#!/usr/bin/env python3
"""THVV Jenkins 编排辅助入口；只新增流程代码，不修改原生测试文件。"""

from __future__ import annotations

import argparse
import builtins
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_KEYS = (
    "API_URL",
    "API_KEY",
    "MODEL_NAME",
    "PROTOCOL",
    "TOKENIZER",
    "TEMPERATURE",
    "CLIENT",
    "PROVIDER",
    "JUDGE_API_KEY",
    "JUDGE_BASE_URL",
    "JUDGE_MODEL",
    "JUDGE_TEMPERATURE",
    "JUDGE_MAX_TOKENS",
)
SECRET_KEYS = {"API_KEY", "JUDGE_API_KEY"}
PERF_BUCKETS = ("1k", "9k", "16k", "32k", "64k", "128k", "200k", "512k", "1m")
DEFAULT_REQUESTS = {1: 20, 4: 40, 8: 60, 16: 80, 32: 120, 64: 200, 128: 400}


def load_params(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        params = json.load(handle)
    if not isinstance(params, dict):
        raise ValueError("构建参数必须是 JSON 对象")
    return params


def text(params: dict, key: str) -> str:
    value = params.get(key, "")
    return "" if value is None else str(value).strip()


def positive_int(value: str, name: str, allow_empty: bool = False) -> int | None:
    if not value and allow_empty:
        return None
    if not re.fullmatch(r"[1-9][0-9]*", value):
        raise ValueError(f"{name} 必须是正整数，当前值: {value!r}")
    return int(value)


def temperature(value: str, name: str) -> float | None:
    if not value:
        return None
    try:
        result = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} 必须是数字，当前值: {value!r}") from exc
    if not 0.0 <= result <= 2.0:
        raise ValueError(f"{name} 必须在 0.0 到 2.0 之间，当前值: {result}")
    return result


def split_values(value: str) -> list[str]:
    return [item for item in re.split(r"[\s,]+", value.strip()) if item]


def normalize_datasets(params: dict) -> str:
    datasets = split_values(text(params, "EVAL_DATASETS"))
    if not datasets:
        raise ValueError("EVAL_DATASETS 至少需要一个数据集")
    for dataset in datasets:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", dataset) or dataset in (".", ".."):
            raise ValueError(f"非法数据集名称: {dataset!r}")
    if "all" in datasets and len(datasets) != 1:
        raise ValueError("EVAL_DATASETS=all 时不能同时指定其他数据集")
    return ",".join(dict.fromkeys(datasets))


def parse_concurrency(value: str) -> list[int]:
    values = split_values(value)
    return [positive_int(item, "并发数") for item in values]


def parse_bucket_concurrency(raw: str) -> dict[str, list[int]]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"PERF_BUCKET_CONCURRENCY 不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("PERF_BUCKET_CONCURRENCY 必须是 JSON 对象")
    result: dict[str, list[int]] = {}
    for raw_bucket, raw_values in data.items():
        bucket = str(raw_bucket).strip().lower()
        if bucket not in PERF_BUCKETS:
            raise ValueError(f"未知 perf 上下文档位: {bucket}")
        if isinstance(raw_values, int):
            raw_values = [raw_values]
        if isinstance(raw_values, str):
            values = parse_concurrency(raw_values)
        elif isinstance(raw_values, list):
            values = [positive_int(str(item), f"{bucket} 并发数") for item in raw_values]
        else:
            raise ValueError(f"{bucket} 的并发数必须是整数、列表或逗号分隔字符串")
        result[bucket] = sorted(set(values))
    return result


def parse_bucket_requests(raw: str) -> dict[str, int]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"PERF_BUCKET_REQUESTS 不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("PERF_BUCKET_REQUESTS 必须是 JSON 对象")
    result = {}
    for raw_bucket, raw_number in data.items():
        bucket = str(raw_bucket).strip().lower()
        if bucket not in PERF_BUCKETS:
            raise ValueError(f"未知 perf 上下文档位: {bucket}")
        result[bucket] = positive_int(str(raw_number).strip(), f"{bucket} 请求数")
    return result


def build_perf_plan(params: dict) -> list[dict]:
    buckets = [item.lower() for item in split_values(text(params, "PERF_BUCKETS"))]
    buckets = list(dict.fromkeys(buckets))
    if not buckets:
        raise ValueError("PERF_BUCKETS 至少需要一个上下文档位")
    unknown = [bucket for bucket in buckets if bucket not in PERF_BUCKETS]
    if unknown:
        raise ValueError(f"未知 perf 上下文档位: {', '.join(unknown)}；可选: {', '.join(PERF_BUCKETS)}")

    common = parse_concurrency(text(params, "PERF_CONCURRENCY"))
    overrides = parse_bucket_concurrency(text(params, "PERF_BUCKET_CONCURRENCY"))
    common_requests = positive_int(text(params, "PERF_REQUESTS"), "PERF_REQUESTS", allow_empty=True)
    request_overrides = parse_bucket_requests(text(params, "PERF_BUCKET_REQUESTS"))

    plan = []
    for bucket in buckets:
        parallels = overrides.get(bucket, common)
        if not parallels:
            raise ValueError(f"档位 {bucket} 没有可用并发数，请设置通用并发或该档位的覆盖值")
        for parallel in sorted(set(parallels)):
            default_number = common_requests or DEFAULT_REQUESTS.get(parallel, 100)
            number = request_overrides.get(bucket, default_number)
            plan.append({"bucket": bucket, "parallel": parallel, "number": number})
    return plan


def validate_output_name(value: str, name: str, allow_slash: bool = False) -> None:
    """限制会进入原生输出目录名的参数，避免路径穿越和附件 Pattern 歧义。"""
    if not value or value.startswith(("/", "\\")) or "\\" in value:
        raise ValueError(f"{name} 含非法路径字符: {value!r}")
    parts = value.split("/") if allow_slash else [value]
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in (".", "..") for part in parts):
        suffix = "；模型名可用 / 分隔安全路径段" if allow_slash else ""
        raise ValueError(f"{name} 仅支持字母、数字、点、下划线和短横线{suffix}，当前值: {value!r}")


def validate_params(params: dict) -> None:
    test_type = text(params, "TEST_TYPE")
    if test_type not in ("eval", "perf"):
        raise ValueError("TEST_TYPE 仅支持 eval 或 perf")
    for key in ("API_URL", "API_KEY", "MODEL_NAME"):
        if not text(params, key):
            hint = "；无认证服务请填 EMPTY" if key == "API_KEY" else ""
            raise ValueError(f"{key} 不能为空{hint}")
    validate_output_name(text(params, "MODEL_NAME"), "MODEL_NAME", allow_slash=True)
    validate_output_name(text(params, "PROVIDER") or "unknown", "PROVIDER")
    if not re.match(r"^https?://", text(params, "API_URL")):
        raise ValueError("API_URL 必须是 http(s) 绝对地址")
    protocol = text(params, "PROTOCOL")
    if protocol not in ("openai", "anthropic"):
        raise ValueError("PROTOCOL 仅支持 openai 或 anthropic")
    if test_type == "eval" and protocol != "openai":
        raise ValueError("当前原生 eval 入口仅支持 openai；anthropic 请仅用于 perf")
    temperature(text(params, "TEMPERATURE"), "TEMPERATURE")
    temperature(text(params, "EVAL_TEMPERATURE"), "EVAL_TEMPERATURE")
    temperature(text(params, "JUDGE_TEMPERATURE"), "JUDGE_TEMPERATURE")
    positive_int(text(params, "JUDGE_MAX_TOKENS"), "JUDGE_MAX_TOKENS", allow_empty=True)
    positive_int(text(params, "EVAL_REPEATS"), "EVAL_REPEATS", allow_empty=True)
    positive_int(text(params, "EVAL_BATCH_SIZE"), "EVAL_BATCH_SIZE", allow_empty=True)
    judge_url = text(params, "JUDGE_BASE_URL")
    if judge_url and not re.match(r"^https?://", judge_url):
        raise ValueError("JUDGE_BASE_URL 必须是 http(s) 绝对地址")

    if test_type == "eval":
        datasets = normalize_datasets(params).split(",")
        if set(datasets) & {"hle", "simple_qa", "all"}:
            for key in ("JUDGE_MODEL", "JUDGE_BASE_URL", "JUDGE_API_KEY"):
                if not text(params, key):
                    raise ValueError(f"hle/simple_qa/all 需要配置 {key}")
    else:
        build_perf_plan(params)


def configure(params_path: str) -> int:
    params = load_params(params_path)
    validate_params(params)
    template = ROOT / "thvv" / "configs" / "env.example"
    env_file = ROOT / "thvv" / "configs" / ".env"
    if not template.is_file():
        raise FileNotFoundError(f"找不到配置模板: {template}")

    # 工作副本使用硬链接节省数据集空间。写 .env 前必须先解除链接，
    # 再复制模板，确保不会覆盖源仓库或其他构建的配置。
    if env_file.exists() or env_file.is_symlink():
        env_file.unlink()
    shutil.copyfile(template, env_file)

    values = {key: text(params, key) for key in ENV_KEYS}
    seen = set()
    output = []
    pattern = re.compile(r"^\s*(?:#\s*)?([A-Z][A-Z0-9_]*)=")
    for line in env_file.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        key = match.group(1) if match else None
        if key in values and key not in seen:
            output.append(f"{key}={shlex.quote(values[key])}")
            seen.add(key)
        else:
            output.append(line)
    missing = [key for key in ENV_KEYS if key not in seen]
    if missing:
        output.extend(["", "# -------- Jenkins 构建参数 --------"])
        output.extend(f"{key}={shlex.quote(values[key])}" for key in missing)
    env_file.write_text("\n".join(output) + "\n", encoding="utf-8")
    os.chmod(env_file, 0o600)

    build_dir = Path(params_path).resolve().parent
    results_dir = build_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    public_params = {key: value for key, value in params.items() if key not in SECRET_KEYS}
    public_params["EVAL_DATASETS"] = (
        normalize_datasets(params) if text(params, "TEST_TYPE") == "eval" else text(params, "EVAL_DATASETS")
    )
    public_params["PERF_PLAN"] = build_perf_plan(params) if text(params, "TEST_TYPE") == "perf" else []
    with open(results_dir / "test-plan.json", "w", encoding="utf-8") as handle:
        json.dump(public_params, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    print(f"已从 {template} 重新生成 {env_file}")
    for key in ENV_KEYS:
        print(f"  {key}={'<已设置，不打印>' if key in SECRET_KEYS else values[key] or '<空>'}")
    if text(params, "TEST_TYPE") == "perf":
        print("perf 执行矩阵:")
        for item in public_params["PERF_PLAN"]:
            print(f"  {item['bucket']} parallel={item['parallel']} number={item['number']}")
    else:
        print(f"eval 数据集: {public_params['EVAL_DATASETS']}")
    return 0


def run_eval(params_path: str) -> int:
    params = load_params(params_path)
    validate_params(params)
    scripts_dir = ROOT / "thvv" / "eval" / "scripts"
    sys.path.insert(0, str(scripts_dir))
    import run_eval  # noqa: PLC0415

    # 原脚本成功后会删除 predictions/reviews/reports 散目录。仅在当前进程内
    # 替换清理钩子，磁盘上的原生 run_eval.py 保持不变，从而完整保留原始输出。
    def preserve_raw_outputs(_summaries):
        print("Jenkins: 保留 predictions/reviews/reports 原始目录，不执行收尾清理。")

    run_eval._cleanup_redundant_artifacts = preserve_raw_outputs

    # 原脚本会打印完整 evalscope 命令（含 --api-key 和 judge key）。只在当前
    # 进程中包装 print 脱敏，实际 subprocess 参数不变。JSON 转义和原始形式
    # 都按长度从长到短替换，避免特殊字符及重叠密钥造成部分泄露。
    redactions = set()
    for key in SECRET_KEYS:
        secret = text(params, key)
        if not secret:
            continue
        redactions.add(secret)
        redactions.add(json.dumps(secret)[1:-1])
        redactions.add(json.dumps(secret, ensure_ascii=False)[1:-1])
    redactions.discard("")
    redactions = sorted(redactions, key=len, reverse=True)

    def safe_print(*args, **kwargs):
        redacted = []
        for arg in args:
            value = str(arg)
            for secret in redactions:
                value = value.replace(secret, "<已脱敏>")
            redacted.append(value)
        builtins.print(*redacted, **kwargs)

    run_eval.print = safe_print

    # 原生 run_eval.py 只组装 Judge 的 model_id/api_url/api_key。通过当前进程的
    # 包装函数补充其已支持的 generation_config，不修改磁盘上的原生文件。
    original_build_eval_command = run_eval.build_eval_command
    judge_temperature = temperature(text(params, "JUDGE_TEMPERATURE"), "JUDGE_TEMPERATURE")
    judge_max_tokens = positive_int(text(params, "JUDGE_MAX_TOKENS"), "JUDGE_MAX_TOKENS", allow_empty=True)

    def build_eval_command_with_judge_config(args, dataset_key, run_dir=None):
        cmd, output_dir = original_build_eval_command(args, dataset_key, run_dir)
        if dataset_key not in ("hle", "simple_qa"):
            return cmd, output_dir
        if judge_temperature is None and judge_max_tokens is None:
            return cmd, output_dir
        try:
            flag_index = cmd.index("--judge-model-args")
            judge_args = json.loads(cmd[flag_index + 1])
        except (ValueError, IndexError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"无法为 {dataset_key} 注入 Judge 采样参数: {exc}") from exc
        generation_config = dict(judge_args.get("generation_config") or {})
        if judge_temperature is not None:
            generation_config["temperature"] = judge_temperature
        if judge_max_tokens is not None:
            generation_config["max_tokens"] = judge_max_tokens
        judge_args["generation_config"] = generation_config
        cmd[flag_index + 1] = json.dumps(judge_args, ensure_ascii=False)
        return cmd, output_dir

    run_eval.build_eval_command = build_eval_command_with_judge_config

    api_url = text(params, "API_URL")
    base_url = api_url
    for suffix in ("/chat/completions", "/v1/messages"):
        if base_url.endswith(suffix):
            base_url = base_url[: -len(suffix)]
            break

    argv = [
        "run_eval.py",
        "--datasets", normalize_datasets(params),
        "--model_name", text(params, "MODEL_NAME"),
        "--provider", text(params, "PROVIDER") or "unknown",
        "--base_url", base_url,
        "--api_key", text(params, "API_KEY"),
        "--judge_model", text(params, "JUDGE_MODEL"),
        "--judge_base_url", text(params, "JUDGE_BASE_URL"),
        "--judge_api_key", text(params, "JUDGE_API_KEY"),
    ]
    optional_values = (
        ("--temperature", text(params, "EVAL_TEMPERATURE")),
        ("--repeats", text(params, "EVAL_REPEATS")),
        ("--eval_batch_size", text(params, "EVAL_BATCH_SIZE")),
    )
    for flag, value in optional_values:
        if value:
            argv.extend((flag, value))
    sys.argv = argv
    run_eval.main()
    return 0


def run_command(command: list[str], cwd: Path = ROOT) -> None:
    print("+ " + shlex.join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def discover_run(results_dir: Path, bucket: str, parallel: int, before: set[str]) -> str:
    candidates = sorted(
        path.name
        for path in results_dir.glob(f"perf-{bucket}-p{parallel}-*")
        if path.is_dir() and path.name not in before
    )
    if len(candidates) != 1:
        raise RuntimeError(
            f"无法唯一识别 {bucket}/parallel={parallel} 的本次输出目录，候选: {candidates}"
        )
    return candidates[0]


def validate_perf_run(results_dir: Path, run_tag: str, item: dict, params: dict) -> None:
    """原生 run.sh 未启用 pipefail，必须用 DB、参数和 summary 确认测试点完整。"""
    bucket = item["bucket"]
    parallel = item["parallel"]
    number = item["number"]
    run_dir = results_dir / run_tag
    args_files = list(run_dir.glob(f"**/parallel_{parallel}_number_{number}/benchmark_args.json"))
    if len(args_files) != 1:
        raise RuntimeError(
            f"{run_tag} 应有一个 parallel_{parallel}_number_{number} 参数文件，实际: {len(args_files)}"
        )
    args_file = args_files[0]
    summary_file = args_file.with_name("benchmark_summary.json")
    db_file = args_file.with_name("benchmark_data.db")
    if not summary_file.is_file() or not db_file.is_file():
        raise RuntimeError(f"{run_tag} 缺少 benchmark_summary.json 或 benchmark_data.db，测试点未完整结束")
    try:
        bench_args = json.loads(args_file.read_text(encoding="utf-8"))
        summary = json.loads(summary_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"{run_tag} 的参数或 summary 无法解析: {exc}") from exc
    checks = (
        bench_args.get("parallel") == parallel,
        bench_args.get("number") == number,
        bench_args.get("model") == text(params, "MODEL_NAME"),
        str(bench_args.get("dataset_path") or "").endswith(f"perf_zh_{bucket}.jsonl"),
        summary.get("Concurrency") == parallel,
        summary.get("Total Requests") == number,
    )
    if not all(checks):
        raise RuntimeError(f"{run_tag} 的模型、档位、并发或请求数与本次计划不一致")

    connection = None
    try:
        connection = sqlite3.connect(f"file:{db_file.resolve().as_posix()}?mode=ro", uri=True)
        row_count = connection.execute("SELECT COUNT(*) FROM result").fetchone()[0]
    except sqlite3.Error as exc:
        raise RuntimeError(f"{run_tag} 的 benchmark_data.db 不可读或缺少 result 表: {exc}") from exc
    finally:
        if connection is not None:
            connection.close()
    if row_count != number:
        raise RuntimeError(f"{run_tag} 的 DB 请求记录数为 {row_count}，应为 {number}，测试点未完整结束")


def run_perf(params_path: str, dry_run: bool = False) -> int:
    params = load_params(params_path)
    validate_params(params)
    plan = build_perf_plan(params)
    if dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0

    results_dir = ROOT / "thvv" / "perf" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    execution_file = results_dir / "jenkins-perf-execution.json"
    run_tags = []

    for item in plan:
        bucket = item["bucket"]
        parallel = item["parallel"]
        number = item["number"]
        before = {path.name for path in results_dir.glob(f"perf-{bucket}-p{parallel}-*")}
        run_command([
            "uv", "run", "--python", ".venv-perf",
            "bash", "thvv/quickstart.sh", "perf", "bench",
            bucket, str(number), str(parallel),
        ])
        run_tag = discover_run(results_dir, bucket, parallel, before)
        validate_perf_run(results_dir, run_tag, item, params)
        item["run_tag"] = run_tag
        run_tags.append(run_tag)
        with open(execution_file, "w", encoding="utf-8") as handle:
            json.dump(plan, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print(f"已确认本次输出: {run_tag}")

    if not run_tags:
        raise RuntimeError("perf 没有可汇总的执行结果")
    summary_dir = results_dir / "_group_jenkins"
    summary_dir.mkdir(parents=True, exist_ok=True)
    title = f"{text(params, 'MODEL_NAME')} 性能压测汇总 (Jenkins #{text(params, 'BUILD_NUMBER')})"

    # 邮件主附件使用原生跨档仪表盘：即使某些请求失败，也会保留所有已完成
    # 测试点的成功/失败数据，不会像自定义指标报告一样跳过零成功样本的 run。
    run_command([
        "uv", "run", "--python", ".venv-perf",
        "python3", "thvv/perf/scripts/gen_perf_dashboard.py",
        "--results-dir", str(results_dir),
        "--title", title,
        "--model", text(params, "MODEL_NAME"),
        "--out", str(summary_dir / "性能测试报告.html"),
    ])
    summary_html = summary_dir / "性能测试报告.html"
    if not summary_html.is_file():
        raise RuntimeError(f"perf 汇总 HTML 未生成: {summary_html}")
    print(f"perf 汇总 HTML: {summary_html}")

    # 同步保留 README_LOCAL_NEW.md 中的词元工厂指标 HTML/XLSX；它是附加产物，
    # 零成功样本时允许跳过，不影响上面的完整原生汇总 HTML。
    custom_command = [
        "uv", "run", "--python", ".venv-perf",
        "python3", "perf_test_report.py",
        "--results-dir", str(results_dir),
        "--filter", *run_tags,
        "--title", title,
        "--out-dir", str(summary_dir / "tokenhub"),
        "--model", text(params, "MODEL_NAME"),
        "--api-url", text(params, "API_URL"),
    ]
    print("+ " + shlex.join(custom_command), flush=True)
    custom_result = subprocess.run(custom_command, cwd=ROOT)
    if custom_result.returncode != 0:
        print("WARN: 词元工厂附加指标报告未生成；完整原生汇总 HTML 不受影响。", file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("configure", "run-eval"):
        sub = subparsers.add_parser(name)
        sub.add_argument("--params", required=True)
    perf_parser = subparsers.add_parser("run-perf")
    perf_parser.add_argument("--params", required=True)
    perf_parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.command == "configure":
        return configure(args.params)
    if args.command == "run-eval":
        return run_eval(args.params)
    return run_perf(args.params, args.dry_run)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, FileNotFoundError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
