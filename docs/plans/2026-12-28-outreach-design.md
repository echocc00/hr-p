---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 69
project_id: 103
tasks: [61, 62, 63, 64, 65]
---

# 设计文档：多轮个性化触达工作台（拿电话）· 2026-12-28

> 需求卡：把逐字稿场景「触达/拿电话（邮箱、领英/GitHub 等多轮个性化触达）」做成独立 Django 工作台纵切模块：新建目标人选（姓名/公司/职位/邮箱/领英/GitHub）→ 录入已知事实素材 → 生成 4 轮固定节奏个性化为触达序列（服务端生成结构、模型只填内容、依据由服务端从事实派生）→ 编辑草稿 → 确认序列 → 人工外发后标记已发送（预留 SMTP 适配器，默认关闭）→ 记录回复 / 拿到电话（填号码）/ 拒绝 → 剩余待执行轮次自动停止 → 列表/首页展示漏斗统计。
> 关联：结果契约 `contracts #69`（project 103，phase `2026-12-28-outreach`，`stage_target=deliverable`，`uiScope=surface`）；场景理解 `docs/research/2026-12-28-outreach-scenario.md`；复用调研 `docs/research/2026-12-28-outreach-reuse.md`；零基比较 `docs/research/2026-12-28-outreach-zero-based.json`（winner=自研 `hrp/outreach`）；计划 `docs/plans/2026-12-28-outreach.md`；逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（01:21:04–01:27:32，行 460–512）；案例库 `docs/双三角/案例库/01-首轮深度沟通-研究员案例.md` §0.2-D；设计契约 `django/DESIGN.md`。
> Route Card（code-flow）：`L3`；chain = `vc-research/wheel-first → ui-design(UI-2 surface，沿用既有 direction) → vc-design → writing-plans → TDD → vc-test → vc-ship stage gate → record_review`；uiScope = `surface`；executionMode = `mixed`；skipped = 自动登录社交平台/自动私信/抓取枚举邮箱电话/SMTP 实发/真实 LLM 商接入（见非目标）；stop = 不可逆 / 安全边界（社交自动化、实发邮件、抓取联系方式）/ 计划外副作用 / 计划全坏。
> 用户对齐记录（ask `ask_a44bc131258381ea89c922c1`）：① 独立「触达」工作台（`/outreach/` 目标库 + `/outreach/new/` + `/outreach/<pk>/`）；② 预留发送适配器（SMTP 默认关闭，本轮以草稿+人工记录为主）；③ FakeLLM + 合成脱敏夹具（env 可切 OpenAI 兼容真实网关）；④ `stage_target=deliverable`。
> 口述核对说明：逐字稿提到「美国一家公司做到 20–30% 拿到电话」（口述疑指 Juicebox），未找到一手来源证实，按**待核口述**处理，仅在调研文档记录为背景；**不作 KPI、不作承诺、不写入产品文案**。本模块只展示本库当前记录的观察性漏斗（已拿电话数/目标总数），不是行业基准。

## 1. 顶层（L0）

- **一句话需求**：顾问为一位没有电话、只有姓名/公司/方向与公开素材的目标人选，在独立「触达」工作台建立目标、录入已知事实、让 AI 按固定 4 轮节奏（D1 邮件 → D3 领英/GitHub 短消息 → D5 邮件 → D7 邮件）生成个性化触达文案（依据可追溯、服务端对齐），人工编辑/确认/外发并记录结果，最终把「拿到电话」落成可统计的转化。
- **谁在什么时刻用**：猎头顾问（温老师团队 / 演示账号 `demo_consultant`）在寻访到一位尚未拿到电话的目标人选、准备开始多轮个性化触达时；入口 `/outreach/`（目标库）、`/outreach/new/`（新建目标）、`/outreach/<pk>/`（事实与序列工作区）。
- **边界**：
  - 负责：`hrp/outreach` 领域模型与迁移（OutreachTarget / OutreachFact / OutreachSequence / OutreachTouch / OutreachEvent）；目标与事实校验；固定 4 轮节奏结构 + LLM 内容生成 + 服务端强制对齐（依据只从事实白名单派生）；草稿编辑、序列确认、人工标记发送、SMTP 发送适配器（默认关闭）、回复/拿到电话/拒绝记录、剩余轮次自动停止、漏斗统计与审计；工作台三页 UI（`/outreach/`、`/outreach/new/`、`/outreach/<pk>/`）与导航/首页卡片、seed/snapshot、隔离金路径脚本、三把 UI 审计、视觉评审、使用与验收文档。
  - 输入来源：顾问手工填写/粘贴的目标信息与已知事实素材（合成脱敏夹具）；默认 `FakeLLMClient` `outreach_sequence` 节点与本地 mock 网关，真实模型仅通过 `HRP_LLM_BASE_URL` 等 env 切换。
  - 产出给谁：顾问本人（页面展示 + 落库重读 + 观察性漏斗）；`OutreachSequence/OutreachTouch` 可被复制用于人工外发；序列确认与结果记录全程留审计。
  - 不负责：不自动登录/操作领英、GitHub、脉脉等社交平台，不自动发送私信；不抓取、不枚举、不猜测邮箱/电话（输入只来自顾问手工填写与粘贴）；SMTP 默认关闭（`HRP_OUTREACH_SEND_ENABLED` 默认 0），本轮不实发真实邮件、不接第三方付费服务、不新增第三方依赖；不接真实 LLM 网关（仅 env 接口）；不宣称文案质量/回复率/转化率，不把口述 20–30% 当作承诺/KPI；不做 Celery/Redis 自动定时跟进与生产部署；不改旧 `backend/`、`frontend/`、旧库数据，不删旧代码或既有 5 节点/线索链路；模型只产出草稿，最终编辑、确认、发送、结果均由顾问人工完成。
- **结果契约对齐**：`stage_target = deliverable`；`originalRef` = 逐字稿 01:21:04–01:27:32 + 案例库 §0.2-D + 用户 2026-12-28 指令与 ask 答复。
  - 原方案阶段门对照：旧栈无对应 outreach 契约，轮子库候选 5 项全部淘汰（见复用调研 §3 与零基比较 JSON）；本 phase 在 Django 新工程新建 `hrp/outreach` 纵切并达到**可交付**阶段门（用户本人验收 + fresh-agent 独立走查 + 三把 UI 审计 + 用户 visual review）。
  - OC 表（contract #69）：

| id | 角色 | 时刻 | 入口 | 输入 | 任务 | 产出 | 时限/步骤 | 验证 by |
|---|---|---|---|---|---|---|---|---|
| OC-1 | 猎头顾问（demo_consultant） | 寻访到一位没有电话、只有姓名/公司/方向与公开素材的目标人选，准备做多轮个性化触达时 | `/outreach/`、`/outreach/new/`、`/outreach/<pk>/` | 合成脱敏目标人选（姓名/公司/职位/邮箱/领英/GitHub）+ 至少一条已知事实素材（标题/内容/来源 URL/可信度）；默认 FakeLLM + 合成夹具 | 打开 `/outreach/` → 新建目标 → 打开详情 → 添加事实素材 → 点「生成多轮触达序列」→ 查看 4 轮（角度/标题/正文/CTA/个性化依据）→ 编辑一轮并保存 → 确认序列 → 标记第 1 轮已发送 → 记录「拿到电话」并填号码 → 查看状态、后续轮次停止、漏斗统计 | 目标/事实落库；序列版本化（draft→confirmed）；4 轮固定节奏且每轮有邮件/社交文案与 server 派生依据徽标；编辑持久化；确认后目标进入触达中；标记发送生成发送记录；拿到电话后目标状态=已拿电话、电话号码保存、剩余 pending 轮次=skipped 且后续发送被拒；列表/首页显示拿到电话数/转化率；无 500/模板错误 | ≤12 步、≤5 分钟 | user（+独立走查） |

- **成功标准（SC）**：
  - SC-0（结果型 / OC-1）：用户（顾问）在 `/outreach/` 全流程 12 步 / 5 分钟内完成新建→事实→生成→编辑→确认→标记发送→记录拿到电话→停止与统计并确认通过；fresh-agent 只读文档（docs_only）独立走查复验通过。
  - SC-1（工件型 / AC-1/2/3/6）：领域模型/服务/对齐/发送适配器测试全绿，全量 check/migrate/makemigrations/pytest/ruff 通过。
  - SC-2（工件型 / AC-4/AC-5）：工作台 UI 行为测试通过 + 隔离环境真实 HTTP 金路径脚本 `verify_outreach_flow.sh` exit 0（含非法输入/未确认发送/重复发送/跨范围/默认关闭发送/网关失败负例）。
  - SC-3（工件型 / AC-7/8/9/10）：三把 UI 审计器报告落盘无未处理 Blocker/High + outreach_list/outreach_new/outreach_detail 6 视口截图视觉评审通过（用户验收）。
- **非目标 / 不做**（与契约 #69 `nonGoals` 一致）：
  1. 不自动登录/操作领英、GitHub、脉脉等社交平台，不自动发送私信；不抓取、不枚举、不猜测邮箱/电话（理由：平台规则与合规红线；输入只来自顾问手工填写与粘贴）。
  2. SMTP 发送适配器默认关闭（`HRP_OUTREACH_SEND_ENABLED` 默认 0），仅显式开启且配置文件完整时可用；本轮不实发真实邮件、不接第三方付费服务、不新增第三方依赖（理由：安全边界 + 保持依赖最小）。
  3. 不接真实 LLM 网关：默认 `FakeLLMClient` + 合成脱敏夹具，真实网关仅通过 `HRP_LLM_BASE_URL` 等 env 切换；不宣称文案质量/回复率/转化率，不把口述 20–30% 当作承诺（理由：无可证实基准，AI 只预判/草稿）。
  4. 不做 Celery/Redis 自动定时跟进与生产部署；轮次由顾问按天手动执行与记录；不改旧 `backend/`、`frontend/`、旧库数据，不删旧代码或既有链路（理由：保持既有工作台可交付状态不回归）。
  5. 不做 AI 自动决策：模型只产出草稿，个性化依据必须来自输入素材且由服务端对齐派生；最终编辑、确认、发送、结果均由顾问人工完成（理由：信任边界与责任归属）。
- **约束**：Python 3.14 + Django 5.2.20 LTS + Unfold + 模板/HTMX/Alpine；不新增第三方依赖（SMTP 用 stdlib `smtplib`/`email`）；SQLite（local/test）与 PostgreSQL（production）兼容；所有读写经 `data_scope` 行级可见性闸门（`OutreachTarget.objects.for_user` + `assert_can_access`）；不信任模型输出（轮次结构/渠道/依据/状态全部服务端校验或重算）；日志/审计不写 SMTP 密码/密钥/完整模型输出；不打印邮箱/电话以外敏感信息。
- **非功能**：
  - 性能：生成序列为同步请求（1 次 LLM 调用 + 4 轮对齐）；FakeLLM/本地 mock 毫秒级；真实网关超时 `HRP_LLM_TIMEOUT`（30s）；SMTP 超时 `HRP_SMTP_TIMEOUT`（默认 10s）。
  - 安全：全部 POST 登录 + CSRF + 目标 `assert_can_access`（越权 403 + `permission_denied` 审计）；跨目标 touch/fact 404；模型幻觉依据（不在事实白名单的 ID/引用文本）丢弃并由服务端重派生；`HRP_SMTP_PASSWORD` 只从 env 读、不落库不打印不写审计；SMTP 默认关闭；社交轮次不允许 SMTP 发送。
  - 数据可靠性：模型输出先校验对齐再单事务写 sequence + 4 touches（失败 502 不落半成品）；生成版本递增且旧版本 superseded；确认/发送/结果状态机拒绝非法转移（重复发送、停止后再发、未确认发送均 400 且无副作用）；事实增删与编辑留审计；记录拿到电话须填有效号码。
  - 可观测/可追溯：`OutreachSequence.input_snapshot` 含生成时的目标快照、事实快照、轮次规格与 `llm_provider`；`OutreachTouch.basis` 只存服务端派生的事实依据（fact_id/title/excerpt/url/credibility）；`OutreachEvent` 记录 sent/reply/phone_obtained/declined；`AuditLog` 记录目标创建/事实增删/序列生成/编辑/确认/发送/回复/拿电话/拒绝/越权。
- **核心差异化**：**服务端结构 + 事实白名单依据 + 状态机护栏 + 默认关闭的发送适配器**——4 轮节奏与渠道由服务端规格决定（模型只填文案，无法增删轮次/改渠道/自动确认/自动发送）；个性化依据只能引用输入事实白名单，标题/摘要/URL 由服务端从事实表派生（模型引用文本一律不采信），无事实时明确标「通用」；确认/发送/结果的状态转移由服务端状态机守卫（未确认不能发送、重复发送拒绝、拿到电话/回复/拒绝后剩余待执行轮次自动 skipped 且再发被拒）；SMTP 适配器默认关闭、密码仅 env、失败不产生发送记录；社交轮次只能人工外发后标记，系统不碰社交平台。

### Acceptance Plan（QOS `qualityPlan`，与契约 #69 一致）

| criterionId | oracleType | method（命令/走查协议） | data | negativeControls（≥1 可失败对照） | independence | bound | passRule |
|---|---|---|---|---|---|---|---|
| OC-1 | independent_walkthrough | 用户本人在本地 Django 工作台按主流程实操确认；fresh-agent 只读 `docs/outreach/使用与验收.md` 在隔离环境（临时 SQLite + seed_demo + 假模型/本地 mock 网关）独立走查复验；辅助 `bash scripts/verify_outreach_flow.sh` | 隔离临时 SQLite + seed_demo 演示顾问账号 + 合成脱敏目标/事实夹具 + FakeLLM / 本地 mock 网关 | ① 没有事实素材时生成的每轮依据必须为空并标「通用」，不得凭空出现个性化依据 ② 添加事实但模型返回素材外的 basis ID 时，仅保留白名单内 ID 且依据文本由服务端派生 ③ 未确认序列不能标记发送；重复标记同轮发送必须拒绝 ④ 记录已拿电话后，剩余 pending 轮次自动 skipped 且再次发送必须 400 ⑤ 未登录访问 `/outreach/` 或跨数据范围账号访问他组目标必须 302/403 且不写入 | independent | ≤12 步、≤5 分钟 | 新建目标→加事实→生成 4 轮→编辑→确认→标记发送→记录拿到电话→后续停止与统计全链路走通；无 500/模板错误 |
| AC-1 | example | `cd django && uv run pytest -q tests/test_outreach_services.py` | SQLite 测试库 + 合成目标/事实/用户 | 重复发送拒绝；未确认发送拒绝；terminal 后再生成/发送拒绝；跨范围不可见；手机号非法拒绝不落库；已拿电话不填号码拒绝 | self | pytest < 60s | 全部通过，0 failed / 0 error |
| AC-2 | property | `cd django && uv run pytest -q tests/test_outreach_alignment.py` | 合成事实快照 + FakeLLM/非法模型输出 | 轮次缺失/重复/结构非法 → ModelOutputError；邮件轮缺标题/正文 → ModelOutputError；白名单外 basis ID 丢弃且依据由服务端派生；无事实时依据为空；模型自称 confirmed/sent 被忽略 | self | pytest < 60s | 全部通过 |
| AC-3 | example | `cd django && uv run pytest -q tests/test_outreach_sender.py` | DisabledEmailSender + 可注入 fake sender + env 切换（monkeypatch） | 默认关闭返回可读错误且无发送记录；SMTP 失败不写 sent 事件/不改 touch；社交轮次走 SMTP 拒绝；密码不落审计/错误消息 | self | pytest < 60s | 全部通过 |
| AC-4 | example | `cd django && uv run pytest -q tests/test_outreach_views.py` | Django test client + 合成账号/目标/事实 + FakeLLM/FakeSender | 删 `data-*` 钩子必红；未登录 302；跨范围 403 不写；跨目标 touch/fact 404；重复发送 400 | self | pytest < 60s | 全部通过 |
| AC-5 | example | `bash scripts/verify_outreach_flow.sh` | 隔离临时目录 + SQLite + mock LLM 网关（含 outreach_sequence）+ curl CSRF 登录 | 非法输入 400 不落库；未确认发送 400；重复发送 400；跨范围 403 无写入；SMTP 默认关闭发送 400 无事件；LLM 网关失败 502 不落行 | self | 脚本 < 180s | exit 0，全部断言 PASS，无 500 |
| AC-6 | example | `cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .` | SQLite 测试库 + 合成数据 | 未使用导入 ruff 报错；改字段未迁移 check 报变化 | self | 命令 < 180s | 全部 exit 0；0 failed / 0 error |
| AC-7 | ui_source_audit | `UI_AUDIT_PREFIX=2026-12-28-outreach bash scripts/verify_django_ui_audit.sh source` | django/ 模板/CSS/静态/DESIGN.md（含新增 outreach 模板） | 固定 px 宽/裸色被标 drift；`transition: all` 被报 | self | audit < 60s | 报告落 `docs/reviews/2026-12-28-outreach-ui-source.md`（json），floor 与 Blocker/High 为 0 或已修复/waiver 有证据 |
| AC-8 | ui_design_audit | `UI_AUDIT_PREFIX=2026-12-28-outreach UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 bash scripts/verify_django_ui_audit.sh design` | seed 渲染的 outreach_list / outreach_new / outreach_detail 快照（含目标、事实与 4 轮序列） | 390 横向滚动被报；缺 label 输入被报 | self | audit < 180s | 6 视口截图齐全；无未处理 Blocker/High |
| AC-9 | ui_mobile_audit | 同上参数 `mobile` | 同上快照 | root font-size px / 缺 viewport 被报；固定底栏无安全区被报 | self | audit < 180s | 报告落 `docs/reviews/2026-12-28-outreach-mobile/`；无未处理 Blocker/High |
| AC-10 | ui_visual_review | 同上参数 + `UI_REVIEW_FILE=docs/reviews/2026-12-28-outreach-ui-review.md UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-outreach-ui-rubric.json ... review` + 用户本人看截图并浏览器实操确认 | `docs/reviews/2026-12-28-outreach-ui/` 6 视口截图 | 未看截图写通过判失败；缺首屏落点/accent 统计/是否通用/确认人判失败 | user | 评审 < 15 分钟 | 视觉评审报告含截图路径、六轴评分、首屏落点与 accent 统计、遗留问题与确认人；用户验收回执落盘 |

> 质量画像：`changeClasses=["deterministic","product"]`、`riskLevel="medium"`、`vcShipVersion="v8"`、`uiScope="surface"`（UI-2，沿用既有 `django/DESIGN.md` 方向 A 案卷台 · Claude 暖色修订，不重新开方向卡）；无 knowledge（无知识库消费）/无 judgment（不宣称文案质量/回复率/转化率，非目标 3）。

## 2. 模块清单（L1）

| 模块 name | 职责一句话 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 | 复用来源 | 三判据 |
|---|---|---|---|---|---|---|---|
| `outreach-domain` | 5 模型/迁移、目标与事实校验、生成版本化序列与 4 轮对齐、编辑/确认/发送/结果状态机、漏斗统计、审计 | `web-crud`（偏离：Django 模板/HTMX 既有栈） | 单测→AC-1/AC-2；联调→AC-4；E2E→AC-5 | `accounts` scoping、`audit`、`integrations.llm` | `outreach-sender`、`outreach-ui`、验收脚本 | 经验 lesson 303/301/302、资产 36/45/44/24/42/33；leads/firstcall 服务与对齐范式；无外部整轮子 | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `outreach-sender` | EmailSender 协议 + DisabledEmailSender（默认）+ SmtpEmailSender（显式开启且配置完整；stdlib smtplib；密码仅 env）+ 发送服务接线 | 不适用（适配器无 UI；协议契约由单测锁定） | 单测→AC-3；E2E→AC-5 | stdlib smtplib/email、`hrp.outreach.services`、`hrp.integrations.llm` | `outreach-ui`、金路径脚本 | 现有 LLM 适配器范式、资产 36（适配器默认关闭+可注入） | ✅ ✅ ✅ |
| `outreach-ui` | 工作台三页（`/outreach/` 列表统计筛选、`/outreach/new/` 新建、`/outreach/<pk>/` 目标/事实/4 轮卡片+编辑/确认/发送/结果记录）+ 导航/首页卡片 + seed/snapshot + DESIGN.md signature | `ui-web`（UI-2 surface；沿用 `django/DESIGN.md` warm-tactile tokens） | 行为测试→AC-4；金路径→AC-5；三把审计+视觉评审→AC-7..10 | `outreach-domain`、`outreach-sender`、`workbench` base/CSS | 顾问（浏览器）、snapshot/审计脚本 | 现有 workbench/leads 模板/CSS 组件（资产 33/28/44、lesson 301/302） | ✅ ✅ ✅ |
| `outreach-verify` | 金路径脚本 + mock 网关 outreach_sequence 节点 + UI 审计页面扩展 + 破坏验证 + 使用与验收文档 + 证据/阶段门 | 不适用（验收工具，非产品代码） | 脚本自身→AC-5；被 OC-1 独立走查复用 | 前三个模块、假网关、种子 | 作者/独立走查者/用户 | `verify_lead_mining_flow.sh`/`verify_django_ui_audit.sh` 范式、资产 20/25/26/46、lesson 303 | ✅ ✅ ✅ |

拆分维度：按纵切（领域服务 / 发送适配器 / 工作台 UI / 验收工具）；不按技术层拆。**模块库未命中**（`search_modules` 空，见调研 §2）。

### 复用清单（检索 → 决策）

见 `docs/research/2026-12-28-outreach-reuse.md` §2 与任务卡 61–65 `reuse[]`：asset 36（applied→发送/LLM 适配器默认关闭+可注入）、45（applied→AC-5 金路径范式）、44（applied→AC-4/8 模板/CSS 复用）、24（applied→AC-1 模型/服务/测试范式）、42（applied→AC-2 服务端对齐范式）、33（applied→AC-4/8 设计契约与审计钩子）、28（applied→AC-4/8 设计系统）、20（applied→AC-5 脚本退出码纪律）、46（applied→OC-1/AC-10 独立走查+阶段门+release）；lesson 303/301/302（importlib 夹具/查询渲染/用户验收），rejected asset 23（与触达无直接关系）、lesson 309（仅作反例）；外部候选 5 项全 rejected（reason 见调研 §3 与零基 JSON）。

### 模块卡：触达领域（name: `outreach-domain`）

- **scene**：顾问为目标人选录入已知事实，生成并确认 4 轮个性化触达序列，人工外发并记录发送/回复/拿到电话/拒绝，系统维护状态机与漏斗统计。
- **数据模型**（`hrp/outreach/models.py`，迁移新增 `0001_initial.py`）：
  - `OutreachTarget`：`team`(FK Team null SET_NULL related_name="outreach_targets")、`owner`(FK User null SET_NULL related_name="outreach_targets")、`created_by`(FK User null SET_NULL related_name="+")、`name`(100)、`company`(200 blank)、`position`(200 blank)、`email`(254 blank)、`linkedin_url`(500 blank)、`github_url`(500 blank)、`notes`(TextField blank)、`phone`(32 blank)、`status`(new 待触达 / active 触达中 / replied 已回复 / phone_obtained 已拿电话 / declined 已拒绝，default new)、`phone_obtained_at`(DateTime null)、`created_at`/`updated_at`；`objects = ScopedQuerySet.as_manager()`；ordering `["-updated_at","-id"]`；属性 `status_label`/`badge_class`（new→missing、active→ready、replied→generated、phone_obtained→generated、declined→stale）。
  - `OutreachFact`：`target`(FK CASCADE related_name="facts")、`title`(200)、`content`(TextField)、`source_url`(500 blank)、`credibility`(high 高/medium 中/low 低，default medium)、`created_by`(FK User null SET_NULL related_name="+")、`created_at`；ordering `["id"]`；属性 `credibility_label`。
  - `OutreachSequence`：`target`(FK CASCADE related_name="sequences")、`version`(PositiveSmallInteger default 1)、`status`(draft 草稿/confirmed 已确认/superseded 已替代，default draft)、`provider`(50 blank，模型提供方)、`input_snapshot`(JSON default dict)、`created_by`(FK User null related_name="+")、`confirmed_by`(FK User null related_name="+")、`confirmed_at`(DateTime null)、`created_at`；唯一约束 `(target, version)` `uniq_outreach_sequence_target_version`；ordering `["-version","-id"]`。
  - `OutreachTouch`：`sequence`(FK CASCADE related_name="touches")、`target`(FK CASCADE related_name="touches")、`round_no`(PositiveSmallInteger 1–4)、`day_offset`(PositiveSmallInteger：1/3/5/7)、`channel`(email 邮件/linkedin 领英/github GitHub，按轮次规格确定：轮 2 无社交链接回落 email)、`goal`(100)、`angle`(120)、`subject`(200 blank，邮件轮)、`subject_alt`(200 blank，邮件轮 A/B 备选)、`body`(TextField)、`cta`(200)、`basis`(JSON list default list，元素 `{fact_id,title,excerpt,url,credibility}`，服务端派生)、`status`(pending 待执行/sent 已发送/skipped 已停止，default pending)、`sent_at`(DateTime null)、`sent_by`(FK User null related_name="+")、`sent_via`(20 blank：manual/smtp)、`created_at`/`updated_at`；唯一约束 `(sequence, round_no)`；ordering `["sequence_id","round_no","id"]`；属性 `is_generic`（`not basis`）、`channel_label`/`status_label`。
  - `OutreachEvent`：`target`(FK CASCADE related_name="events")、`touch`(FK OutreachTouch null SET_NULL related_name="events")、`kind`(sent 已发送/reply 已回复/phone_obtained 已拿电话/declined 已拒绝)、`channel`(20 blank)、`detail`(TextField blank)、`phone`(32 blank)、`actor`(FK User null related_name="+")、`created_at`；ordering `["-created_at","-id"]`。
- **接口契约（`hrp/outreach/services.py`）**：
  - 错误：`OutreachError(message, status=400)`；发送错误 `SendError(OutreachError)`（默认 status=400，SMTP 传输失败 502）。
  - 常量（`constants.py`）：`ROUND_SPECS` 固定 4 轮：
    1. `{round_no:1, day_offset:1, channel:"email", goal:"初次触达", angle_hint:"用一条已确认事实切入，说明来意与价值，不群发感", default_cta:"如果您愿意，回复一个方便的时间，我先发一页简要介绍。"}`
    2. `{round_no:2, day_offset:3, channel:"social", goal:"换渠道跟进", angle_hint:"领英/GitHub 短消息，轻量跟进并引用同一事实", default_cta:"方便的话在这里回我一句，我发您详细一点的信息。"}`
    3. `{round_no:3, day_offset:5, channel:"email", goal:"补充价值", angle_hint:"换角度补充一条新事实或行业观察，不催问", default_cta:"如果这个方向值得聊，回复一个您方便的时间。"}`
    4. `{round_no:4, day_offset:7, channel:"email", goal:"收尾轻推", angle_hint:"礼貌收尾，给出低门槛下一步并尊重对方节奏", default_cta:"不打扰您，若之后想看机会，随时回我。"}`
    渠道推导：轮 2 默认 `linkedin`（若目标仅有 `github_url` 无 `linkedin_url` → `github`；两者皆无 → 回落 `email`）；其余轮 `email`。轮 2 若回落 email，则产出邮件标题；`channel` 仍由服务端决定，模型不能改。
    上限：`NAME_MAX=100`、`COMPANY_MAX=200`、`POSITION_MAX=200`、`EMAIL_MAX=254`、`URL_MAX=500`、`NOTES_MAX=2000`、`PHONE_MAX=32`、`FACT_TITLE_MAX=200`、`FACT_CONTENT_MAX=2000`、`ANGLE_MAX=120`、`SUBJECT_MAX=200`、`BODY_MAX=4000`、`CTA_MAX=200`、`MAX_BASIS=3`、`EXCERPT_MAX=160`；`PHONE_RE = ^[0-9+\-\s()]{3,32}$`；`EMAIL_RE = ^[^@\s]+@[^@\s]+\.[^@\s]+$`。
  - `create_target(*, user, name, company="", position="", email="", linkedin_url="", github_url="", notes="", team=None) -> OutreachTarget`：name 非空且 ≤100（否则 400「请填写目标姓名」/「姓名不能超过 100 字」）；company/position 长度校验；email 非空须匹配 `EMAIL_RE` 且 ≤254（400「邮箱格式不正确」）；linkedin_url/github_url 非空须 `http://` 或 `https://` 开头且 ≤500（400「链接必须以 http:// 或 https:// 开头」）；notes ≤2000；`owner=user`、`team=team or user.team`、`created_by=user`、status=new；审计 `outreach_target_create`（after 不含敏感键）。
  - `add_fact(*, target, user, title, content, source_url="", credibility="medium") -> OutreachFact`：title/content 非空且 ≤上限；source_url 非空须 http(s) ≤500；credibility 归一（高/high→high、中/medium→medium、低/low→low，其它 400「可信度不合法」）；审计 `outreach_fact_add`（obj=target，after fact_id/title/credibility）。
  - `delete_fact(*, target, fact_id, user) -> None`：fact 不属于 target → `OutreachError("事实素材不存在", status=404)`；删除；审计 `outreach_fact_delete`。
  - `latest_sequence(target) -> OutreachSequence | None`：`target.sequences.order_by("-version","-id").first()`。
  - `generate_sequence(*, target, user, llm=None) -> OutreachSequence`：target 状态 ∈ stopped（replied/phone_obtained/declined）→ 400「目标已停止触达，不能重新生成序列」；事实列表按 id 升序 → 快照 `[{"id": f"F{f.pk}", "title", "content", "source_url", "credibility"}]`；`input_payload = {"node":"outreach_sequence","target":{...},"facts":facts_payload,"valid_fact_ids":[...],"rounds":[{round_no,day_offset,channel,goal,angle_hint}...]}`；`llm_client = llm or get_llm_client()`；`prompts.build_prompt(input_payload)` → `llm_client.chat_json` → `alignment.align_llm_touches(raw, facts_payload, target=target, specs=round_payload)`；捕获 `(LLMError, ModelOutputError)` → `OutreachError(str(exc), status=502)`（不落行）；事务内：version=max+1；`OutreachSequence.objects.filter(target=target, status__in=["draft","confirmed"]).update(status="superseded")`；建 sequence（status=draft，provider=llm name，input_snapshot=input_payload，created_by=user）；建 4 条 touch（status=pending，basis 已由 alignment 派生）；审计 `outreach_sequence_generate`（after sequence_id/version/touch_count/provider）。
  - `edit_touch(*, target, touch_id, user, angle, subject="", subject_alt="", body, cta) -> OutreachTouch`：touch 不属于 target → 404「触达轮次不存在」；touch.sequence.status != draft 或 touch.status != pending → 400「仅草稿序列的待执行轮次可编辑」；angle/cta/body 去首尾空格后非空（400「请填写角度」/「请填写 CTA」/「请填写正文」）；邮件渠道 subject 非空（400「邮件轮次必须填写标题」）且 subject_alt 可空；社交渠道忽略传入 subject/subject_alt（清空）；字段超上限 → 400 可读（「标题不能超过 200 字」等）；保存并审计 `outreach_touch_edit`（before/after 摘要）。
  - `confirm_sequence(*, target, sequence_id, user) -> OutreachSequence`：sequence 不属于 target → 404「触达序列不存在」；target 状态 ∈ stopped → 400「目标已停止触达，不能确认序列」；sequence 必须是 target 最新版本且 status=draft（否则 400「只能确认最新草稿序列」）；置 confirmed、confirmed_by=user、confirmed_at=now；target.status new → active；审计 `outreach_sequence_confirm`。
  - `mark_touch_sent(*, target, touch_id, user) -> OutreachTouch`：touch 不属于 target → 404；`_assert_can_send(target, touch)`：target 状态 ∈ stopped → 400「目标已停止触达，不能再发送」；target.status == new → 400「请先确认序列后再发送」；touch.sequence 必须是 target 最新且已确认（否则 400「请先确认序列后再发送」）；touch.status != pending → 400「该轮次已发送或已停止，不能重复标记」（若已 sent →「该轮次已标记发送，不能重复标记」）；touch 置 sent、sent_at=now、sent_by=user、sent_via="manual"；建 `OutreachEvent(kind=sent, touch=touch, target=target, channel=touch.channel, actor=user)`；审计 `outreach_touch_sent`。
  - `send_touch_email(*, target, touch_id, user, sender=None) -> OutreachTouch`：touch 归属 404；`_assert_can_send`；touch.channel != email → 400「社交轮次不支持系统发送，请人工外发后标记已发送」；target.email 为空/非法 → 400「目标缺少有效邮箱，无法发送邮件」；`sender = sender if sender is not None else get_email_sender()`；`sender.send(to=target.email, subject=touch.subject, body=touch.body)`，捕获 `SendError` → `OutreachError(exc.message, status=exc.status)`（不写事件/不改状态）；成功后置 sent、sent_via="smtp"、建 sent 事件、审计 `outreach_touch_email_sent`（不记密码）。
  - `record_reply(*, target, user, note="") -> OutreachEvent`：target 状态 ∈ (phone_obtained, declined) → 400「目标已结束触达，不能再记录回复」；置 status=replied；停止所有 pending touch（`target.touches.filter(status="pending").update(status="skipped")`）；建 event(kind=reply, detail=note[:500], actor=user)；审计 `outreach_reply`。
  - `record_phone_obtained(*, target, user, phone, note="") -> OutreachEvent`：phone strip 后须匹配 `PHONE_RE`（400「请填写有效的电话号码（3–32 位数字/空格/+/-/括号）」）；target 状态 == declined → 400「目标已拒绝，不能记录拿到电话」；停止所有 pending touch；置 target.phone=phone、status=phone_obtained、phone_obtained_at=now；建 event(kind=phone_obtained, phone=phone, detail=note[:500], actor=user)；审计 `outreach_phone_obtained`。
  - `record_declined(*, target, user, note="") -> OutreachEvent`：target 状态 == phone_obtained → 400「已拿到电话的目标不能标记拒绝」；停止所有 pending touch；置 status=declined；建 event(kind=declined, detail=note[:500], actor=user)；审计 `outreach_declined`。
  - `target_stats(user) -> dict`：`total/new/active/replied/phone_obtained/declined/conversion_rate`（conversion_rate = round(phone_obtained / total * 100, 1) 若 total>0 否则 0.0；仅统计 `for_user` 可见记录，**观察性指标非基准**）；`targets_queryset(user, *, status="", q="")`（`OutreachTarget.objects.for_user(user).filter(...)`，q 匹配 name/company/position/email/phone，非法 status 忽略）；`latest_events(target, limit=5)`。
- **对齐口径（`hrp/outreach/alignment.py`，lesson 285/42）**：
  - 模型输出必须是 `{"touches":[...]}` 且 list 长度恰为 4，每项 dict，`round_no` 去重后恰为 {1,2,3,4}，否则 `ModelOutputError`（消息含「模型返回的触达序列结构不合法」）。
  - 按服务端 `specs` 固定映射 round_no→day_offset/channel/goal（忽略模型给的同名字段）；`target` 社交链接决定轮 2 渠道（由服务端传入 specs）。
  - 内容字段：`angle` trim 截断 120（空则用 spec goal 作 fallback?——不：要求模型给角度，空则回退 `goal`）、`cta` trim 截断 200（空则回退 spec.default_cta）；邮件轮（或轮 2 回落 email）：`subject` trim 必填且截断 200（空 → `ModelOutputError`「邮件轮次缺少标题」），`subject_alt` trim 截断 200（可空），`body` trim 必填且截断 4000（空 → `ModelOutputError`「触达轮次缺少正文」）；社交轮：`subject`/`subject_alt` 置空，`body` trim 必填截断 4000（空 → `ModelOutputError`）。
  - 依据：读取模型 `basis_fact_ids`（若为字符串则视为单元素；其它类型视为空）；只保留 ∈ 输入事实白名单的 ID（保序去重、最多 `MAX_BASIS` 条）；每条由服务端从事实快照派生 `{fact_id, title, excerpt: content[:160], url: source_url, credibility}`（模型给的标题/摘要/URL/内容一律不采用）；无有效 ID → `basis=[]`（UI 显示「通用」）。
  - 模型输出里的 `status`/`sent`/`confirmed`/`sequence_status` 等状态字段一律忽略；返回 `[{round_no, day_offset, channel, goal, angle, subject, subject_alt, body, cta, basis}]`，服务端恒以 `status=pending` + sequence `status=draft` 落库。
- **提示词（`hrp/outreach/prompts.py`）**：`OUTREACH_SEQUENCE_SYSTEM` 约束「固定 4 轮只能填内容；只能引用输入 facts/valid_fact_ids；不得编造事实或经历；不得声称已发送/已确认；无事实时用通用表达且 basis_fact_ids=[]；只输出 JSON」；user 固定 `NODE_KEY: outreach_sequence` + `INPUT_JSON:`；输出结构 `{"touches":[{"round_no":1,"angle":"...","subject":"...","subject_alt":"...","body":"...","cta":"...","basis_fact_ids":["F1"]}, ...]}`。
- **files**：`hrp/outreach/{__init__,apps,constants,errors,models,alignment,prompts,sender,services,admin}.py`、`hrp/outreach/migrations/0001_initial.py`、`config/settings/base.py`（`LOCAL_APPS` 加 `hrp.outreach`）、`hrp/integrations/llm.py`（`FakeLLMClient._build_outreach_sequence`）。
- **depends / consumers**：依赖 `accounts.services.assert_can_access`、`accounts.scoping.ScopedQuerySet`、`audit.log_event`、`integrations.llm`；消费方为 `outreach-sender`、`outreach-ui`、mock 网关、验收脚本。
- **useWhen / avoidWhen**：对尚未拿到电话的目标人选做多轮文字触达编排时用；已有电话可直接进入首轮沟通/案件链路，不走触达；不做社交平台自动化。
- **standardCard**：`web-crud`（偏离：Django 模板/HTMX，不引 SPA）；requiredVerification：单测→AC-1/AC-2；路由/视图→AC-4；E2E→AC-5；首次使用→OC-1；UI→AC-7..10。
- **testLayers**：L1 模块契约（pytest：模型校验/状态机/对齐/发送适配器）；L2 联调（FakeLLM + FakeSender + views）；L3 场景 E2E（隔离金路径脚本）；L3.5 真实任务走查（OC-1：用户 + fresh-agent）。
- **acceptance**：AC-1、AC-2、AC-4、AC-6。
- **failureMode**：目标/事实非法输入 → 400 中文且不落库；生成网关失败/模型结构非法 → 502 中文且不落半成品 sequence/touch；未确认/重复/停止后发送 → 400 可读且无副作用；跨范围 → 403 + `permission_denied` 审计；跨目标 touch/fact → 404；SMTP 默认关闭/配置不完整 → 400 可读且无事件；SMTP 发送失败 → 502 且不改 touch/不写 sent 事件。

### 模块卡：发送适配器（name: `outreach-sender`）

- **scene**：邮件轮次可选择由系统 SMTP 发送（默认关闭）；社交轮次永远只能人工外发后标记。
- **contract**（`hrp/outreach/sender.py`）：
  - `EmailSender` 协议：`name: str`；`send(*, to: str, subject: str, body: str) -> None`，失败抛 `SendError`。
  - `DisabledEmailSender(name="disabled", reason="")`：默认发送器；`send` 恒抛 `SendError(message, status=400)`，消息含「邮件发送默认关闭」/原因说明；不产生任何 DB 写入。
  - `SmtpEmailSender(name="smtp", *, host, port, username="", password="", use_tls=True, from_addr="", timeout=10.0)`：stdlib `smtplib.SMTP` + `email.message.EmailMessage`；`use_tls` 时 `starttls()`；有 username 时 `login`；`send_message`；`quit`；异常 `(OSError, smtplib.SMTPException)` → `SendError("SMTP 发送失败，请检查配置或稍后重试", status=502)`（异常消息不携带密码/服务器响应正文）。
  - `get_email_sender() -> EmailSender`：仅当 `HRP_OUTREACH_SEND_ENABLED` 去空白后等于 `"1"` 且 `HRP_SMTP_HOST`、`HRP_SMTP_FROM` 非空、`HRP_SMTP_PORT` 可转 1–65535 整数时返回 `SmtpEmailSender`；否则返回 `DisabledEmailSender`（flag=1 但配置不完整时 reason 说明「配置不完整，按关闭处理」）；env：`HRP_OUTREACH_SEND_ENABLED`、`HRP_SMTP_HOST`、`HRP_SMTP_PORT`（默认 587）、`HRP_SMTP_USER`、`HRP_SMTP_PASSWORD`、`HRP_SMTP_USE_TLS`（默认 1，`0/false/no/off` 关闭）、`HRP_SMTP_FROM`、`HRP_SMTP_TIMEOUT`（默认 10）；密码只从 env 读取，不落库、不打印、不写审计/错误消息。
- **files**：`hrp/outreach/sender.py`；`hrp/outreach/services.py`（`send_touch_email` 接线）；`tests/test_outreach_sender.py`。
- **depends / consumers**：stdlib `smtplib`/`email`/`os`；被 `services.send_touch_email` 与视图/金路径脚本消费。
- **useWhen / avoidWhen**：只有顾问显式选择系统发邮件且运维显式配置 env 时才启用；社交轮次/默认人工外发场景不走发送器。
- **standardCard**：不适用（适配器无 UI；协议契约由单测锁定）。
- **testLayers**：L1 单测（Disabled 默认/flag=1 缺配置/flag=1 完整环境返回 SmtpEmailSender/密码仅 env/注入 fake sender 成功与失败路径）；L2 视图（send-email 默认关闭 400 无事件）；L3 金路径（默认关闭 400）；L3.5 走查（文档说明默认人工外发）。
- **acceptance**：AC-3、AC-5。
- **failureMode**：默认关闭 → 400 可读「邮件发送默认关闭，请人工外发后标记已发送」且无事件；SMTP 失败 → 502 可读且无事件/不改 touch；社交轮次 → 400。

### 模块卡：触达工作台 UI（name: `outreach-ui`）

- **scene**：顾问在 `/outreach/` 查看目标库与漏斗统计、在 `/outreach/new/` 新建目标、在 `/outreach/<pk>/` 管理事实与 4 轮序列并记录结果。
- **contract**（视图 `hrp/workbench/outreach_views.py`；路由 `hrp/workbench/urls.py`；模板 `hrp/workbench/templates/workbench/outreach_{list,new,detail}.html`）：
  - 路由（`app_name = "workbench"`）：
    - `outreach/` → `outreach_list`（`OutreachListView`）
    - `outreach/new/` → `outreach_new`（`OutreachNewView`，GET 渲染表单 / POST 创建→302 `/outreach/<pk>/?notice=target_created`）
    - `outreach/<int:pk>/` → `outreach_detail`（`OutreachDetailView`）
    - `outreach/<int:pk>/facts/add/` → `outreach_fact_add`（POST → 302 `?notice=fact_add`）
    - `outreach/<int:pk>/facts/<int:fact_id>/delete/` → `outreach_fact_delete`（POST → 302 `?notice=fact_delete`）
    - `outreach/<int:pk>/generate/` → `outreach_generate`（POST → 302 `?notice=generate`）
    - `outreach/<int:pk>/touches/<int:touch_id>/edit/` → `outreach_touch_edit`（POST → 302 `?notice=touch_edit`）
    - `outreach/<int:pk>/sequences/<int:sequence_id>/confirm/` → `outreach_sequence_confirm`（POST → 302 `?notice=confirm`）
    - `outreach/<int:pk>/touches/<int:touch_id>/send/` → `outreach_touch_send`（POST 人工标记已发送 → 302 `?notice=sent`）
    - `outreach/<int:pk>/touches/<int:touch_id>/send-email/` → `outreach_touch_email_send`（POST SMTP 发送 → 302 `?notice=email_sent`）
    - `outreach/<int:pk>/reply/` → `outreach_reply`（POST → 302 `?notice=reply`）
    - `outreach/<int:pk>/phone/` → `outreach_phone`（POST → 302 `?notice=phone_obtained`）
    - `outreach/<int:pk>/decline/` → `outreach_decline`（POST → 302 `?notice=declined`）
    - 动作 URL 均 `login_required`（302 登录）+ CSRF；`_OutreachAccessMixin.get_target(pk, action)`：404 if missing，`assert_can_access`（403 + `permission_denied` 审计）；跨目标 touch/fact 由服务层 404 并渲染详情错误横幅 404。
  - 通知文案 `OUTREACH_NOTICES`：`target_created`「目标已创建，请先补充事实素材再生成触达序列。」、`fact_add`「事实素材已添加。」、`fact_delete`「事实素材已删除。」、`generate`「已生成 4 轮触达序列草稿，请检查/编辑后确认。」、`touch_edit`「触达轮次已保存。」、`confirm`「序列已确认，目标进入触达中；可人工外发后标记已发送。」、`sent`「已标记该轮为已发送。」、`email_sent`「已通过已配置邮箱发送并记录。」、`reply`「已记录回复，剩余待执行轮次已停止。」、`phone_obtained`「已记录拿到电话，目标完成转化，剩余轮次已停止。」、`declined`「已记录拒绝，剩余待执行轮次已停止。」。
  - 列表 `/outreach/`：4 统计卡（目标总数含「新建目标」主按钮 / 触达中 / 已回复 / 已拿电话 + 转化率文字「已拿电话 X / 目标 Y（Z%）」）→ 筛选（状态下拉 + 关键词 search + 筛选按钮）→ 表格（姓名/公司/职位、联系方式徽标（邮箱/领英/GitHub/电话）、状态徽标、最新序列进度（草稿/已确认 + 已发送 n/4）、负责人、打开目标；`data-target-id`/`data-target-status`；≤48rem `data-table--stack` 字段行卡片）→ 空态说明 + 新建按钮。
  - 新建 `/outreach/new/`：面包屑 → 表单面板（`data-target-form`）字段：姓名*、公司、职位、邮箱、领英链接、GitHub 链接、备注；提交「创建目标」+ 返回列表；错误 400 `.form-errors[role=alert]` 重渲染保留已填内容。
  - 详情 `/outreach/<pk>/`：面包屑 → 目标面板（`data-target-id`/`data-target-status`，姓名 + 状态徽标；meta-list：公司/职位/邮箱/领英/GitHub/电话 `data-phone`/负责人/备注；结果记录区：`data-reply-form`（备注 + 记录回复）、`data-phone-form`（电话必填 + 备注 + 记录拿到电话）、`data-decline-form`（备注 + 记录拒绝）；目标停止时隐藏表单并显示停止说明）→ 事实素材面板（`data-fact-form` 添加事实：标题/内容/来源链接/可信度；事实列表 `data-fact-id` 每条含可信度徽标/标题/内容/来源链接/`data-fact-delete-form` 删除）→ 生成面板（`data-generate-form` 按钮「生成多轮触达序列」/「重新生成序列」+ 固定节奏说明 D1 邮件 → D3 领英/GitHub → D5 邮件 → D7 邮件；目标停止时隐藏表单显示停止说明）→ 最新序列面板（`data-sequence-id`/`data-sequence-status`/`data-sequence-version`：版本徽标/模型提供方/状态徽标；草稿显示 `data-sequence-confirm-form`「确认序列」；已确认显示已确认人/时间）→ 4 轮触达卡片（`data-touch` + `data-touch-id`/`data-touch-round`/`data-touch-channel`/`data-touch-day`/`data-touch-status`：头部「第 N 轮 · D{day_offset} · 渠道 · 目标」+ 状态徽标；草稿待执行轮显示编辑表单 `data-touch-edit-form`（角度、邮件轮显示标题与备选标题、正文 textarea、CTA、保存）；非草稿/已发送显示只读角度/标题（+备选）/正文/CTA/依据列表 `data-touch-basis`（每条：标题 + 摘要 + 来源链接；空时 `<span class="badge badge--missing" data-basis-generic>通用（无事实依据）</span>`）；已确认且目标触达中且待执行显示 `data-touch-send-form`「标记已发送」与 `data-touch-email-send-form`「SMTP 发送邮件（默认关闭）」（仅邮件轮显示）；skipped 显示「已停止」说明）→ 历史版本列表（`data-sequence-history` 版本/状态/时间）。
  - 导航与首页：`base.html` `#rail-links` 新增「触达」链接（`/outreach/`，`outreach_*` 路由下 `aria-current="page"`）；`home.html` 新增「触达目标」卡片（可见目标数 / 已拿电话数 + 「打开触达工作台」入口）。
  - 样式：`workbench.css` 末尾追加 token-only 类 `.outreach-stats`/`.outreach-filters`/`.outreach-meta`/`.outreach-actions`/`.outreach-subgrid`/`.outreach-touch*`/`.outreach-basis*`/`.outreach-edit`（无裸色/裸 px 字号/裸圆角/固定像素宽度/`transition: all`），复用 `panel`/`cards`/`stat`/`field`/`form`/`btn`/`badge`/`meta-list`/`chain-actions`/`chain-list`/`table-wrap`/`data-table--stack`/`crumbs`/`placeholder-note`/`form-errors`/`empty-state`。
- **files**：`hrp/workbench/outreach_views.py`、`hrp/workbench/urls.py`、`hrp/workbench/views.py`（`HomeView` 触达计数）、`hrp/workbench/templates/workbench/{base,home,outreach_list,outreach_new,outreach_detail}.html`、`hrp/static/workbench/css/workbench.css`、`hrp/workbench/management/commands/{seed_demo,render_ui_snapshots}.py`、`django/DESIGN.md`、`tests/test_outreach_views.py`。
- **depends / consumers**：`outreach-domain`、`outreach-sender`、`workbench` base/CSS；被顾问、snapshot 与 UI 审计脚本消费。
- **useWhen / avoidWhen**：桌面/移动浏览器操作目标库与序列工作区；不替代人工外发（社交/邮件均按顾问节奏手动执行）。
- **standardCard**：`ui-web`（UI-2 surface）；requiredVerification 落：行为测试→AC-4；联调/金路径→AC-5；UI 三把审计→AC-7/8/9；视觉评审+用户验收→AC-10；首次使用→OC-1。
- **testLayers**：L1（views 单测 + 权限/状态机分支/钩子）；L2（FakeLLM+FakeSender 端到端视图链路）；L3（金路径脚本）；L3.5（用户浏览器实操 + fresh-agent 独立走查）。
- **acceptance**：AC-4、AC-5、AC-7、AC-8、AC-9、AC-10、OC-1。
- **failureMode**：创建/事实校验错误 400 横幅保留输入；生成网关失败 502 横幅不清空已有序列/事实；未确认/重复/停止后发送 400 横幅；跨范围 403/404；跨目标 touch/fact 404 横幅；SMTP 默认关闭 400 可读横幅且无发送事件。

### 模块卡：触达验收工具（name: `outreach-verify`）

- **scene**：隔离环境真实 HTTP 验收、UI 审计页面扩展、使用与验收文档、独立走查入口。
- **contract**：
  - `scripts/mock_llm_gateway.py`：`build_chain_payload` 识别 `node == "outreach_sequence"` → `build_outreach_sequence_payload(payload)`：从 `INPUT_JSON.rounds/facts/valid_fact_ids` 生成 4 条 touches（邮件轮含 subject/subject_alt、社交轮无标题、正文引用事实或通用、cta），其中一轮故意附带白名单外 `F999` 与被截断场景的长文本/非法状态字段供对齐过滤；固定返回 JSON `{"touches":[...]}`。
  - `scripts/verify_outreach_flow.sh`：隔离临时目录/SQLite/随机端口/mock 网关/curl 登录 CSRF；覆盖：未登录 `/outreach/` 与 POST 302 无写入 → 登录 → 新建目标非法邮箱 400 不落库 → 合法创建 302 → 目标列表/详情钩子 → 无事实生成 4 轮依据为空（通用）→ 添加事实 → 重新生成 4 轮（`data-touch-round` 1..4、D1/D3/D5/D7、渠道 email/social、依据 `data-touch-basis` 含事实标题+服务端派生且 `F999`/幻觉文本不出现）→ 编辑一轮 302 并重读持久化 → 确认序列 302 状态 active → 负例未确认前发送 400（另建目标）→ 标记第 1 轮发送 302 → 重复发送 400 → SMTP 默认关闭 send-email 400 无 sent 事件 → 记录回复（另建目标验证 skipped）→ 记录拿到电话（号码必填校验 400、成功后 status phone_obtained、phone 保存、剩余 pending→skipped、再次发送 400）→ 列表/首页统计出现拿到电话计数 → 负例跨范围账号 403 + 审计无写入、跨目标 touch 404、网关失败 502 无新增 sequence/touch、server.log 无 500；exit 0 全 PASS。
  - `scripts/verify_django_ui_audit.sh`：支持 `UI_SNAPSHOT_WITH_OUTREACH=1` → 给 `render_ui_snapshots` 传 `--with-outreach`（`UI_AUDIT_PAGES` 已支持）。
  - `docs/outreach/使用与验收.md`：场景/入口/操作步骤/命令/env/边界/验收清单/独立走查入口；`docs/decisions.md` 追加 D34；`docs/reviews/2026-12-28-outreach-*.md/json` 与截图。
- **files**：`scripts/mock_llm_gateway.py`、`scripts/verify_django_ui_audit.sh`、`scripts/verify_outreach_flow.sh`、`docs/outreach/使用与验收.md`、`docs/decisions.md`、`docs/reviews/2026-12-28-outreach-*`。
- **depends / consumers**：前三个模块、`verify_lead_mining_flow.sh` 范式；被作者、独立走查者与用户使用。
- **useWhen / avoidWhen**：任何改动 outreach 模块后跑金路径与全量工程门；真实 SMTP/社交平台操作不在脚本内。
- **standardCard**：不适用（验收工具）；requiredVerification 落 AC-5/AC-7..10。
- **testLayers**：脚本自检（bash -n + 实跑）；被 `tests/test_outreach_*.py` 与独立走查复用。
- **acceptance**：AC-5、AC-7、AC-8、AC-9、AC-10、OC-1。
- **failureMode**：脚本任一断言失败即 `exit 1` 并打印响应片段；mock 网关无法识别场景返回 400 可读错误；临时目录 `trap` 清理。

## 3. 组件与数据流（L2）

- 模块内部交互：`outreach_new` 视图 → `services.create_target` → `OutreachTarget` + 审计。`outreach_detail` 视图 → `services.add_fact/delete_fact` → `OutreachFact` + 审计。`outreach_generate` 视图 → `services.generate_sequence` → `prompts.build_prompt` → `get_llm_client().chat_json` → `alignment.align_llm_touches`（结构/轮次/依据白名单/派生/截断）→ 单事务写 `OutreachSequence` + 4 `OutreachTouch` + 审计。`outreach_touch_edit` → 草稿编辑校验 → 保存 + 审计。`outreach_sequence_confirm` → 状态机确认 + target new→active + 审计。`outreach_touch_send` → 状态机标记 sent + `OutreachEvent(sent)` + 审计。`outreach_touch_email_send` → `sender.get_email_sender().send` → 成功后同标记 sent（sent_via=smtp）+ 事件 + 审计；失败不写。`outreach_reply/phone/decline` → 停止 pending touches + `OutreachEvent` + target 状态/电话 + 审计。
- 跨模块数据流：`outreach-domain` ← `accounts`（scoping/assert_can_access）与 `audit`；`outreach-sender` ← env（`HRP_OUTREACH_SEND_ENABLED`/`HRP_SMTP_*`）；`outreach-ui` → `outreach-domain`/`outreach-sender`（只通过 services，不直接写模型）；`outreach-verify` → 全部（隔离环境）。与既有 `leads`/`firstcall`/`cases` 无写入耦合（独立工作台，不改旧链路）。
- 外部依赖边界：DB（SQLite/PostgreSQL，全部经 ORM/迁移）；网络仅 `OpenAICompatibleClient`（env 切换，默认 FakeLLM）与 `SmtpEmailSender`（默认禁用）；模型输出不可信，全部经 `alignment` 对齐；社交平台零访问、零抓取；无文件系统写入（除测试/脚本临时目录）。

## 4. 场景与验收（L3）

| 场景 id | 类型 | WHEN | THEN | 承接模块 | 验收断言 |
|---|---|---|---|---|---|
| S-01 | 正常 | 顾问在 `/outreach/new/` 填写姓名/公司/职位/邮箱/领英/GitHub 并提交 | 302 到详情 `?notice=target_created`，目标 `new` 落库，列表出现该目标 | outreach-domain/ui | AC-1/AC-4/OC-1 |
| S-02 | 异常 | 新建目标姓名为空 / 邮箱非法 / 链接非 http(s) | 400 可读中文横幅保留输入，不落库 | outreach-domain/ui | AC-1/AC-4 |
| S-03 | 正常 | 详情添加事实素材（标题/内容/来源链接/可信度）并删除一条 | 事实落库并显示可信度/来源链接/内容；删除后消失；审计留痕 | outreach-domain/ui | AC-1/AC-4 |
| S-04 | 正常 | 无事实时点「生成多轮触达序列」 | 生成 draft v1 + 4 轮（D1 邮件/D3 社交或回落邮件/D5 邮件/D7 邮件），每轮 `basis=[]` 且页面标「通用」 | outreach-domain/ui | AC-2/AC-4/OC-1 |
| S-05 | 正常 | 有事实时重新生成 | draft v2 生成，旧 v1 变 `superseded` 保留可查；依据只来自白名单事实并由服务端派生标题/摘要/URL | outreach-domain | AC-1/AC-2/AC-4 |
| S-06 | 异常（对抗） | 模型返回缺轮次/重复轮次/缺邮件标题/缺正文/非对象/非 JSON | 502 可读中文，不新增 sequence/touch 行，已有历史保留 | outreach-domain/adapters/ui | AC-2/AC-5 |
| S-07 | 异常（对抗） | 模型返回 `basis_fact_ids` 含白名单外 ID（如 F999）/自造依据文本/`status:"confirmed"`/`sequence_status:"confirmed"` | 白名单外 ID 丢弃；依据文本只用服务端派生；sequence 恒 draft、touch 恒 pending；模型无法自动确认/发送 | outreach-domain | AC-2 |
| S-08 | 边界 | 社交轮（轮 2）模型给 title 字段 | 社交轮忽略标题（subject/subject_alt 清空）；社交链接缺失时按目标链接回落 linkedin→github→email | outreach-domain | AC-2 |
| S-09 | 正常 | 草稿中编辑第 1 轮（角度/标题/备选/正文/CTA）并保存 | 编辑持久化，页面/DB 反映新值；审计记录 before/after | outreach-domain/ui | AC-1/AC-4/OC-1 |
| S-10 | 边界 | 编辑已确认序列的轮次 / 编辑非最新序列 | 400 可读「仅草稿序列的待执行轮次可编辑」，不落库 | outreach-domain | AC-1/AC-4 |
| S-11 | 正常 | 点「确认序列」 | 最新 draft→confirmed，目标 new→active；页面显示已确认与发送按钮 | outreach-domain/ui | AC-1/AC-4/OC-1 |
| S-12 | 正常 | 确认后点「标记已发送」第 1 轮 | touch→sent（sent_at/sent_by/sent_via=manual），生成 `OutreachEvent(sent)`；重复标记第 1 轮 400 且事件数不增 | outreach-domain/ui | AC-1/AC-4/AC-5/OC-1 |
| S-13 | 异常 | 未确认序列直接标记发送；或目标 new 时发送 | 400 可读，touch 仍 pending、事件不增 | outreach-domain/ui | AC-1/AC-4/AC-5 |
| S-14 | 正常 | 记录回复（备注） | target→replied，剩余 pending 轮次全部 skipped，事件 reply 落库；之后发送 400 | outreach-domain/ui | AC-1/AC-4/AC-5 |
| S-15 | 正常 | 记录拿到电话并填号码 | target→phone_obtained，phone/phone_obtained_at 保存，剩余 pending→skipped，事件 phone_obtained 落库；之后发送/生成 400；列表/首页统计更新 | outreach-domain/ui | AC-1/AC-4/OC-1 |
| S-16 | 异常 | 记录拿到电话不填号码 / 号码非法（含字母或过短）/ 目标已拒绝再记录拿电话 | 400 可读，不落库不改状态 | outreach-domain/ui | AC-1/AC-4/AC-5 |
| S-17 | 正常 | 记录拒绝 | target→declined，剩余 pending→skipped，事件 declined；之后发送 400 | outreach-domain | AC-1/AC-4 |
| S-18 | 正常/安全 | 邮件轮点击「SMTP 发送邮件」在默认配置下 | 400 可读「邮件发送默认关闭…」，不产生 sent 事件、touch 仍 pending；社交轮返回 400「社交轮次不支持系统发送」 | outreach-sender/ui | AC-3/AC-4/AC-5 |
| S-19 | 权限 | 未登录 GET/POST `/outreach/*` | 302 到登录页且无写入 | outreach-ui | AC-4/AC-5 |
| S-20 | 权限 | 跨数据范围账号访问/操作他组目标；跨目标 touch/fact 操作 | 403 + `permission_denied` 审计 + 无写入；跨目标 touch/fact 404 | outreach-domain/ui | AC-4/AC-5 |
| S-21 | 边界 | 记录已拿电话后，列表/首页漏斗统计 | 目标总数/触达中/已回复/已拿电话/观察性转化率正确；越权账号不可见 | outreach-domain/ui | AC-1/AC-4/AC-5/OC-1 |
| S-22 | 首次使用（冷启动） | 非作者按 `docs/outreach/使用与验收.md` 在隔离环境用 `seed_demo` + 浏览器从 `/outreach/` 走新建→加事实→生成→编辑→确认→标记发送→记录拿到电话→查看停止与统计 | ≤12 步、≤5 分钟内完成，页面无 500，用户确认通过；fresh-agent docs_only 独立走查复验通过 | 全部 | OC-1 |
| S-23 | 视觉/可访问 | 390/768/1280/1440 六视口渲染 outreach_list/outreach_new/outreach_detail；键盘/tab 与 200% 字号 | 无横向滚动、label 关联、触控 ≥44px、三把审计 0 未处理 Blocker/High；视觉评审+用户验收通过 | outreach-ui | AC-7/8/9/10 |

**上线才暴露的问题（必答）**

| 问题 | 答案 / 落点 |
|---|---|
| 数据迁移 | 新增迁移 `hrp/outreach/migrations/0001_initial.py`（5 模型）；`migrate --noinput` + `makemigrations --check --dry-run` 纳入 AC-6；不改旧表。 |
| 配置与密钥 | 全部 env：`HRP_LLM_BASE_URL/API_KEY/MODEL/TIMEOUT`（既有，默认 FakeLLM）、`HRP_OUTREACH_SEND_ENABLED`（默认 0）、`HRP_SMTP_HOST/PORT/USER/PASSWORD/USE_TLS/FROM/TIMEOUT`；SMTP 密码只从 env 读、不落库/不打印/不写审计；默认 DisabledEmailSender；无 `.env` 硬编码。 |
| 外部回调/重试幂等 | 无外部回调；生成按 version 递增不覆盖历史；标记发送按 touch 状态幂等（重复 400）；记录结果按 target 状态机拒绝非法转移；SMTP 失败不写事件可安全重试。 |
| 冷启动/初始化 | `manage.py migrate` + `seed_demo`（幂等注入演示目标与 2 条事实）；首次使用场景 S-22 + `docs/outreach/使用与验收.md`；首次生成无需事实也可走「通用」路径。 |
| 运行中旧实例/重启 | 改静态资源/CSS/模板/新增 app 后需重启 runserver（开发 `--noreload` 场景）；验收脚本每次起隔离 runserver 并烟测 `/outreach/` 返回 200、无 500；UI 审计快照重新渲染新页面（`UI_SNAPSHOT_WITH_OUTREACH=1`）并跑三把审计确认 0 console error/0 横向滚动；已存在的 outreach 数据与旧会话 session 兼容（新增表不改旧表）。 |
| 权限/鉴权 | 所有页面/动作 `LoginRequiredMixin` + `_OutreachAccessMixin.get_target`（404→`assert_can_access` 403+审计）；touch/fact 按 `(target, id)` 归属校验 404；`OutreachTarget.objects.for_user` 列表/统计/首页按 `data_scope` 过滤。 |
| 数据边界（空/超长/并发） | 空姓名/空事实标题内容/空正文 400；各字段上限见 constants；电话格式 `PHONE_RE`；生成版本唯一约束 `(target, version)` 兜底 `IntegrityError` → 400 可重试；模型输出超长字段截断；并发两次确认/发送以 `transaction.atomic` + 行读取校验为准（第二次 400）。 |

## 5. 13 项一致性自检

| # | 检查项 | 结果（过/缺） | 说明 |
|---|---|---|---|
| 1 | 顶层成功标准有模块承接 + 含结果型 SC | 过 | SC-0 结果型 OC-1 由 outreach-domain/sender/ui/verify 承接；SC-1..3 工件型对应 AC-1..10；changeClasses/riskLevel 已声明。 |
| 2 | 结果契约 active（stage_target/originalRef/OC 齐全） | 过 | 契约 #69 active，phase `2026-12-28-outreach`，stageTarget=deliverable，OC-1 字段齐全，与原方案对照已写；口述 20–30% 按待核口述不作承诺。 |
| 3 | 每个模块三判据 | 过 | 4 模块均单一能力/一会话/依赖可 mock（LLM 可注入 Fake、sender 可注入 fake、邮箱/社交零外部调用）。 |
| 4 | 每个模块有接口契约 | 过 | services/sender/UI 路由与 `data-*` 钩子/verify 脚本契约均写入模块卡。 |
| 5 | 跨模块契约有消费方与测试 | 过 | outreach-domain→sender/UI/脚本；测试 AC-1..5 + 金路径承接。 |
| 6 | 每个场景有模块与验收断言 | 过 | S-01..S-23 全映射模块 + AC/OC。 |
| 7 | 场景含首次使用/冷启动 | 过 | S-22：非作者按 `docs/outreach/使用与验收.md` 隔离环境走查（OC-1），fresh-agent docs_only 复验。 |
| 8 | 非功能有落点 | 过 | 性能/安全/数据可靠性/可观测见 L0 非功能各条。 |
| 9 | 失败模式有降级/处理 | 过 | 每模块 failureMode 非空（400/403/404/502 与幂等/无副作用）。 |
| 10 | 选型有标准卡且 requiredVerification 落地 | 过 | outreach-domain=`web-crud`、outreach-ui=`ui-web`（UI-2 surface，沿用 DESIGN.md），requiredVerification 逐条落到 testLayers 与 AC；sender/verify 写明不适用理由。 |
| 11 | 每模块有测试层级与验收命令 | 过 | qualityPlan 覆盖 OC-1 + AC-1..10：oracleType/method/data/negativeControls(≥1)/independence/bound/passRule 齐全；OC-1 by user+独立走查；routeCard L3/executionMode=mixed/uiScope=surface；UI-2 方向沿用既有 DESIGN.md（D22/D23 用户已选，不重开方向卡）并写质感/动效、视口矩阵含 1280、布局预算、区域×状态清单。无 knowledge/judgment。 |
| 12 | 上线才暴露清单已答 | 过 | 迁移/配置密钥/幂等/冷启动/运行中旧实例重启/权限/数据边界 7 项已答（含重启后烟测新路由 200 + 审计截图）。 |
| 13 | 复用有落点 + 不跨阶段宣称 | 过 | 复用清单到 id 级（lesson 303/301/302 + 资产 36/45/44/24/42/33/28/20/46）均 applied 带 convertedTo；rejected 项带 reason；零基比较已通过（winner=自研）；本轮不跨阶段宣称，等阶段门通过后交付。 |

## 6. UI-2 视觉与量测补充（沿用既有方向，不重开方向卡）

- **方向**：A 案卷台 · Claude 暖色修订（macro `workbench`、style `warm-tactile`、pairing `news-public`、signature `content-crossfade`）；只追加 outreach 三页与首页卡片/导航，不改变既有 tokens 与组件语义。
- **质感与动效**：纸面色面 `--color-surface`、墨色正文、陶土色 `--color-accent` 仅作主按钮/焦点/强调；沿用 120/200/280ms 动效 token 与 reduced-motion 归零；不新增自定义动效。
- **布局预算**：列表页 4 统计卡（`auto-fit minmax` 换行）、筛选表单可换行、表格 `.table-wrap` + `.data-table--stack`；详情页 4 轮卡片单列堆叠、依据列表可换行、编辑表单字段 `min-inline-size: 0`；390 宽度无根文档横向滚动，触控目标 ≥44px，`label for` 全关联，焦点环 2px `--color-border-focus`。
- **区域 × 状态清单**：
  - 列表：有数据/空态/筛选无结果/不同状态徽标/最新序列草稿/已确认/已停止。
  - 新建：初始/错误 400 保留输入/提交成功。
  - 详情：无事实/有事实；无序列/草稿序列（可编辑+确认）/已确认序列（可发送）/已发送轮次/已停止（replied/phone_obtained/declined）/历史版本；错误横幅/通知横幅。
- **截图与审计**：三页 360/390/768/1024/1440/1920 六视口截图于 `docs/reviews/2026-12-28-outreach-ui/<page>/`，mobile-audit 于 `docs/reviews/2026-12-28-outreach-mobile/`；源码审计 `docs/reviews/2026-12-28-outreach-ui-source.md/.json`；六轴评审 `docs/reviews/2026-12-28-outreach-ui-review.md` + `docs/reviews/2026-12-28-outreach-ui-rubric.json`（用 `verify_django_ui_audit.sh review` 校验）。
