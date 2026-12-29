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
import time
from contextlib import contextmanager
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
SECRET_KEYS = {"API_KEY", "JUDGE_API_KEY", "PROXY"}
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


def venv_path(params: dict, name: str) -> str:
    """eval/perf 在 WORK_DIR 下分别复用固定 venv，彼此仍严格隔离。"""
    base = text(params, "WORK_DIR")
    return str(Path(base) / name) if base else str(ROOT / name)


def positive_int(value: str, name: str, allow_empty: bool = False) -> int | None:
    if not value and allow_empty:
        return None
    if not re.fullmatch(r"[1-9][0-9]*", value):
        raise ValueError(f"{name} 必须是正整数，当前值: {value!r}")
    return int(value)


def non_negative_int(value: str, name: str) -> int:
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"{name} 必须是非负整数，当前值: {value!r}")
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
    raw_requests = text(params, "PERF_REQUESTS").lower()
    common_requests = None if raw_requests in ("", "auto") else positive_int(raw_requests, "PERF_REQUESTS")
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
    proxy = text(params, "PROXY")
    if proxy and not re.match(r"^https?://[^\s]+$", proxy):
        raise ValueError("PROXY 必须是合法的 http(s) 代理地址，且不能包含空白字符")
    temperature(text(params, "TEMPERATURE"), "TEMPERATURE")
    temperature(text(params, "EVAL_TEMPERATURE"), "EVAL_TEMPERATURE")
    temperature(text(params, "JUDGE_TEMPERATURE"), "JUDGE_TEMPERATURE")
    positive_int(text(params, "JUDGE_MAX_TOKENS"), "JUDGE_MAX_TOKENS", allow_empty=True)
    positive_int(text(params, "EVAL_REPEATS"), "EVAL_REPEATS", allow_empty=True)
    positive_int(text(params, "EVAL_BATCH_SIZE"), "EVAL_BATCH_SIZE", allow_empty=True)
    positive_int(text(params, "EVAL_LIMIT"), "EVAL_LIMIT", allow_empty=True)
    positive_int(text(params, "EVAL_MAX_TOKENS"), "EVAL_MAX_TOKENS", allow_empty=True)
    non_negative_int(text(params, "PERF_COOLDOWN") or "120", "PERF_COOLDOWN")
    judge_url = text(params, "JUDGE_BASE_URL")
    if judge_url and not re.match(r"^https?://", judge_url):
        raise ValueError("JUDGE_BASE_URL 必须是 http(s) 绝对地址")

    if test_type == "eval":
        datasets = normalize_datasets(params).split(",")
        subsets = split_values(text(params, "EVAL_SUBSET_LIST"))
        if subsets:
            invalid = sorted(set(subsets) - {"airline", "retail", "telecom"})
            if invalid:
                raise ValueError(f"EVAL_SUBSET_LIST 包含不支持的领域: {', '.join(invalid)}")
            if not set(datasets) & {"tau2_bench", "all"}:
                raise ValueError("EVAL_SUBSET_LIST 仅用于 tau2_bench，请同时勾选该数据集或使用原生 all")
        if set(datasets) & {"hle", "simple_qa", "all"}:
            for key in ("JUDGE_MODEL", "JUDGE_BASE_URL", "JUDGE_API_KEY"):
                if not text(params, key):
                    raise ValueError(f"hle/simple_qa/all 需要配置 {key}")
    else:
        build_perf_plan(params)


TEST_PROCESS_MARKERS = (
    "thvv_jenkins.py",
    "thvv/eval/scripts/run_eval.py",
    "thvv/eval/scripts/usage_hook.py",
    "evalscope",
    "thvv/quickstart.sh",
    "thvv/perf/run.sh",
    "perf_test_report.py",
    "thvv/perf/scripts/",
)


def is_thvv_jenkins_test_process(proc_dir: Path, output_root: str) -> bool:
    """仅匹配 output 下的 Jenkins 测试进程；其他仓库同名进程一律不匹配。"""
    try:
        cmdline = (proc_dir / "cmdline").read_bytes().replace(b"\x00", b" ").decode(
            "utf-8", errors="replace"
        )
        if not any(marker in cmdline for marker in TEST_PROCESS_MARKERS):
            return False
        cwd = os.path.realpath(proc_dir / "cwd").removesuffix(" (deleted)")
        return os.path.commonpath((cwd, output_root)) == output_root
    except (FileNotFoundError, PermissionError, OSError, ValueError):
        return False


def cleanup_processes(params_path: str, proc_root: str = "/proc", wait_seconds: float = 3.0) -> int:
    """先 TERM 后 KILL；每次发信号前重新核对 PID、cwd 和命令，避免 PID 复用误杀。"""
    params = load_params(params_path)
    validate_params(params)
    output_root = os.path.realpath(Path(text(params, "WORK_DIR")) / "output")
    root = Path(proc_root)
    if not root.is_dir():
        raise RuntimeError(f"进程目录不存在: {root}")

    current_pid = os.getpid()
    current_ppid = os.getppid()
    stale = []
    for proc_dir in root.iterdir():
        if not proc_dir.name.isdigit():
            continue
        pid = int(proc_dir.name)
        if pid in (current_pid, current_ppid):
            continue
        if is_thvv_jenkins_test_process(proc_dir, output_root):
            stale.append(pid)

    if not stale:
        print("未发现 TokenHub-Vendor-Verifier Jenkins 历史测试进程")
        return 0

    for pid in stale:
        try:
            print(f"发送 SIGTERM 给历史测试进程 PID={pid}")
            os.kill(pid, 15)
        except (ProcessLookupError, PermissionError) as exc:
            print(f"跳过 PID={pid}: {exc}")
    if wait_seconds > 0:
        import time

        time.sleep(wait_seconds)

    for pid in stale:
        proc_dir = root / str(pid)
        if not is_thvv_jenkins_test_process(proc_dir, output_root):
            continue
        try:
            print(f"历史测试进程仍未退出，发送 SIGKILL PID={pid}")
            os.kill(pid, 9)
        except (ProcessLookupError, PermissionError) as exc:
            print(f"无法强制清理 PID={pid}: {exc}")
    print("历史测试进程清理完成；未匹配其他仓库或源仓库手动测试进程")
    return 0


def request_endpoint(url: str, protocol: str, api_key: str, payload: dict | None, timeout: int) -> str:
    """使用无代理 opener 请求端点，并返回响应正文；错误信息不包含密钥。"""
    import urllib.error
    import urllib.request

    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if api_key and api_key != "EMPTY":
        if protocol == "anthropic":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
        else:
            headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
    try:
        with proxy_environment(""):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=timeout) as response:
                status = response.status
                body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read(2000).decode("utf-8", errors="replace")
        hint = "；请检查 API_KEY 是否正确或是否有访问权限" if exc.code in (401, 403) else ""
        raise RuntimeError(f"HTTP {exc.code}{hint}，URL={url}，响应={body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"无法连接被测模型，URL={url}，原因={exc}") from exc
    if status != 200:
        raise RuntimeError(f"HTTP {status}，URL={url}，响应={body[:2000]}")
    return body


def check_connectivity(params_path: str) -> int:
    """参考 evalscope-test：先检查 models，再发送最小生成请求验证协议和模型。"""
    params = load_params(params_path)
    validate_params(params)
    api_url = text(params, "API_URL").rstrip("/")
    api_key = text(params, "API_KEY")
    model = text(params, "MODEL_NAME")
    protocol = text(params, "PROTOCOL")
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "hello"}],
        "max_tokens": 10,
    }

    if protocol == "anthropic":
        endpoint = api_url if api_url.endswith("/messages") else f"{api_url}/messages"
        print(f"检查 Anthropic Messages 接口: {endpoint}")
        request_endpoint(endpoint, protocol, api_key, payload, timeout=60)
        print("[OK] Anthropic Messages 连通性检查通过")
        return 0

    if api_url.endswith("/chat/completions"):
        base_url = api_url[: -len("/chat/completions")]
        chat_url = api_url
    else:
        base_url = api_url
        chat_url = f"{api_url}/chat/completions"
    models_url = f"{base_url}/models"
    print(f"检查 OpenAI Models 接口: {models_url}")
    request_endpoint(models_url, protocol, api_key, None, timeout=30)
    print("[OK] Models 接口检查通过")
    print(f"检查 OpenAI Chat Completions 接口: {chat_url}")
    request_endpoint(chat_url, protocol, api_key, payload, timeout=60)
    print("[OK] Chat Completions 连通性检查通过")
    return 0


def validate_openai_stream(body: str) -> None:
    """验证 OpenAI SSE 至少包含一个 choice 及对应 finish_reason。"""
    indices = set()
    finish_reasons = set()
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(":"):
            continue
        if not line.startswith("data:"):
            if line.startswith(("event:", "id:", "retry:")):
                continue
            raise RuntimeError(f"Judge 返回了非 SSE 内容: {line[:1000]}")
        data = line[5:].strip()
        if data == "[DONE]":
            continue
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Judge SSE chunk 不是合法 JSON: {data[:1000]}") from exc
        choices = chunk.get("choices") if isinstance(chunk, dict) else None
        if choices is None:
            continue
        if not isinstance(choices, list):
            raise RuntimeError("Judge SSE choices 字段格式错误")
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            if choice.get("index") is not None:
                indices.add(choice["index"])
            if choice.get("finish_reason"):
                finish_reasons.add(choice.get("index", 0))
    if not indices:
        raise RuntimeError("No valid chat completion chunks received from stream")
    unfinished = indices - finish_reasons
    if unfinished:
        raise RuntimeError(f"Stream ended without a finish reason for choices {sorted(unfinished)}")


def check_judge_connectivity(params_path: str) -> int:
    """检查 Judge /models 及实际 stream=true 响应，提前发现空流和协议不兼容。"""
    params = load_params(params_path)
    validate_params(params)
    api_url = text(params, "JUDGE_BASE_URL").rstrip("/")
    api_key = text(params, "JUDGE_API_KEY")
    if api_url.endswith("/chat/completions"):
        base_url = api_url[: -len("/chat/completions")]
        chat_url = api_url
    else:
        base_url = api_url
        chat_url = f"{api_url}/chat/completions"
    models_url = f"{base_url}/models"
    print(f"检查 Judge Models 接口: {models_url}")
    request_endpoint(models_url, "openai", api_key, None, timeout=30)
    print("[OK] Judge Models 接口检查通过")

    payload = {
        "model": text(params, "JUDGE_MODEL"),
        "messages": [{"role": "user", "content": "Reply with OK"}],
        "max_tokens": 32,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    judge_temperature = temperature(text(params, "JUDGE_TEMPERATURE"), "JUDGE_TEMPERATURE")
    if judge_temperature is not None:
        payload["temperature"] = judge_temperature
    print(f"检查 Judge 流式 Chat Completions 接口: {chat_url}")
    body = request_endpoint(chat_url, "openai", api_key, payload, timeout=120)
    validate_openai_stream(body)
    print("[OK] Judge 流式 Chat Completions 连通性检查通过")
    return 0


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


def native_eval_argv(params: dict, datasets: str) -> list[str]:
    """复用原生参数解析，确保预下载与正式评测使用同一数据集配置。"""
    api_url = text(params, "API_URL")
    base_url = api_url
    for suffix in ("/chat/completions", "/v1/messages"):
        if base_url.endswith(suffix):
            base_url = base_url[: -len(suffix)]
            break
    argv = [
        "run_eval.py",
        "--datasets", datasets,
        "--model_name", text(params, "MODEL_NAME"),
        "--provider", text(params, "PROVIDER") or "unknown",
        "--base_url", base_url,
        "--api_key", text(params, "API_KEY"),
        "--judge_model", text(params, "JUDGE_MODEL"),
        "--judge_base_url", text(params, "JUDGE_BASE_URL"),
        "--judge_api_key", text(params, "JUDGE_API_KEY"),
    ]
    for flag, value in (
        ("--temperature", text(params, "EVAL_TEMPERATURE")),
        ("--repeats", text(params, "EVAL_REPEATS")),
        ("--eval_batch_size", text(params, "EVAL_BATCH_SIZE")),
        ("--limit", text(params, "EVAL_LIMIT")),
        ("--max_tokens", text(params, "EVAL_MAX_TOKENS")),
        ("--subset_list", ",".join(split_values(text(params, "EVAL_SUBSET_LIST")))),
    ):
        if value:
            argv.extend((flag, value))
    dataset_dir = text(params, "EVAL_DATASET_DIR")
    if dataset_dir:
        argv.extend(["--dataset_dir", dataset_dir])
    return argv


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
        cmd = configure_local_media(cmd, dataset_key)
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

    sys.argv = native_eval_argv(params, normalize_datasets(params))
    run_eval.main()
    return 0


def run_command(command: list[str], cwd: Path = ROOT) -> None:
    print("+ " + shlex.join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def selected_eval_datasets(params: dict, run_eval) -> list[str]:
    selected = normalize_datasets(params)
    if selected == "all":
        known, unknown = run_eval.resolve_datasets("all")
        return known + unknown
    return selected.split(",")


def command_option(cmd: list[str], flag: str, default=None):
    try:
        return cmd[cmd.index(flag) + 1]
    except (ValueError, IndexError):
        return default


def configure_local_media(cmd: list[str], name: str) -> list[str]:
    """MSR-VTT 必须使用本地视频和对应 HF 标注，禁止把外部 URL 当作离线数据。"""
    if name != "msr_vtt":
        return cmd
    raw_args = command_option(cmd, "--dataset-args", "{}")
    dataset_args = json.loads(raw_args)
    extra = dataset_args.setdefault("msr_vtt", {}).setdefault("extra_params", {})
    video_dir = extra.get("video_dir") or str(ROOT / "thvv" / "eval" / "datasets" / "msr_vtt" / "test_1k")
    video_root = Path(video_dir).resolve()
    videos = list(video_root.rglob("*.mp4")) if video_root.is_dir() else []
    if not videos or not any(path.stat().st_size > 0 for path in videos):
        raise RuntimeError(f"msr_vtt 需要包含 MP4 的本地视频目录，当前无效: {video_root}")
    extra["video_dir"] = str(video_root)
    if command_option(cmd, "--dataset-hub") is None:
        cmd.extend(["--dataset-hub", "huggingface"])
    if command_option(cmd, "--dataset-args") is None:
        cmd.extend(["--dataset-args", json.dumps(dataset_args, ensure_ascii=False)])
    else:
        index = cmd.index("--dataset-args")
        cmd[index + 1] = json.dumps(dataset_args, ensure_ascii=False)
    return cmd


def predownload_task_config(params: dict, name: str, run_eval, task_config_class):
    """从正式评测命令提取 dataset_dir/dataset_args，避免两套配置漂移。"""
    sys.argv = native_eval_argv(params, name)
    args = run_eval.parse_args()
    cmd, _ = run_eval.build_eval_command(args, name, "jenkins-predownload")
    cmd = configure_local_media(cmd, name)
    dataset_dir = command_option(cmd, "--dataset-dir", run_eval.default_dataset_dir())
    dataset_args = json.loads(command_option(cmd, "--dataset-args", "{}"))
    config_kwargs = {"dataset_dir": dataset_dir, "dataset_args": dataset_args}
    dataset_hub = command_option(cmd, "--dataset-hub")
    if dataset_hub:
        config_kwargs["dataset_hub"] = dataset_hub
    config = task_config_class(**config_kwargs)
    return config, dataset_args


@contextmanager
def proxy_environment(proxy: str):
    """仅在需要代理的操作期间设置环境变量，退出后完整恢复原环境。"""
    keys = (
        "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
        "ALL_PROXY", "all_proxy", "no_proxy", "NO_PROXY",
    )
    previous = {key: os.environ.get(key) for key in keys}
    for key in keys:
        os.environ.pop(key, None)
    if proxy:
        for key in keys[:6]:
            os.environ[key] = proxy
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def is_network_error(exc: Exception) -> bool:
    message = f"{type(exc).__name__}: {exc}".lower()
    patterns = (
        "connection", "timeout", "timed out", "network", "ssl", "eof",
        "502", "503", "504", "dns", "unreachable", "reset by peer", "forbidden",
    )
    return any(pattern in message for pattern in patterns)


def ensure_preload_dependencies(datasets: list[str], proxy: str = "", venv: str = ".venv-eval") -> None:
    """安装选中任务加载数据所需的额外依赖；仅安装期间使用代理。"""
    import importlib.util

    requirements = []
    if "tau2_bench" in datasets and importlib.util.find_spec("tau2") is None:
        requirements.append(("tau2", "git+https://github.com/sierra-research/tau2-bench@v0.2.0"))
    if "swe_bench_verified_mini_agentic" in datasets and importlib.util.find_spec("swebench") is None:
        requirements.append(("swebench", "swebench==4.1.0"))
    if any(name.startswith("swe_bench") for name in datasets) and importlib.util.find_spec("ms_enclave") is None:
        requirements.append(("ms_enclave", "ms_enclave"))

    if not requirements:
        return
    with proxy_environment(proxy):
        for import_name, package in requirements:
            print(f"[MISS] {import_name} Python 依赖，开始安装")
            run_command(["uv", "pip", "install", "--python", venv, package])


def validate_loaded_dataset(name: str, data, adapter) -> None:
    """校验 load-only 返回的数据，残缺或空数据不得进入正式评测。"""
    if data is None or not hasattr(data, "keys"):
        raise RuntimeError(f"{name} 未返回有效 DatasetDict")
    keys = list(data.keys())
    if not keys:
        raise RuntimeError(f"{name} 返回空 DatasetDict")
    if getattr(adapter, "reformat_subset", False):
        required = keys
    else:
        required = list(getattr(adapter, "subset_list", None) or keys)
    for subset in required:
        if subset not in keys:
            raise RuntimeError(f"{name} 缺少所需 subset: {subset}")
        if len(data[subset]) == 0:
            raise RuntimeError(f"{name} 的 subset {subset} 没有样本")


def load_dataset_only(adapter):
    """只加载 test/few-shot 数据，不执行样本后处理或 Docker 构建。"""
    load = getattr(adapter, "load", None)
    if not callable(load):
        return adapter.load_dataset(), None
    result = load()
    if isinstance(result, tuple):
        return result
    return result, None


def iter_sample_metadata(data):
    for subset in data.values():
        for sample in subset:
            yield getattr(sample, "metadata", None) or {}


def validate_local_video(path: str) -> None:
    if not path or str(path).startswith(("http://", "https://")):
        raise RuntimeError(f"视频仍引用外部地址而非本地文件: {path}")
    video = Path(path)
    if not video.is_file() or video.stat().st_size == 0:
        raise RuntimeError(f"本地视频不存在或为空: {video}")


def validate_video_against_archive(output_path: str, archive_file: str, member_name: str) -> None:
    """ZIP 解压后的字节必须与 member 一致，识别非零截断和损坏文件。"""
    import zipfile
    import zlib

    output = Path(output_path)
    if not output.is_file():
        raise RuntimeError(f"视频文件不存在: {output}")
    with zipfile.ZipFile(archive_file) as archive:
        info = archive.getinfo(member_name)
    if output.stat().st_size != info.file_size:
        raise RuntimeError(
            f"视频大小与归档不一致: {output}，实际 {output.stat().st_size}，应为 {info.file_size}"
        )
    crc = 0
    with open(output, "rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            crc = zlib.crc32(chunk, crc)
    if crc != info.CRC:
        raise RuntimeError(f"视频 CRC 与归档不一致: {output}")


def validate_archive_videos(name: str, adapter, data) -> None:
    """只校验本次样本引用的视频；重复样本按输出路径去重。"""
    if not hasattr(adapter, "_cache_output_path"):
        return
    import importlib
    import zipfile

    adapter_module = sys.modules[type(adapter).__module__]
    utils = importlib.import_module(type(adapter).__module__.rsplit(".", 1)[0] + ".utils")
    checked = set()
    for metadata in iter_sample_metadata(data):
        if name == "videomme_v2":
            video_id = str(metadata["video_id"])
            output = adapter._cache_output_path(video_id)
            if str(output) in checked:
                continue
            archive = adapter.source_dataset.download_file(f"videos/{utils.archive_name(video_id)}")
            member = utils.find_archive_member(archive, video_id)
        else:
            subset = metadata["subset"]
            video_name = str(metadata["video"])
            if name == "tvbench" and getattr(adapter, "local_video_dir", None):
                validate_local_video(adapter._local_video_path(adapter.local_video_dir, subset, video_name))
                continue
            output = adapter._cache_output_path(subset, video_name)
            if str(output) in checked:
                continue
            if name == "mvbench":
                archive_name = adapter_module.SUBSET_SPECS[subset].archive
                archive = adapter.source_dataset.download_file(f"video/{archive_name}")
                member = utils.find_archive_member(archive, subset, video_name)
            else:
                archive = adapter.source_dataset.download_file(utils.archive_path(subset, video_name))
                with zipfile.ZipFile(archive) as zip_file:
                    member = utils.find_archive_member(zip_file, video_name)
        validate_video_against_archive(output, archive, member)
        checked.add(str(output))


def validate_selected_media(name: str, adapter, data) -> None:
    if name == "msr_vtt":
        for metadata in iter_sample_metadata(data):
            validate_local_video(str(metadata.get("video") or ""))
    elif name in ("mvbench", "tvbench", "videomme_v2"):
        validate_archive_videos(name, adapter, data)


def load_and_validate_selected(name: str, adapter) -> None:
    test_dataset, fewshot_dataset = load_dataset_only(adapter)
    validate_loaded_dataset(name, test_dataset, adapter)
    if fewshot_dataset is not None:
        validate_loaded_dataset(f"{name} few-shot", fewshot_dataset, adapter)
    validate_selected_media(name, adapter, test_dataset)


def predownload_selected_dataset(name: str, config, proxy: str, get_benchmark) -> None:
    """本地/缓存/ModelScope 直接加载；仅 HF 网络错误时使用代理重试。"""
    adapter = None
    try:
        with proxy_environment(""):
            adapter = get_benchmark(name, config=config)
            load_and_validate_selected(name, adapter)
        print(f"[DIRECT] {name}: 数据已通过直连加载并校验")
        return
    except Exception as exc:
        dataset_hub = str(getattr(adapter, "dataset_hub", "") or getattr(config, "dataset_hub", "") or "modelscope")
        if dataset_hub.lower() != "huggingface" or not proxy or not is_network_error(exc):
            raise
        print(f"[PROXY] {name}: 外部网络直连失败（{type(exc).__name__}），使用代理重试")

    with proxy_environment(proxy):
        adapter = get_benchmark(name, config=config)
        load_and_validate_selected(name, adapter)
    print(f"[OK] {name}: 数据已通过代理下载并校验")


def predownload_eval(params_path: str) -> int:
    params = load_params(params_path)
    validate_params(params)
    scripts_dir = ROOT / "thvv" / "eval" / "scripts"
    sys.path.insert(0, str(scripts_dir))
    import run_eval  # noqa: PLC0415
    from evalscope.api.registry import get_benchmark  # noqa: PLC0415
    from evalscope.config import TaskConfig  # noqa: PLC0415

    datasets = selected_eval_datasets(params, run_eval)
    print("本次预下载数据集: " + ", ".join(datasets))
    ensure_preload_dependencies(datasets, text(params, "PROXY"), venv_path(params, ".venv-eval"))

    for name in datasets:
        try:
            config, dataset_args = predownload_task_config(params, name, run_eval, TaskConfig)
            local_path = (dataset_args.get(name) or {}).get("local_path")
            if local_path and Path(local_path).is_dir():
                print(f"[LOCAL] {name}: 使用本地完整镜像 {local_path}，无需下载")
                continue

            print(f"[LOAD] {name}: 优先直连校验缓存并下载缺失数据")
            predownload_selected_dataset(name, config, text(params, "PROXY"), get_benchmark)
            print(f"[OK] {name}: 选定数据已就绪")
        except Exception as exc:
            raise RuntimeError(f"预下载数据集 {name} 失败: {exc}") from exc
    print("所有选定数据集均已就绪；后续正式评测将取消代理。")
    return 0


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

    perf_venv = venv_path(params, ".venv-perf")
    cooldown = non_negative_int(text(params, "PERF_COOLDOWN") or "120", "PERF_COOLDOWN")
    results_dir = ROOT / "thvv" / "perf" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    execution_file = results_dir / "jenkins-perf-execution.json"
    run_tags = []
    previous_bucket = None

    for item in plan:
        bucket = item["bucket"]
        parallel = item["parallel"]
        number = item["number"]
        if previous_bucket is not None and bucket != previous_bucket and cooldown > 0:
            print(f"档位切换 {previous_bucket} -> {bucket}，冷却 {cooldown} 秒")
            time.sleep(cooldown)
        previous_bucket = bucket
        before = {path.name for path in results_dir.glob(f"perf-{bucket}-p{parallel}-*")}
        run_command([
            "uv", "run", "--python", perf_venv,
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
        "uv", "run", "--python", perf_venv,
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
        "uv", "run", "--python", perf_venv,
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
    for name in ("configure", "check-connectivity", "check-judge-connectivity", "predownload-eval", "run-eval"):
        sub = subparsers.add_parser(name)
        sub.add_argument("--params", required=True)
    perf_parser = subparsers.add_parser("run-perf")
    perf_parser.add_argument("--params", required=True)
    perf_parser.add_argument("--dry-run", action="store_true")
    cleanup_parser = subparsers.add_parser("cleanup-processes")
    cleanup_parser.add_argument("--params", required=True)
    cleanup_parser.add_argument("--proc-root", default="/proc")
    cleanup_parser.add_argument("--wait-seconds", type=float, default=3.0)
    args = parser.parse_args()

    if args.command == "configure":
        return configure(args.params)
    if args.command == "check-connectivity":
        return check_connectivity(args.params)
    if args.command == "check-judge-connectivity":
        return check_judge_connectivity(args.params)
    if args.command == "cleanup-processes":
        return cleanup_processes(args.params, args.proc_root, args.wait_seconds)
    if args.command == "predownload-eval":
        return predownload_eval(args.params)
    if args.command == "run-eval":
        return run_eval(args.params)
    return run_perf(args.params, args.dry_run)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, FileNotFoundError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
