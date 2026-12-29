# THVV Jenkins 触发操作手册

本文说明如何通过 Jenkins 执行 TokenHub Vendor Verifier（THVV）的效果评测（eval）和性能压测（perf），以及如何获取测试报告和客户原始证据。

实现文件：

- `Jenkinsfile`：Jenkins 参数、构建编排、结果归档和邮件通知。
- `jenkins/thvv_jenkins.py`：`.env` 生成、eval 原始产物保留、perf 测试矩阵和汇总报告。

无需手工修改 THVV 原生测试文件。

## 1. 工作流程

每次构建按以下顺序执行：

1. 检查 Jenkins 参数和远端目录。
2. 在远端创建本次构建独立的工作副本。
3. 从 `thvv/configs/env.example` 重新生成 `.env`，再用 Jenkins 参数覆盖配置。
4. 按工作目录和命令特征清理历史 Jenkins 测试进程，不匹配其他仓库或源仓库手动测试进程。
5. 强制直连检查被测模型的 API 和最小生成请求；失败则停止后续测试。
6. 需要 Judge 时，检查 Judge `/models` 和实际流式 Chat Completions 响应，失败则停止后续测试。
7. 按测试类型准备固定 uv 虚拟环境；已存在时直接复用，不存在或不完整时才创建：
   - eval：`WORK_DIR/.venv-eval`
   - perf：`WORK_DIR/.venv-perf`
8. 仅对 eval：在正式评测前，按 boolean 勾选项选择的数据集预下载缺失数据。
9. 取消全部代理环境变量，在对应 uv 虚拟环境中执行测试。
10. 将本次构建的完整结果和日志拉取到 Jenkins，并校验 HTML 的 SHA-256。
11. 发送仅包含 HTML 报告附件的邮件。
12. 归档 Jenkins Artifacts，删除临时源码工作副本，保留固定 venv、数据集缓存、`results/` 和 `logs/`。

每次构建的 `.env` 和结果目录相互独立；固定 venv 与数据集缓存按路径复用，不会在每个构建中重复创建或下载。

## 2. 前置条件

### 2.1 Jenkins 侧

需要以下 Jenkins 能力或插件：

- Pipeline
- SSH Agent Plugin
- Email Extension Plugin（`emailext`）
- Pipeline Utility Steps（`readJSON` / `writeJSON`）
- Workspace Cleanup Plugin（`cleanWs`）
- 已配置 SMTP 邮件服务
- Jenkins agent 可执行 `ssh`、`scp`、`chmod`、`find`、`sort`、`xargs` 和 `sha256sum`

Jenkinsfile 默认配置位于文件顶部，部署时应按实际环境修改：

```groovy
agent {
    label 'slave-2'
}

environment {
    SSH_CREDENTIALS = 'HOST_SSH_KEY'
    REMOTE_HOST = '10.201.132.50'
    REMOTE_USER = 'root'
}
```

说明：

- `slave-2`：执行 SSH/SCP、结果归档和邮件发送的 Jenkins agent。
- `HOST_SSH_KEY`：Jenkins Credentials 中 SSH 私钥的 ID。
- `REMOTE_HOST` / `REMOTE_USER`：实际运行 THVV 测试的远端 Linux 主机和用户。
- SSH 使用 `StrictHostKeyChecking=accept-new`。生产环境建议预先配置并校验远端 `known_hosts`。

### 2.2 远端测试主机

远端主机需要：

- Linux 和 Bash
- Python 3
- uv；虚拟环境统一使用 Python 3.10，uv 可按需下载
- 支持硬链接的 `cp -al`
- 可访问依赖下载源、模型 API、tokenizer 和 eval 数据集下载源
- 已准备 THVV 源仓库
- perf 数据集已经通过 Git LFS 拉取

检查命令：

```bash
cd <WORK_DIR>
uv --version
python3 --version
git lfs version
```

如 perf 数据文件仍是 Git LFS 指针或尚未拉取，在源仓库手工执行一次：

```bash
cd <WORK_DIR>
git lfs install
git lfs pull --include="thvv/perf/datasets_clean/**"
```

Jenkins 会复用这些只读数据集，不会为每次构建复制数 GB 的数据内容。

### 2.3 源仓库要求

`WORK_DIR` 必须指向包含以下内容的 THVV 源仓库：

```text
jenkins/thvv_jenkins.py
thvv/
perf_test_report.py
```

本地或远端仓库中的 `Jenkinsfile` 用于复制到 Jenkins Job；使用内联 `Pipeline script` 时，远端执行不依赖 Jenkins 从 SCM 拉取 Jenkinsfile，但远端必须保留 `jenkins/thvv_jenkins.py`，因为实际测试编排由该辅助脚本完成。

不需要提前创建 `.env`、`.venv-eval` 或 `.venv-perf`。首次构建会在 `WORK_DIR` 下创建固定虚拟环境，后续构建直接复用；每次构建仍会正常执行依赖安装。

### 2.4 固定虚拟环境和数据集缓存

以下路径由所有构建复用：

```text
WORK_DIR/.venv-eval
WORK_DIR/.venv-perf
WORK_DIR/cache/eval-datasets
```

行为说明：

- 首次构建或解释器文件缺失时，执行 `uv venv` 创建对应环境；已存在时直接复用，不重复创建。
- 每次构建仍执行 `uv pip install -r requirements.txt`，用于补齐或更新依赖。
- eval 预下载和正式评测显式使用同一个 `EVAL_DATASET_DIR=WORK_DIR/cache/eval-datasets`，避免临时工作副本清理导致重复下载。
- 源仓库已有 `thvv/eval/datasets/datasets` 或 `repos` 缓存时，只在固定缓存对应路径不存在时通过硬链接接入一次，不覆盖固定缓存，也不改写源文件。
- 缓存命中后，原生 loader 直接读取，不重复下载；只有缺失或缓存不完整时才执行下载。
- 临时 `RUN_REPO` 在构建结束时删除，固定 venv 和固定数据集缓存不会随之删除。

## 3. 创建和打开 Jenkins Job

本流程使用 Jenkins Job 页面中的 **Pipeline script**，不使用 `Pipeline script from SCM`：

1. 新建 Pipeline Job。
2. 打开仓库根目录的 `Jenkinsfile`，复制完整内容。
3. 在 Job 的 `Pipeline` 区域，将 `Definition` 设置为 `Pipeline script`。
4. 将完整 Jenkinsfile 内容粘贴到脚本编辑框。
5. 在粘贴后的脚本中检查并按环境修改：
   - `agent.label`
   - `SSH_CREDENTIALS`
   - `REMOTE_HOST`
   - `REMOTE_USER`
   - 默认 `WORK_DIR`
   - 默认 `RECIPIENTS`
6. 保存 Job，打开 `Build with Parameters`。
7. 填写参数后点击 `Build`。

构建开始后，`检查构建参数` 阶段会在 Console Output 中打印通用、eval 和 perf 参数值，便于核对本次输入。`API_KEY`、`JUDGE_API_KEY` 不会打印，`PROXY` 也只显示是否设置，避免密钥或代理认证信息进入日志。

使用内联脚本时需注意：

- Jenkins 执行的是 Job 中保存的脚本副本。仓库中的 `Jenkinsfile` 后续如有修改，必须重新复制并更新 Job 中的脚本，Jenkins 不会自动同步。
- `jenkins/thvv_jenkins.py` 没有嵌入内联 Jenkinsfile，仍需随 THVV 源仓库部署到远端 `WORK_DIR`。
- `parameters` 块定义在脚本中。若 Job 初次创建后尚未显示预期参数，先让 Jenkins 加载脚本并核对参数定义。
- 首次构建也可能按脚本默认值发起真实测试，不是无成本的初始化。建议首次粘贴时将 `TEST_TYPE` 的 choices 顺序调整为 `['perf', 'eval']`，同时将 `PERF_BUCKETS`、`PERF_CONCURRENCY`、`PERF_REQUESTS` 的默认值分别设为 `1k`、`1`、`20`，用小规模配置完成验证；之后可在构建页面正常选择 eval 或 perf。

## 4. 通用参数

无论选择 eval 还是 perf，都先检查以下参数。

| 参数 | 必填 | 默认值/示例 | 说明 |
|---|---|---|---|
| `TEST_TYPE` | 是 | `eval` | 测试类型：`eval` 或 `perf` |
| `TESTER` | 是 | `liwt` | 测试人员，用于输出目录隔离；仅支持字母、数字、点、下划线和短横线 |
| `DESCRIPTION` | 否 | 空 | 模型服务描述，仅用于邮件展示 |
| `PROXY` | 否 | 空 | 依赖安装及外部数据集直连失败重试使用的 http(s) 代理；留空不使用代理，正式测试前取消 |
| `API_URL` | 是 | `https://example.com/v1/chat/completions` | 被测模型完整请求路径 |
| `API_KEY` | 是 | `sk-xxx` | 被测模型密钥；无认证服务填写 `EMPTY`，不能完全留空 |
| `MODEL_NAME` | 是 | `glm-5.4` | 请求体中的被测模型名称 |
| `PROTOCOL` | 是 | `openai` | eval 当前仅支持 `openai`；perf 支持 `openai` 和 `anthropic` |
| `TOKENIZER` | 否 | 空 | perf 使用的 ModelScope tokenizer 仓库名；留空按模型名自动推断 |
| `TEMPERATURE` | 否 | 空 | 写入 `.env` 的 perf 温度；留空按模型名自适应 |
| `RECIPIENTS` | 是 | `liwt@zetyun.com` | 邮件接收者，多个地址用逗号分隔 |
| `WORK_DIR` | 是 | Jenkinsfile 中的路径 | 远端 THVV 源仓库绝对路径，不能包含空格或 `..` |

URL 格式：

- OpenAI：`https://<host>/v1/chat/completions`
- Anthropic perf：`https://<host>/v1/messages`
- Judge：`JUDGE_BASE_URL` 填 OpenAI 兼容 base URL，例如 `https://<host>/v1`，不追加 `/chat/completions`

路径安全约束：

- `TESTER`、`PROVIDER` 仅支持字母、数字、点、下划线和短横线。
- `MODEL_NAME` 可以使用 `/` 分隔安全的模型路径段，例如 `org/model-a`，但每段仍只能包含上述字符。
- 不允许绝对模型路径、反斜杠或 `..` 路径穿越。

### 4.1 被测模型连通性预检

创建 uv 虚拟环境前，流水线会参考 evalscope-test 的方式检查被测模型：

- OpenAI：
  1. 请求 `<API_URL去掉/chat/completions>/models`。
  2. 向实际 `/chat/completions` 地址发送 `hello`，`max_tokens=10`。
- Anthropic：向实际 `/messages` 地址发送同样的最小生成请求，并携带 `x-api-key` 和 `anthropic-version`。

检查规则：

- 只接受 HTTP 200。
- `API_KEY=EMPTY` 时不发送认证头；其他值按对应协议发送认证头。
- 401/403 会提示检查密钥和访问权限，其他非 200 会记录响应摘要。
- 预检强制直连，不使用 `PROXY`，避免模型评测流量经过下载代理。
- 任一检查失败都会跳过 venv 创建、依赖安装、数据预下载和正式测试。
- 日志保存在 `logs/connectivity.log`，即使没有生成 HTML 报告，也会拉取并归档。
- 邮件正文展示连通性状态和失败日志摘要，不额外附加日志文件。

### 4.2 裁判模型连通性预检

当 `EVAL_DATASETS_RESOLVED` 包含 `hle`、`simple_qa`，或选择原生 `all` 时，被测模型预检通过后还会执行 Judge 预检：

1. 请求 `<JUDGE_BASE_URL去掉/chat/completions>/models`。
2. 使用 `stream=true`、`stream_options.include_usage=true` 和 `max_tokens=32` 调用 Judge `/chat/completions`。
3. 校验 SSE 中至少有一个有效 `choice.index`，并存在对应的 `finish_reason`。

检查规则：

- `JUDGE_TEMPERATURE` 使用本次构建值；Kimi 默认 `1.0`。
- 预检强制直连，不使用 `PROXY`。
- 只有 HTTP 200 不足以判定成功：空流、非 SSE 文本、没有有效 choices、缺少 finish reason 都会判定失败。
- 预检失败会跳过 venv、依赖安装、数据预下载和正式测试。
- 日志位于 `logs/judge-connectivity.log`，邮件正文展示失败摘要，不附加日志文件。
- 未选择 Judge 数据集时不执行该检查，也不会因为 Judge 服务不可用而阻塞其他 eval 或 perf 任务。

### 4.3 历史测试进程清理

连通性预检前，流水线会清理上一次可能遗留的测试进程。清理必须同时满足两个条件：

1. 进程当前工作目录位于 `WORK_DIR/output/` 下，即 TokenHub-Vendor-Verifier 的 Jenkins 构建输出目录。
2. 命令行包含本流水线明确允许的测试入口：`jenkins/thvv_jenkins.py`、`run_eval.py`、`usage_hook.py`、`evalscope`、`thvv/quickstart.sh`、`thvv/perf/run.sh`、`perf_test_report.py` 或 `thvv/perf/scripts/`。

安全保证：

- 不使用 `pkill -f evalscope`、按模型名 kill 或全量 Python 进程清理。
- 当前清理进程及其父进程会被排除。
- 先发送 SIGTERM，等待后只对仍未退出的已匹配进程发送 SIGKILL；每次发信号前重新检查 PID、cwd 和命令，避免 PID 复用误杀。
- 源仓库中的手动测试、cwd 不在 `WORK_DIR/output/` 下的 EvalScope 进程、其他仓库进程和不相关命令均不会清理。
- 清理日志位于 `logs/process-cleanup.log`，清理失败会阻止后续预检和测试。

## 5. 执行 eval 效果评测

### 5.1 eval 参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `PROVIDER` | `AlayaToken` | 供应商名，用于 eval 结果目录命名 |
| `EVAL_DATASETS_ALL` | `false` | 使用原生 `all` 集合；勾选后忽略单项选择 |
| 各 `EVAL_DATASET_*` | 见下方清单 | 每个数据集一个 boolean 勾选项，可单选或多选，无需手写数据集名称 |
| `EVAL_TEMPERATURE` | `1.0` | eval 采样温度，范围 0.0～2.0；留空使用框架默认值 |
| `EVAL_REPEATS` | 空 | 所有选中数据集统一使用的 repeats；留空使用各数据集默认值 |
| `EVAL_BATCH_SIZE` | 空 | 所有选中数据集统一使用的 batch size；留空使用各数据集默认值 |
| `EVAL_LIMIT` | 空 | 每个数据集最多评测 N 条，正整数，用于冒烟验证；留空运行全量 |
| `EVAL_MAX_TOKENS` | 空 | 被测模型最大输出 token 数，正整数；留空使用框架自动推断值 |
| `EVAL_SUBSET_LIST` | 空 | tau2_bench 领域子集，逗号分隔 `airline,retail,telecom`；留空使用默认全部领域 |
| `JUDGE_MODEL` | `kimi-k3.1` | 裁判模型名称 |
| `JUDGE_BASE_URL` | `https://token-bj11.alayanew.com:26443` | 裁判模型 OpenAI 兼容 base URL |
| `JUDGE_API_KEY` | 空 | 裁判模型密钥；`hle`、`simple_qa`、`all` 必填 |
| `JUDGE_TEMPERATURE` | `1.0` | 裁判模型采样温度，范围 0.0～2.0；留空使用框架默认值 |
| `JUDGE_MAX_TOKENS` | `131072` | 裁判模型最大输出 token 数，正整数；留空使用框架默认值 |

#### 数据集勾选项

以下列出原生 `SUPPORTED_DATASETS` 的全部 18 个数据集。每个参数都是 `booleanParam`，默认只勾选 `gpqa_diamond`、`mmlu_pro` 和 `longbench_v2`：

| Jenkins 参数 | 数据集 | 默认勾选 | 说明 |
|---|---|---|---|
| `EVAL_DATASET_AIME25` | `aime25` | 否 | AIME25 数学竞赛题 |
| `EVAL_DATASET_AIME26` | `aime26` | 否 | AIME26，已废弃，建议使用 arxivmath |
| `EVAL_DATASET_ARXIVMATH` | `arxivmath` | 否 | ArXiv-Math 研究级数学题 |
| `EVAL_DATASET_GPQA_DIAMOND` | `gpqa_diamond` | 是 | GPQA-Diamond 研究生级问答 |
| `EVAL_DATASET_HLE` | `hle` | 否 | Humanity's Last Exam，需要 Judge |
| `EVAL_DATASET_TAU2_BENCH` | `tau2_bench` | 否 | tau2-bench Agent 对话评测 |
| `EVAL_DATASET_MMLU_PRO` | `mmlu_pro` | 是 | MMLU-Pro 多学科多选题 |
| `EVAL_DATASET_SIMPLE_QA` | `simple_qa` | 否 | SimpleQA，需要 Judge |
| `EVAL_DATASET_LONGBENCH_V2` | `longbench_v2` | 是 | LongBench v2 长上下文理解 |
| `EVAL_DATASET_LIVE_CODE_BENCH` | `live_code_bench` | 否 | LiveCodeBench，推荐 Docker |
| `EVAL_DATASET_SWE_BENCH_VERIFIED_MINI_AGENTIC` | `swe_bench_verified_mini_agentic` | 否 | 需要 Docker、swebench、ms_enclave |
| `EVAL_DATASET_SWE_BENCH_PRO` | `swe_bench_pro` | 否 | 需要 Docker、ms_enclave 和 sandbox 支持 |
| `EVAL_DATASET_MSR_VTT` | `msr_vtt` | 否 | MSR-VTT 视频描述 |
| `EVAL_DATASET_MVBENCH` | `mvbench` | 否 | MVBench 视频理解，默认 action_antonym |
| `EVAL_DATASET_TVBENCH` | `tvbench` | 否 | TVBench 时序视频理解，默认 action_count |
| `EVAL_DATASET_MATH_VISION` | `math_vision` | 否 | MathVision 图像数学推理 |
| `EVAL_DATASET_HALLUSION_BENCH` | `hallusion_bench` | 否 | HallusionBench 图像幻觉检测 |
| `EVAL_DATASET_VIDEOMME_V2` | `videomme_v2` | 否 | Video-MME-v2 视频理解，数据量较大 |

Jenkins 会将勾选结果组装为 `EVAL_DATASETS_RESOLVED` 并传给现有辅助脚本。`EVAL_DATASETS_ALL=true` 时使用原生 `all` 集合，忽略单项选择；该集合不包含 `aime25`、`aime26` 和 `swe_bench_pro`，需要时可单独勾选它们。至少必须选择一个数据集，否则构建会在远端任务执行前失败。

`TEMPERATURE` 和 `EVAL_TEMPERATURE` 不要混淆：

- `TEMPERATURE`：写入 `.env`，供 perf 使用。
- `EVAL_TEMPERATURE`：传给 eval 的 `--temperature`。

`EVAL_REPEATS` 和 `EVAL_BATCH_SIZE` 一旦填写，会覆盖所有选中数据集的各自默认值。

`JUDGE_TEMPERATURE` 和 `JUDGE_MAX_TOKENS` 会写入本次构建的 `.env`，并由 Jenkins 辅助入口注入 `judge_model_args.generation_config.temperature` 和 `max_tokens`，用于实际的 `hle` / `simple_qa` Judge 请求；留空则不覆盖框架默认配置。

### 5.2 单数据集示例

```text
TEST_TYPE=eval
PROVIDER=zhipu
EVAL_DATASET_MMLU_PRO=true
EVAL_LIMIT=10
EVAL_MAX_TOKENS=2048
EVAL_TEMPERATURE=1.0
EVAL_REPEATS=1
EVAL_BATCH_SIZE=10
```

单选前请先取消其他数据集勾选项。`EVAL_LIMIT=10` 表示该数据集最多评测 10 条；删除或留空 `EVAL_LIMIT` 则恢复全量。`EVAL_MAX_TOKENS=2048` 表示被测模型单次响应最多生成 2048 个 token，留空则使用框架按模型和数据集推断的默认值。`JUDGE_MAX_TOKENS` 只控制裁判模型，两者互不影响。不需要 Judge 时，Judge 参数不会参与该数据集的评分。

### 5.3 多数据集示例

```text
TEST_TYPE=eval
EVAL_DATASET_MMLU_PRO=true
EVAL_DATASET_GPQA_DIAMOND=true
EVAL_DATASET_LONGBENCH_V2=true
EVAL_TEMPERATURE=1.0
EVAL_REPEATS=
EVAL_BATCH_SIZE=
```

此配置会按顺序执行三个数据集，并分别使用框架为各数据集定义的 repeats 和 batch size 默认值。

如果希望所有数据集只跑一轮并统一并发：

```text
EVAL_REPEATS=1
EVAL_BATCH_SIZE=10
```

#### tau2_bench 领域子集示例

```text
TEST_TYPE=eval
EVAL_DATASET_TAU2_BENCH=true
EVAL_SUBSET_LIST=airline,retail
EVAL_LIMIT=10
```

`EVAL_SUBSET_LIST` 仅用于 `tau2_bench`，可选值为 `airline`、`retail`、`telecom`。不填写时按框架默认领域执行；填写后只加载指定领域。选择其他数据集并填写该参数会在预检阶段报错，避免参数被静默忽略。

#### README 4.1 常用可选参数支持情况

| 原生命令参数 | 当前 Jenkins 支持情况 | 对应 Jenkins 参数 |
|---|---|---|
| `--limit N` | 已支持 | `EVAL_LIMIT`，每个数据集最多 N 条，留空全量 |
| `--repeats K` | 已支持 | `EVAL_REPEATS` |
| `--eval_batch_size N` | 已支持 | `EVAL_BATCH_SIZE` |
| `--temperature` | 已支持 | `EVAL_TEMPERATURE` |
| `--top_p` | 暂未添加 | 当前不传，使用框架默认值 |
| `--max_tokens` | 已支持 | `EVAL_MAX_TOKENS`，控制被测模型；`JUDGE_MAX_TOKENS` 独立控制 Judge |
| `--thinking true/false` | 暂未添加 | 当前按框架默认逻辑 |
| `--thinking-type <t>` | 暂未添加 | 当前按 provider/model 自动映射 |
| `--provider_override NAME` | 暂未添加 | 当前不注入 `X-Provider-Override` |
| `--subset_list airline,retail,telecom` | 已支持 | `EVAL_SUBSET_LIST`，仅用于 tau2_bench |
| `--mmlu_pro_subset` | 暂未添加 | 当前不传 |
| `--longbench_v2_subset` | 暂未添加 | 当前不传 |
| `--live_code_bench_subset` | 暂未添加 | 当前不传 |

此外，Judge 相关 `JUDGE_MODEL`、`JUDGE_BASE_URL`、`JUDGE_API_KEY`、`JUDGE_TEMPERATURE` 和 `JUDGE_MAX_TOKENS` 均已支持，供应商参数 `PROVIDER` 默认是 `AlayaToken`。

### 5.4 使用 Judge 的示例

```text
TEST_TYPE=eval
EVAL_DATASET_HLE=true
EVAL_DATASET_SIMPLE_QA=true
JUDGE_MODEL=kimi-k3.1
JUDGE_BASE_URL=https://token-bj11.alayanew.com:26443
JUDGE_API_KEY=sk-judge-xxx
JUDGE_TEMPERATURE=1.0
JUDGE_MAX_TOKENS=131072
```

`EVAL_DATASETS_ALL=true` 包含需要 Judge 的数据集，因此也必须完整配置 Judge 的模型名、URL 和 Key。

### 5.5 代理和数据集预下载

`PROXY` 只用于以下阶段：

1. 创建 uv 虚拟环境并安装 `requirements.txt` 中的依赖。
2. 正式 eval 前下载本次选中但尚未缓存的数据集，以及选中任务加载数据所需的额外依赖（例如 `tau2_bench`、SWE-Bench 相关包）。

数据集加载不会在整个预下载阶段一律设置代理，而是按以下来源处理：

- 本地完整镜像：不下载、不设置代理。
- 已有缓存：先直连加载并校验，命中缓存时不需要代理。
- ModelScope：使用直连，不因为配置了 `PROXY` 就自动切换代理。
- Hugging Face：先清空代理并尝试直连；只有出现连接、超时、SSL、DNS、502/503/504 等网络错误时，才使用 `PROXY` 重试。
- GitHub/PyPI 额外依赖：仅在实际缺少并安装对应包时使用代理。

每次直连或代理操作都有独立环境作用域，结束后恢复原环境，不会把代理变量带入下一阶段。

代理格式：

```text
PROXY=http://proxy.example.com:8080
```

留空表示直连。代理地址不能包含空白字符；如代理包含认证信息，应避免在日志或其他公开位置展示。

预下载规则：

- 只处理 boolean 参数明确勾选的数据集，未勾选的任务不会下载。
- 所有构建共用 `WORK_DIR/cache/eval-datasets`；前面构建已下载的数据集会直接复用，不随临时工作副本删除。
- 单个或多个数据集按选择顺序处理。
- `EVAL_DATASETS_ALL=true` 按原生 `run_eval.py` 的全部任务集合展开，与正式评测一致；其中可能包含大型视频数据，请谨慎使用。
- 通过 adapter 的 `load()` 仅加载 test/few-shot 数据，不执行 `_post_process_samples()`，不会触发 SWE/Docker 镜像构建。
- 原生 loader 会按精确缓存键复用完整缓存，只下载缺失部分；本地 `.mirror_complete` 镜像直接跳过下载。
- 加载后校验 test/few-shot 的所需 subset 和样本数，空数据或缺失 subset 会被视为失败。
- `mvbench`、`tvbench`、`videomme_v2` 按本次实际样本逐个核对本地视频与 ZIP member 的大小和 CRC，空文件、截断文件和损坏文件都会阻止正式评测。
- `msr_vtt` 与正式 eval 共用仓库内的 `thvv/eval/datasets/msr_vtt/test_1k` 本地视频和 Hugging Face 标注源，逐个校验样本引用的本地文件；缺少本地视频时明确失败，不使用外部视频 URL。
- `videomme_v2` 与正式评测一致使用 `archive` 视频源，并执行幂等校验/下载。
- 任一所需数据集预下载失败都会阻止正式评测，避免断代理后在评测阶段再次联网。
- Jenkins 不额外执行 `rm -rf` 清理数据集缓存；不完整缓存由原生 loader 按自身恢复机制处理。

阶段隔离：

- `uv` 依赖安装完成后立即取消代理。
- 数据集预下载完成后立即取消代理。
- 正式 eval 和 perf 开始前都会再次清空 `http_proxy`、`https_proxy`、`ALL_PROXY` 及其大小写变体，并设置 `no_proxy='*'`、`NO_PROXY='*'`。
- 预下载日志保存在本次构建的 `logs/predownload-eval.log`；正式 eval 日志仍保存在 `logs/eval.log`。

代理和预下载不会破坏原始仓库文件：

- `PROXY` 只修改当前构建进程的环境变量，不写回源仓库的 `.env` 或其他配置。
- 每次构建使用独立 `RUN_REPO` 工作副本，源仓库文件只读复用；`.env` 在副本中解除硬链接后重新生成。
- Python 依赖只安装到固定的 `WORK_DIR/.venv-eval` 或 `WORK_DIR/.venv-perf`，不会覆盖系统 Python。
- 新增/更新的数据集缓存只写入固定的 `WORK_DIR/cache/eval-datasets`，不写回源仓库已有文件；已有缓存由原生 loader 按自身恢复机制处理。
- 源仓库中客户手动执行的历史结果不会因代理或预下载而被修改，本次测试结果仍写入独立的 `build_num/results`。

### 5.6 eval 结果和原始证据

结果位于本次构建的 `results/eval/` 下，典型结构为：

```text
results/eval/<provider>-<model>-<timestamp>/
├── all_eval_summary.json
├── eval_results.tar.gz
└── <dataset>/
    ├── <dataset>.html
    ├── eval_summary.json
    ├── per_sample_details.csv
    ├── usage_ledger.jsonl
    ├── predictions/
    ├── reviews/
    ├── reports/
    ├── configs/
    └── logs/
```

模型名包含 `/` 时，目录层级可能相应增加。

作为客户原始证据，以下文件不会由 Jenkins 包装入口清理：

- `predictions/`：模型原始预测和响应。
- `reviews/`：逐题评分、Judge 评判和相关元数据。
- `reports/`：EvalScope 原生 JSON/HTML 报告。
- `configs/`、`logs/`、`usage_ledger.jsonl` 和其他结果文件。

`per_sample_details.csv` 是派生摘要，不能替代上述原始证据；其中的长请求和响应可能被截断。

## 6. 执行 perf 性能压测

### 6.1 perf 参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `CLIENT` | `AlayaToken` | 供应商/客户端名称，用于 perf 报告署名 |
| `PERF_BUCKETS` | `1k,9k,16k,32k,64k,128k,200k,512k` | 与原生 bench-all 一致的 8 个默认档位，不含 1m |
| `PERF_CONCURRENCY` | `1,8,32,64,128` | 原生默认并发梯度，适用于未被分档覆盖的档位 |
| `PERF_BUCKET_CONCURRENCY` | `{"64k":[1,8,32,64],"128k":[1,8,32],"200k":[1,8,16],"512k":[1,8],"1m":[1,8]}` | 原生分档并发上限，命中档位替换通用列表 |
| `PERF_REQUESTS` | `auto` | 按原生并发请求数映射；填正整数则所有测试点统一覆盖 |
| `PERF_BUCKET_REQUESTS` | `{}` | 按上下文档位覆盖通用请求数，默认不覆盖 |
| `PERF_COOLDOWN` | `120` | 上下文档位之间的冷却秒数；0 表示不等待 |

可选上下文档位：

```text
1k 9k 16k 32k 64k 128k 200k 512k 1m
```

默认执行计划与原生 `bench-all` 一致，共 32 个测试点：

| 档位 | 默认并发点 |
|---|---|
| `1k`、`9k`、`16k`、`32k` | 1、8、32、64、128 |
| `64k` | 1、8、32、64 |
| `128k` | 1、8、32 |
| `200k` | 1、8、16 |
| `512k` | 1、8 |

`PERF_BUCKET_CONCURRENCY` 的命中档位会**替换**通用并发列表，未命中的档位仍使用 `PERF_CONCURRENCY`。例如：

```json
{
  "32k": [64, 128],
  "128k": [8, 16],
  "512k": "4,8"
}
```

`PERF_BUCKET_REQUESTS` 用于给每个上下文档位单独指定请求数，例如：

```json
{
  "32k": 400,
  "128k": 80,
  "512k": 60
}
```

命中档位的请求数会覆盖 `PERF_REQUESTS`，并应用于该档位选中的所有并发点；未命中档位继续使用 `PERF_REQUESTS`。`PERF_REQUESTS=auto` 或留空时，未命中档位按并发数使用框架默认映射。

`PERF_REQUESTS=auto`（也兼容留空）时，按并发数使用框架默认请求数：

| 并发数 | 1 | 4 | 8 | 16 | 32 | 64 | 128 | 其他 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 请求数 | 20 | 40 | 60 | 80 | 120 | 200 | 400 | 100 |

`PERF_COOLDOWN=120` 表示每次切换到新的上下文档位前等待 120 秒，同一档位的不同并发点之间不额外等待；设为 `0` 可关闭冷却。

### 6.2 小规模冒烟示例

```text
TEST_TYPE=perf
CLIENT=vendor-a
PERF_BUCKETS=1k
PERF_CONCURRENCY=1
PERF_BUCKET_CONCURRENCY=
PERF_REQUESTS=20
PERF_COOLDOWN=0
```

实际执行一个测试点：`1k × 并发1 × 20请求`。

### 6.3 通用并发列表示例

```text
TEST_TYPE=perf
PERF_BUCKETS=16k,32k
PERF_CONCURRENCY=1,8,32
PERF_BUCKET_CONCURRENCY=
PERF_REQUESTS=auto
PERF_COOLDOWN=0
```

实际执行 6 个测试点：

- `16k`：并发 1、8、32
- `32k`：并发 1、8、32

### 6.4 三档位独立并发示例

```text
TEST_TYPE=perf
PERF_BUCKETS=32k,128k,512k
PERF_CONCURRENCY=1
PERF_BUCKET_CONCURRENCY={"32k":[128],"128k":[16],"512k":[8]}
PERF_REQUESTS=auto
PERF_BUCKET_REQUESTS={}
PERF_COOLDOWN=120
```

实际执行：

- `32k × 128并发 × 400请求`
- `128k × 16并发 × 80请求`
- `512k × 8并发 × 60请求`

如果 `PERF_REQUESTS=20`，则上述每个测试点都使用 20 请求。

如果需要分别指定三个档位的请求数，可改用：

```text
PERF_REQUESTS=auto
PERF_BUCKET_REQUESTS={"32k":400,"128k":80,"512k":60}
```

此时不再依赖并发默认映射，而是明确执行 `32k=400`、`128k=80`、`512k=60` 请求。

### 6.5 perf 结果和原始证据

典型结果结构：

```text
results/perf/
├── perf-<bucket>-p<P>-<timestamp>/
│   ├── run.log
│   ├── 性能测试报告.html
│   ├── 性能测试报告.xlsx
│   └── <model>/parallel_<P>_number_<N>/
│       ├── benchmark_args.json
│       ├── benchmark_summary.json
│       └── benchmark_data.db
├── _group_jenkins/
│   ├── 性能测试报告.html
│   └── tokenhub/
│       ├── 性能测试报告.html
│       └── 性能测试报告.xlsx
└── jenkins-perf-execution.json
```

客户原始证据包括：

- `benchmark_args.json`：实际测试参数。
- `benchmark_summary.json`：测试点汇总。
- `benchmark_data.db`：逐请求原始性能记录。
- `run.log`：原始执行日志。
- 单测试点及跨档位 HTML 报告。

每个测试点结束后，流水线会核对参数、summary，并实际读取 SQLite 的 `result` 表检查请求记录数，避免异常测试点被静默遗漏或生成不完整的汇总报告。

邮件使用 `_group_jenkins/性能测试报告.html`，即所有上下文档位和并发点的完整原生汇总报告，不使用单档位报告。`tokenhub/` 下的附加指标报告仍保留在 Artifacts 中。

## 7. 构建输出位置

远端输出目录：

```text
<WORK_DIR>/output/<TESTER>/<jobSafe>-<jobHash>/<BUILD_NUMBER>/
├── results/
│   ├── test-plan.json
│   ├── eval/ 或 perf/
├── logs/
└── reports.sha256
```

其中：

- `jobSafe` 和 `jobHash` 用来避免不同 Jenkins Job 的相同构建号相互冲突。
- `test-plan.json` 保存非敏感执行参数和 perf 测试矩阵。
- `reports.sha256` 用于验证 HTML 在远端和 Jenkins 之间传输后内容一致。
- 临时工作副本中的 `.env`、参数 JSON 和源码在收尾时删除；固定 venv 和数据集缓存保留。
- `results/` 和 `logs/` 保留，不会被其他构建覆盖。

Jenkins 侧结果先放在：

```text
builds/<BUILD_NUMBER>/
```

随后归档到该构建的 **Artifacts**。工作区清理不会影响已经归档的 Artifacts。

## 8. 邮件报告和原始证据的区别

邮件只发送 HTML 测试报告：

| 测试类型 | 邮件附件 |
|---|---|
| eval | 结果目录中各数据集的 HTML 报告；存在原生 HTML 时也保留并发送 |
| perf | `_group_jenkins/性能测试报告.html`，即跨档位完整汇总报告 |

邮件不会发送：

- `predictions/`、`reviews/`
- `benchmark_data.db`
- JSON、JSONL、CSV、XLSX
- 测试日志
- `eval_results.tar.gz`

完整原始证据只通过远端 `results/` 和 Jenkins Artifacts 获取。这样可以控制邮件体积，同时保留客户审计所需数据。

完整原始产物可能包含敏感请求、模型响应或配置内容，应限制 Jenkins Job、Artifacts 和远端输出目录的访问权限。

## 9. 查看结果的标准操作

1. 打开 Jenkins 构建页面。
2. 查看 `Console Output`，确认测试和报告生成阶段成功。
3. 打开 `Artifacts`，下载本次构建的完整原始证据。
4. 查收邮件，获取 HTML 报告。
5. 如需复核报告未被修改，使用构建中的 `reports.sha256` 校验文件。

建议提交给客户时：

- HTML 报告可直接使用邮件附件或 Artifacts 中的同名文件。
- 原始证据从 Artifacts 获取，不要只提交 `per_sample_details.csv` 或汇总 JSON。

## 10. 常见问题

### 10.1 提示 `API_KEY 不能为空`

填写真实密钥；如果服务不需要认证，填写 `EMPTY`，不要留空。

### 10.2 提示 eval 不支持 anthropic

当前原生 eval 编排仅支持 `PROTOCOL=openai`。`anthropic` 只用于 perf。

### 10.3 `hle`、`simple_qa` 或 `all` 预检查失败

确认以下三项均已填写：

```text
JUDGE_MODEL
JUDGE_BASE_URL
JUDGE_API_KEY
```

### 10.4 tokenizer 下载失败或返回 404

`TOKENIZER` 必须是 ModelScope 上存在的仓库名，不一定是 Hugging Face 名称。可以：

- 改为正确的 ModelScope tokenizer 仓库名；或
- 留空，让 perf 根据 `MODEL_NAME` 自动推断。

同时检查远端网络、代理和 ModelScope 访问情况。

### 10.5 提示 perf 数据集不存在

在远端源仓库执行 Git LFS 拉取，并确认文件不是 LFS 指针：

```bash
cd <WORK_DIR>
git lfs pull --include="thvv/perf/datasets_clean/**"
ls -lh thvv/perf/datasets_clean/
```

### 10.6 uv 或依赖安装失败

检查远端 uv、Python 3.10 下载能力和依赖源网络。不要改为系统 Python 执行测试；eval 和 perf 必须继续使用各自 uv 虚拟环境。

### 10.7 提示构建目录已存在

流水线会拒绝覆盖已有目录，且不会清理不是由当前构建创建的目录。检查是否重复使用了同一 Job 和构建号，或者是否存在异常的人工目录。不要删除其他正在运行构建的目录。

### 10.8 perf 提示 DB 不可读或请求记录数不一致

说明该测试点未完整结束或结果损坏。查看对应 `run.log` 和原始 DB。流水线会将其视为失败，避免生成缺少测试点的“完整”报告。

### 10.9 构建完成但未收到邮件

依次检查：

1. `RECIPIENTS` 是否正确。
2. Jenkins SMTP 和 Email Extension 配置。
3. 控制台中的邮件阶段错误。
4. HTML 是否实际生成。

邮件发送失败不会删除已经生成的原始结果，仍可从 Artifacts 获取。

### 10.10 Artifacts 体积较大

这是保留完整客户原始证据的预期结果，尤其是 eval 的 `predictions/` 和 `reviews/`。可根据合规要求配置 Jenkins 构建保留策略和远端磁盘配额，但不要在测试收尾时重新删除这些证据目录。

### 10.11 Kimi Judge 提示 `invalid temperature: only 1 is allowed`

原生 `run_eval.py` 只组装 Judge 的 `model_id`、`api_key` 和 `api_url`，没有读取 `JUDGE_TEMPERATURE` 时，EvalScope 会回退到 `temperature=0.0`。Kimi-K3.1 在 thinking 模式下只允许温度为 1，因此会在 `simple_qa` 等 Judge 评测中返回 HTTP 400。

解决方法：

1. 确认 Jenkins Job 中的内联 `Jenkinsfile` 已更新到包含 `JUDGE_TEMPERATURE` 的版本。
2. 确认远端 `jenkins/thvv_jenkins.py` 已同步到包含 Judge 参数注入的版本。
3. 在本次构建参数中设置 `JUDGE_TEMPERATURE=1.0`，不要只手工修改源仓库的 `.env`。
4. 发起一个新构建，不要复用旧构建的控制台或结果判断配置是否生效。
5. 在 `logs/eval.log` 中确认 `--judge-model-args` 包含：

```json
{
  "model_id": "kimi-k3.1",
  "generation_config": {
    "temperature": 1.0
  }
}
```

Jenkins 辅助入口会将参数注入 `judge_model_args.generation_config`，无需修改原生 `run_eval.py`。

### 10.12 数据集预下载或代理连接失败

检查 `logs/predownload-eval.log` 中失败的数据集名称，并确认：

1. `PROXY` 是合法的 http(s) 地址，远端可以经该代理访问 ModelScope、Hugging Face、PyPI 或 GitHub。
2. 只选择了本次实际需要的数据集；不要为少量测试误选 `all`。
3. 数据集缓存目录有足够磁盘空间，尤其是 `videomme_v2` 和其他视频任务。
4. 本地镜像包含 `.mirror_complete` 时无需重复下载，可检查镜像标记是否完整。

预下载失败时正式 eval 不会启动。预下载成功后会取消代理，正式评测不会再使用该代理。

### 10.13 被测模型连通性预检失败

查看 `logs/connectivity.log` 或邮件中的预检日志摘要，并按状态排查：

- 连接超时、DNS、TLS 或连接拒绝：检查 `API_URL`、远端到模型服务的网络和端口。
- 401/403：检查 `API_KEY` 是否正确、是否过期，以及是否有该模型的访问权限；无认证服务使用 `EMPTY`。
- 404：检查完整请求路径是否应为 `/chat/completions` 或 `/messages`，以及 `/models` 是否受服务支持。
- 其他 4xx/5xx：检查模型名、服务错误响应和网关状态。

预检强制直连，不会使用 `PROXY`。如果模型服务只能通过特定代理访问，需要调整网络或在 Job 运行主机上配置对应直连路由，而不是让正式评测隐式使用下载代理。

### 10.14 数据集下载成功后提示 `预下载数据集 ... 失败: 0`

这通常不是网络或数据集内容问题，而是旧版辅助脚本在加载后校验时误用 `subset not in data`。EvalScope 的 `DatasetDict` 未实现 `__contains__`，该写法会触发 `KeyError: 0`。

当前辅助脚本已改为使用 `data.keys()` 判断 subset 是否存在，并验证了包含 4326 条样本的 SimpleQA 结构。遇到此错误时，请同步更新远端 `jenkins/thvv_jenkins.py` 后重新构建。原生 loader 会复用仍可用的缓存；如果上一次构建的临时工作副本已清理，重新生成处理缓存属于正常流程，无需手工删除数据。

### 10.15 Judge 流式连通性预检失败

查看 `logs/judge-connectivity.log` 或邮件中的 Judge 预检摘要：

- 401/403：检查 `JUDGE_API_KEY` 和模型访问权限。
- 404：检查 `JUDGE_BASE_URL` 是否应为 `/v1` 或其他 base path。
- 空流、没有有效 choices、缺少 finish reason：检查网关 SSE 兼容性、连接超时和服务端流式生成状态。
- 返回非 SSE 文本：检查是否返回了 HTML 错误页、普通 JSON 错误页或代理拦截内容。

预检使用较小的 `max_tokens=32` 验证真实流式响应，避免大输出开销。正式评测若仍出现流式错误，可尝试降低 `EVAL_BATCH_SIZE` 和 `JUDGE_MAX_TOKENS`，并对比 `stream=false` 请求。

## 11. 推荐首次验证顺序

1. 使用 `perf`、`1k`、并发 `1`、请求 `20` 做冒烟构建。
2. 检查 `.env` 覆盖、uv 环境、原始 DB、汇总 HTML、Artifacts 和邮件是否正常。
3. 使用单个 eval 数据集验证 eval 流程；如需 Judge，先验证 Judge 连通性。
4. 确认输出隔离和邮件接收无误后，再执行完整多数据集或多档位测试。
