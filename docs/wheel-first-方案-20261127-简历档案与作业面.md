# 复用调研与拆分方案 · 简历档案与作业面（2026-11-27）

> **时点**：2026-11-27，代码状态 = `1add295`。
> **触发**：用户实测 `/coach/workbench`「等于是个页面，根本没办法开展工作」，
> 并指出「应该有一个简历档案的过程：有了一个档案之后，等于维护了一个客户的信息，
> 基于这个，再上传简历、聊天记录等，再往下推进」。
> **本轮定版决策**（用户逐条拍板）：
> ① 档案 = 案件（给 `coach_case` 加客户信息字段，**不新建档案表**）；
> ② 简历上传即 AI 抽取，抽取结果**单独存**、回填成「待确认」区块，顾问主动应用；
> ③ 聊天记录 = **语音通话录音（mp3/m4a/wav）为主 + 文字沟通**；
> ④ ASR 走**可插拔适配器**：默认云端 OpenAI 兼容转写接口，本地 FunASR 可切。
>
> **性质**：L3 新功能（跨前后端 + 数据模型变更 + 端点契约新增）。
> **链路**：wheel-first P0-P4 → writing-plans → executing-plans + TDD → 终审 → 收尾。

---

## P0 · 四问（复用调研前置）

| 问题 | 答案 | 依据 |
|---|---|---|
| 成功标准 | 顾问从「一份简历进来」到「阶段推进」全程在页面上跑完，中途不切到别的系统 | 用户原话 |
| 技术栈 | Python 3.12 + FastAPI + SQLAlchemy 2.0 + Vue 3.5 + Element Plus（**沿用，不换**） | `README.md` 技术栈表 |
| 部署形态 | Docker Compose（本地 dev + Linux 云主机同一套拓扑）；推理走云端 | `README.md`、`docs/wheel-first-方案-20261125.md` §技术栈约束 |
| 核心差异化 | AI 的判断贴着**猎头本人方法论**跑（rubric 版本化），且**语音是第二数据源** | `docs/wheel-first-方案-20261125.md` §1 |

---

## P1 · 复用调研（本仓库已有实现，**先查已有再写新的**）

### P1.1 结论一句话

> **后端闭环 80% 已在，前端作业面 20% 已在、且 0 个动作被接线。**
> 本轮**不造新轮子**：补字段、补端点接线、补页面。

### P1.2 已有实现清单（可直接复用）

| 轮子 | 位置 | 本轮怎么用 |
|---|---|---|
| 案件主档 + 阶段机 | `case/model.py`、`case/stage.py` | **档案 = 案件**（用户决策①）：只加列，不动语义 |
| 案件可见性口径 | `case/scope.py`、`case/scoped_crud.py` | 新增档案字段**自动继承**现有 data_scope，**零新增权限逻辑** |
| 事件流（只追加） | `case/event_model.py`、`event_service.py` | 建档/上传/抽取/录沟通继续写事件，档案页时间轴不用改 |
| 简历上传链路 | `resume/service.py:192`、`resume/storage.py` | 复用「临时文件 → 存储适配器 → 删临时文件」三步（G6），**音频走同一条路** |
| 简历文本抽取 | `resume/parser.py`（pypdf / python-docx） | PDF/DOCX 纯文本已能抽；不重写 |
| **简历结构化抽取（LLM）** | `resume/structure.py:56` `extract_resume_structure()` | **本轮从「内部中间产物」升格为「落库产物」**（决策②）；已接假网关可直接验 |
| LLM 客户端 | `llm/client.py` `chat_json(schema=...)` | 档案回填、聊天记录抽取、提纲**共用一个客户端** |
| 方法论引擎 | `rubric/*` | 沟通提纲/诊断**不改**，继续吃 rubric 版本 |
| 沟通轮次 / 沟通记录 | `round_service.py`、`communication_service.py` | 字段（目标/聊到/顾虑/结论/下一步）**已够用**，只缺前端表单 |
| 存储适配器 | `app/modules/task/storage/core/*` | 音频/任意二进制**零新增机制**，只放开 MIME 白名单 |
| 假 LLM 网关 | `scripts/mock_llm_gateway.py` | 本地验收靠它；本轮**扩两个场景**（聊天抽取 / 语音复盘） |
| 底座菜单自愈 | `app/scripts/initialize.py` | 新页面菜单**自动注册**（type=2 + 组件路径） |
| 前端路由 | 后端菜单驱动（`route_path` 拼接） | 档案页**不新增路由**，复用 `/coach/detail` |

### P1.3 缺口扫描（跑起来的后端 `openapi` = 36 个 coach 端点 vs 前端实际调用）

| 能力 | 后端端点 | 前端调用情况 |
|---|---|---|
| 建档案 | `POST /coach/case/create` | 案件列表页有；**工作台无入口** |
| 编辑档案 | `PUT /coach/case/update/{id}` | ⚠️ 前端 API 函数已写好，**全项目零调用** |
| 传简历 | `POST /coach/resume/upload` | 案件列表页有；**档案页无** |
| 跑诊断 / 审漏洞 | `/coach/diagnosis/run`、`/finding/{id}` | ✅ |
| 建轮次 / 流转轮次 | `POST /coach/case/rounds`、`PATCH /coach/case/round/{id}` | ⚠️ **零调用** |
| 录沟通记录 | `POST /coach/case/communications` | ⚠️ **零调用** |
| 生成沟通提纲 | `POST /coach/case/call-prep` | ✅ 档案详情页 |
| 语音链路 | —— | ❌ **不存在**（Stage 2 新建） |

> **判断依据**：后端 36 个端点 ≠ 需求落地。**顾问能不能在页面上把活干完**，才是落地标准。

---

## P2 · 目标态用户旅程（顾问视角，一句话一段）

1. **落地页**（`/coach/workbench`）→ 点「**新建档案**」→ 填姓名（必填）/ 岗位 / 公司 / 联系方式 → 建档 → 直接落到**档案页**。
2. **档案页 · 材料区** → 上传简历 → 系统**自动 AI 抽取**结构化信息 → 出现在「**AI 提取待确认**」区块（**不自动改档案**）→ 顾问逐行点「应用」→ 落到档案空位（**已填的字段不覆盖**）→ 保存。
3. **档案页 · 诊断区** → 点「开始诊断」→ 跳诊断页 → 逐条审漏洞 → 反馈落库 → 回方法论候选。
4. **档案页 · 沟通区** → 「生成沟通提纲」（自动开一轮）→ 通话后「录入沟通」：**上传语音录音**（转写 → AI 抽取 → 生成沟通记录**草稿** → 顾问确认落库）或**粘贴文字沟通**（同一条 AI 抽取链路）→ 轮次状态流转（准备中 → 沟通中 → 已复盘）。
5. **档案页 · 推进区** → 阶段流转（待筛 → 待沟通 → 辅导中 → 已面试 → 已成交）。
6. **工作台** → 四张待办卡**可点**进档案页 → 「我的档案」表带快捷动作（传简历 / 录沟通 / 诊断）。

---

## P3 · 数据模型变更

### P3.1 `coach_case` 扩列（档案 = 案件，客户信息）

| 列 | 类型 | 说明 |
|---|---|---|
| `phone` | String(32) | 手机号 |
| `wechat` | String(64) | 微信 |
| `email` | String(128) | 邮箱 |
| `source` | String(64) | 来源渠道（猎头推荐/招聘网站/内推/主动寻访/其他） |
| `current_company` | String(128) | 当前公司 |
| `current_title` | String(128) | 当前职位 |
| `expected_salary` | String(64) | 期望薪资（**自由文本**：避开了数字/币种/面议的歧义） |
| `intention` | Integer | 意向强度 0未知 1很低 2较低 3一般 4较高 5很高 |
| `tags` | String(256) | 标签（逗号分隔，自由文本） |
| `notes` | Text | 备注 |

> **为什么不用新建档案表**（决策①）：档案=案件 → 阶段机 / 事件流 / 轮次 / data_scope
> **全部现成**；新建表则要双层权限 + 双层可见性 + 迁移 + 前端两套入口，收益只有
> 「一个客户可以同时投多个岗位」—— 该场景**本轮不出现**（登记为后续项）。

### P3.2 `coach_resume` 扩列（AI 抽取结果落库）

| 列 | 类型 | 说明 |
|---|---|---|
| `structure_json` | Text | 结构化简历 JSON（`ResumeStructure` 序列化） |
| `structure_status` | Integer | 0未抽取 1已抽取 2抽取失败 |
| `structure_error` | String(512) | 抽取失败原因 |

> **为什么单独存、而不是直接写进 `coach_case`**（决策②）：
> 「待确认」必须**可回退**。直接写档案 = AI 一手改客户信息，出错就污染了主数据；
> 单独存 → 档案页两个区块（已确认 / 待确认），顾问点「应用」才落，**只填空位**。
> 这也让「AI 抽错了」不造成不可逆损害。

### P3.3 `coach_recording` 新表（Stage 2 · 语音/文字沟通材料）

| 列 | 类型 | 说明 |
|---|---|---|
| `case_id` | Integer | 所属档案（沿用「不建真 FK + Service 校验」的项目约定） |
| `round_id` | Integer? | 归属轮次（可空 → 未归轮的先记着，与沟通记录同口径） |
| `kind` | Integer | 0文字 1语音 |
| `file_name` / `storage_path` / `file_size` / `mime_type` | | 与 `coach_resume` 同构（走同一存储适配器） |
| `duration_seconds` | Integer? | 语音时长 |
| `transcript` | Text? | 转写全文 |
| `speakers_json` | Text? | 分说话人结果 |
| `extracted_json` | Text? | AI 抽取出的沟通记录草稿 |
| `status` | Integer | 0待处理 1已转写 2已抽取 3失败 |
| `error` | String(512)? | 失败原因 |

---

## P4 · 选型与拆分

### P4.1 ASR 选型（决策④：可插拔适配器）

| 候选 | 判定 |
|---|---|
| **云端 OpenAI 兼容转写接口（默认）** | ✅ 选中：`openai` SDK 已在依赖里（`requirements/base.txt`），零新增依赖、零新增权重、部署轻；与既有「推理走云端」一致 |
| 本地 FunASR（CPU） | 备选（可切）：中文标点 + 分说话人一体，但需 `torch` + 权重（~2GB+）、**权重商用许可待核**（`docs/wheel-first-方案-20261125.md` §风险表） |
| Whisper / faster-whisper | 淘汰：中文标点与分说话人需拼 3-4 个库 |
| 微信 silk 直接转写 | 淘汰（决策③：输入是 mp3/m4a/wav 通话录音，不需要 silk 解码） |

**落地形态**：`asr/transcribe.py` 定义 `AsrAdapter` 协议 → `asr/cloud.py`（OpenAI 兼容）/ `asr/funasr.py`（本地，Stage 2 可选）→ `asr/factory.py` 按配置选；配置全外置（G3）。

> **落地修正（2026-11-27）**：
> ① 目录名是 `asr/`（不是 `asr/transcribe.py`）→ 协议在 `asr/base.py`；
> ② **云端后端用 httpx 直连** OpenAI 兼容 `/audio/transcriptions`（不是 `openai` SDK）——
> 与本模块 `llm/client.py` 的既有抽象同款（那边也是 httpx 直连），零新增依赖、零 SDK 版本风险；
> ③ 端点 / 模型 / 密钥 / 超时全部走 `coach_settings`（`ASR_PROVIDER` / `ASR_BASE_URL` / `ASR_MODEL` / `ASR_API_KEY` / `ASR_TIMEOUT`），
> 留空时分别退回底座 `OPENAI_BASE_URL` / `OPENAI_MODEL` / `OPENAI_API_KEY`；
> ④ **不认识的后端不静默退回云端** —— 「以为在本地跑、实际把候选人语音发上了云」必须避免。

### P4.2 模块卡（边界单一，与既有分层一致）

| 模块 | 职责 | 不负责 | 落位 |
|---|---|---|---|
| `case.profile` | 档案客户信息字段读写 | 不做抽取 | `case/` 内新增 `profile.py`（纯字段映射） |
| `resume.extract` | 简历原文 → 结构化 → 落库 | 不改档案 | `resume/structure.py` + `resume/service.py` |
| `resume.apply` | 把抽取结果应用到档案空位 | 不抽 | `case/service.py::apply_extracted_profile` |
| `recording` | 语音/文字材料入库 + 转写 + 抽取草稿 | 不直接写沟通记录（要顾问确认） | 新增 `recording/` 子模块 |
| `communication` | 沟通记录落库（已有） | 不改 | `case/communication_service.py` |

### P4.3 端点契约（新增 3 个，其余接线已有端点）

| 端点 | 权限串 | 说明 |
|---|---|---|
| `POST /coach/resume/upload`（改） | `module_coach:resume:create` | 上传即抽取：纯文本解析后**同步**调 `extract_resume_structure` → 落 `structure_json`；**失败不阻塞上传**（写 `structure_status=2` + 原因） |
| `POST /coach/resume/{id}/extract` | `module_coach:resume:create` | 抽取失败后的**手动重试** |
| `POST /coach/recording/upload`（Stage 2） | `module_coach:recording:create`（新增权限串） | 音频/文字 → 转写 → 抽取 → 返回**草稿**，不落沟通记录 |
| `POST /coach/recording/{id}/confirm`（Stage 2） | `module_coach:recording:create`（新增权限串） | 顾问确认草稿 → 落 `coach_communication`（**幂等**：重复确认不落两条） |

> **实现偏差（2026-11-27 落地时修正）**：原表写「confirm 用 `module_coach:case:create`」——
> Stage 2 既然新增了 recording 权限串，「上传」与「确认」同属写操作，用同一个串语义更准（顾问与管理员都自动获得）。
> 另：`GET /coach/recording/list?case_id=`（材料清单）与 `GET /coach/recording/detail/{id}` 两个读端点
> 用 `module_coach:recording:query` —— 档案页刷新后要能看到已上传的材料。

> **不新增权限串的原则**（除 Stage 2 的 recording）：沿用 `module_coach:case:*` /
> `module_coach:resume:*` —— 与「避免改动底座种子数据」的既有约定一致。

---

## P5 · 阶段划分与范围裁剪

| 阶段 | 内容 | 为什么这么切 |
|---|---|---|
| **Stage 1 · 作业面**（本轮优先） | 档案字段扩展 + 简历 AI 抽取落库 + 档案页四区块（编辑/材料/沟通/推进）+ 工作台建档入口与待办可点 + 顾问权限补授 | **这是「没法开展工作」的直接解**：不装任何新依赖、不引入语音风险，先让顾问能干活 |
| **Stage 2 · 语音链路** | `coach_recording` + ASR 适配器 + 转写 → 抽取 → 顾问确认 + 档案页语音上传区 | 依赖 Stage 1 的档案页与沟通落库通道；且 ASR 需要真实网关/权重验证，单独立项 |

> **Stage 2 已于 2026-11-27 落地**（提交 `b0bb35c`）：代码、测试、金路径（第 ⑱ 步）全绿。
> **未闭环的是「接真实 ASR 端点」与「本地 FunASR 落地」** —— 见 `docs/遗留债清单.md` A12 / A13。

**本轮明确不做**：多客户多岗位（档案拆表）、微信 silk 解码、移动端、方法论真实内容录入
（仍是 A7 产品输入缺口）。

---

## P6 · 验收标准

| # | 标准 | 怎么验 |
|---|---|---|
| V1 | 顾问在工作台点「新建档案」→ 建档成功 → 落到档案页 | 浏览器实操 + vitest |
| V2 | 档案页能改客户信息并保存（刷新不丢） | pytest + vitest |
| V3 | 上传简历 → 出现「AI 提取待确认」区块 → 点「应用」→ 档案空位被填、已有值不被覆盖 | pytest（假网关）+ vitest |
| V4 | 档案页能建轮次、生成提纲、录沟通、流转轮次状态 | vitest（现有端点接线） |
| V5 | 档案页能推进阶段；工作台待办卡可点进档案页 | vitest |
| V6 | 顾问角色点任何写操作**不 403** | 授权脚本 + 守护测试 |
| V7 | 金路径脚本扩展后仍全绿 | `scripts/verify_skeleton_flow.sh` |

---

## P7 · 风险与兜底

| 风险 | 兜底 |
|---|---|
| 上传时同步调 LLM 变慢 | 首版同步（假网关 < 1s）；生产可切异步；失败**不阻塞上传** |
| AI 抽取把档案写脏 | 抽取结果**独立存**，只填空位，顾问显式「应用」才落 |
| 顾问角色没被授按钮权限 → 全 403 | Task 6：授权脚本 + 守护测试 + 文档（**这是实测踩过的坑**） |
| 阶段划分 | Stage 1 不含 ASR → 语音链路风险不阻塞作业面 |

---

## P8 · 复用调研与拆分方案 · 自审

- [x] 每一项新代码都对应一条「P1.2 已有实现 → 本轮怎么用」的映射（**没有重复造轮子**）
- [x] 每个模块卡都写了「不负责」（边界单一）
- [x] 新增端点全部列了权限串来源（不新增除非必要）
- [x] 阶段划分有理由，且 Stage 1 **不含**高风险项
- [x] 验收标准可执行（每条都有「怎么验」）
