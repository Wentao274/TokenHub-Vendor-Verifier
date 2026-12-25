#!/usr/bin/env bash
# ============================================================
# THVV — 词元工厂三场景性能压测：顺序执行 + 统一汇总
# 场景：32K×128（N=400）→ 128K×16（N=80）→ 512K×8（N=60）
#
# 前置：README_LOCAL_NEW.md 第 0 章及第 1 章 1.1 → 1.4 已完成
#       （.venv-perf、压测数据集、thvv/configs/.env、环境自检与冒烟）
# 用法：
#   bash perf_test.sh --report          # 推荐：跑三场景并汇总 HTML + XLSX
#   bash perf_test.sh --report --sleep 120  # 自定义场景间隔（默认 120 秒）
#   bash perf_test.sh                   # 只跑三场景，不自动汇总
#
# 原生源码零修改：
#   - 压测：thvv/quickstart.sh / thvv/perf/run.sh
#   - HTML/XLSX：根目录 perf_test_report.py 直接计算 TTFT/TPOT/Input TPS/Output TPS/Total TPS/RPM（不含 SLA）
# 全部命令经 uv 虚拟环境执行（uv run --python .venv-perf ...）
# ============================================================
set -euo pipefail

cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

DO_REPORT=0
COOLDOWN=120
while [ $# -gt 0 ]; do
    case "$1" in
        --report) DO_REPORT=1; shift ;;
        --sleep)  COOLDOWN="$2"; shift 2 ;;
        -h|--help) awk '/^set -/ {exit} NR>1 && /^#/' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "未知参数: $1（--help 查看用法）"; exit 1 ;;
    esac
done
[[ "$COOLDOWN" =~ ^[0-9]+$ ]] || { echo "❌ --sleep 必须为非负整数"; exit 1; }

if [ -t 1 ]; then
    GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; NC='\033[0m'
else
    GREEN=''; RED=''; YELLOW=''; NC=''
fi

command -v uv >/dev/null 2>&1 || { echo -e "${RED}❌ 未找到 uv——先完成 README_LOCAL_NEW.md §0.1 / §1.1${NC}"; exit 1; }
[ -d .venv-perf ] || { echo -e "${RED}❌ 未找到 .venv-perf——先完成 §1.1${NC}"; exit 1; }
[ -f thvv/configs/.env ] || { echo -e "${RED}❌ 未找到 thvv/configs/.env——先完成 §0.2${NC}"; exit 1; }
[ -f thvv/quickstart.sh ] && [ -f thvv/perf/run.sh ] || {
    echo -e "${RED}❌ 未找到原生 thvv/quickstart.sh / thvv/perf/run.sh${NC}"; exit 1; }
[ -f thvv/perf/scripts/gen_perf_dashboard.py ] && [ -f thvv/perf/scripts/gen_report_from_db.py ] || {
    echo -e "${RED}❌ 未找到原生报告生成器${NC}"; exit 1; }
[ -f perf_test_report.py ] || {
    echo -e "${RED}❌ 未找到根目录 perf_test_report.py——请同步该文件后重试${NC}"; exit 1; }

# 读取连接配置，供候选 run 的 model/url 校验使用；不打印密钥。
set -a; source thvv/configs/.env; set +a

if [ -n "${DATASET_DIR:-}" ]; then
    if [[ "$DATASET_DIR" = /* ]]; then DS_ROOT="$DATASET_DIR"; else DS_ROOT="thvv/perf/$DATASET_DIR"; fi
elif [ -d thvv/perf/datasets_clean ]; then
    DS_ROOT="thvv/perf/datasets_clean"
else
    DS_ROOT="thvv/perf/datasets"
fi
for bucket in 32k 128k 512k; do
    [ -f "$DS_ROOT/perf_zh_${bucket}.jsonl" ] || {
        echo -e "${RED}❌ 未找到数据集: $DS_ROOT/perf_zh_${bucket}.jsonl——先完成 §1.2${NC}"; exit 1; }
done

on_int() {
    echo ""
    echo -e "${YELLOW}⚠️ 已中断：已完成场景保留；当前半截 run 不会进入汇总。${NC}"
    exit 130
}
trap on_int INT

# 用参数、mtime 和场景前快照识别唯一候选 run；拒绝用“最新三个目录”猜测。
identify_run() {
    local bucket="$1" expected_p="$2" expected_n="$3" t0="$4" before_names="$5"
    SCENARIO_BUCKET="$bucket" EXPECTED_P="$expected_p" EXPECTED_N="$expected_n" \
    BENCH_START="$t0" BEFORE_NAMES="$before_names" \
    EXPECTED_MODEL="${MODEL_NAME:-}" EXPECTED_URL="${API_URL:-}" PROTOCOL="${PROTOCOL:-openai}" \
    uv run --python .venv-perf python3 - <<'PYEOF'
import json, os, sys
from pathlib import Path

bucket = os.environ['SCENARIO_BUCKET']
p, n = int(os.environ['EXPECTED_P']), int(os.environ['EXPECTED_N'])
t0 = float(os.environ['BENCH_START'])
before = set(os.environ['BEFORE_NAMES'].splitlines())
expected_model = os.environ.get('EXPECTED_MODEL', '')
expected_url = os.environ.get('EXPECTED_URL', '').rstrip('/')
suffix = '/messages' if os.environ.get('PROTOCOL') == 'anthropic' else '/chat/completions'
candidates = []
for d in sorted(Path('thvv/perf/results').glob(f'perf-{bucket}-*')):
    if not d.is_dir() or d.name in before:
        continue
    for args_file in d.glob(f'*/parallel_{p}_number_{n}/benchmark_args.json'):
        summary_file = args_file.with_name('benchmark_summary.json')
        db_file = args_file.with_name('benchmark_data.db')
        if not summary_file.is_file() or not db_file.is_file():
            continue
        if summary_file.stat().st_mtime < t0:
            continue
        try:
            args = json.loads(args_file.read_text(encoding='utf-8'))
            summary = json.loads(summary_file.read_text(encoding='utf-8'))
        except Exception:
            continue
        actual_url = str(args.get('url') or '').rstrip('/')
        url_ok = (not expected_url or actual_url in (expected_url, expected_url + suffix))
        if not all((
            args.get('parallel') == p,
            args.get('number') == n,
            str(args.get('dataset_path') or '').endswith(f'perf_zh_{bucket}.jsonl'),
            not expected_model or args.get('model') == expected_model,
            url_ok,
            summary.get('Concurrency') == p,
            summary.get('Total Requests') == n,
        )):
            continue
        candidates.append((d.name, summary))

if len(candidates) != 1:
    print(f'❌ 场景 {bucket} 应有唯一有效 run，实际为 {len(candidates)} 个: '
          + ', '.join(name for name, _ in candidates), file=sys.stderr)
    sys.exit(2)
name, summary = candidates[0]
succ, total = summary.get('Success Requests'), summary.get('Total Requests')
print(f'本场景 run: {name}；成功率: {succ}/{total}', file=sys.stderr)
print(name)
PYEOF
}

RUNS=()
run_scenario() {
    local idx="$1" bucket="$2" p="$3" default_n="$4"
    local n_var="N_${bucket}"
    local expected_n="${!n_var:-$default_n}"
    local t0 before_names run_name collision

    echo ""
    echo "============================================================"
    echo " 场景 $idx/3：$bucket × 并发 $p（N=$expected_n）"
    echo "============================================================"

    # 原生目录只有分钟精度；当前分钟目录已存在时拒绝复用，避免 DB 冲突/历史混淆。
    collision="thvv/perf/results/perf-${bucket}-$(date +%Y%m%d-%H%M)"
    if [ -e "$collision" ]; then
        echo -e "${RED}❌ 当前分钟输出目录已存在，拒绝复用: $collision${NC}" >&2
        echo -e "${YELLOW}   请等待下一分钟，或先备份/改名该目录后重试。${NC}" >&2
        return 1
    fi

    t0=$(date +%s)
    before_names=$(find thvv/perf/results -maxdepth 1 -type d -name "perf-${bucket}-*" -printf '%f\n' 2>/dev/null || true)
    if ! BUCKETS="$bucket" CONCURRENCY_LADDER="$p" TPM_BUDGET=0 \
        uv run --python .venv-perf bash thvv/quickstart.sh perf bench-all; then
        echo -e "${RED}❌ 场景命令异常退出: $bucket${NC}" >&2
        return 1
    fi
    if ! run_name=$(identify_run "$bucket" "$p" "$expected_n" "$t0" "$before_names"); then
        echo -e "${RED}❌ 无法确认场景 $bucket 的本次 run；不生成汇总，避免混入历史结果。${NC}" >&2
        return 1
    fi
    RUNS+=("$run_name")
    echo -e "${GREEN}✅ 场景 $bucket 已确认: $run_name${NC}"
}

echo "============================================================"
echo " 词元工厂三场景性能压测"
echo " 32K×128 → 128K×16 → 512K×8；场景间隔 ${COOLDOWN}s"
echo " 原生 run.sh / 报告脚本保持不变"
echo "============================================================"

run_scenario 1 32k 128 400
sleep "$COOLDOWN"
run_scenario 2 128k 16 80
sleep "$COOLDOWN"
run_scenario 3 512k 8 60

if [ "${#RUNS[@]}" -ne 3 ]; then
    echo -e "${RED}❌ 未收齐三个场景的 run，停止汇总。${NC}" >&2
    exit 1
fi

GROUP_DIR="thvv/perf/results/_group_perf_test_$(date +%Y%m%d-%H%M%S)"
echo ""
echo "本次三个 run：${RUNS[*]}"
echo "汇总组目录：$GROUP_DIR"

print_commands() {
    echo ""
    echo "补汇总命令（目录名已填好，直接计算词元工厂指标，不含 SLA）："
    echo "  uv run --python .venv-perf python3 perf_test_report.py \\"
    echo "    --results-dir thvv/perf/results --filter ${RUNS[*]} \\"
    echo "    --title '词元工厂三场景性能压测汇总' --out-dir $GROUP_DIR"
}

print_commands
if [ "$DO_REPORT" -eq 1 ]; then
    echo ""
    echo ">>> --report：直接计算 TTFT/TPOT/Input TPS/Output TPS/Total TPS/RPM，生成无 SLA 的统一 HTML + XLSX……"
    uv run --python .venv-perf python3 perf_test_report.py \
        --results-dir thvv/perf/results --filter "${RUNS[@]}" \
        --title "词元工厂三场景性能压测汇总" \
        --out-dir "$GROUP_DIR" \
        ${MODEL_NAME:+--model "$MODEL_NAME"} \
        ${API_URL:+--api-url "$API_URL"}
    echo ""
    echo -e "${GREEN}✅ 汇总 HTML：$GROUP_DIR/性能测试报告.html${NC}"
    echo -e "${GREEN}✅ 汇总 XLSX：$GROUP_DIR/性能测试报告.xlsx${NC}"
fi
