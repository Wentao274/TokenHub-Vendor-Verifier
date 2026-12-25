# 本地测试指南 — uv 虚拟环境版（Linux）

> **目标**：在不污染系统 Python 环境的前提下，用 uv 虚拟环境完成 THVV 的 **perf 性能压测** 与 **eval 效果评测**。
> **perf 与 eval 是两个完全独立的章节**（第 1 章 / 第 2 章），各自包含从创建虚拟环境 → 拉数据 → 配置 → 冒烟 → 正式跑 → 出报告 → FAQ → 清理的全流程。**只跑其中一个时，做完第 0 章通用准备后直接进对应章节即可**；两章互不依赖，可在同一台机器上共存（两个独立 venv），也可分别在不同机器上执行。另有**第 3 章 = 模型服务峰值测试**（perf 的 512k 档冲高场景，可选）：复用第 1 章环境（1.2 → 1.6 即可），不依赖 eval。
> 所有命令均在 **bash** 中、**仓库根目录**（下文用 `$THVV_ROOT` 指代，如 `/root/TokenHub-Vendor-Verifier`）下执行。
> uv 的 venv / pip / run 行为跨平台一致；关键环节（python3 解析、pip、evalscope CLI）在 1.3 / 2.3 有逐步自检。

---

## 本次评测覆盖的场景与 Token 消耗预估

三部分互相独立、可按需只跑其中部分（见前言），只跑部分时按表对应行取数即可。

| 部分 | 章节 | 场景 | 输入 token | 输出 token | 合计 |
|---|---|---|---|---|---|
| 性能压测 | 1.8 | 32K 档 × 128 并发（N=400） | ≈1,300 万 | 可忽略 | ≈1,300 万 |
| 性能压测 | 1.8 | 128K 档 × 16 并发（N=80） | ≈1,000 万 | 可忽略 | ≈1,000 万 |
| 性能压测 | 1.8 | 512K 档 × 8 并发（N=60） | ≈3,100 万 | 可忽略 | ≈3,100 万 |
| 效果评测 | 2.10 | mmlu_pro（12,032 题） | 1,621 万 | 5,230 万 | 6,851 万 |
| 效果评测 | 2.10 | longbench_v2（472/503 题） | 6,213 万 | 477 万 | 6,689 万 |
| 效果评测 | 2.10 | gpqa_diamond（198 题） | 5 万 | 324 万 | 329 万 |
| 峰值测试 | 3.2 | peak_512k.sh 并发爬升 8→400 | 1.35 ~ 12.1 亿 | 可忽略 | 1.35 ~ 12.1 亿 |
| **合计①** | | **性能 + eval（本次必跑）** | **≈1.3 亿** | **≈6,100 万** | **≈1.9 亿** |
| **合计②** | | **+ 峰值测试（可选）** | | | **≈3.3 ~ 14.0 亿** |

- **口径**：eval 三数据集为 2026-12-04 实测（repeats 1、采样温度 1.0、batch 框架默认 40/25/10）；perf / 峰值按数据集体积 × N/P 推算（输出 `max_tokens=4096`、每档仅数万~数十万，可忽略）
- **longbench_v2 472/503**：31 题 prompt 超端点 1M context 上限被跳过（见 2.15），已含在实测口径内
- **预热另计**（带 `--warmup-num` 标记、不进统计）：性能三场景合计 ≈550 万；峰值测试每档 ≈420 万（8 条 × 52.4 万），按实际执行档数累加；当前默认 7 档峰值预热 ≈2,940 万
- **峰值测试区间**：下限 = 爬到 32 档到顶即停（1.35 亿）、上限 = 400 档全梯度（约 12.1 亿），实际到顶档位取决于服务承载（见 3.4）
- **无 Judge 消耗**：eval 三数据集均不使用裁判模型；换用需裁判的数据集（如 tau2）需另计
- **耗时参考**：eval 串行 ≈4h（2.88 + 0.85 + 0.31）；perf / 峰值时长取决于端点吞吐；429 重试与网关配额拦截产生的额外消耗未计入（峰值测试单分钟 token 可上千万，注意配额，见 3.1-1）

---

## 0. 通用准备（无论跑 perf 还是 eval，先做这一章）

### 0.1 环境自检（通用）

| 项 | 要求 | 自检命令 |
|---|---|---|
| uv | 已安装 | `uv --version`（未装：`curl -LsSf https://astral.sh/uv/install.sh \| sh`，装完重开终端或 `source ~/.bashrc` 让 `uv` 进 PATH） |
| bash | 系统自带 | `bash --version` |
| Python 3.10 | 系统有 3.10 直接用；没有则 uv 自动下载托管版（`-p 3.10`，需外网到 GitHub） | `python3 --version` |
| Git LFS | perf 压测数据集（~698MB）+ eval 的 MSR-VTT 视频（~210MB）走 LFS，按章拉取见 1.4 / 2.5 | `git lfs version`（未装：`sudo apt-get install -y git-lfs`（Debian/Ubuntu）或 `sudo yum install -y git-lfs`（RHEL 系）） |
| 网络 | 数据集默认走 ModelScope（国内直连）；uv 装包走 PyPI；tau2 预装与 uv 托管 Python 需 GitHub；部分数据集走 HF，国内超时可先 `export HF_ENDPOINT=https://hf-mirror.com` | — |

perf 专属的 `bc`、eval 专属的 Docker 分别见 1.1 / 2.1。根 `.gitignore` 注释所写"压测数据集共 2.7GB"与实测不符（LFS 实测共 ~0.9GB），以本文件实测数字为准。

### 0.2 获取仓库（目标机还没有代码时）

```bash
git clone https://github.com/Tencent/TokenHub-Vendor-Verifier.git && cd TokenHub-Vendor-Verifier
# 若该机 git-lfs 已全局 install、想 clone 时跳过 LFS 下载（~0.9GB）：命令前加前缀 GIT_LFS_SKIP_SMUDGE=1，
# clone 后按 1.4 / 2.5 的 --include 写法选择性 pull
```

### 0.3 原理：为什么必须这样做（4 个坑）

框架脚本（`quickstart.sh` / `run.sh` / `run_eval.py`）**零 venv 管理**：缺包直接 `python3 -m pip install` 装进当前解释器，且 eval 钉死 `evalscope==1.9.0`、`modelscope==1.38.1` 等十余个精确版本，裸装会污染系统 Python 且极易与其他项目冲突。

| # | 坑 | 解法 |
|---|---|---|
| 1 | `uv venv` 默认**不带 pip** → 脚本里所有 `python3 -m pip install` 报 `No module named pip` | 创建时加 `--seed` |
| 2 | **裸跑** `bash quickstart.sh ...` → 脚本里的 `python3` 解析到**系统解释器**，钉版依赖直接装进系统 Python（`--root-user-action=ignore` 还会吞掉 root 警告；新版 Debian/Ubuntu 的 PEP 668 机制则会直接报 `externally-managed-environment` 失败） | 一律经 `uv run`（或先 `source` 激活 venv）执行 |
| 3 | uv 默认拉**最新版 Python**（如 3.15）→ evalscope 1.9.0 等老钉版包可能无 wheel，源码编译失败 | 显式 `-p 3.10` |
| 4 | perf（`evalscope[perf]>=0.13.0`）与 eval（`evalscope==1.9.0`）装同一环境**互相覆盖版本**，脚本只查"能否导入"不查版本 | **perf / eval 各建一个独立 venv**（1.2 / 2.2），正好对应两章分开跑 |

**核心机制**：`uv run --python <venv> <命令>` 会把 venv 的 `bin` 目录注入子进程 PATH 最前面 → bash 脚本内部所有 `python3` / `pip` / `evalscope` 自动解析到 venv；Linux 下 uv venv 原生创建 `bin/python3` 符号链接，无需任何手工处理；`run_eval.py` 拉起的 `usage_hook.py` 等子进程经 `sys.executable` 继承 venv，token 统计不受影响。

### 0.4 执行模板与两条纪律

```bash
# eval 效果评测（第 2 章）
uv run --python .venv-eval bash thvv/quickstart.sh eval <子命令> [参数]

# perf 性能压测（第 1 章）
uv run --python .venv-perf bash thvv/quickstart.sh perf <子命令> [参数]
```

**两条纪律**：
- 不要**不经 uv run** 直接 `bash thvv/quickstart.sh ...` → 脚本里的 `python3` 会解析到系统解释器，把钉版依赖装进系统 Python（见 0.3 坑 2）；
- 不要**裸用** `uv run`（不带 `--python`）→ 无 venv 时 uv 的行为是隐式的（可能自动建别的环境）。

等价写法：先 `source .venv-perf/bin/activate`（或 `.venv-eval`）再直接 `bash thvv/quickstart.sh ...` 也可以（激活同样把 venv/bin 置顶 PATH），但本文统一用 `uv run`，避免忘记 `deactivate` 导致串环境。

### 0.5（建议）venv 不入版本库（本次词元工厂评测可直接跳过该步）

`.gitignore` 目前不含 `.venv*`，追加两行（两个 venv 只建其一也没关系）：

```bash
printf '\n# uv 虚拟环境（本地测试用）\n.venv-eval/\n.venv-perf/\n' >> .gitignore
```

### 0.6 通用 FAQ（uv / venv 相关）

**Q1：怀疑脚本把包装进了系统 Python（`pip list` 里冒出钉版包）**
某次不经 `uv run` 裸跑了脚本，或用了 `sudo pip`。检查：`uv run --python .venv-perf bash -c 'command -v python3'`（eval 同理用 `.venv-eval`）必须指向 venv 内的 python3；清理系统侧污染可用 `pip uninstall` 逐个卸载，或直接重建容器/用户环境。

**Q2：`No module named pip`**
创建 venv 时忘了 `--seed`。删掉对应 venv 后带 `--seed` 重跑 1.2（perf）或 2.2（eval）。

**Q3：装依赖时 wheel 源码编译失败**
创建 venv 时忘了 `-p 3.10`，uv 拉了过新的 Python。删掉重建；服务器无 3.10 时 uv 会自动下载托管版（需外网到 astral/GitHub，慢时提前 `uv python install 3.10`）。

**Q4：evalscope 版本混乱 / eval 结果异常**
把 perf 和 eval 装进了同一个 venv。检查：`uv pip list --python .venv-eval | grep evalscope` 必须是 `1.9.0`；perf venv 里是最新版（`>=0.13`）。两者严格分开。

**Q5：venv 内没有 `python3`（极少见的旧版 uv）**
补一个软链即可：`ln -sf python .venv-eval/bin/python3`（perf venv 同理）。

---

## 1. 性能压测（perf）— 完整步骤

### 1.1 本章专属环境要求

| 项 | 要求 | 自检命令 |
|---|---|---|
| bc | 仅 `bench-all` 的 `SUCCESS_RATE_MIN` 早停用到（`perf/run.sh:720`）；只跑单档 bench 用不到 | `command -v bc`（未装：`sudo apt-get install -y bc`（Debian/Ubuntu）或 `sudo yum install -y bc`（RHEL 系），最小化容器常见） |
| TOKENIZER | `.env` 必填，计长口径分词器（如 `zai-org/GLM-4.6`），首跑联网下载 | — |

`stdbuf` / `du` / `find` / `flock` 均为 Linux 标配，无需处理；缺 bc 且不装时 bench-all 的成功率早停会静默失效（默认 0=关闭时不影响）。**Linux 即本框架压测的推荐口径**，可直接跑正式的全档 × 高并发报告。

### 1.2 创建 perf 虚拟环境

```bash
cd $THVV_ROOT     # 或直接 cd 到仓库根目录
uv venv --seed -p 3.10 .venv-perf
uv pip install --python .venv-perf -r thvv/perf/requirements.txt
```

### 1.3 验证 venv

```bash
# python3 必须解析到 venv 内（输出第一位应是 .venv-perf/bin/python3）
uv run --python .venv-perf bash -c 'command -v python3; python3 --version'
# venv 内 pip 可用（脚本兜底安装依赖它）
uv run --python .venv-perf python -m pip --version
# evalscope 版本：perf 侧应为最新版（>=0.13）
uv run --python .venv-perf evalscope --version
```

### 1.4 拉取压测数据集（Git LFS，实际上当前仓库已有离线测试数据集）

只跑 perf **不需要**拉 MSR-VTT 视频（那是 eval 的 msr_vtt 专用），选择性拉取：

```bash
git lfs install
git lfs pull --include="thvv/perf/datasets_clean/**"
```

9 个档位共 ~698MB（实测）：

| 档位 | 1k | 9k | 16k | 32k | 64k | 128k | 200k | 512k | 1m |
|---|---|---|---|---|---|---|---|---|---|
| 大小 | 0.8M | 5.3M | 9.4M | 16.3M | 38.6M | 76.8M | 89.9M | 144.6M | 316.5M |

- `META.json` 是普通 git 文件，不用 LFS
- `datasets_hot/`（线上流量热数据集）被 `.gitignore` 排除、不在 LFS，需要时运行 `cls_pull.py` 重建
- 想连视频一起全拉（多 ~210MB）：`git lfs pull`

### 1.5 配置 `thvv/configs/.env`

```bash
cp thvv/configs/env.example thvv/configs/.env
vi thvv/configs/.env
```

perf 用到的变量：

| 变量 | 必填 | 说明 |
|---|---|---|
| `API_URL` | 必填 | **完整请求路径**（含 `/v1/chat/completions` 或 `/v1/messages`），脚本会自动剥掉后缀取 base_url |
| `API_KEY` | 必填 | 密钥 |
| `MODEL_NAME` | 必填 | 被测模型名 |
| `PROTOCOL` | 必填 | `openai` 或 `anthropic` |
| `TOKENIZER` | 必填（perf） | 计长口径分词器（如 `zai-org/GLM-4.6`），首跑联网下载 |

### 1.6 环境自检

```bash
uv run --python .venv-perf bash thvv/quickstart.sh check
# 或直连 perf 脚本：uv run --python .venv-perf bash thvv/perf/run.sh check
```

会逐项检查 python3 / pip / evalscope / matplotlib、`.env` 五个变量、`perf/datasets_clean` 数据集数量。

> 若出现 `matplotlib: 未安装（TPM 趋势图需要）` —— **属遗留误报，直接忽略**：全仓没有任何脚本 import matplotlib，TPM 趋势图实为 `gen_report_from_db.py` 用 Chart.js 渲染的 HTML，与 matplotlib 无关。想让检查全绿可装一下：`uv pip install --python .venv-perf matplotlib`（不装也不影响任何功能）。

### 1.7 冒烟测试（新环境必做，约 5 分钟）

> **目的**：用最小请求量（20 请求 × 4 并发）把「读配置 → 启动 → 调 API → 落库 → 出结果」整条链路走一遍，避免正式压测跑了几小时才发现环境问题。

```bash
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 1k 20 4
```

另开一个终端可实时跟踪进度：

```bash
tail -f thvv/perf/results/perf-1k-*/run.log
```

**看到以下内容即通过**：
- 终端出现 evalscope perf 的实时进度与统计表（TTFT / TPOT / TPS / 成功率等）
- 生成 run 目录 `thvv/perf/results/perf-1k-<时间戳>/`，含 `run.log`、`benchmark_data.db`、`性能测试报告.html` + `.xlsx`（单档 bench 自动出报告；openpyxl 已随 1.2 的 requirements 装好）
- 成功率 100%（或接近）

### 1.8 正式压测（词元工厂评测方案：三场景）

> **测试背景**：词元工厂确定的性能测试方案中，上下文长度档位 × 并发档位只覆盖三个场景，均为单档 × 单并发：**① 32K 上下文 × 128 并发；② 128K 上下文 × 16 并发；③ 512K 上下文 × 8 并发**。三个并发点均在框架各档位并发上限（`bucket_max_parallel`：32k≤128、128k≤32、512k≤8）之内；三场景合计约 **5,400 万输入 token**（分场景数字见下方命令注释）。

**方式一：一键脚本（推荐）**——根目录 `perf_test.sh` 顺序执行三个场景，场景间默认冷却 **120 秒**，全部收齐后自动汇总。**只需同步 `perf_test.sh` 与 `perf_test_report.py` 两个根目录文件，原生 `thvv/perf` 源码不需要修改。**

**词元工厂评测唯一推荐命令**（直接复制执行，无需添加其他参数）：

```bash
bash perf_test.sh --report
```

执行流程与产物：

- 依次执行 **32K×128（N=400）→ 128K×16（N=80）→ 512K×8（N=60）**，每场景仍由原生 `perf bench-all` 生成独立 run 和 `_group_<时间戳>/` 组报告
- 最后生成 `_group_perf_test_<时间戳>/性能测试报告.html` + `性能测试报告.xlsx`：两份汇总只含本次三个 run。**保留原始逐档完整性能表**，同时新增“词元工厂指标”表，直接列出 **TTFT(ms)、TPOT(ms)、Input TPS、Output TPS、Total TPS、RPM**；新表的“成功数/请求数”采用 `400/400` 格式，100% 显示绿色、低于 100% 显示红色。XLSX 同时包含“词元工厂指标”（三行）与完整“性能指标”（46 列）两个 sheet
- 脚本按“场景前目录快照 + `benchmark_args.json` 参数 + summary mtime”识别唯一候选，**不取最新三个目录凑数**；缺 summary、候选不唯一或当前分钟目录已存在时会停止并提示，避免混入历史数据或覆盖旧结果
- `--report` 由根目录 `perf_test_report.py` 只读复用原生 DB 聚合函数并直接计算指标，**不包含 SLA 判定、准入说明、标红或 SLA sheet**；原生压测和单场景报告行为不变

**其他可选用法**（非标准推荐流程，按需使用）：

```bash
bash perf_test.sh --report --sleep 120  # 显式指定场景间隔 120 秒（默认值）
bash perf_test.sh                       # 只跑三场景，不自动汇总；结束后会打印填好目录名的手动汇总命令
```

**方式二：手动逐场景**（排障或单独补跑时使用；命令与脚本等价）：

```bash
# ① 32K 档 × 128 并发（N 默认 400，约 1300 万输入 token）
BUCKETS=32k CONCURRENCY_LADDER=128 uv run --python .venv-perf bash thvv/quickstart.sh perf bench-all
sleep 120
# ② 128K 档 × 16 并发（N 默认 80，约 1000 万输入 token）
BUCKETS=128k CONCURRENCY_LADDER=16 uv run --python .venv-perf bash thvv/quickstart.sh perf bench-all
sleep 120
# ③ 512K 档 × 8 并发（N 默认 60，约 3100 万输入 token）
BUCKETS=512k CONCURRENCY_LADDER=8 uv run --python .venv-perf bash thvv/quickstart.sh perf bench-all
```

**手动生成三场景统一报告**：三个场景全部完成后执行下面的命令，同时生成无 SLA 的 HTML + XLSX，并直接计算 TTFT(ms)、TPOT(ms)、Input TPS、Output TPS、Total TPS、RPM。先把三个变量替换为本次实际 run 目录名（可从各场景终端输出或其 `_group_*/group.log` 查看），**不要按“最新三个目录”猜测，以免混入历史结果**：

```bash
RUN_32K="perf-32k-<时间戳>"
RUN_128K="perf-128k-<时间戳>"
RUN_512K="perf-512k-<时间戳>"
GROUP_DIR="thvv/perf/results/_group_perf_test_manual_$(date +%Y%m%d-%H%M%S)"

uv run --python .venv-perf python3 perf_test_report.py \
  --results-dir thvv/perf/results \
  --filter "$RUN_32K" "$RUN_128K" "$RUN_512K" \
  --title "词元工厂三场景性能压测汇总" \
  --out-dir "$GROUP_DIR"
```

**细节补充**：
- N 默认取并发档口径（128→400 / 16→80 / 8→60），要改用 `N_32k=…` / `N_128k=…` / `N_512k=…`（变量名带**小写**档位后缀；脚本会同步按覆盖后的 N 校验本次 run）
- 512K 场景默认预热预算 200 万会裁剪到 **4 条**（4 组公共前缀各一遍），在意缓存命中率列 / 首条延迟时可临时 `export WARMUP_TOKEN_BUDGET=8000000` 调大到 8 条（3.1 同款）
- 漏加 `--report` 不需要重跑：脚本结束时会打印已填好三个目录名的 HTML/XLSX 汇总命令；汇总机制见 1.10

### 1.9 其他跑法（通用参考）

以下均为框架通用能力，**非本次词元工厂方案**（正式三场景见 1.8），补跑 / 扩展测试时按需取用。

**单档压测**（任意档位 × 任意请求数 / 并发）：

```bash
# 档位: 1k | 9k | 16k | 32k | 64k | 128k | 200k（512k/1m 需单独指定）
# 默认 500 请求 / 并发 10
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 16k

# 指定请求数与并发
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 16k 500 32
```

**全档位 × 并发梯度（bench-all）**：

```bash
# 环境变量直接前缀在命令上（只对本次生效）
TPM_BUDGET=4000000 BUCKETS="1k 9k 16k" CONCURRENCY_LADDER="1 8 32" \
  uv run --python .venv-perf bash thvv/quickstart.sh perf bench-all
```

可用环境变量：`TPM_BUDGET`（TPM 预算，0=不限）、`BUCKETS`（档位，默认 `"1k 9k 16k 32k 64k 128k 200k 512k"`；`1m` 不在默认里、数据集保留，需要时 `BUCKETS="... 1m"` 显式加）、`CONCURRENCY_LADDER`（并发梯度，默认 `"1 8 32 64 128"`）、`BUCKET_COOLDOWN`（档间冷却秒，默认 120）、`N_<档位>`（如 `N_1k=20` 覆盖特定档请求数）、`SUCCESS_RATE_MIN`（成功率早停阈值，依赖 `bc`，见 1.1）。

**三个变量全不指定时（默认）= 全 8 档全量矩阵，不要当冒烟用**：
- 档位：8 档 `1k 9k 16k 32k 64k 128k 200k 512k`；TPM_BUDGET=0 → 不裁剪任何并发
- 并发梯度默认 `1 8 32 64 128`，但会按各档位的并发上限裁剪（`run.sh` 的 `bucket_max_parallel`）：1k~32k 全保留 5 点；64k 截到 `1/8/32/64`；128k 截到 `1/8/32`；200k 截到 `1/8` 并自动补一个 16 的专属测点；512k 截到 `1/8`
- 每个并发点的请求数按并发自适应（`N_<档位>` 未设时）：并发 1→20 条、8→60、16→80、32→120、64→200、128→400
- 合计 **30 个测量点、约 4000 条请求**，外加档间冷却 120s×7 和各档预热，整场耗时数小时起（取决于服务端吞吐）——只有需要全档位完整报告时才这么跑；试跑请像上面示例那样缩小 `BUCKETS` / `CONCURRENCY_LADDER`
- 被测网关有真实 TPM 限额而未设 TPM_BUDGET 时，高并发点可能撞 429（perf 记录失败后继续，不中断整场）
- 注意 `TPM_BUDGET` 的口径（run.sh:567 注释）：按「单条 token × 并发」折算**并发上限**，等价于假设每条请求耗时 60 秒——单条实际更快时真实 TPM 会高于预算值，它是并发裁剪器**不是硬限流**；需要严格限流用 evalscope 原生 `--rate`

### 1.10 生成报告与结果位置

`bench` / `bench-all` **正常跑完会自动生成报告**（路径结束时打印），一般无需手动；中途中断才需要补：

```bash
# 裸跑 = 汇总 results/ 下全部历史 run（全量视图，输出 results/性能测试报告.html）
uv run --python .venv-perf bash thvv/quickstart.sh perf report
# 只补某一次 bench-all 的报告（--run-dir 相对 thvv/perf 解析——quickstart 会先 cd 到 thvv/perf 再执行；report 子命令只生成 HTML）
uv run --python .venv-perf bash thvv/quickstart.sh perf report --run-dir results/_group_<时间戳>
```

结果都在 `thvv/perf/results/`：
- 单档：`perf-<档位>-<时间戳>/`（`run.log`、`benchmark_data.db` + 报告；生成时 `--filter` 限定该次 run）
- bench-all：`_group_<时间戳>/`，内含 `性能测试报告.html` + `.xlsx` + `缓存命中率.csv` + `group.log`
- 1.8 一键三场景：`_group_perf_test_<时间戳>/`，内含 `性能测试报告.html` + `性能测试报告.xlsx`，由根目录 `perf_test.sh --report` 自动汇总本次 32K/128K/512K 三个 run，不包含历史 perf 目录；报告保留原始完整性能表，并新增词元工厂指标表（TTFT(ms)、TPOT(ms)、Input TPS、Output TPS、Total TPS、RPM + 成功数/请求数红绿标识），不含 SLA 判定

**重复跑互不覆盖、也不串数据**——连续两次 bench-all 会得到**两套报告，各自只含当次结果**：
- 每次的报告写进自己的时间戳组目录 `_group_<时间戳>`，两套并存
- HTML（`gen_perf_dashboard.py`）走组目录内当次 run 的软链（`--run-dir`，followlinks），天然扫不到历史 run
- Excel（`gen_report_from_db.py`）虽扫全 `results/`，但 `--filter` 只传本次跑出的 run 目录名（run.sh:754-777 注释明言"只统计本次跑出的 run，否则历史构建会被一起算进交付表格"），按目录名子串过滤（gen_report_from_db.py:581-582）
- 缓存命中率重算（`patch_cache_metrics.py`）用同一套 filter，同样只算本次

### 1.11 报告指标说明（词元工厂评定指标）

HTML 报告共四章：一、总体结论（卡片）；二、并发梯度对比（每档位一张表、一行一个并发档）；三、失败分析（原因聚合）；四、失败请求明细（逐条）。表内指标全部从该并发组 `benchmark_data.db` 的**成功请求**逐条聚合（失败请求只进三/四章），口径与 xlsx「性能指标」sheet 完全一致（`gen_perf_dashboard.py:115` / `gen_report_from_db.py:202`）：

| 指标 | 列 | 口径 |
|---|---|---|
| 请求 | 并发 / 总请求 / 成功 / 失败 / 成功率 | 该并发档请求计数；成功率 = 成功 ÷ 总请求 |
| TTFT(s) | Avg / Min / Max / P50 / P90 / P95 / P99 | **首 token 时延**：请求发出 → 收到第一个流式 chunk（db 列 `first_chunk_latency`），含排队与 prefill |
| TTLT(s) | Avg / P50 / P90 / P95 / P99 | **总时延**：请求发出 → 最后一个 chunk（db 列 `latency`） |
| Rate(t/s) | Avg / P5 / P50 / P90 / P95 / P99 | 单请求 decode 速率 = completion_tokens ÷ (TTLT − TTFT)；只计 completion ≥ 5 且生成段 ≥ 0.1s 的请求——剔除排队/prefill，纯看生成快慢 |
| ITL(s) | Avg / P50 / P90 / P95 / P99 | **token 间隔**：相邻流式 chunk 的时间差（db 列 `inter_token_latencies`），全部请求的 chunk 拉平后取分位；与 TPOT 是两个口径（见 1.12） |
| Tokens | Avg Prompt / Avg Completion / Total Tokens | 成功请求输入/输出 token 均值与（输入+输出）总和 |
| KV 缓存 | Avg Cached Tokens / Avg Cache Hit Ratio | 命中率 = 命中 tokens ÷ 输入 tokens；`patch_cache_metrics.py` 按 usage 明细重算写回（无明细沿用原生值）；不参与 SLA 标红 |
| 总耗时 | Avg Total Time(ms) | = Avg TTLT × 1000（同一指标的毫秒版） |
| 吞吐 | Output TPM / Output TPS / Input TPM / TPM | **墙钟口径**（分母用真实经过时间，即"挂钟"走过的时间）：窗口 = max(completed_time) − min(start_time)，从全组第一条请求发出到最后一条完成；并发下各请求时间互相重叠，不能把单请求耗时相加作分母，否则吞吐被低估。Output TPS = 输出 token 总和 ÷ 窗口秒数，各 TPM = 对应 TPS × 60（墙钟分钟数 = 窗口秒数 ÷ 60），TPM = Input + Output——是整组并发的服务端总吞吐，不是单请求速率 |

- 分位数统一为线性插值；P5 只取在 Rate 上（看长尾慢请求），TTFT/TTLT/ITL 无 P5
- 标红 = SLA 判定（阈值单一事实源 `sla_eval.py`）：成功率须 100%；准入模型命中时分桶判 TPS P50/P5 与 TTFT P50/P95（准入线 = 基准 × 60%），不达标行标红、未达标单元格加粗
- 词元工厂指定的 TTFT / TPOT / TPS / 服务可用率 / RPM 五项指标，其取值、单位换算和判定边界统一见 1.12

### 1.12 词元工厂五项评定指标：计算与判定

> 本节统一词元工厂关注的五项指标。HTML/XLSX 中 TTFT、TPOT 主要以**秒**展示，交付毫秒值时统一 `×1000`；原生 `benchmark_summary.json` 已直接给出部分毫秒字段。除服务可用率外，其余四项均可由现有 perf 产物直接取得或等价换算。

**1. 首词元时延（TTFT，ms）**

```text
TTFT(ms) = first_chunk_latency(s) × 1000
```

- **直接来源**：HTML/XLSX 的 Avg/Min/Max/P50/P90/P95/P99 `TTFT(s)`；原生 summary 的 `Avg TTFT (ms)`。
- **含义**：请求发出到收到第一个流式 chunk，包含客户端排队、网络、服务端排队与 prefill，不只是模型计算时间。
- **判定**：越小越好；不能只看 Avg，至少同时看 P50 / P95（必要时 P99）。比较不同并发档时，应保持输入长度、缓存命中和输出要求口径一致；峰值章节只把它作为排队/饱和观察项，不设 SLA 门槛。

**2. 单输出词元平均时延（TPOT，ms）**

```text
TPOT(ms) = time_per_output_token(s) × 1000
```

- **直接来源**：XLSX「性能指标」的 Avg/P50/P90/P95/P99 `TPOT(s)`（db 列 `time_per_output_token`，`gen_report_from_db.py:243-301`）；原生 summary 的 `Avg TPOT (ms)`。原生通用 HTML 表没有 TPOT 列，**1.8 一键汇总的 HTML/XLSX 已直接展示 TPOT(ms)**。
- **单请求 decode 口径可理解为**：`(TTLT − TTFT) ÷ (输出 token 数 − 1)`；只有 HTML 时可近似估算 `TPOT ≈ 1 ÷ Rate(t/s)`（实测偏差约 3%），正式交付优先取 XLSX 或原生值。
- **判定**：越小越好，反映生成阶段单 token 平均耗时；同时看 Avg 与分位数，不与 TTFT 混算。
- **ITL ≠ TPOT**：ITL 是相邻 **chunk** 的间隔，流式响应一个 chunk 常带多个 token（样例报告 1k 并发 1：ITL 0.022s ≈ 3.6 × TPOT 0.0061s，约 3~4 token/chunk），所以 ITL 系统性大于 TPOT，两者勿混用。

**3. 每秒词元数（TPS）**

TPS 必须先声明口径，当前产物中有三种相关指标：

```text
Output TPS = 成功请求输出 token 总和 ÷ 墙钟秒数       # 服务端总输出吞吐，推荐用于服务吞吐结论
Total TPS  = TPM ÷ 60                                # 输入 + 输出总吞吐
Rate(t/s)  = 单请求 completion_tokens ÷ (TTLT − TTFT) # 单请求 decode 速率
```

- **直接来源**：HTML/XLSX 的 `Output TPS`、Avg/P5/P50/P90/P95/P99 `Rate(t/s)`；原生 summary 的 `Output Throughput (tok/s)`、`Total Throughput (tok/s)`。
- **判定**：`Output TPS` 用于整组并发的服务端输出能力，`Rate(t/s)` 用于单流生成快慢，二者不能混写为同一个“TPS”。比较 TPS 时应保持输入/输出长度、并发和缓存口径一致；过载失败档的高 TPS 不作为有效能力结论。

**4. 服务可用率（SLA）**

现有报告中的两个概念不能混用：

- **测试窗口请求成功率**（现有产物直接覆盖）：

  ```text
  请求成功率(%) = 成功请求数 ÷ 总请求数 × 100%
  ```

  它只代表本次压测窗口内的请求成功比例，可能受 429 配额、客户端超时、请求配置、内容审核等影响，应写成“测试窗口请求成功率”，不能直接写成长期“服务可用率”。

- **SLA 达标/不达标判定**：普通 perf 报告的标红与 SLA 列表示性能准入判定（成功率 + TTFT/TPS 基准），**不是服务可用率百分比**；1.8 一键汇总与第 3 章峰值测试均不包含该判定。

若词元工厂要求严格的服务可用率，需要另做持续探活，并约定统计窗口、探活频率、超时阈值、429/5xx 归类和计划停机口径：

```text
服务可用率(%) =（探活统计总时长 − 不可用时长）÷ 探活统计总时长 × 100%
```

固定间隔探活时也可用“成功探活次数 ÷ 总探活次数”近似，但**不能由一次 perf 压测直接推出 99.9% / 99.99% 这类服务可用率结论**。

**5. 每分钟请求数（RPM，requests/minute）**

原生通用 HTML/XLSX 表中没有 RPM 列（吞吐只统计到 token 维度的 TPM/TPS），**1.8 一键汇总的 HTML/XLSX 已直接展示 RPM**；其他报告可用以下途径换算：

1. 表内两列**等价换算**（与 TPM 同一墙钟口径）：

   ```text
   RPM = Output TPM ÷ Avg Completion Tokens = 成功请求数 ÷ 墙钟分钟数
   ```

   推导：Output TPM = 输出 token 总和 ÷ 墙钟分钟数 =（平均每请求输出 tokens）× RPM。例：样例报告 1k 档并发 8 行，64030.86 ÷ 2993.2 ≈ 21.4 请求/分。
2. 原生 summary 直接换算：`RPM = Req Throughput (req/s) × 60`；第 3 章的峰值汇总 HTML 已按此等价口径直接展示 RPM。
3. 框架内置 **QPM 趋势图**（RPM 的滑动窗口版）：`gen_report_from_db.py` 内置 QPM（每分钟完成请求数，`request_success_total` 的 rate 口径），按 60s 滑动窗口、50% 重叠画趋势；bench / bench-all 自动报告带了 `--no-tpm-html` 把它关掉了，手动补一次即得——xlsx 同目录伴随生成 `<xlsx名>_TPM.html`，含 Total/Input/Output TPM 与 QPM 四张趋势图：

   ```bash
   uv run --python .venv-perf python3 thvv/perf/scripts/gen_report_from_db.py \
     --results-dir thvv/perf/results --filter <run目录名...> \
     --client "国内广州" --out thvv/perf/results/性能测试报告_趋势版.xlsx
   ```

   （要 SLA 判定口径与自动报告完全一致的话，先 `set -a; source thvv/perf/configs/.env; set +a` 再跑，让 ADMISSION_MODEL/ADMISSION_RATIO 生效）
4. **判定**：RPM 越高代表单位时间完成请求越多，但必须与成功率、TTFT 和输出长度一起判断；失败请求不计入有效 RPM，不能用过载下的高 RPM 宣称服务容量提升。

### 1.13 perf 常见问题

**Q：429 限流**
perf 会记录失败请求后继续；并发过大导致限流时，把 bench 第三个参数（并发）调小，或 bench-all 用 `TPM_BUDGET` 控预算。

**Q：bench-all 提示 bc 相关 / 早停不生效**
按 1.1 补装 bc；只跑单档 bench 不受影响。

**Q：想推倒重来**
`rm -rf .venv-perf` 后重跑 1.2；压测数据集（1.4）与结果目录不受影响，不用重新拉取。

### 1.14 清理（如果需要多次执行该评测，请不要执行该步骤）

```bash
rm -rf .venv-perf
```

数据集、结果、`configs/.env` 全部保留；下次压测只需重跑 1.2 → 1.3。

---

## 2. 效果评测（eval）— 完整步骤

### 2.1 本章专属环境要求

| 项 | 要求 | 自检命令 |
|---|---|---|
| Docker Engine | 仅 `live_code_bench` / `swe_bench_*` 需要；不跑这几个可跳过 | `docker version` |
| 网络 | 数据集默认 ModelScope（国内直连）；tau2 预装需 GitHub；图像/视频系部分走 HF，超时先 `export HF_ENDPOINT=https://hf-mirror.com` | — |

### 2.2 创建 eval 虚拟环境

```bash
cd $THVV_ROOT     # 或直接 cd 到仓库根目录
uv venv --seed -p 3.10 .venv-eval
uv pip install --python .venv-eval -r thvv/eval/requirements.txt
```

### 2.3 验证 venv

```bash
# python3 必须解析到 venv 内（输出第一位应是 .venv-eval/bin/python3）
uv run --python .venv-eval bash -c 'command -v python3; python3 --version'
# venv 内 pip 可用（脚本兜底安装依赖它）
uv run --python .venv-eval python -m pip --version
# evalscope 版本：eval 钉死 1.9.0，必须是 1.9.0
uv run --python .venv-eval evalscope --version
```

### 2.4 可选预装（按需，本次词元工厂评测可直接跳过该步）

```bash
# 跑 tau2_bench / all 前必装（包名是 tau2 而非 tau2-bench，需 GitHub 网络）
# 注意：requirements.txt 只含 tau2 的运行依赖、本体那行是注释；run_eval.py 预检的自动安装
# 兜底同样只执行 pip install -r requirements.txt，装不上 tau2 本体 —— 不预装会在预检阶段直接退出
uv pip install --python .venv-eval 'tau2 @ git+https://github.com/sierra-research/tau2-bench@v0.2.0'
# 跑 live_code_bench / swe_bench_* 前（另需 Docker Engine；不装则这两个数据集运行期失败跳过、不影响其余数据集）
uv pip install --python .venv-eval swebench==4.1.0 ms_enclave
```

### 2.5 数据集获取（本次词元工厂评测可直接跳过该步）

> **不跑 msr_vtt → 本节无需执行任何拉取命令**。其余所有数据集都不在仓库里、也不需要提前拉取，评测过程中会自动下载。

- **17 个数据集（arxivmath、gpqa、hle、mmlu_pro 等）**：评测首跑时由 evalscope 从 ModelScope（国内直连）或 HF 自动下载到 `thvv/eval/datasets/`，之后走本地缓存；离线环境可提前把数据放到 `thvv/eval/datasets/repos/<仓库名>/` 并建 `.mirror_complete` 标记文件，直读本地不重下
- **唯一例外 msr_vtt**：视频在仓库 Git LFS 里（1040 个共 ~210MB：`test_1k/` 1000 个 + `smoke/` 40 个）。**只有要跑 msr_vtt 才执行下面的命令，不跑则跳过**：

```bash
git lfs install
git lfs pull --include="thvv/eval/datasets/msr_vtt/**"
```

跑 msr_vtt 必须用本地视频参数（默认源走 YouTube，国内不可达）：

```bash
uv run --python .venv-eval bash thvv/quickstart.sh eval bench msr_vtt \
  --dataset_hub huggingface \
  --msr_vtt_video_dir "$PWD/thvv/eval/datasets/msr_vtt/test_1k"
```

> 视频目录用**绝对路径**（`$PWD` = 仓库根，文档约定在根目录执行）：quickstart 执行时会先 `cd` 到 `thvv/eval`，相对路径按进程 cwd 解析，写成 `eval/datasets/...` 会错误解析到 `thvv/eval/eval/...`。

注意：`--datasets all` 包含 msr_vtt 且 CLI 无排除参数——不加上面的参数时 msr_vtt 会走默认源重试 3 次后失败并**继续跑其余数据集**（不中断），详见 2.11。

### 2.6 配置 `thvv/configs/.env`

```bash
cp thvv/configs/env.example thvv/configs/.env
vi thvv/configs/.env
```

eval 用到的变量：

| 变量 | 必填 | 说明 |
|---|---|---|
| `API_URL` | 必填 | **完整请求路径**（含 `/v1/chat/completions` 或 `/v1/messages`），脚本会自动剥掉后缀取 base_url |
| `API_KEY` | 必填 | 密钥 |
| `MODEL_NAME` | 必填 | 被测模型名 |
| `PROTOCOL` | 必填 | `openai` 或 `anthropic` |
| `PROVIDER` | 可选 | 供应商名，用于 eval 结果目录命名；未设置时目录前缀为 `unknown` |
| `JUDGE_API_KEY` | hle / simple_qa / `all` | LLM Judge 密钥（Judge 模型默认 `deepseek-v4-pro` @ api.deepseek.com，国内直连；`--datasets all` 预检强制要求，缺则一个数据集都不跑） |

### 2.7 环境自检 + 列出数据集

```bash
uv run --python .venv-eval bash thvv/quickstart.sh check
uv run --python .venv-eval bash thvv/quickstart.sh eval list
```

### 2.8 冒烟测试（新环境必做，约 5 分钟）

> **目的**：用最小请求量把「读配置 → 启动 → 调 API → 落库 → 出结果」整条链路走一遍。以 `mmlu_pro`（MMLU-Pro 多学科多选题，无 Judge / Docker 依赖）为例；首次运行会自动下载数据集（需联网，之后走本地缓存）。

```bash
uv run --python .venv-eval bash thvv/quickstart.sh eval bench mmlu_pro --limit 10
```

**看到以下内容即通过**：
- 终端打印逐数据集进度，最后输出分数汇总
- 结果目录 `thvv/eval/results/<PROVIDER>-<模型名>-<时间戳>/mmlu_pro/`（`.env` 未设 PROVIDER 时前缀为 `unknown`）下生成：`eval_summary.json`、`per_sample_details.csv`、`usage_ledger.jsonl`、`*_report_v2.html`
- 全程无 `No module named pip` / evalscope 版本错误

### 2.9 进阶冒烟（按需，验证特殊能力，本次词元工厂评测可忽略该步）

主链路通过后，如需验证特殊能力再逐个加测（均 `--limit 10`）：`hallusion_bench`（图像）→ `mvbench`（视频）→ `tau2_bench --limit 1`（Agent 多轮）→ `simple_qa --judge_api_key <key>`（Judge）→ `live_code_bench`（Docker）。最后才碰 Docker 系。

前置：`tau2_bench` 需先按 2.4 预装 tau2；`live_code_bench` 需 Docker + 2.4 预装 swebench / ms_enclave；图像/视频系首跑联网下载数据，遇 huggingface.co 超时先 `export HF_ENDPOINT=https://hf-mirror.com`。

### 2.10 正式评测 （适用于词元工厂的测评）

> **测试背景**：根据词元工厂评测方案，本次 eval 测试计划评测 **mmlu_pro、gpqa_diamond、longbench_v2** 三个数据集，分别覆盖学科知识与推理（12 学科大题量 MCQ）、研究生级科学问答、长上下文理解三类能力。三个数据集均为纯文本，无需 Judge、无需 Docker，首次运行自动下载数据（需联网）。**全部数据集均只跑一轮测试**：命令统一加 `--repeats 1`——mmlu_pro / longbench_v2 框架默认即 1 轮，gpqa_diamond 框架默认 3 轮，必须显式覆盖。
>
> 消耗与耗时（batch 均为框架默认 40/25/10、温度 1.0）：合计约 **1.39 亿** token（输入 ~7,840 万 / 输出 ~6,030 万）、串行约 **4h**——mmlu_pro 6,851 万 / 2.9h（12,032/12,032 题）、longbench_v2 6,689 万 / 0.85h（472/503 题、跳过 31）、gpqa_diamond 329 万 / 0.3h（198/198 题）

> **特别说明（GLM-5.3 采样温度）**：针对 GLM-5.3 的评测，采样温度参考官方统一定为 **1.0**。eval 命令原生支持温度参数——`--temperature`（取值 0.0~2.0，透传给 run_eval.py，对主模型与 tau2 用户模拟器统一生效），**因此直接在测试命令里显式加上 `--temperature 1.0`**（下方命令已带）。两点补充：`thvv/configs/.env` 只承载 MODEL_NAME / PROVIDER / API_URL / API_KEY 等连接信息，**没有 TEMPERATURE 配置项**，温度不走 .env；框架注册表的默认温度本就是 1.0（run_eval.py:78），显式指定是为了命令自解释、排除歧义。

**一条命令跑完三个数据集（本次正式评测，推荐）**：

```bash
uv run --python .venv-eval bash thvv/quickstart.sh eval bench mmlu_pro,gpqa_diamond,longbench_v2 --repeats 1 --temperature 1.0
```

**单独（重）跑单个数据集（补跑 / 复测用）**：

```bash
uv run --python .venv-eval bash thvv/quickstart.sh eval bench mmlu_pro --repeats 1 --temperature 1.0
uv run --python .venv-eval bash thvv/quickstart.sh eval bench gpqa_diamond --repeats 1 --temperature 1.0
uv run --python .venv-eval bash thvv/quickstart.sh eval bench longbench_v2 --repeats 1 --temperature 1.0
```

**看到以下内容即通过**：
- 终端逐数据集打印进度，最后输出三个数据集的分数汇总（mmlu_pro 12 学科各自的 accuracy；gpqa_diamond 四选一准确率；longbench_v2 选择题准确率）
- 结果目录 `thvv/eval/results/<PROVIDER>-<模型名>-<时间戳>/` 下生成三个数据集子目录，各含 `eval_summary.json`、`per_sample_details.csv`、`usage_ledger.jsonl`、`*_report_v2.html`，根目录另有 `all_eval_summary.json` 三合一汇总

### 2.11 其他跑法（通用参考）

以下均为框架通用能力，**非本次词元工厂方案**（正式三数据集见 2.10），按需取用：

```bash
# 单数据集 / 多数据集（逗号分隔），不传 --repeats 则用各数据集默认轮数
uv run --python .venv-eval bash thvv/quickstart.sh eval bench mmlu_pro
uv run --python .venv-eval bash thvv/quickstart.sh eval bench arxivmath,gpqa_diamond,mmlu_pro

# 全量：all = 15 个（自动排除 aime25 / aime26 / swe_bench_pro）
# 预检两道硬门槛（缺一即整场不跑、直接退出）：
#   ① Judge：--judge_api_key 或 .env 的 JUDGE_API_KEY（all 强制要求）
#   ② tau2：必须先按 2.4 预装（预检的自动安装兜底只装依赖、装不上本体）
# 两关都过后，Docker 未就绪时 live_code_bench / swe_bench_verified_mini_agentic 与 msr_vtt
# （默认走 YouTube 视频源）会各自重试 3 次后标记失败并继续，其余 12 个正常完成。
# 要 15 个全绿还需：Docker daemon + swebench + ms_enclave，并单独补跑 msr_vtt：
#   --dataset_hub huggingface --msr_vtt_video_dir "$PWD/thvv/eval/datasets/msr_vtt/test_1k"
uv run --python .venv-eval bash thvv/quickstart.sh eval bench all
```

### 2.12 需要 Judge 的数据集（hle / simple_qa，本次词元工厂评测可忽略该步）

```bash
uv run --python .venv-eval bash thvv/quickstart.sh eval bench simple_qa --judge_api_key sk-xxxx
# Judge 模型默认 deepseek-v4-pro；也可在 .env 里配 JUDGE_API_KEY 一劳永逸
```

### 2.13 常用可选参数（直接追加在命令尾部，透传给 run_eval.py）

| 参数 | 说明 |
|---|---|
| `--limit N` | 每数据集最多跑 N 条 |
| `--eval_batch_size N` | 并发数（覆盖各数据集默认并发，被 429 限流时调小） |
| `--repeats K` | 每题重复轮数 / pass@k。**不指定时按数据集默认**（run_eval.py 注册表）：aime25/aime26=16、gpqa_diamond=3、tau2_bench=5、其余=1；**指定后全局覆盖**，多数据集跑时对所有数据集统一生效，请求量按 K 倍放大 |
| `--use_cache <路径>` | 断点续跑（429 中断后用它接着跑，已完成的样本不重跑） |
| `--subset_list a,b` | 多模态数据集跑多个子集（默认只跑 1 个冒烟子集） |
| `--dataset_dir <路径>` | 数据集缓存目录（默认 `thvv/eval/datasets`） |
| `--output_dir <路径>` | 自定义结果目录 |

### 2.14 结果位置与产物

默认结果目录：`thvv/eval/results/<PROVIDER>-<模型名>-<时间戳>/<数据集>/`，包含：

- `eval_summary.json` — 该数据集总分
- `per_sample_details.csv` — 每题明细（含 token 用量）
- `usage_ledger.jsonl` — 每次请求的原始 usage（token / 缓存统计）
- `reviews/` `predictions/` — 原始回复与判分
- `*_report_v2.html` — 单数据集可视化报告

分数可对照 `thvv/eval/效果验收标准.xlsx` 里的基线（±2-4% 浮动）。

### 2.15 eval 常见问题

**Q：跑 hle / simple_qa 报 Judge 未配置（或 `all` 在预检直接退出）**
这两个数据集必须提供 `--judge_api_key`（或在 `.env` 配 `JUDGE_API_KEY`），`all` 同样强制。Judge 默认模型 `deepseek-v4-pro`，走 api.deepseek.com，国内直连。

**Q：tau2_bench 报 tau2 未安装**
requirements.txt 里 tau2 本体那行是注释、预检的兜底安装只执行 `pip install -r requirements.txt`（装不上 tau2 本体），必须按 2.4 用 git+ 预装（需 GitHub 网络）；注意 uv 语法里包名必须写 `tau2`（写 `tau2-bench` 会报 "Package metadata name does not match"）。

**Q：live_code_bench / swe_bench 报 Docker 相关错误**
需 Docker Engine 且 daemon 已启动；先按 2.4 预装 `swebench==4.1.0 ms_enclave`。`swe_bench_pro` 还需 `--sandbox` 参数（JSON 格式沙箱配置），且 `all` 不包含它，须显式指定。

**Q：429 限流中断**
框架会自动等待重试（等 60s 续跑）。彻底中断后用 `--use_cache <结果目录>` 续跑；平时可 `--eval_batch_size` 调小并发。

**Q：longbench_v2 为什么只有 472/503 题？**
31 题原始 prompt 超过端点 context 上限（本次端点为 1M=1,048,576，这批题 prompt 在 1.06M~4.15M 之间），请求直接 400、被按题静默跳过——`--ignore_errors` 框架默认开，超限题跳过、不中断其余题目，分数按实际跑到的 472 题计。换 context 更小的端点会跳得更多，属正常现象而非故障；实测消耗口径见 2.10。

**Q：数据集要重新下载吗？**
不用。数据缓存在 `thvv/eval/datasets`（框架自己的 `--dataset_dir`）和用户目录（ModelScope/HF 缓存），与 venv 无关；重建 venv 后直接跑。另有完全离线机制见 2.5。

**Q：想推倒重来**
`rm -rf .venv-eval` 后重跑 2.2；数据集缓存与结果目录不受影响。

### 2.16 清理 （如需多次执行评测，请不要执行该步）

```bash
rm -rf .venv-eval
```

数据集、结果、`configs/.env` 全部保留；下次评测只需重跑 2.2 → 2.3。

---

## 3. 模型服务峰值测试（512k 档，可选）

> **目的**：只压 **512k 档**、逐档爬升并发，测出被测服务能承载的**最大负载（有效并发）**与**峰值吞吐（TPM/RPM）**，判定方式见 3.4 / 3.5。
> **前置**：第 1 章 1.2 → 1.6 已完成（venv、LFS 数据集已含 512k jsonl、`.env`、环境自检）；本章复用第 1 章环境，不新建 venv。
> **为什么不用 bench-all**：它对 512k 有硬性并发上限 8（`run.sh:378` 按实测能力约定；显式 `CONCURRENCY_LADDER` 也会被 :625-627 裁掉）。单档 `bench 512k <N> <P>` 直传 `--parallel`（`run.sh:469`）不做裁剪，所以峰值测试用**单档逐档爬升**。
> **判定口径**：本章只测容量上限（成功率 + TPM 走势），**不设 SLA / 性能指标门槛**。峰值能力全部由仓库根目录的 `peak_512k.sh`、`peak_gen_perf_dashboard.py`、`peak_gen_report_from_db.py` 实现，**不修改原生 `thvv/perf` 源码**；每档原生命令完成后会用根目录扩展重生成无 SLA 单档报告，`--report` 汇总报告也不含 SLA / 准入基准。

### 3.1 测试前确认

1. **网关 TPM 配额**：512k 单条 prompt ≈ 52 万 token，高并发下单分钟 token 量级即可上千万——若被测网关有硬 TPM 配额，TPM 会被 429 压在配额值上，测出的是"配额"不是"能力"。先确认配额远高于预期峰值，或临时提额。
2. **预热预算**：`WARMUP_TOKEN_BUDGET` 默认 200 万，512k 会被裁到 4 条（4 组公共前缀各一遍、无第二轮复核）。实测 glm-5.3 服务端缓存写入有滞后（前两次请求 `cached_tokens=0`、第 3 次才命中），只预热一轮会让首个并发档的 TTFT / KV 命中率失真，因此峰值测试统一调大到 800 万。注意该预算只做**裁剪上限**（`run.sh:218-234`）：实际条数封顶在 `WARMUP_NUM`（默认 8），即 800 万下 512k 预热 = **8 条 = 4 组前缀 × 2 轮**（第二轮在"本该命中"状态下复核缓存写入滞后）。**标准峰值测试无需手动设置 `WARMUP_NUM`**——框架默认 8（`run.sh:180`）即目标值，3.2 的命令只需 `export WARMUP_TOKEN_BUDGET=8000000` 解除默认 200 万的裁剪即可；只有想预热 4 轮（16 条）才需同时 `export WARMUP_NUM=16`。预热请求带 `--warmup-num` 标记、**不进任何统计**，只负责把共享前缀的 KV 缓存建热，不影响测量阶段的负载供给与峰值判定。
3. **N / P 必须显式传**：单档 bench 默认 N=500、P=10（`run.sh:439-440`），不能裸跑。N 按框架并发档口径取（与 bench-all 的 `parallel_number` 默认一致，保证高并发下 ≥ 3 波请求，墙钟 TPM 才稳定）：

| P（并发） | N（请求数） | 单档输入 token |
|---|---|---|
| 8 | 60 | ≈3100 万 |
| 16 | 80 | ≈4200 万 |
| 32 | 120 | ≈6200 万 |
| 64 | 200 | ≈1 亿 |
| 96 | 288 | ≈1.5 亿 |
| 128 | 400 | ≈2 亿 |
| 400 | 1200 | ≈6.2 亿 |

（输出 token 每档仅数万~数十万，可忽略；P=128 单档约 2 亿输入 token，一般爬到 32/64 确认平台即可停。**P=400 是高位扩展档，只有前面各档全部成功且 TPM 仍未饱和时才继续；当前全梯度约 12.1 亿输入 token，执行前务必确认网关配额、客户端资源与预算**）

### 3.2 逐档爬升

**方式一：一键脚本（推荐）**——仓库根目录的 `peak_512k.sh` 把整条流程自动化（预热预算、逐档爬升、档间冷却、每档成功率检查、到顶即停、结论输出），内部执行的命令与方式二完全一致，全程走 uv 虚拟环境。

**词元工厂评测唯一推荐命令**（直接复制执行，无需添加其他参数）：

```bash
bash peak_512k.sh --report
```

该命令从并发 8 起爬全梯度，成功率 <100% 自动到顶即停，并在结束后自动生成峰值汇总报告。

**其他可选用法**（非词元工厂标准推荐流程，仅断点续爬或调整参数时按需使用）：

```bash
# 断点续爬：跳过并发 <16 的档，只汇总本次新增 run
bash peak_512k.sh --report --start 16

# 自定义档间冷却为 60 秒（默认 120）
bash peak_512k.sh --report --sleep 60

# 只爬升、不自动汇总（漏加 --report 时可按 3.3 用已有 run 补汇总，无需重跑）
bash peak_512k.sh
```

- 每档跑完脚本自动取最新 `benchmark_summary.json` 检查成功率：100% → 冷却后爬下一档；< 100% → 到顶即停，并按 3.4 口径打印"最大有效并发"结论
- **`--report` 是推荐参数**：爬完后把本次各档合并为一个专用 HTML，顶部直接给出峰值 TPM / Input / Output / RPM / 最大有效并发，并用逐档表展示 TPM 环比；未出现平台或过载时只写“峰值下限”，不会误报已测得峰值
- **单档报告去 SLA 的实现方式**：原生 `thvv/quickstart.sh perf bench` 仍按原逻辑先出报告，随后根目录 `peak_gen_perf_dashboard.py` / `peak_gen_report_from_db.py` 重生成同名 HTML/XLSX，最终文件不含 SLA；原生源码不需要修改
- **升级时只需同步 3 个根目录峰值文件**：`peak_512k.sh`、`peak_gen_perf_dashboard.py`、`peak_gen_report_from_db.py`。脚本启动时会预检这些文件及参数支持，缺失或版本不一致会在压测前退出；若旧版本已在汇总阶段报 `unrecognized arguments: --no-sla`，同步这 3 个文件后按 3.3 补汇总即可，**已完成 run 无需重测**
- **Ctrl+C 止损**随时可用：已完成各档报告保留；被中断档的半截目录在 `--report` 汇总时自动排除（仍建议手动删除，见 3.3）
- 3.5 的"峰值候选档 N×2 复测"、"平台或边界附近加密一档并发"这类单档补测，用方式二手动跑

**方式二：手动逐档**（与脚本等价；单独跑某一档 / 补测时用）：

```bash
export WARMUP_TOKEN_BUDGET=8000000    # 调大预热预算（当前 shell 生效）

uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 60 8    # 并发 8 起爬
sleep 120
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 80 16
sleep 120
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 120 32
sleep 120
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 200 64
sleep 120
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 288 96   # 并发 96，N=288
sleep 120
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 400 128   # 并发 128，N=400
sleep 120
uv run --python .venv-perf bash thvv/quickstart.sh perf bench 512k 1200 400  # 并发 400，N=1200
# 成功率跌破 100% 即到顶，停止后续档位
```

手动方式每档跑完检查成功率（自动取**最新一档**的 summary）：

```bash
python3 -c "
import json, glob
s = sorted(glob.glob('thvv/perf/results/perf-512k-*/**/benchmark_summary.json', recursive=True))[-1]
d = json.load(open(s))
print('最新档:', s)
print('成功率: %s / %s' % (d['Success Requests'], d['Total Requests']))"
```

- 成功率 **100%** → 继续爬下一档；**< 100%**（出现 429 / 超时 / 5xx）→ 已过载，到顶即停，不必跑满整条梯度
- 某档开始刷 429/超时也可直接 **Ctrl+C 止损**：已完成的档各自已出报告不受影响；被中断的档**不会出报告**，但留有半截 db，汇总前记得删掉该档目录（见 3.3）

### 3.3 汇总报告

> **推荐**：`bash peak_512k.sh --report` 自动完成本节两条汇总（只收本次新增 run、半截档自动排除）。**漏加 `--report` 不需要重跑**，用以下手动命令即可根据已有 run 补出同样的汇总。

**xlsx 汇总**（`--filter` 按 run 目录名子串匹配，可传多个、任一命中即保留；把 `<日期YYYYMMDD>` 换成实际测试日，跨天就多传几个）：

```bash
uv run --python .venv-perf python3 peak_gen_report_from_db.py \
  --results-dir thvv/perf/results --filter perf-512k-<日期YYYYMMDD> \
  --no-sla --no-tpm-html \
  --out thvv/perf/results/性能测试报告_512k峰值.xlsx
```

**峰值 HTML 汇总**：每个 `--peak-run-dir` 指向一次单档 run；重复传参即可合并所有档，不再需要组目录软链。下面示例自动收集指定日期的完整 run（无 summary 的半截档不加入）：

```bash
PEAK_RUN_ARGS=()
for d in thvv/perf/results/perf-512k-<日期YYYYMMDD>*; do
  if find "$d" -name benchmark_summary.json -print -quit | grep -q .; then
    PEAK_RUN_ARGS+=(--peak-run-dir "$d")
  fi
done

uv run --python .venv-perf python3 peak_gen_perf_dashboard.py \
  "${PEAK_RUN_ARGS[@]}" \
  --title "512k 模型服务峰值测试汇总" \
  --plateau-pct 5 \
  --out thvv/perf/results/_group_512k_peak/性能测试报告.html
```

- **汇总前先删半截档**：被 Ctrl+C 中断的档目录（无 summary、只有部分 db）不应进入 xlsx；先 `rm -rf thvv/perf/results/perf-512k-<该档时间戳>` 再执行上面的命令。峰值 HTML 的收集循环也会主动排除这些目录
- 可选：先重算 KV 命中率再出报告（缓存两列才有值）：`uv run --python .venv-perf python3 thvv/perf/scripts/patch_cache_metrics.py --results-dir thvv/perf/results --filter perf-512k-<日期YYYYMMDD> --write-back`
- 产物：`性能测试报告_512k峰值.xlsx`（每并发档一行）+ `_group_512k_peak/性能测试报告.html`（峰值结论 + 逐档 TPM/TPM 环比/RPM）。**两份报告均不含 SLA 判定**。HTML 顶部会明确区分“已测得峰值”“当前峰值下限”和“疑似网关配额受限”；同并发重复测量自动取最新一次参与判定

### 3.4 判定一：最大有效并发（当前测试条件）

**不能只看最后一个 100% 档就直接宣称服务上限**，必须先区分“已见过载”与“未见过载”：

1. **更高档已失败**：首个失败档前的最后一个 100% 档，只能先记为**当前测试条件下的有效上限候选**。确认失败不是配额、配置、网络或客户端问题后，才可写“当前有效上限”；不要直接写服务物理硬上限
2. **所有已测档都成功**：最高成功并发只能写成“当前已验证最大并发（未测到上限）”，不能宣称服务上限；汇总 HTML 会自动区分这两种状态
3. **失败类型必须单独归因**：429 优先查网关配额；超时需区分客户端 `read-timeout`、网络问题与服务排队；5xx 偏向服务端异常但需结合服务监控；其余 4xx 优先查 URL、模型名、请求体和上下文上限。任何一类失败都不能不经复核就直接等同于模型服务到顶
4. **边界需要复测**：对有效上限候选档做 N ×2 复测，必要时在候选档与失败档之间加密一档并发，排除短时抖动和墙钟窗口过短造成的误判
5. （观察项，不作门槛）**长尾恶化**：Rate P5、TTFT P95 较前一档陡增 = 接近饱和的先兆，提示 TPM 平台将至

> **一句话口径：确认更高档过载后，取最后一个 100% 档作为当前有效上限；未见过载只写已验证最大值；429 优先写配额受限，不写模型真实上限。**

**全部默认档均 100% 成功时的直接写法**：

- 并发结论固定写为：**当前已验证最大并发 = P=400（未测到上限）**，不能写“服务最大并发 = 400”。
- 若 TPM 仍逐档增长 ≥5%：当前最高 TPM 仅为**峰值下限**，需要继续扩展梯度，暂不对服务峰值下结论。
- 若已出现相邻档 TPM 增幅 <5% 的平台：可将平台中的最高 TPM 作为**候选峰值**并做 N ×2 复测，但 P=400 仍然只是当前已验证最大并发，服务并发上限依然未知。
- 即：**全部成功时可以形成候选峰值 TPM 结论，但不能据此形成最大并发结论。**

### 3.5 判定二：峰值吞吐 TPM（当前测试条件）

看汇总表 **TPM 列**（墙钟口径，Input + Output，口径见 1.11）随并发的走势：

| TPM 走势 | 含义 | 判定动作 |
|---|---|---|
| 随并发上升（相邻档增幅 ≥ 5%） | 未饱和 | 继续爬，当前最高值只记为峰值下限 |
| 停滞 / 回落（增幅 < 5%） | **候选吞吐饱和，需复核** | 复核平台真实性后，取所有成功档中最高的 TPM |
| 成功率跌破 100% | 停止继续爬档并分类排查 | 该档及其后续档不计入；429 / 配置 / 客户端问题不能直接算作服务峰值 |

- **最大 TPM = TPM 曲线最高、且成功率 100% 那档的 TPM**；若过载档 TPM 略高但有失败，不计入——过载吞吐无效
- **必须看到“平台”或“更高档过载”才能写已测得峰值**：若所有已测档均 100% 成功且 TPM 仍逐档增长 ≥5%，当前最高值只能写成“峰值下限”，继续爬升；汇总 HTML 会自动给出这个状态，避免把未打满误报为峰值。由过载确认峰值时，还需按 3.4 排除配额、配置、网络和客户端问题
- **RPM 同理**：报告中 RPM = 成功请求数 ÷ 墙钟秒数 × 60，也等价于 Output TPM ÷ Avg Completion Tokens（见 1.12）；其停滞点即峰值请求数/分
- **两种"到顶"要分开**：TPM 平台 = 候选吞吐饱和（服务未失败，再加并发可能主要转为排队、延迟涨）；成功率 < 100% = 停止爬档信号。前者按平台最高点定峰值，后者在失败归因确认后按最后一个 100% 档定有效峰值
- **平台真实性复核**：TPM 停滞也可能来自网关限流但未失败、客户端 CPU/网络/连接数瓶颈、缓存命中率变化或测量窗口过短。写最终峰值前应结合服务端 GPU/队列监控、网关配额与客户端资源确认，并用峰值候选档 N ×2 复测排除墙钟稀释
- **429 干扰识别**：若失败几乎全是 429、且 TPM 恰好停在某个整数附近，大概率是网关 TPM 配额而非服务能力——提额后复测。汇总 HTML 在过载档失败中限流占比 ≥80% 时会标为“疑似配额受限”，不会把它写成模型真实峰值
- **512k 档的 TPM ≈ 99% 由输入构成**（单条 ~52 万输入 vs ~3000 输出），峰值 TPM 主要反映 prefill / KV 缓存的摄取能力；关心生成侧吞吐看 **Output TPM** 的平台值
- **热缓存口径**：512k 数据集按业务共享前缀设计、设计 KV 命中率 96.8%（`sla_eval.py:504`），测得的是**热缓存场景**的峰值；冷缓存（前缀不复用）会显著更低，写结论时注明口径。还要同时记录各档**实测 KV 命中率**；若相邻档命中率差异明显，TPM 增幅不能全部归因于服务并发能力，应先统一预热与缓存口径再比较
- **峰值候选档复测**：出现平台或过载边界后，对峰值候选档把 N ×2 再复测一次（墙钟窗口更长，起止爬坡/收尾的稀释更小），以最新复测值为最终候选峰值 TPM；平台或边界附近可加密一档并发（如 32 与 64 之间补 48）定位更准

**结论模板**（填进测试记录；汇总 HTML 会自动给出对应措辞）：

> **已确认峰值时**：当前测试条件下，被测服务 512k 档最大有效并发 = X；峰值吞吐 TPM = Y（Output TPM = Z，RPM ≈ W 请求/分）。更高档出现 TPM 平台（增幅 <5%）/ 非限流过载，且已排除网关配额、配置、网络与客户端瓶颈，峰值候选档 N ×2 复测结果为 ______。
>
> **尚未打满时**：当前已验证最大并发 = X（未测到上限）；当前最高有效 TPM = Y（仅为峰值下限）。已测档均 100% 成功且 TPM 仍逐档增长 ≥5%，需继续爬升，暂不对服务峰值下结论。
>
> **疑似配额受限时**：当前配额下最大有效并发 = X、有效 TPM 上限 = Y；更高档失败以 429 为主，暂不写成模型服务真实峰值，提额后复测。

### 3.6 清理

本章不新建 venv，无需清理环境；峰值产物都在 `thvv/perf/results/`（`perf-512k-*` run 目录 + 两份汇总报告），重跑前按日期前缀自行删除即可。

---

## 4. 附录

### 4.1 uv 日常命令速查

```bash
uv pip list --python .venv-eval                  # 查看已装包（perf 换 .venv-perf 同理）
uv pip install --python .venv-eval <包名>         # 加包
uv pip install --python .venv-eval -r xxx.txt     # 按 requirements 装
uv run --python .venv-eval python -c "..."        # 在 venv 里直接跑 python
uv run --python .venv-eval evalscope --version    # 验证 CLI
uv cache clean                                    # 清 uv 下载缓存（不动 venv）
```

### 4.2 全量清理（两章都跑过时）

```bash
rm -rf .venv-eval .venv-perf
```

数据集、结果、`configs/.env` 全部保留；下次测试只需重跑 1.2（perf）和/或 2.2（eval）。
