pipeline {
    agent {
        label 'slave-2'
    }
    options {
        skipDefaultCheckout()
    }
    environment {
        SSH_CREDENTIALS = 'HOST_SSH_KEY'
        REMOTE_HOST = '10.201.132.50'
        REMOTE_USER = 'root'
    }
    parameters {
        choice(name: 'TEST_TYPE', choices: ['eval', 'perf'], description: '测试类型：eval=效果评测，perf=性能压测')
        string(name: 'TESTER', defaultValue: 'liwt', description: '测试人员；用于隔离输出目录，仅支持字母、数字、点、下划线和短横线')
        string(name: 'DESCRIPTION', defaultValue: '', description: '模型服务描述，仅用于邮件展示')
        string(name: 'PROXY', defaultValue: '', description: '依赖安装及外部数据集直连失败重试使用的代理，如 http://proxy.example.com:8080；留空不使用代理，本地/缓存/ModelScope 优先直连，正式测试前取消')

        string(name: 'API_URL', defaultValue: 'https://api.xxx.com/v1/chat/completions', description: '被测模型完整请求路径；OpenAI 以 /chat/completions 结尾，Anthropic 以 /v1/messages 结尾')
        password(name: 'API_KEY', defaultValue: '', description: '被测模型 API Key；无认证服务请填 EMPTY')
        string(name: 'MODEL_NAME', defaultValue: 'glm-5.4', description: '被测模型名称')
        choice(name: 'PROTOCOL', choices: ['openai', 'anthropic'], description: '请求协议；当前原生 eval 入口仅支持 openai，anthropic 仅用于 perf')
        string(name: 'TOKENIZER', defaultValue: '', description: 'perf 计长 tokenizer 的 ModelScope 仓库名；留空则按模型名自动推断')
        string(name: 'TEMPERATURE', defaultValue: '', description: '写入 .env 的 perf 采样温度；留空则按模型名自适应')

        string(name: 'PROVIDER', defaultValue: 'AlayaToken', description: '[eval] 供应商名称，用于 eval 结果目录命名')
        booleanParam(name: 'EVAL_DATASETS_ALL', defaultValue: false, description: '[eval] 使用原生 all 数据集集合（不含 aime25/aime26/swe_bench_pro；勾选后忽略单项选择）')
        booleanParam(name: 'EVAL_DATASET_AIME25', defaultValue: false, description: '[eval] aime25 数学竞赛题')
        booleanParam(name: 'EVAL_DATASET_AIME26', defaultValue: false, description: '[eval] aime26 数学竞赛题（已废弃，建议 arxivmath）')
        booleanParam(name: 'EVAL_DATASET_ARXIVMATH', defaultValue: false, description: '[eval] arxivmath 研究级数学题')
        booleanParam(name: 'EVAL_DATASET_GPQA_DIAMOND', defaultValue: true, description: '[eval] gpqa_diamond 研究生级科学问答')
        booleanParam(name: 'EVAL_DATASET_HLE', defaultValue: false, description: '[eval] hle 综合评测（需要 Judge）')
        booleanParam(name: 'EVAL_DATASET_TAU2_BENCH', defaultValue: false, description: '[eval] tau2_bench Agent 对话评测')
        booleanParam(name: 'EVAL_DATASET_MMLU_PRO', defaultValue: true, description: '[eval] mmlu_pro 多学科多选题')
        booleanParam(name: 'EVAL_DATASET_SIMPLE_QA', defaultValue: false, description: '[eval] simple_qa 事实准确性评测（需要 Judge）')
        booleanParam(name: 'EVAL_DATASET_LONGBENCH_V2', defaultValue: true, description: '[eval] longbench_v2 长上下文理解')
        booleanParam(name: 'EVAL_DATASET_LIVE_CODE_BENCH', defaultValue: false, description: '[eval] live_code_bench 代码生成（需要 Docker）')
        booleanParam(name: 'EVAL_DATASET_SWE_BENCH_VERIFIED_MINI_AGENTIC', defaultValue: false, description: '[eval] swe_bench_verified_mini_agentic（需要 Docker/swebench/ms_enclave）')
        booleanParam(name: 'EVAL_DATASET_SWE_BENCH_PRO', defaultValue: false, description: '[eval] swe_bench_pro（需要 Docker/ms_enclave 和 sandbox 参数支持）')
        booleanParam(name: 'EVAL_DATASET_MSR_VTT', defaultValue: false, description: '[eval] msr_vtt 视频描述（多模态视频）')
        booleanParam(name: 'EVAL_DATASET_MVBENCH', defaultValue: false, description: '[eval] mvbench 视频理解（多模态视频）')
        booleanParam(name: 'EVAL_DATASET_TVBENCH', defaultValue: false, description: '[eval] tvbench 时序视频理解（多模态视频）')
        booleanParam(name: 'EVAL_DATASET_MATH_VISION', defaultValue: false, description: '[eval] math_vision 数学视觉推理（多模态图像）')
        booleanParam(name: 'EVAL_DATASET_HALLUSION_BENCH', defaultValue: false, description: '[eval] hallusion_bench 幻觉检测（多模态图像）')
        booleanParam(name: 'EVAL_DATASET_VIDEOMME_V2', defaultValue: false, description: '[eval] videomme_v2 视频理解（多模态视频，数据量较大）')
        string(name: 'EVAL_TEMPERATURE', defaultValue: '1.0', description: 'eval 采样温度，0.0~2.0；留空使用框架默认值')
        string(name: 'EVAL_REPEATS', defaultValue: '', description: 'eval repeats，正整数；留空使用各数据集默认值')
        string(name: 'EVAL_BATCH_SIZE', defaultValue: '', description: 'eval batch-size，正整数；留空使用各数据集默认值')
        string(name: 'EVAL_LIMIT', defaultValue: '', description: '每个数据集最多评测 N 条，正整数，用于冒烟验证；留空运行全量')
        string(name: 'EVAL_MAX_TOKENS', defaultValue: '', description: '被测模型最大输出 token 数，正整数；留空使用框架按模型和数据集推断的默认值')
        string(name: 'EVAL_SUBSET_LIST', defaultValue: '', description: 'tau2_bench 领域子集，逗号分隔：airline,retail,telecom；留空使用默认全部领域')
        string(name: 'JUDGE_MODEL', defaultValue: 'kimi-k3.1', description: '[eval] 裁判模型名称，对应 JUDGE_MODEL/--judge_model')
        string(name: 'JUDGE_BASE_URL', defaultValue: 'https://token-bj11.alayanew.com:26443', description: '[eval] 裁判模型 OpenAI 兼容 base URL，不含 /chat/completions')
        password(name: 'JUDGE_API_KEY', defaultValue: '', description: '[eval] 裁判模型 API Key；hle/simple_qa/all 必填')
        string(name: 'JUDGE_TEMPERATURE', defaultValue: '1.0', description: '[eval] 裁判模型采样温度，0.0~2.0；留空使用框架默认值')
        string(name: 'JUDGE_MAX_TOKENS', defaultValue: '131072', description: '[eval] 裁判模型最大输出 token 数，正整数；留空使用框架默认值')

        string(name: 'CLIENT', defaultValue: 'AlayaToken', description: '[perf] 供应商/客户端名称，用于 perf 报告署名')
        string(name: 'PERF_BUCKETS', defaultValue: '1k,9k,16k,32k,64k,128k,200k,512k', description: 'perf 上下文档位，逗号/空格分隔；默认与原生 bench-all 一致（不含 1m）')
        string(name: 'PERF_CONCURRENCY', defaultValue: '1,8,32,64,128', description: '原生默认并发梯度，所有档位通用；下面的分档 JSON 会按原生上限覆盖对应档位')
        text(name: 'PERF_BUCKET_CONCURRENCY', defaultValue: '{"64k":[1,8,32,64],"128k":[1,8,32],"200k":[1,8,16],"512k":[1,8],"1m":[1,8]}', description: '原生分档并发上限：64k≤64、128k≤32、200k≤16、512k/1m≤8；命中档位替换通用列表。自定义通用列表且不希望分档覆盖时请清空')
        string(name: 'PERF_REQUESTS', defaultValue: 'auto', description: 'auto=按原生请求数映射：1→20、4→40、8→60、16→80、32→120、64→200、128→400、其他→100；填正整数则所有测试点统一覆盖')
        text(name: 'PERF_BUCKET_REQUESTS', defaultValue: '{}', description: '按上下文档位覆盖通用请求数，默认 {} 表示不覆盖。例：{"32k":400,"128k":80,"512k":60}')
        string(name: 'PERF_COOLDOWN', defaultValue: '120', description: '上下文档位之间的冷却秒数，与原生 BUCKET_COOLDOWN 默认一致；0 表示不等待')

        text(name: 'RECIPIENTS', defaultValue: 'liwt@zetyun.com', description: '报告邮件接收者，逗号分隔')
        string(name: 'WORK_DIR', defaultValue: '/dingofs/data2/userdata/liwt/maas-image/TokenHub-Vendor-Verifier', description: '远端 THVV 源仓库目录；每次构建在其 output/<tester>/<job>/<build_num> 下使用独立工作副本')
    }

    stages {
        stage('检查构建参数') {
            steps {
                script {
                    env.BUILD_DIR_OWNED = 'false'
                    if (!(params.TESTER ==~ /[A-Za-z0-9_.-]+/) || params.TESTER in ['.', '..']) {
                        error 'TESTER 仅支持字母、数字、点、下划线和短横线，且不能为 . 或 ..'
                    }
                    if (!(params.WORK_DIR ==~ /^\/[A-Za-z0-9._\/-]+$/) || params.WORK_DIR.contains('..')) {
                        error 'WORK_DIR 必须是不含空格和 .. 的 Linux 绝对路径'
                    }
                    if (!params.RECIPIENTS?.trim()) {
                        error 'RECIPIENTS 不能为空'
                    }
                    def datasetParams = [
                        EVAL_DATASET_AIME25: 'aime25',
                        EVAL_DATASET_AIME26: 'aime26',
                        EVAL_DATASET_ARXIVMATH: 'arxivmath',
                        EVAL_DATASET_GPQA_DIAMOND: 'gpqa_diamond',
                        EVAL_DATASET_HLE: 'hle',
                        EVAL_DATASET_TAU2_BENCH: 'tau2_bench',
                        EVAL_DATASET_MMLU_PRO: 'mmlu_pro',
                        EVAL_DATASET_SIMPLE_QA: 'simple_qa',
                        EVAL_DATASET_LONGBENCH_V2: 'longbench_v2',
                        EVAL_DATASET_LIVE_CODE_BENCH: 'live_code_bench',
                        EVAL_DATASET_SWE_BENCH_VERIFIED_MINI_AGENTIC: 'swe_bench_verified_mini_agentic',
                        EVAL_DATASET_SWE_BENCH_PRO: 'swe_bench_pro',
                        EVAL_DATASET_MSR_VTT: 'msr_vtt',
                        EVAL_DATASET_MVBENCH: 'mvbench',
                        EVAL_DATASET_TVBENCH: 'tvbench',
                        EVAL_DATASET_MATH_VISION: 'math_vision',
                        EVAL_DATASET_HALLUSION_BENCH: 'hallusion_bench',
                        EVAL_DATASET_VIDEOMME_V2: 'videomme_v2',
                    ]
                    def selectedDatasets = params.EVAL_DATASETS_ALL ? ['all'] : datasetParams.findAll { params[it.key] }.collect { it.value }
                    if (params.TEST_TYPE == 'eval' && selectedDatasets.isEmpty()) {
                        error '请至少勾选一个 eval 数据集，或勾选 EVAL_DATASETS_ALL'
                    }
                    env.EVAL_DATASETS_RESOLVED = selectedDatasets.join(',')
                    def resolvedDatasetList = env.EVAL_DATASETS_RESOLVED.split(',')
                    env.REQUIRES_JUDGE = (env.EVAL_DATASETS_RESOLVED == 'all' || resolvedDatasetList.contains('hle') || resolvedDatasetList.contains('simple_qa')).toString()
                    env.JUDGE_CONNECTIVITY_OK = 'false'
                    echo "选择的 eval 数据集: ${env.EVAL_DATASETS_RESOLVED}"
                    def jobSafe = JOB_NAME.replaceAll(/[^A-Za-z0-9_.-]/, '_')
                    def jobHash = JOB_NAME.hashCode().toString()
                    env.REMOTE_BUILD_DIR = "${params.WORK_DIR}/output/${params.TESTER}/${jobSafe}-${jobHash}/${BUILD_NUMBER}"
                    env.PREPARED = 'false'
                    env.PROCESSES_CLEANED = 'false'
                    env.CONNECTIVITY_OK = 'false'
                    env.ENV_READY = 'false'
                    env.DATASETS_READY = 'false'
                    echo "测试类型: ${params.TEST_TYPE}"
                    echo "远端独立构建目录: ${env.REMOTE_BUILD_DIR}"
                    echo '=== 构建参数（敏感值不打印） ==='
                    def displayValue = { value ->
                        return value == null || value.toString().isEmpty() ? '<空>' : value.toString()
                    }
                    def parameterLog = [
                        TEST_TYPE: params.TEST_TYPE,
                        TESTER: params.TESTER,
                        DESCRIPTION: params.DESCRIPTION,
                        API_URL: params.API_URL,
                        MODEL_NAME: params.MODEL_NAME,
                        PROTOCOL: params.PROTOCOL,
                        TOKENIZER: params.TOKENIZER,
                        TEMPERATURE: params.TEMPERATURE,
                        PROVIDER: params.PROVIDER,
                        CLIENT: params.CLIENT,
                        EVAL_DATASETS_ALL: params.EVAL_DATASETS_ALL,
                        EVAL_DATASETS_RESOLVED: env.EVAL_DATASETS_RESOLVED,
                        EVAL_DATASET_DIR: "${params.WORK_DIR}/cache/eval-datasets",
                        EVAL_TEMPERATURE: params.EVAL_TEMPERATURE,
                        EVAL_REPEATS: params.EVAL_REPEATS,
                        EVAL_BATCH_SIZE: params.EVAL_BATCH_SIZE,
                        EVAL_LIMIT: params.EVAL_LIMIT,
                        EVAL_MAX_TOKENS: params.EVAL_MAX_TOKENS,
                        EVAL_SUBSET_LIST: params.EVAL_SUBSET_LIST,
                        JUDGE_MODEL: params.JUDGE_MODEL,
                        JUDGE_BASE_URL: params.JUDGE_BASE_URL,
                        JUDGE_TEMPERATURE: params.JUDGE_TEMPERATURE,
                        JUDGE_MAX_TOKENS: params.JUDGE_MAX_TOKENS,
                        PERF_BUCKETS: params.PERF_BUCKETS,
                        PERF_CONCURRENCY: params.PERF_CONCURRENCY,
                        PERF_BUCKET_CONCURRENCY: params.PERF_BUCKET_CONCURRENCY,
                        PERF_REQUESTS: params.PERF_REQUESTS,
                        PERF_BUCKET_REQUESTS: params.PERF_BUCKET_REQUESTS,
                        PERF_COOLDOWN: params.PERF_COOLDOWN,
                        RECIPIENTS: params.RECIPIENTS,
                        WORK_DIR: params.WORK_DIR,
                    ]
                    parameterLog.each { name, value ->
                        echo "${name}=${displayValue(value)}"
                    }
                    echo 'API_KEY=<不打印>'
                    echo 'JUDGE_API_KEY=<不打印>'
                    echo "PROXY=${params.PROXY ? '<已设置，不打印>' : '<未设置>'}"
                }
            }
        }

        stage('准备独立工作副本与.env') {
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    script {
                        def configFile = "thvv-build-${BUILD_NUMBER}.json"
                        def config = [
                            BUILD_NUMBER: BUILD_NUMBER,
                            BUILD_URL: env.BUILD_URL ?: '',
                            TEST_TYPE: params.TEST_TYPE,
                            WORK_DIR: params.WORK_DIR,
                            EVAL_DATASET_DIR: "${params.WORK_DIR}/cache/eval-datasets",
                            PROXY: params.PROXY,
                            API_URL: params.API_URL,
                            API_KEY: params.API_KEY?.toString() ?: '',
                            MODEL_NAME: params.MODEL_NAME,
                            PROTOCOL: params.PROTOCOL,
                            TOKENIZER: params.TOKENIZER,
                            TEMPERATURE: params.TEMPERATURE,
                            CLIENT: params.CLIENT,
                            PROVIDER: params.PROVIDER,
                            JUDGE_MODEL: params.JUDGE_MODEL,
                            JUDGE_BASE_URL: params.JUDGE_BASE_URL,
                            JUDGE_API_KEY: params.JUDGE_API_KEY?.toString() ?: '',
                            JUDGE_TEMPERATURE: params.JUDGE_TEMPERATURE,
                            JUDGE_MAX_TOKENS: params.JUDGE_MAX_TOKENS,
                            EVAL_DATASETS: env.EVAL_DATASETS_RESOLVED,
                            EVAL_TEMPERATURE: params.EVAL_TEMPERATURE,
                            EVAL_REPEATS: params.EVAL_REPEATS,
                            EVAL_BATCH_SIZE: params.EVAL_BATCH_SIZE,
                            EVAL_LIMIT: params.EVAL_LIMIT,
                            EVAL_MAX_TOKENS: params.EVAL_MAX_TOKENS,
                            EVAL_SUBSET_LIST: params.EVAL_SUBSET_LIST,
                            PERF_BUCKETS: params.PERF_BUCKETS,
                            PERF_CONCURRENCY: params.PERF_CONCURRENCY,
                            PERF_BUCKET_CONCURRENCY: params.PERF_BUCKET_CONCURRENCY,
                            PERF_REQUESTS: params.PERF_REQUESTS,
                            PERF_BUCKET_REQUESTS: params.PERF_BUCKET_REQUESTS,
                            PERF_COOLDOWN: params.PERF_COOLDOWN,
                        ]
                        writeJSON file: configFile, json: config, pretty: 2
                        sh "chmod 600 ${configFile}"

                        sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                            sh "ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} \"set -e; if [ -e '${env.REMOTE_BUILD_DIR}' ]; then echo '构建目录已存在，拒绝覆盖: ${env.REMOTE_BUILD_DIR}' >&2; exit 1; fi; mkdir -p '${env.REMOTE_BUILD_DIR}/logs'\""
                            env.BUILD_DIR_OWNED = 'true'
                            sh "scp -p -o StrictHostKeyChecking=accept-new ${configFile} ${REMOTE_USER}@${REMOTE_HOST}:${env.REMOTE_BUILD_DIR}/build-config.json"
                            sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -euo pipefail
SOURCE_DIR='${params.WORK_DIR}'
BUILD_DIR='${env.REMOTE_BUILD_DIR}'
RUN_REPO="\${BUILD_DIR}/repo"
RESULT_DIR="\${BUILD_DIR}/results"
mkdir -p "\${RUN_REPO}" "\${RESULT_DIR}/eval" "\${RESULT_DIR}/perf" "\${BUILD_DIR}/logs"
chmod 600 "\${BUILD_DIR}/build-config.json"

# 硬链接复用大型数据集，源仓库的 output、git 元数据和 venv 不进入构建副本。
# 后续依赖安装和数据下载只写 RUN_REPO 独立目录，不写回源仓库文件。
find "\${SOURCE_DIR}" -mindepth 1 -maxdepth 1 \
    ! -name '.git' \
    ! -name 'output' \
    ! -name 'cache' \
    ! -name '.venv-eval' \
    ! -name '.venv-perf' \
    -exec cp -al -- {} "\${RUN_REPO}/" ';'

# 结果和配置绝不与其他构建共享；测试结果直接落在 build_num/results 下。
rm -rf "\${RUN_REPO}/thvv/eval/results" "\${RUN_REPO}/thvv/perf/results"
ln -s "\${RESULT_DIR}/eval" "\${RUN_REPO}/thvv/eval/results"
ln -s "\${RESULT_DIR}/perf" "\${RUN_REPO}/thvv/perf/results"

# eval 数据集使用固定缓存目录，临时 RUN_REPO 清理后仍可复用。
# 源仓库已有缓存只硬链接接入一次，不覆盖固定缓存，也不改写源文件。
EVAL_DATASET_CACHE='${params.WORK_DIR}/cache/eval-datasets'
mkdir -p "\${EVAL_DATASET_CACHE}"
if [ ! -e "\${EVAL_DATASET_CACHE}/datasets" ] && [ -d "\${SOURCE_DIR}/thvv/eval/datasets/datasets" ]; then
    cp -al "\${SOURCE_DIR}/thvv/eval/datasets/datasets" "\${EVAL_DATASET_CACHE}/"
fi
if [ ! -e "\${EVAL_DATASET_CACHE}/repos" ] && [ -d "\${SOURCE_DIR}/thvv/eval/datasets/repos" ]; then
    cp -al "\${SOURCE_DIR}/thvv/eval/datasets/repos" "\${EVAL_DATASET_CACHE}/"
fi
cd "\${RUN_REPO}"
python3 jenkins/thvv_jenkins.py configure --params "\${BUILD_DIR}/build-config.json"
ENDSSH
"""
                        }
                        env.PREPARED = 'true'
                    }
                }
            }
        }

        stage('清理历史测试进程') {
            when {
                expression { env.PREPARED == 'true' }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -o pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
python3 jenkins/thvv_jenkins.py cleanup-processes \
    --params '${env.REMOTE_BUILD_DIR}/build-config.json' \
    2>&1 | tee '${env.REMOTE_BUILD_DIR}/logs/process-cleanup.log'
exit \${PIPESTATUS[0]}
ENDSSH
"""
                    }
                    script {
                        env.PROCESSES_CLEANED = 'true'
                    }
                }
            }
        }

        stage('被测模型连通性预检') {
            when {
                allOf {
                    expression { env.PREPARED == 'true' }
                    expression { env.PROCESSES_CLEANED == 'true' }
                }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -o pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy no_proxy NO_PROXY
export no_proxy='*' NO_PROXY='*'
python3 jenkins/thvv_jenkins.py check-connectivity \
    --params '${env.REMOTE_BUILD_DIR}/build-config.json' \
    2>&1 | tee '${env.REMOTE_BUILD_DIR}/logs/connectivity.log'
exit \${PIPESTATUS[0]}
ENDSSH
"""
                    }
                    script {
                        env.CONNECTIVITY_OK = 'true'
                    }
                }
            }
        }

        stage('裁判模型连通性预检') {
            when {
                allOf {
                    expression { params.TEST_TYPE == 'eval' }
                    expression { env.CONNECTIVITY_OK == 'true' }
                    expression { env.REQUIRES_JUDGE == 'true' }
                }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -o pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy no_proxy NO_PROXY
export no_proxy='*' NO_PROXY='*'
python3 jenkins/thvv_jenkins.py check-judge-connectivity \
    --params '${env.REMOTE_BUILD_DIR}/build-config.json' \
    2>&1 | tee '${env.REMOTE_BUILD_DIR}/logs/judge-connectivity.log'
exit \${PIPESTATUS[0]}
ENDSSH
"""
                    }
                    script {
                        env.JUDGE_CONNECTIVITY_OK = 'true'
                    }
                }
            }
        }

        stage('准备共享uv虚拟环境') {
            when {
                allOf {
                    expression { env.PREPARED == 'true' }
                    expression { env.CONNECTIVITY_OK == 'true' }
                    expression { env.REQUIRES_JUDGE != 'true' || env.JUDGE_CONNECTIVITY_OK == 'true' }
                }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -euo pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
PROXY_URL=\$(python3 -c 'import json; print(json.load(open("${env.REMOTE_BUILD_DIR}/build-config.json")).get("PROXY") or "")')
clear_proxy() {
    unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy no_proxy NO_PROXY
}
set_proxy() {
    clear_proxy
    if [ -n "\${PROXY_URL}" ]; then
        export http_proxy="\${PROXY_URL}" https_proxy="\${PROXY_URL}"
        export HTTP_PROXY="\${PROXY_URL}" HTTPS_PROXY="\${PROXY_URL}"
        export ALL_PROXY="\${PROXY_URL}" all_proxy="\${PROXY_URL}"
        echo "依赖安装阶段使用客户指定代理"
    else
        echo "未配置代理，依赖安装使用直连"
    fi
}
trap clear_proxy EXIT
set_proxy
if [ '${params.TEST_TYPE}' = 'eval' ]; then
    VENV_PATH='${params.WORK_DIR}/.venv-eval'
    REQUIREMENTS_FILE='thvv/eval/requirements.txt'
else
    VENV_PATH='${params.WORK_DIR}/.venv-perf'
    REQUIREMENTS_FILE='thvv/perf/requirements.txt'
fi

if [ ! -x "\${VENV_PATH}/bin/python3" ]; then
    echo "固定虚拟环境不存在或不完整，开始创建: \${VENV_PATH}"
    rm -rf "\${VENV_PATH}"
    uv venv --seed -p 3.10 "\${VENV_PATH}"
else
    echo "复用固定虚拟环境: \${VENV_PATH}"
fi
uv pip install --python "\${VENV_PATH}" -r "\${REQUIREMENTS_FILE}"
clear_proxy
trap - EXIT
uv run --python "\${VENV_PATH}" python -c 'import sys; print("uv Python:", sys.executable)'
uv run --python "\${VENV_PATH}" evalscope --version
ENDSSH
"""
                    }
                    script {
                        env.ENV_READY = 'true'
                    }
                }
            }
        }

        stage('按选择预下载eval数据集') {
            when {
                allOf {
                    expression { env.ENV_READY == 'true' }
                    expression { params.TEST_TYPE == 'eval' }
                }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -euo pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
clear_proxy() {
    unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy no_proxy NO_PROXY
}
trap clear_proxy EXIT
clear_proxy
echo "数据集加载优先直连；仅外部网络直连失败时由辅助脚本按需使用代理"
set +e
uv run --python '${params.WORK_DIR}/.venv-eval' python jenkins/thvv_jenkins.py predownload-eval \
    --params '${env.REMOTE_BUILD_DIR}/build-config.json' \
    2>&1 | tee '${env.REMOTE_BUILD_DIR}/logs/predownload-eval.log'
STATUS=\${PIPESTATUS[0]}
set -e
clear_proxy
trap - EXIT
exit \${STATUS}
ENDSSH
"""
                    }
                    script {
                        env.DATASETS_READY = 'true'
                    }
                }
            }
        }

        stage('执行eval测试') {
            when {
                allOf {
                    expression { env.DATASETS_READY == 'true' }
                    expression { params.TEST_TYPE == 'eval' }
                }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -o pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy no_proxy NO_PROXY
export no_proxy='*' NO_PROXY='*'
set -a
source thvv/configs/.env
set +a
uv run --python '${params.WORK_DIR}/.venv-eval' python jenkins/thvv_jenkins.py run-eval \
    --params '${env.REMOTE_BUILD_DIR}/build-config.json' \
    2>&1 | tee '${env.REMOTE_BUILD_DIR}/logs/eval.log'
exit \${PIPESTATUS[0]}
ENDSSH
"""
                    }
                }
            }
        }

        stage('执行perf测试并汇总') {
            when {
                allOf {
                    expression { env.ENV_READY == 'true' }
                    expression { params.TEST_TYPE == 'perf' }
                }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -o pipefail
cd '${env.REMOTE_BUILD_DIR}/repo'
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy no_proxy NO_PROXY
export no_proxy='*' NO_PROXY='*'
python3 jenkins/thvv_jenkins.py run-perf \
    --params '${env.REMOTE_BUILD_DIR}/build-config.json' \
    2>&1 | tee '${env.REMOTE_BUILD_DIR}/logs/perf.log'
exit \${PIPESTATUS[0]}
ENDSSH
"""
                    }
                }
            }
        }

        stage('拉取并校验完整原始输出') {
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    script {
                        if (env.PREPARED == 'true') {
                            sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                                sh """
ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd '${env.REMOTE_BUILD_DIR}'
find results -type f -name '*.html' -print0 | sort -z | xargs -0 -r sha256sum > reports.sha256
ENDSSH
"""
                                sh "rm -rf builds/${BUILD_NUMBER}; mkdir -p builds/${BUILD_NUMBER}"
                                sh "scp -r -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST}:${env.REMOTE_BUILD_DIR}/results builds/${BUILD_NUMBER}/"
                                sh "scp -r -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST}:${env.REMOTE_BUILD_DIR}/logs builds/${BUILD_NUMBER}/"
                                sh "scp -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST}:${env.REMOTE_BUILD_DIR}/reports.sha256 builds/${BUILD_NUMBER}/reports.sha256"
                                sh "cd builds/${BUILD_NUMBER}; if [ -s reports.sha256 ]; then sha256sum -c reports.sha256; else echo '本次构建没有 HTML 报告'; fi"
                            }
                        } else {
                            echo '独立工作副本未准备成功，无远端结果可拉取'
                        }
                    }
                }
            }
        }

        stage('发送原始HTML报告邮件') {
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    script {
                        def esc = { value ->
                            return String.valueOf(value == null ? '' : value)
                                .replace('&', '&amp;')
                                .replace('<', '&lt;')
                                .replace('>', '&gt;')
                                .replace('"', '&quot;')
                                .replace("'", '&#39;')
                        }
                        def detailRows = new StringBuilder()
                        def localBase = "builds/${BUILD_NUMBER}"
                        def attachments = []

                        if (params.TEST_TYPE == 'eval') {
                            def summaryPath = sh(
                                returnStdout: true,
                                script: "find '${localBase}/results/eval' -type f -name all_eval_summary.json -print -quit 2>/dev/null || true"
                            ).trim()
                            if (summaryPath) {
                                def summary = readJSON file: summaryPath
                                summary.results.each { row ->
                                    def rawScore = row.score
                                    def scoreText = '见附件'
                                    if (rawScore != null && rawScore.toString() != 'null') {
                                        try {
                                            scoreText = String.format('%.2f%%', Double.parseDouble(rawScore.toString()) * 100)
                                        } catch (Exception ignored) {
                                            scoreText = rawScore.toString()
                                        }
                                    }
                                    detailRows.append('<tr>')
                                        .append("<td>${esc(row.dataset)}</td>")
                                        .append("<td>${row.success ? '成功' : '失败'}</td>")
                                        .append("<td>${esc(scoreText)}</td>")
                                        .append("<td>${esc(row.num_samples)}</td>")
                                        .append("<td>${esc(row.skipped_count)}</td>")
                                        .append('</tr>')
                                }
                            }
                            if (detailRows.length() == 0) {
                                detailRows.append('<tr><td colspan="5">未找到 eval 汇总结果，请查看日志和 Jenkins 构建状态</td></tr>')
                            }
                            def evalHtml = sh(
                                returnStdout: true,
                                script: "find '${localBase}/results/eval' -type f -name '*.html' 2>/dev/null || true"
                            ).trim()
                            if (evalHtml) {
                                evalHtml.readLines().findAll { it.trim() }.each { attachments.add(it.trim()) }
                            }
                        } else {
                            def planPath = "${localBase}/results/test-plan.json"
                            if (fileExists(planPath)) {
                                def testPlan = readJSON file: planPath
                                testPlan.PERF_PLAN.each { row ->
                                    detailRows.append('<tr>')
                                        .append("<td>${esc(row.bucket)}</td>")
                                        .append("<td>${esc(row.parallel)}</td>")
                                        .append("<td>${esc(row.number)}</td>")
                                        .append('</tr>')
                                }
                            }
                            if (detailRows.length() == 0) {
                                detailRows.append('<tr><td colspan="3">未找到 perf 执行矩阵，请查看日志</td></tr>')
                            }
                            def perfHtml = "${localBase}/results/perf/_group_jenkins/性能测试报告.html"
                            if (fileExists(perfHtml)) {
                                attachments.add(perfHtml)
                            }
                        }

                        def testSpecificRows = params.TEST_TYPE == 'eval' ? """
                            <tr><th>数据集</th><td>${esc(env.EVAL_DATASETS_RESOLVED)}</td></tr>
                            <tr><th>Temperature / Repeats / Batch size</th><td>${esc(params.EVAL_TEMPERATURE)} / ${esc(params.EVAL_REPEATS ?: '框架默认')} / ${esc(params.EVAL_BATCH_SIZE ?: '框架默认')}</td></tr>
                            <tr><th>Limit / Subset list</th><td>${esc(params.EVAL_LIMIT ?: '全量')} / ${esc(params.EVAL_SUBSET_LIST ?: '默认全部领域')}</td></tr>
                            <tr><th>被测模型 Max tokens</th><td>${esc(params.EVAL_MAX_TOKENS ?: '框架自动推断')}</td></tr>
                            <tr><th>裁判模型 / URL</th><td>${esc(params.JUDGE_MODEL)} / ${esc(params.JUDGE_BASE_URL)}</td></tr>
                            <tr><th>裁判模型连通性</th><td>${env.REQUIRES_JUDGE == 'true' ? (env.JUDGE_CONNECTIVITY_OK == 'true' ? '通过' : '未通过或未执行') : '本次任务不需要 Judge'}</td></tr>
                            <tr><th>裁判 Temperature / Max tokens</th><td>${esc(params.JUDGE_TEMPERATURE ?: '框架默认')} / ${esc(params.JUDGE_MAX_TOKENS ?: '框架默认')}</td></tr>
                        """ : """
                            <tr><th>上下文档位</th><td>${esc(params.PERF_BUCKETS)}</td></tr>
                            <tr><th>通用并发</th><td>${esc(params.PERF_CONCURRENCY)}</td></tr>
                            <tr><th>分档并发覆盖</th><td>${esc(params.PERF_BUCKET_CONCURRENCY ?: '无')}</td></tr>
                            <tr><th>每测试点通用请求数</th><td>${esc(params.PERF_REQUESTS ?: '按并发默认映射')}</td></tr>
                            <tr><th>分档请求数覆盖</th><td>${esc(params.PERF_BUCKET_REQUESTS ?: '无')}</td></tr>
                            <tr><th>档间冷却秒数</th><td>${esc(params.PERF_COOLDOWN)}</td></tr>
                        """
                        def detailTable = params.TEST_TYPE == 'eval' ? """
                            <h3>数据集执行摘要</h3>
                            <table><tr><th>数据集</th><th>状态</th><th>得分</th><th>样本数</th><th>跳过数</th></tr>${detailRows}</table>
                        """ : """
                            <h3>性能测试矩阵</h3>
                            <table><tr><th>上下文档位</th><th>并发数</th><th>请求数</th></tr>${detailRows}</table>
                        """
                        def connectivityNotice = ''
                        def connectivityLog = "${localBase}/logs/connectivity.log"
                        if (env.CONNECTIVITY_OK != 'true' && fileExists(connectivityLog)) {
                            def connectivityText = readFile(connectivityLog).trim()
                            if (connectivityText.length() > 4000) {
                                connectivityText = connectivityText.substring(connectivityText.length() - 4000)
                            }
                            if (connectivityText) {
                                connectivityNotice = "<h3>连通性预检日志</h3><pre style=\"white-space:pre-wrap;background:#fff3f3;padding:12px;border:1px solid #e0b4b4\">${esc(connectivityText)}</pre>"
                            }
                        }
                        def judgeConnectivityLog = "${localBase}/logs/judge-connectivity.log"
                        if (env.REQUIRES_JUDGE == 'true' && env.JUDGE_CONNECTIVITY_OK != 'true' && fileExists(judgeConnectivityLog)) {
                            def judgeConnectivityText = readFile(judgeConnectivityLog).trim()
                            if (judgeConnectivityText.length() > 4000) {
                                judgeConnectivityText = judgeConnectivityText.substring(judgeConnectivityText.length() - 4000)
                            }
                            if (judgeConnectivityText) {
                                connectivityNotice += "<h3>裁判模型连通性预检日志</h3><pre style=\"white-space:pre-wrap;background:#fff3f3;padding:12px;border:1px solid #e0b4b4\">${esc(judgeConnectivityText)}</pre>"
                            }
                        }
                        def emailBody = """
                        <html><body style="font-family:Arial,sans-serif;color:#222">
                        <h2>TokenHub Vendor Verifier ${esc(params.TEST_TYPE.toUpperCase())} 测试报告 - 构建 #${BUILD_NUMBER}</h2>
                        <p>原始 HTML 报告作为附件发送，文件内容未经过邮件模板修改。</p>
                        <table border="1" cellspacing="0" cellpadding="7" style="border-collapse:collapse">
                            <tr><th>构建状态</th><td>${esc(currentBuild.currentResult)}</td></tr>
                            <tr><th>被测模型连通性</th><td>${env.CONNECTIVITY_OK == 'true' ? '通过' : '未通过或未执行'}</td></tr>
                            <tr><th>测试人员</th><td>${esc(params.TESTER)}</td></tr>
                            <tr><th>模型 / 协议</th><td>${esc(params.MODEL_NAME)} / ${esc(params.PROTOCOL)}</td></tr>
                            <tr><th>API URL</th><td>${esc(params.API_URL)}</td></tr>
                            <tr><th>Provider / Tokenizer</th><td>${esc(params.PROVIDER)} / ${esc(params.TOKENIZER ?: '自动推断')}</td></tr>
                            <tr><th>描述</th><td>${esc(params.DESCRIPTION)}</td></tr>
                            ${testSpecificRows}
                            <tr><th>远端输出目录</th><td>${esc(env.REMOTE_BUILD_DIR)}/results</td></tr>
                        </table>
                        ${detailTable}
                        ${connectivityNotice}
                        <p>Jenkins 构建地址：<a href="${esc(env.BUILD_URL)}">${esc(env.BUILD_URL)}</a></p>
                        <p>完整原始输出已归档到 Jenkins Artifacts；此邮件由 Jenkins 自动发送，请勿回复。</p>
                        </body></html>
                        """

                        emailext(
                            subject: "[TokenHub Vendor Verifier-${params.TEST_TYPE}] #${BUILD_NUMBER} ${params.MODEL_NAME} - ${currentBuild.currentResult}",
                            body: emailBody,
                            to: params.RECIPIENTS,
                            mimeType: 'text/html',
                            attachmentsPattern: attachments.join(',')
                        )
                    }
                }
            }
        }
    }

    post {
        always {
            script {
                archiveArtifacts artifacts: "builds/${BUILD_NUMBER}/**", allowEmptyArchive: true, fingerprint: false
                echo "构建完成: ${currentBuild.currentResult}"
            }
            script {
                if (env.REMOTE_BUILD_DIR && env.BUILD_DIR_OWNED == 'true') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        catchError(buildResult: 'SUCCESS', stageResult: 'SUCCESS') {
                            // 删除参数文件和独立源码副本；固定 venv、eval 数据缓存及 results/logs 保留。
                            sh "ssh -o StrictHostKeyChecking=accept-new ${REMOTE_USER}@${REMOTE_HOST} \"rm -rf '${env.REMOTE_BUILD_DIR}/repo'; rm -f '${env.REMOTE_BUILD_DIR}/build-config.json'\""
                        }
                    }
                }
            }
        }
        cleanup {
            cleanWs()
        }
    }
}
