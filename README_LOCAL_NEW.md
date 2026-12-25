# 词元工厂评测执行指南（精简版）

> 本文基于 `README_LOCAL.md` 精简，仅保留词元工厂评测必需步骤。
> **perf 与 eval 环境相互独立**；只执行其中一项时，完成第 0 章后进入对应章节即可。第 3 章峰值测试为能源转化测试提供数据。
> 所有命令均在 **bash** 中、**仓库根目录**执行，并统一通过 `uv run --python <venv>` 运行，避免依赖污染系统 Python。

---

## 评测范围与 Token 消耗预估

| 部分 | 场景 | 输入 token | 输出 token | 合计 |
|---|---|---|---|---|
| 性能压测 | 32K × 128 并发（N=400） | ≈1,300 万 | 可忽略 | ≈1,300 万 |
| 性能压测 | 128K × 16 并发（N=80） | ≈1,000 万 | 可忽略 | ≈1,000 万 |
| 性能压测 | 512K × 8 并发（N=60） | ≈3,100 万 | 可忽略 | ≈3,100 万 |
| 效果评测 | mmlu_pro（12,032 题） | 1,621 万 | 5,230 万 | 6,851 万 |
| 效果评测 | longbench_v2（472/503 题） | 6,213 万 | 477 万 | 6,689 万 |
| 效果评测 | gpqa_diamond（198 题） | 5 万 | 324 万 | 329 万 |
| 峰值测试（可选） | 并发爬升 8→400 | 1.35～12.1 亿 | 可忽略 | 1.35～12.1 亿 |
| **性能 + eval** | 必跑部分 | **≈1.3 亿** | **≈6,100 万** | **≈1.9 亿** |
| **含可选峰值测试** | 全部场景 | | | **≈3.3～14.0 亿** |

- eval 数据为实测口径（`repeats=1`、温度 1.0）；perf / 峰值按数据集体积估算。
- 由于GLM-5.3模型本身支持最大上下文长度为1M，longbench_v2 有 31 题 prompt 超过端点 1M context 上限，被框架按题跳过，因此实际评测 472/503 题。
- 预热不计入统计：perf 三场景合计约 550 万 token；峰值每档约 420 万，当前默认 7 档共约 2,940 万。
- eval 串行参考耗时约 4 小时；perf / 峰值耗时取决于端点吞吐，429 与重试产生的额外消耗未计入。

---

## 0. 最小环境准备

### 0.1 必备条件

| 项目 | 要求 |
|---|---|
| Linux + bash | 所有脚本均在 bash 中运行 |
| uv | `uv --version`；未安装时执行 `curl -LsSf https://astral.sh/uv/install.sh \| sh` 并重开终端 |
| Python 3.10 | 创建 venv 时显式使用 `-p 3.10`；没有时 uv 可自动下载 |
| Git LFS | perf 数据集需要；`git lfs version` |
| 网络 | uv 包下载、tokenizer 下载及 eval 数据集首跑下载需要联网 |

如果目标机尚无仓库代码：

```bash
git clone https://github.com/Tencent/TokenHub-Vendor-Verifier.git
cd TokenHub-Vendor-Verifier
```

### 0.2 配置 `thvv/configs/.env`

```bash
cp thvv/configs/env.example thvv/configs/.env
vi thvv/configs/.env
```

必填项：

| 变量 | 说明 |
|---|---|
| `API_URL` | 完整请求路径，例如 `https://<host>/v1/chat/completions` |
| `API_KEY` | 被测服务密钥 |
| `MODEL_NAME` | 被测模型名 |
| `PROTOCOL` | 本次使用 `openai` |
| `TOKENIZER` | perf 计长分词器，例如 `zai-org/GLM-4.6` |
| `PROVIDER` | 可选，供应商名，用于 eval 结果目录命名 |

本次三个 eval 数据集均不需要 Judge、Docker、tau2 或 `JUDGE_API_KEY`。

### 0.3 根目录扩展文件

确认以下文件存在，原生 `thvv/perf` 源码保持原样即可：

```text
perf_test.sh
perf_test_report.py
peak_512k.sh
peak_gen_perf_dashboard.py
peak_gen_report_from_db.py
```

---

## 1. 性能压测（perf）

### 1.1 创建并验证独立环境

```bash
uv venv --seed -p 3.10 .venv-perf
uv pip install --python .venv-perf -r thvv/perf/requirements.txt

uv run --python .venv-perf bash -c 'command -v python3; python3 --version'
uv run --python .venv-perf python -m pip --version
uv run --python .venv-perf evalscope --version
```

第一条验证命令的输出应指向 `.venv-perf/bin/python3`。

### 1.2 准备压测数据集

```bash
git lfs install
git lfs pull --include="thvv/perf/datasets_clean/**"
```

只跑 perf 不需要拉取 eval 的 MSR-VTT 视频。

### 1.3 环境自检

```bash
uv run --python .venv-perf bash thvv/quickstart.sh check
```

若仅出现 `matplotlib: 未安装（TPM 趋势图需要）`，属于遗留误报，不影响本次测试。

### 1.4 冒烟测试

```bash
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 1k 20 4
```

通过标准：生成 `thvv/perf/results/perf-1k-<时间戳>/`，其中包含 `run.log`、`benchmark_data.db`、HTML/XLSX 报告，且请求全部或基本成功。

### 1.5 三场景正式压测与自动汇总

**词元工厂评测唯一推荐命令**：

```bash
bash perf_test.sh --report
```

脚本自动完成：

```text
32K × 128（N=400）
→ 冷却 120 秒
128K × 16（N=80）
→ 冷却 120 秒
512K × 8（N=60）
→ 生成统一 HTML + XLSX
```

脚本会逐个校验本次 run 的参数、summary 和生成时间，避免混入历史结果；缺 summary、候选不唯一或当前分钟目录冲突时会停止并提示。

### 1.6 结果位置与报告内容

```text
thvv/perf/results/_group_perf_test_<时间戳>/
├── 性能测试报告.html
└── 性能测试报告.xlsx
```

报告包含：

- 原始逐档完整性能表；
- 词元工厂指标表：**TTFT(ms)、TPOT(ms)、Input TPS、Output TPS、Total TPS、RPM**；
- 成功数/请求数（如 `400/400`）：100% 为绿色，低于 100% 为红色；
- XLSX 的 `词元工厂指标`、完整 `性能指标`、`失败请求详情` 三个 sheet。

汇总报告不包含 SLA 判定。原生单场景报告仍按原逻辑保留在各 run / `_group_<时间戳>/` 目录中。

### 1.7 原始档位表指标与词元工厂指标计算口径

#### 原始档位表格的指标

原始汇总表按 32K、128K、512K 三个档位分别展示，每一档一行，字段来自该并发组 `benchmark_data.db` 中成功请求的逐条聚合：

| 指标组 | 报告列 | 含义 |
|---|---|---|
| 请求 | 并发 / 总请求 / 成功 / 失败 / 成功率 | 并发档的请求计数；成功率 = 成功请求数 ÷ 总请求数 |
| TTFT(s) | Avg / Min / Max / P50 / P90 / P95 / P99 | 请求发出到收到第一个流式 chunk 的时延（`first_chunk_latency`），包含排队、网络与 prefill |
| TTLT(s) | Avg / P50 / P90 / P95 / P99 | 请求发出到收到最后一个 chunk 的总时延（`latency`） |
| Rate(t/s) | Avg / P5 / P50 / P90 / P95 / P99 | 单请求 decode 速率：`completion_tokens ÷ (TTLT − TTFT)`；仅统计输出 ≥5 token 且生成段 ≥0.1s 的请求 |
| ITL(s) | Avg / P50 / P90 / P95 / P99 | 相邻流式 chunk 的时间差（`inter_token_latencies`）；一个 chunk 可含多个 token，因此 ITL 不等同于 TPOT |
| Tokens | Avg Prompt / Avg Completion / Total Tokens | 成功请求的平均输入 token、平均输出 token，以及输入与输出 token 总和 |
| KV 缓存 | Avg Cached Tokens / Avg Cache Hit Ratio | 缓存命中 token 均值及 token 维度命中率；`patch_cache_metrics.py` 有 usage 明细则重算，无明细沿用原生 summary |
| 总耗时 | Avg Total Time(ms) | 平均 TTLT 的毫秒表示：`Avg TTLT(s) × 1000` |
| 吞吐 | Output TPM / Output TPS / Input TPM / TPM | 墙钟吞吐：Output TPS 为输出 token/秒，Input TPM 为输入 token/分，Output TPM 为输出 token/分，TPM 为输入与输出 token/分之和 |

原始表中的分位数统一采用线性插值；P5 只用于 Rate，用于观察长尾慢请求。XLSX 的完整 `性能指标` sheet 还包含 Avg/P50/P90/P95/P99 `TPOT(s)`。

#### 词元工厂关注指标的准确计算方式

以下指标均在**成功请求**上计算，统一使用墙钟窗口：

```text
墙钟秒数 = max(completed_time) − min(start_time)
```

每个指标只采用一种直接、准确的计算方式，不使用近似替代公式。

| 指标 | 数据源 | 唯一采用的计算方式 | 判定与使用说明 |
|---|---|---|---|
| TTFT(ms) | `benchmark_data.db` 的 `result.first_chunk_latency`（秒） | `Avg TTFT(s) × 1000` | 成功请求首 token 平均时延，包含排队与 prefill；同时参考原始表 P50/P95/P99 观察长尾 |
| TPOT(ms) | `benchmark_data.db` 的 `result.time_per_output_token`（秒） | `Avg TPOT(s) × 1000` | 直接读取 db 字段后取平均并换算毫秒；反映 decode 阶段单输出 token 平均耗时，不使用 `1 ÷ Rate` 近似 |
| Input TPS | `result.prompt_tokens`、`start_time`、`completed_time`，由原生聚合得到 `Input TPM` | `Input TPM ÷ 60` | 整组成功请求的输入 token 吞吐，等价于输入 token 总和 ÷ 墙钟秒数 |
| Output TPS | `result.completion_tokens`、`start_time`、`completed_time`，由原生聚合得到 `Output TPM` | `Output TPM ÷ 60` | 整组成功请求的输出 token 吞吐，等价于输出 token 总和 ÷ 墙钟秒数 |
| Total TPS | `result.prompt_tokens`、`result.completion_tokens` 及上述墙钟字段，由原生聚合得到 `TPM` | `TPM ÷ 60` | 输入与输出 token 总和 ÷ 墙钟秒数；同一墙钟下也满足 `Total TPS = Input TPS + Output TPS` |
| RPM | `result.completion_tokens` 及上述墙钟字段，由原生聚合得到 `Output TPM`、`Avg Completion Tokens` | `Output TPM ÷ Avg Completion Tokens` | 等价于成功请求数 ÷ 墙钟分钟数；表示每分钟成功完成的请求数 |
| 成功数/请求数 | `result.success`；可用 summary 的 `Success Requests` / `Total Requests` 交叉核对 | `成功请求数 ÷ 总请求数` | 仅表示本次压测窗口的请求成功比例；100% 显示绿色，低于 100% 显示红色，不等同于长期服务可用率 SLA |

不同输入长度和并发场景分别计算，不对三个档位的 TTFT、TPOT、TPS、RPM 做简单平均或加权平均。

---

## 2. 效果评测（eval）

### 2.1 创建并验证独立环境

```bash
uv venv --seed -p 3.10 .venv-eval
uv pip install --python .venv-eval -r thvv/eval/requirements.txt

uv run --python .venv-eval bash -c 'command -v python3; python3 --version'
uv run --python .venv-eval python -m pip --version
uv run --python .venv-eval evalscope --version
```

第一条验证命令的输出应指向 `.venv-eval/bin/python3`，evalscope 必须为 **1.9.0**。不要与 perf 共用 venv。

### 2.2 环境自检与冒烟测试

```bash
uv run --python .venv-eval bash thvv/quickstart.sh check
uv run --python .venv-eval bash thvv/quickstart.sh eval list
uv run --python .venv-eval bash thvv/quickstart.sh eval bench mmlu_pro --limit 10
```

三个正式数据集会在首次运行时自动下载，之后使用本地缓存，无需提前执行数据集拉取步骤。

通过标准：生成 `thvv/eval/results/<PROVIDER>-<模型名>-<时间戳>/mmlu_pro/`，其中包含 `eval_summary.json`、`per_sample_details.csv`、`usage_ledger.jsonl` 和 HTML 报告。

### 2.3 三数据集正式评测

```bash
uv run --python .venv-eval bash thvv/quickstart.sh eval bench mmlu_pro,gpqa_diamond,longbench_v2 --repeats 1 --temperature 1.0
```

该命令依次覆盖：

- `mmlu_pro`：学科知识与推理；
- `gpqa_diamond`：研究生级科学问答；
- `longbench_v2`：长上下文理解。

三个数据集均只跑一轮，GLM-5.3 采样温度统一为 1.0。

### 2.4 结果位置

```text
thvv/eval/results/<PROVIDER>-<模型名>-<时间戳>/
├── all_eval_summary.json
├── mmlu_pro/
├── gpqa_diamond/
└── longbench_v2/
```

每个数据集目录包含：

- `eval_summary.json`
- `per_sample_details.csv`
- `usage_ledger.jsonl`
- `reviews/`、`predictions/`
- `*_report_v2.html`

longbench_v2 的 31 道超长 prompt 题被跳过属于预期行为，分数按实际完成的 472 题计算。

---

## 3. 模型服务峰值测试（可选）

> 复用第 1 章的 `.venv-perf`、数据集与 `.env`，不依赖 eval。只测 512K 档，逐档提高并发，报告不含 SLA 判定。

### 3.1 执行前确认

- 网关 TPM 配额应高于预期峰值，否则测到的可能是配额上限而非服务能力。
- `peak_512k.sh` 自动设置 `WARMUP_TOKEN_BUDGET=8000000`，无需额外设置预热参数。
- 当前默认 7 档，输入 token 较多；应根据预算决定是否执行完整梯度。

| P（并发） | N（请求数） | 单档输入 token |
|---:|---:|---:|
| 8 | 60 | ≈3,100 万 |
| 16 | 80 | ≈4,200 万 |
| 32 | 120 | ≈6,200 万 |
| 64 | 200 | ≈1 亿 |
| 96 | 288 | ≈1.5 亿 |
| 128 | 400 | ≈2 亿 |
| 400 | 1200 | ≈6.2 亿 |

### 3.2 逐档爬升与自动汇总

**唯一推荐命令**：

```bash
bash peak_512k.sh --report
```

脚本自动执行预热、逐档爬升、档间冷却、成功率检查、到顶停止和统一汇总。

产物：

```text
thvv/perf/results/性能测试报告_512k峰值.xlsx
thvv/perf/results/_group_512k_peak/性能测试报告.html
```

HTML 包含逐档 TPM、TPM 环比、RPM、Input/Output TPM 和最大有效并发。

### 3.3 结果判定

- **出现更高档失败**：最后一个 100% 成功档仅作为当前有效上限候选，需先区分 429、超时、5xx 和其他配置错误。
- **全部档均成功**：只能写“当前已验证最大并发 = P=400（未测到上限）”，不能宣称服务最大并发就是 400。
- **TPM 仍逐档增长 ≥5%**：当前最高 TPM 仅为峰值下限，应继续扩展梯度。
- **相邻档 TPM 增幅 <5%**：可视为候选平台，复核客户端、网关、服务端监控及缓存口径后，再确定候选峰值。
- **失败以 429 为主**：优先判定为网关配额受限，提额后复测，不写成模型真实峰值。
- 候选峰值或边界档建议将 N 扩大为 2 倍复测，使用最新结果作为最终候选值。
