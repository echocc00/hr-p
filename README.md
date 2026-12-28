# 猎头 AI 辅导工作台（hr-p）

给猎头团队用的 AI 辅助工作台：把「简历筛选 → 找简历漏洞 → 电话沟通辅导 → 拿面试反馈 → 多轮迭代」做成 **输入 → 输出 → 校验回馈** 的闭环，AI 的判断贴着**猎头本人（你）的方法论**跑。

## 当前状态

✅ **骨架轮与辅导工作台深化轮均已完成**，进入「方法论真实内容录入」阶段。
方案见 [`docs/wheel-first-方案-20261125.md`](docs/wheel-first-方案-20261125.md)（骨架轮）与
[`docs/wheel-first-方案-20261126-辅导工作台深化.md`](docs/wheel-first-方案-20261126-辅导工作台深化.md)（深化轮）。

| 阶段 | 状态 |
|---|---|
| 复用调研与拆分（P1-P4） | ✅ 完成 |
| 实施计划 | ✅ 完成（两轮合计 17 Task：骨架轮 8 Task（Task 1–7 完成，Task 8 语音链路后置）+ 深化轮 9 Task） |
| walking skeleton（骨架） | ✅ Task 1–7 完成（骨架端到端验收 + 可迁移性二次验收已通过） |
| 辅导工作台深化轮 | ✅ Task 1–9 完成（金路径 14 步全 ✓；门禁 A/B、前端、可迁移性全绿） |
| **简历档案与作业面轮** | ✅ Task 1–6 全完成（金路径 **19 步**全 ✓）；Stage 2 语音链路已落地（**待接真实 ASR 端点与密钥**，验收路径已备好） |
| **首轮深度沟通（firstcall）** | ✅ Task 1–5 完成（`pilot_kit` 阶段门通过）：案件详情新增「首轮沟通」页签（网搜材料 → 生成 20 点要点/4 必确认/结构化话术 → 逐点判定与确认）；使用与验收见 [`docs/firstcall/使用与验收.md`](docs/firstcall/使用与验收.md) |
| 方法论真实内容录入 | ⏸ 后置 |
| 语音链路（可插拔 ASR） | ✅ **默认云端** OpenAI 兼容转写；本地 FunASR 保留可切位（`ASR_PROVIDER=funasr`）—— 适配器见 `backend/app/plugin/module_coach/recording/asr/` |

已登记的残余项（真债 / 残余风险 / 有意设计 / 底座债 / 后置）见
[`docs/遗留债清单.md`](docs/遗留债清单.md) —— 验收结论见
[`docs/骨架验收清单.md`](docs/骨架验收清单.md)。

## 技术栈

| 层 | 选型 | 理由 |
|---|---|---|
| 底座 | [FastapiAdmin](https://github.com/fastapiadmin/FastapiAdmin) (MIT) | 实测 1240 pytest / 97% 行覆盖；自带 RBAC、部门、操作日志、代码生成器 |
| 后端 | Python 3.12 + FastAPI 0.138 + SQLAlchemy 2.0 | 与 FunASR 语音栈同运行时 |
| 前端 | Vue 3.5 + Vite 7 + Element Plus 2.14 + TS 6 | 中文团队最熟，底座原生 |
| 数据库 | PostgreSQL 16（与底座默认 MySQL 的取舍见方案 §15.4） | pgvector 支持向量检索 |
| LLM 网关 | [LiteLLM](https://github.com/BerriAI/litellm) (MIT) | 路由/成本统计/fallback，换模型不改业务代码 |
| 语音 | **可插拔 ASR 适配器**：默认云端 OpenAI 兼容转写（零新增依赖）／本地 [FunASR](https://github.com/modelscope/FunASR) 可切 | 中文 ASR 事实标准（含 VAD+标点+说话人分离）；选本地时需 torch + 权重（~2GB+，**商用许可待核**），故默认走云端 |
| 容器 | Docker Compose | **可迁移性**：本地与 Linux 云主机同一套拓扑 |

## 目录结构

```
hr-p/
├── docs/                 # 方案文档与实施计划
│   ├── fastapiadmin/     # 底座设计规范（DESIGN-SPEC / COVERAGE-PLAN，前端必须遵循）
│   └── 迁移到Linux云主机.md
├── backend/              # FastapiAdmin 后端（业务模块在 app/plugin/ 下）
├── frontend/web/         # FastapiAdmin 前端
├── docker/               # compose 与环境模板（dev / prod 两套）
│   └── fastapiadmin/     # 底座自带 compose（留作参考）
├── rubric/               # ★ 方法论 YAML（业务资产，卷挂载，不烘进镜像）
├── eval/                 # ★ 评测集（效果基线）
├── scripts/              # 运维脚本（setup-local.sh 等）
└── Makefile              # 命令别名：make dev / make test
```

## 开发环境准备

当前开发机为 macOS（Apple M4 / 16GB），**仅用于开发**，部署目标为 Linux 云主机。

```bash
# 0. 一键准备（检查 Docker/uv/pnpm，生成带真实密钥的本地环境文件）
bash scripts/setup-local.sh

# 1. Docker Desktop（含 compose v2）—— 可迁移性验证的前提，必装
#    注意：Docker Desktop 的 CLI 在 ~/.docker/bin，不在默认 PATH。
#    setup-local.sh 会自动补 PATH 并提示把下面这行写进 ~/.zshrc：
#    export PATH="$HOME/.docker/bin:$PATH"

# 2. Python 3.12（用 uv 管理，不动系统 Python）
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.12

# 3. pnpm（Node 自带 corepack，零额外安装）
corepack enable && corepack prepare pnpm@9.15.3 --activate
```

### 环境文件（都不含可提交的真实密钥）

| 文件 | 入库 | 用途 |
|---|---|---|
| `docker/.env.development.example` | ✅ | compose 栈变量模板 |
| `docker/.env.development` | ❌ | compose 栈真实变量（含 `SECRET_KEY`），由 setup 脚本生成 |
| `backend/env/.env.dev.example` | ✅ | 本机直跑后端的变量模板 |
| `backend/env/.env.dev` | ❌ | 本机直跑后端的真实变量，由 setup 脚本生成 |
| `django/.env.example` | ✅ | Django 本地真实环境变量模板（LLM / 博查等，不含 Key） |
| `django/.env` | ❌ | Django 本地真实环境变量（含 Key），`config.settings.local` 自动加载，绝不提交 |
| `frontend/web/.env*` | ✅ | Vite 前端配置（只有公开的 `VITE_*` 变量） |

> Django 本地真实配置写进 `django/.env`（从 `django/.env.example` 复制，建议 `chmod 600`）：`config.settings.local` 会自动加载，无需每次 export；进程环境变量优先于 `.env`。`pytest` 使用 `config.settings.test` 不加载；隔离验收脚本会自动设置 `HRP_DISABLE_LOCAL_ENV=1` 跳过加载；手动强制 Fake/隔离时也可设 `HRP_DISABLE_LOCAL_ENV=1`。

> **变量名必须与底座 `backend/app/config/setting.py` 一致**：
> 数据库用 `DATABASE_TYPE` / `DATABASE_HOST` / `DATABASE_PORT` / `DATABASE_USER` /
> `DATABASE_PASSWORD` / `DATABASE_NAME`，**不是** `DB_TYPE` / `DB_HOST`（写错不报错，只会静默回落默认值）。

## 开发命令

```bash
# ---- 整套栈（推荐：与生产同构）----
make dev                              # docker compose up -d + ps
docker compose -f docker/docker-compose.dev.yaml logs -f backend
docker compose -f docker/docker-compose.dev.yaml down

# ---- 本机直跑（需要先起 PG + Redis）----
cd backend && uv sync --extra postgres && uv run main.py run --env=dev
cd frontend/web && pnpm install && pnpm dev     # http://localhost:9527

# ---- 测试 ----
make test                             # 后端 pytest + 前端 vitest
make collect                          # 只收集后端用例（验证依赖装对）
```

后端首次启动会自动建表并灌种子数据（底座 `init_db` 行为），**不需要手工跑迁移**。

## 启动与验收

> ⚠️ 下面「起栈」命令起的是**骨架轮**的 compose 镜像。若要验收**深化轮**的端点，
> 请用**本机后端**（跑最新代码）并把 `HRP_BACKEND_ROOT_URL` 指过去 —— 见「验收入口」。

### 起栈

```bash
export PATH="$HOME/.docker/bin:$PATH"          # Docker Desktop 的 CLI 不在默认 PATH
docker compose -f docker/docker-compose.dev.yaml up -d --build
docker compose -f docker/docker-compose.dev.yaml ps   # 4 个服务都 healthy 才算起好
```

- 后端：`http://localhost:8001`（接口在 `/api/v1`，文档在 `/docs`）
- 前端：`http://localhost:9527`
- 方法论资产 `rubric/*.yaml` 以**只读卷**挂到容器内 `/app/rubric`（不烘进镜像，改完重启后端即可生效）

### 假 LLM 网关（仅本地验收用，绝不进生产）

骨架的诊断链路**必须真的调一次模型**才能验收。本机没有真实网关，所以仓库里带了一个
**只用 Python 标准库**的假网关：

```bash
python3 scripts/mock_llm_gateway.py --port 9099      # OpenAI 兼容：POST /v1/chat/completions
```

它按提示词内容分流「简历结构化抽取」「简历诊断」「沟通提纲」「沟通草稿抽取」四种场景，返回**合法但编造**的 JSON
（维度 key 取自 `rubric/resume/v1.yaml` 的真实 key）。**它返回的简历内容是编的，不能用于任何业务判断。**

### 假 ASR 网关（仅本地验收用，绝不进生产）

语音链路（录音 → 转写 → 抽草稿 → 顾问确认）同样**必须真的过一次 ASR 协议**才算跑通，
所以仓库里还有第二个**只用 Python 标准库**的假网关：

```bash
python3 scripts/mock_asr_gateway.py --port 9098      # OpenAI 兼容：POST /v1/audio/transcriptions
```

它把音频转写成一段固定的编造文本（带 `[mock-asr]` 标记），按 `verbose_json` 返回 `text` / `duration` / `segments`。
另有两个故障开关，用来覆盖后端适配器的分支：`--no-verbose`（对 `response_format=verbose_json` 回 400 → 验证降级重试）、
`--fail`（回 500 → 验证「失败但材料仍在库」）。**它返回的转写内容是编的，不能用于任何业务判断。**

让后端指过去（只改配置，不改代码）：

```bash
# 本机直跑：
#   ASR_BASE_URL=http://127.0.0.1:9098/v1
#   ASR_MODEL=mock-asr
#   ASR_API_KEY=mock-asr-key
# 容器访问：ASR_BASE_URL=http://host.docker.internal:9098/v1
```

让后端容器指向它（`docker/.env.development` 是本地文件，已被 gitignore）：

```bash
# docker/.env.development 里改三行，然后重启后端容器
#   OPENAI_BASE_URL=http://host.docker.internal:9099/v1
#   OPENAI_MODEL=mock-llm-gateway
#   LLM_MODEL=mock-llm-gateway
docker compose -f docker/docker-compose.dev.yaml up -d backend
```

> `host.docker.internal` 在 Docker Desktop 上原生可用；Linux 上 compose 已给 backend 服务配了
> `extra_hosts: ["host.docker.internal:host-gateway"]`（见 `docker/docker-compose.dev.yaml`）。

### 改方法论（rubric）并让它生效

方法论 = **一个版本 = 一个 YAML = 一套维度 + 档位标准 + 出处**（`rubric/<scene>/v<n>.yaml`）。
场景（scene）目前只有 `resume` 与 `call` 两个标签；**内容真正影响产品的地方只有 `resume` 场景**：
诊断读它的当前生效版，沟通提纲读「诊断报告那一版」，采纳反馈按它的维度归属。
（`call` 场景写了**不生效** —— 只有方法论查看页/技能包编译会碰它，详见 `docs/遗留债清单.md` A15。）

改方法论的三步：

```bash
# ① 写/改 rubric/resume/v<n+1>.yaml（维度权重之和必须 = 1.0；source_ref 必填）
# ② 重启假 LLM 网关 —— 它默认取「版本号最大」的那份方法论，不重启会对不上维度
./scripts/dev_stack.sh restart
# ③ 发布并验证（金路径第 ③ 步会自动发布最大版本，并断言「发布记录版本号 == 文件名版本号」）
HRP_BACKEND_ROOT_URL=http://127.0.0.1:8001 ./scripts/verify_skeleton_flow.sh
```

也可以只发布不跑金路径：

```bash
curl -X POST http://127.0.0.1:8001/api/v1/coach/rubric/publish \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"scene":"resume","file_path":"resume/v2.yaml"}'
```

> ⚠️ **维度 key 换了，历史采纳率不会跟着换**：采纳率按 `dimension_key` 聚合，换版后
> `by_dimension` 会**同时出现新旧 key**，`by_version` 能区分是哪一版产生的行 —— 这是有意的
> （证据不许丢），看数时**按 by_version 切**，别把新旧 key 加在一起算。

### 本地开发栈（一键起停）

四个进程凑成一个能干活的环境：假 LLM 网关（9099）· 假 ASR 网关（9098）· 后端（8001）· 前端 dev（9528）。

```bash
./scripts/dev_stack.sh start     # 缺哪个起哪个（已在跑的跳过）
./scripts/dev_stack.sh status    # 四个服务的 pid / 端口 / 健康
./scripts/dev_stack.sh stop      # 只停本脚本起过的进程（pid 文件 + 命令行双重校验）
./scripts/dev_stack.sh restart   # 四个一起重起
```

- **端口可用环境变量改**：`HRP_DEV_BACKEND_PORT` / `HRP_DEV_FRONTEND_PORT` /
  `HRP_DEV_MOCK_LLM_PORT` / `HRP_DEV_MOCK_ASR_PORT`；日志与 pid 落在 `${TMPDIR}/hrp-dev-stack/`（不进仓库）。
- 前端端口**默认 9528**：9527 常被 Docker Desktop 占着，vite 会自动跳端口 → URL 会变。
- **`restart` 能顺手消掉「代理僵死连接」**：后端重启后 vite 代理会返回 500（页面报「服务器繁忙」），
  重起 vite 即可（详见下方排障段）。

### 验收入口

```bash
# ① 可迁移性检查（不需要起栈；13 个检查点逐条实现，退出码非 0 = 不过）
./scripts/verify-portability.sh

# ② 金路径（对着真实运行的后端跑 19 步，每步都有可判定的断言）
export HRP_BACKEND_ROOT_URL=http://localhost:8002   # ⚠️ 见下方说明
export HRP_USERNAME=admin HRP_PASSWORD='<你的口令>'    # 或 export HRP_TOKEN=<access_token>
export HRP_EXPECT_MODEL=mock-llm-gateway
./scripts/verify_skeleton_flow.sh

# ③ 首轮深度沟通一键验收（自起假网关 + 隔离 SQLite 后端，跑 10 步金路径）
bash scripts/verify_firstcall_flow.sh
```

> **第 ⑲ 步（录音路径）需要后端配好 ASR**：本地可用上面的假 ASR 网关（`ASR_BASE_URL=http://127.0.0.1:9098/v1`）；
> 接真实服务商时把 `ASR_BASE_URL` / `ASR_MODEL` / `ASR_API_KEY` 指过去即可 —— **断言与服务商无关**。
> 没配 ASR 时第 ⑲ 步会红并报出失败原因（材料仍在库，可重传），**不会让前 18 步的结论失真**。

> ⚠️ **`HRP_BACKEND_ROOT_URL` 要指向本机后端（8002），不是 compose 栈（8001）**：
> compose 的 `hrp-backend` 容器跑的是骨架轮构建的镜像，**不含深化轮新增的端点** →
> 打在 8001 上会表现为「新端点 404」的假象。

### 排障：页面报「服务器繁忙，请稍后重试」

**先看后端日志有没有那条请求**：

```bash
curl -s -o /dev/null -w "直连后端 HTTP %{http_code}\n" http://127.0.0.1:8001/api/v1/monitor/health/check
curl -s -o /dev/null -w "走前端代理 HTTP %{http_code}\n" http://localhost:9528/api/v1/monitor/health/check
```

- **直连 200、代理 500，且后端日志里查不到请求** → vite dev server 的代理持有后端**重启前**的
  keep-alive 连接（僵死）→ **重启前端 dev server**（`node node_modules/vite/bin/vite.js --mode development --port 9528`）
  或直接 `./scripts/dev_stack.sh restart` 即恢复。这不是产品缺陷，但会让「页面打不开」看起来像功能坏了。
- **代理 500 且后端日志有请求** → 是后端自己的错，看后端日志里的异常。

**怎么拿到 token**（脚本第 ② 步需要，二选一）：

- **a) 让脚本自己登录**：dev 环境底座自带「docs 豁免」—— Referer 以 `docs`/`redoc` 结尾时跳过滑块验证码
  （`backend/app/modules/system/auth/service.py` 的 `login_from_docs` 分支，**仅非生产环境生效**）：
  `export HRP_USERNAME=admin HRP_PASSWORD='<口令>'`
- **b) 自己贴 token**：浏览器登录后从 devtools 里复制 `access_token`，`export HRP_TOKEN=<token>`。
  **生产环境没有豁免，只能走这条路。**

逐条验收结论见 [`docs/骨架验收清单.md`](docs/骨架验收清单.md)（分「脚本自动验证」与「人工确认」两类）。

## 版本管理

- 分支：`main`（始终可运行）/ `feat/*` / `spike/*` / `fix/*`
- 提交：Conventional Commits，每个 Task 完成后立即提交
- 里程碑 tag：`v0.1.0-skeleton` → `v0.2.0-rubric` → `v0.3.0-diagnosis` → `v0.4.0-voice`

## 不可提交的内容

`.gitignore` 已排除：**密钥**（`.env*`）、**业务敏感数据**（简历/录音/转写，`.gitignore` 的 `data/`、`uploads/`、`recordings/`）、评测集原始简历文件。

> 简历与通话录音含个人信息，一律不入 Git。评测集只保留**脱敏后的期望标注**。

## License

底座 FastapiAdmin 为 MIT 许可，保留其版权声明。本项目为私有业务系统。
