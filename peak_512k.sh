#!/usr/bin/env bash
# ============================================================
# THVV — 512k 峰值测试：逐档爬升一键脚本
# 对应 README_LOCAL_NEW.md §3.1（执行前确认）、§3.2（逐档爬升与自动汇总）、§3.3（结果判定）
#
# 前置：README_LOCAL_NEW.md 第 0 章及第 1 章 1.1 → 1.4 已完成
#       （.venv-perf、压测数据集、thvv/configs/.env、环境自检与冒烟）
#
# 用法：
#   bash peak_512k.sh --report              # 推荐：爬全梯度并生成峰值汇总（xlsx + HTML）
#   bash peak_512k.sh --report --start 16   # 从并发 ≥16 的档续爬并汇总本次新增 run
#   bash peak_512k.sh --report --sleep 60   # 自定义档间冷却秒数（默认 120）
#   bash peak_512k.sh                       # 只爬升，不自动汇总（补汇总可用根目录生成器）
#
# 行为（与 §3.2 一致）：
#   - WARMUP_TOKEN_BUDGET=8000000（默认 200 万对 512k 只够预热 4 条，§3.1）
#   - 逐档爬升（N/P 见 §3.1 表）：60/8 → 80/16 → 120/32 → 200/64 → 288/96 → 400/128 → 1200/400
#   - 每档跑完自动检查最新 benchmark_summary.json：
#       成功率 100%  → 冷却后爬下一档
#       成功率 <100% → 停止继续爬档并复核失败原因（最后一个 100% 档仅为上限候选）
#   - 每档原生命令完成后，用根目录峰值生成器重生成无 SLA 单档报告，不改原生源码
#   - --report 汇总逐档 TPM/环比/RPM，明确区分已测得峰值、峰值下限与疑似配额受限
#   - 任一档可 Ctrl+C 止损：已完成档报告保留；被中断档只有半截 db（无 summary），
#     汇总前先删该档目录 thvv/perf/results/perf-512k-<该档时间戳>
#
# 全部命令经 uv 虚拟环境执行（uv run --python .venv-perf ...）
# ============================================================
set -euo pipefail

cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

# ---- 参数 ----
START_P=8
COOLDOWN=120
DO_REPORT=0
while [ $# -gt 0 ]; do
    case "$1" in
        --start)  START_P="$2"; shift 2 ;;
        --sleep)  COOLDOWN="$2"; shift 2 ;;
        --report) DO_REPORT=1; shift ;;
        -h|--help) awk '/^set -/ {exit} NR>1 && /^#/' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "未知参数: $1（--help 查看用法）"; exit 1 ;;
    esac
done
[[ "$START_P"  =~ ^[0-9]+$ ]] || { echo "❌ --start 必须为正整数"; exit 1; }
[[ "$COOLDOWN" =~ ^[0-9]+$ ]] || { echo "❌ --sleep 必须为非负整数"; exit 1; }

# ---- 颜色 ----
if [ -t 1 ]; then
    GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; NC='\033[0m'
else
    GREEN=''; RED=''; YELLOW=''; NC=''
fi

# ---- 前置检查（第 1 章完成情况）----
command -v uv >/dev/null 2>&1 || { echo -e "${RED}❌ 未找到 uv——先完成 README_LOCAL_NEW.md §0.1 / §1.1${NC}"; exit 1; }
[ -d .venv-perf ] || { echo -e "${RED}❌ 未找到 .venv-perf——先完成 §1.1（uv venv + 安装依赖）${NC}"; exit 1; }
[ -f thvv/configs/.env ] || { echo -e "${RED}❌ 未找到 thvv/configs/.env——先完成 §0.2${NC}"; exit 1; }
[ -f thvv/quickstart.sh ] && [ -f thvv/perf/run.sh ] || { echo -e "${RED}❌ 未找到 thvv/quickstart.sh / thvv/perf/run.sh——请在仓库根目录运行本脚本${NC}"; exit 1; }
if [ -f thvv/perf/datasets_clean/perf_zh_512k.jsonl ] || [ -f thvv/perf/datasets/perf_zh_512k.jsonl ]; then
    echo -e "${GREEN}✅ 前置检查通过${NC}"
else
    echo -e "${RED}❌ 未找到 512k 数据集（thvv/perf/datasets[_clean]/perf_zh_512k.jsonl）——先完成 §1.2${NC}"; exit 1
fi

# ---- 根目录峰值扩展检查：原生 run.sh / scripts 无需也不应修改 ----
SYNC_ERRORS=()
[ -f peak_gen_perf_dashboard.py ] || SYNC_ERRORS+=("peak_gen_perf_dashboard.py（文件缺失）")
[ -f peak_gen_report_from_db.py ] || SYNC_ERRORS+=("peak_gen_report_from_db.py（文件缺失）")
if [ "${#SYNC_ERRORS[@]}" -eq 0 ]; then
    if ! uv run --python .venv-perf python3 peak_gen_report_from_db.py --help 2>&1 | grep -q -- '--no-sla'; then
        SYNC_ERRORS+=("peak_gen_report_from_db.py（缺少 --no-sla 兼容参数）")
    fi
    if ! uv run --python .venv-perf python3 peak_gen_perf_dashboard.py --help 2>&1 | grep -q -- '--peak-run-dir'; then
        SYNC_ERRORS+=("peak_gen_perf_dashboard.py（缺少 --peak-run-dir）")
    fi
fi
if [ "${#SYNC_ERRORS[@]}" -gt 0 ]; then
    echo -e "${RED}❌ 峰值扩展文件缺失或版本不一致，请先同步：${NC}"
    printf '  - %s\n' "${SYNC_ERRORS[@]}"
    echo -e "${YELLOW}   需要同步的根目录文件：peak_512k.sh、peak_gen_perf_dashboard.py、peak_gen_report_from_db.py。${NC}"
    echo -e "${YELLOW}   原生 thvv/perf/run.sh 与 thvv/perf/scripts/* 不需要修改。已完成的 run 可用根目录生成器补汇总，无需重测。${NC}"
    exit 1
fi

# ---- 快照已有 run 目录（--report 时只汇总本次新增）----
mapfile -t BEFORE_DIRS < <(ls -d thvv/perf/results/perf-512k-* 2>/dev/null || true)

# ---- §3.2：预热预算调大 + 逐档爬升 ----
export WARMUP_TOKEN_BUDGET=8000000
MAX_P=400
LADDER=("60 8" "80 16" "120 32" "200 64" "288 96" "400 128" "1200 400")

on_int() {
    echo ""
    echo -e "${YELLOW}⚠️  已中断：已完成各档报告保留；被中断的档只有半截 db（无 summary）。${NC}"
    echo -e "${YELLOW}    汇总前请删除被中断档的目录：rm -rf thvv/perf/results/perf-512k-<该档时间戳>${NC}"
    exit 130
}
trap on_int INT

# 检查本档新生成的 benchmark_summary.json 成功率（§3.2）
# 返回码：0=100%；1=<100%（到顶）；2=summary 异常/缺失
check_success() {
    BENCH_START="$1" uv run --python .venv-perf python3 - <<'PYEOF'
import json, glob, os, sys
files = glob.glob('thvv/perf/results/perf-512k-*/**/benchmark_summary.json', recursive=True)
if not files:
    print('❌ 未找到任何 benchmark_summary.json'); sys.exit(2)
s = max(files, key=os.path.getmtime)
if os.path.getmtime(s) < float(os.environ['BENCH_START']):
    print('❌ 本档未生成 summary（最新 summary 来自更早的档）: ' + s); sys.exit(2)
d = json.load(open(s))
succ = d.get('Success Requests'); total = d.get('Total Requests')
print('最新档: ' + s)
print('成功率: {} / {}'.format(succ, total))
sys.exit(0 if total and succ == total else 1)
PYEOF
}

# 原生 run.sh 会先生成带 SLA 的单档报告；峰值场景随后用根目录扩展重生成同名报告。
# 这样不改原生源码，也能保证最终保留的单档 HTML/XLSX 均无 SLA。
regenerate_level_report() {
    local bench_start="$1" p="$2" d xlsx
    d=$(ls -td thvv/perf/results/perf-512k-* 2>/dev/null | head -1)
    if [ -z "$d" ] || [ "$(stat -c %Y "$d")" -lt "$bench_start" ]; then
        echo -e "${RED}❌ 未找到本档 run 目录，无法重生成无 SLA 单档报告${NC}" >&2
        return 1
    fi
    echo "[report] 峰值场景：用根目录扩展重生成无 SLA 单档报告（不改原生源码）..."
    uv run --python .venv-perf python3 peak_gen_perf_dashboard.py \
        --run-dir "$d" --title "512k 峰值单档测试（P=$p）" \
        --out "$d/性能测试报告.html"
    xlsx=$(find "$d" -maxdepth 1 -type f -name '性能测试报告*.xlsx' -print -quit)
    [ -n "$xlsx" ] || xlsx="$d/性能测试报告.xlsx"
    uv run --python .venv-perf python3 peak_gen_report_from_db.py \
        --results-dir thvv/perf/results --filter "$(basename "$d")" \
        --no-sla --no-tpm-html --out "$xlsx"
}

echo ""
echo "============================================================"
echo " 512k 峰值测试 — 逐档爬升（README_LOCAL_NEW.md §3.2）"
echo "============================================================"
echo " 起爬并发: $START_P    档间冷却: ${COOLDOWN}s"
echo " 预热预算: WARMUP_TOKEN_BUDGET=$WARMUP_TOKEN_BUDGET"
echo " 并发梯度: 8 → 16 → 32 → 64 → 96 → 128 → 400（N: 60 → 80 → 120 → 200 → 288 → 400 → 1200）"
echo " 任一档可 Ctrl+C 止损（已完成档报告保留）；确认平台即可停（§3.3）"
echo ""

peak=""
top=0
aborted=0
for lv in "${LADDER[@]}"; do
    N="${lv% *}"; P="${lv#* }"
    if [ "$P" -lt "$START_P" ]; then
        echo "跳过档 P=$P（--start=$START_P）"
        continue
    fi
    echo "============================================================"
    echo ">>> 开始压测：并发 P=$P，请求数 N=$N"
    echo "============================================================"
    t0=$(date +%s)
    if ! uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k "$N" "$P"; then
        echo -e "${RED}❌ 本档压测命令异常退出（配置/网络/配额问题，非成功率判定）${NC}"
        echo -e "${YELLOW}   排查后从该档续爬：bash peak_512k.sh --start $P${NC}"
        aborted=1
        break
    fi
    rc=0
    check_success "$t0" || rc=$?
    if [ "$rc" -ne 2 ]; then
        regenerate_level_report "$t0" "$P"
    fi
    if [ "$rc" -eq 0 ]; then
        peak="P=$P（N=$N）"
        echo -e "${GREEN}✅ 成功率 100%——该档计入最大负载候选${NC}"
        if [ "$P" -lt "$MAX_P" ]; then
            echo "[wait] 档间冷却 ${COOLDOWN}s（对齐 bench-all 的 BUCKET_COOLDOWN）..."
            sleep "$COOLDOWN"
        fi
    elif [ "$rc" -eq 1 ]; then
        echo -e "${YELLOW}[stop] 成功率 <100%——停止继续爬档；最后一个 100% 档仅作有效上限候选，需复核失败原因（§3.3）${NC}"
        top=1
        break
    else
        echo -e "${RED}❌ 本档 summary 异常/缺失，停止爬升；排查后：bash peak_512k.sh --start $P${NC}"
        aborted=1
        break
    fi
done

# ---- 收集本次新增 run（半截档自动排除）----
NEW_RUNS=()
for d in thvv/perf/results/perf-512k-*; do
    [ -d "$d" ] || continue
    is_old=0
    for b in "${BEFORE_DIRS[@]}"; do [ "$b" = "$d" ] && { is_old=1; break; }; done
    [ "$is_old" -eq 1 ] && continue
    name="$(basename "$d")"
    if find "$d" -name benchmark_summary.json -print -quit | grep -q .; then
        NEW_RUNS+=("$name")
    else
        echo -e "${YELLOW}⚠️  $name 无 benchmark_summary.json（被中断的半截档），已排除在汇总外；建议删除：rm -rf thvv/perf/results/$name${NC}"
    fi
done

# ---- 结论（README_LOCAL_NEW.md §3.3）----
echo ""
echo "============================================================"
echo " 结论（§3.3：最大有效并发，当前测试条件）"
echo "============================================================"
if [ -n "$peak" ]; then
    if [ "$top" -eq 1 ]; then
        echo "  当前有效上限候选 = $peak"
        echo "  更高档位成功率 <100%——需按 429 / 超时 / 5xx / 其他 4xx 复核原因后再定上限"
    elif [ "$aborted" -eq 0 ]; then
        echo "  当前已验证最大并发 = $peak（本次执行档位均 100%，未测到上限）"
        echo "  如需更高并发，可在脚本 LADDER 中追加档位"
    else
        echo "  当前已验证最大并发 = $peak（异常中断，仅为已完成档结果）"
    fi
else
    if [ "$top" -eq 1 ]; then
        echo "  ⚠️ 最低档即成功率 <100%——先检查配置 / 网关 TPM 配额（§3.1）"
    else
        echo "  ⚠️ 首个执行档异常退出，未形成判定"
    fi
fi
echo ""
echo "TPM 判定（§3.3）：相邻档增幅 ≥5% 且未过载 = 未饱和，当前最高值仅作峰值下限；"
echo "出现 <5% 平台或更高档过载，并排除配额/配置/客户端问题后，才将最高且 100% 档记为实测峰值"

# ---- §3.2 自动汇总 ----
if [ "${#NEW_RUNS[@]}" -gt 0 ]; then
    filter_str="${NEW_RUNS[*]}"
    echo ""
    echo "本次新增 run：$filter_str"
    echo ""
    GROUP_DIR="thvv/perf/results/_group_512k_peak"
    XLSX_OUT="thvv/perf/results/性能测试报告_512k峰值.xlsx"
    echo "补汇总命令（可直接复制，目录名已填好）："
    echo "  uv run --python .venv-perf python3 peak_gen_report_from_db.py \\"
    echo "    --results-dir thvv/perf/results --filter $filter_str --no-sla --no-tpm-html \\"
    echo "    --out $XLSX_OUT"
    echo "  uv run --python .venv-perf python3 peak_gen_perf_dashboard.py \\"
    for f in "${NEW_RUNS[@]}"; do
        echo "    --peak-run-dir thvv/perf/results/$f \\"
    done
    echo "    --title '512k 模型服务峰值测试汇总' --out $GROUP_DIR/性能测试报告.html"
    if [ "$DO_REPORT" -eq 1 ]; then
        echo ""
        echo ">>> --report：自动执行 §3.2 汇总（含峰值 TPM 结论，无 SLA 判定）……"
        uv run --python .venv-perf python3 peak_gen_report_from_db.py \
            --results-dir thvv/perf/results --filter "${NEW_RUNS[@]}" \
            --no-sla --no-tpm-html \
            --out "$XLSX_OUT"
        PEAK_RUN_ARGS=()
        for f in "${NEW_RUNS[@]}"; do
            PEAK_RUN_ARGS+=(--peak-run-dir "thvv/perf/results/$f")
        done
        uv run --python .venv-perf python3 peak_gen_perf_dashboard.py \
            "${PEAK_RUN_ARGS[@]}" \
            --title "512k 模型服务峰值测试汇总" \
            --out "$GROUP_DIR/性能测试报告.html"
        echo ""
        echo -e "${GREEN}✅ 汇总产物：$XLSX_OUT + $GROUP_DIR/性能测试报告.html${NC}"
    fi
else
    echo ""
    echo "本次没有产生新的完整 run 目录，无需汇总。"
fi
