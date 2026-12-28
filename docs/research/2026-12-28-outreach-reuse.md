---
status: current
date: 2026-12-28
phase: 2026-12-28-outreach
project_id: 103
---

# 复用调研与落地方案：触达 / 拿电话（邮箱 + 领英/GitHub 多轮个性化触达） · 2026-12-28

> 输入：用户 2026-12-28 指令「场景：触达/拿电话（邮箱、领英/GitHub 等多轮个性化触达）——行业有标杆（美国一家公司做到 20–30% 拿到电话），但团队尚未跑通，先充分理解这个场景的需求 背景 目标，调用 VC-ship，完成从调研到开发落地整个过程」；逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（01:21:04–01:27:32）；场景理解 `docs/research/2026-12-28-outreach-scenario.md`。
> 用户对齐答复（ask `ask_a44bc131258381ea89c922c1`）：① 入口＝独立触达工作台；② 渠道与发送＝预留发送适配器（默认关闭，可 env 开启 SMTP，本轮仍以草稿/人工记录为主）；③ AI＝FakeLLM + 合成夹具（env 可切真实网关）；④ `stage_target=deliverable`。
> 检索日期：2026-12-28。外部候选事实以 GitHub API / 仓库 README / LICENSE / 官方帮助文档为主源；二手评测只作线索。

## 0. 结论

1. **没有可直接整体复用的「邮件 + 领英/GitHub 多轮个性化触达工作台」合规整轮子**：Linki / OutreachAI / OpenOutreach 都依赖登录领英或浏览器自动化抓取/私信（账号与 ToS 风险，违反非目标）；coldforge（MIT）仅邮件 CLI/MCP 且不是 Django 工作台；`ai-sales-team-claude` / `claude-skills cold-outreach` 是提示词技能，只能借鉴「多轮节奏、每轮换角度、不编造个性化、退出触发」方法论。零基比较（`docs/research/2026-12-28-outreach-zero-based.json`，validator 通过）：本仓库自研 `hrp/outreach` 4.75 分最高。
2. **不引入任何新增第三方依赖**：Django 5.2.20 工作台 + `hrp/integrations/llm.py`（FakeLLM / OpenAI 兼容）+ `hrp/audit` + `accounts.scoping` + 三把 UI 审计器 + 隔离金路径脚本已是成熟底座；SMTP 预留适配器用标准库 `smtplib`/`email.message`，默认关闭。
3. **推荐落地路径（P4 定版）**：
   - 独立工作台 `/outreach/`：目标库（统计/筛选）→ `/outreach/new/` 新建目标（姓名/公司/职位/邮箱/领英/GitHub）→ `/outreach/<pk>/` 详情：目标信息、事实素材（标题/内容/来源 URL/可信度）、生成多轮序列、4 轮卡片（角度/标题 A、B/正文/CTA/服务端派生依据）、草稿编辑、确认序列、标记已发送（人工外发）/ SMTP 发送（默认关闭）、记录回复/拿到电话/拒绝、漏斗统计。
   - **固定 4 轮节奏由服务端生成结构**（D1 邮件 → D3 领英或 GitHub 短消息（若均无则回落邮件）→ D5 邮件 → D7 邮件）；模型只填每轮内容字段与 `basis_fact_ids`。服务端对齐：`basis_fact_ids` 必须 ∈ 本次输入事实白名单 F1..Fn，否则丢弃；依据的标题/摘要/URL 由服务端从数据库事实派生（不采用模型引用文本）；无事实时依据恒空并标「通用」；非法结构/缺轮次/邮件缺标题或正文 → `ModelOutputError` → 502 不落行；模型不能确认序列/标记发送。
   - **复用现有范式**：沿用 `leads` 的 `outreach` 纵切结构（models/services/alignment/prompts/errors/constants）、`workbench` 模板/tokens/HTMX、`seed_demo`/`render_ui_snapshots`、`scripts/verify_django_ui_audit.sh` 与金路径脚本范式。
4. **不宣称文案效果/转化率**：口述美国标杆（「jubox/gbox」，疑似 Juicebox）20–30% 拿电话没有一手数据证实；本 phase 只验证流程、依据可追溯、状态机/权限/UI 质量门，不做回复率/拿电话率承诺。

## 1. 检索范围与记录（L0 → L3）

| 层 | 渠道 | 查询 / 命令 | 结果 |
|---|---|---|---|
| L0 | 个人轮子库 | 检查当前仓库：`ls scripts \| grep lib`、`find . -name 'lib-search.sh'` | 当前工作区**不存在** `scripts/lib-search.sh` / `scripts/lib-check.py` / `library/`（前一 phase 文档提到的脚本不在本工作区）；以 L0.5 本仓库 grep 与 docs 检索代替 |
| L0.5 | 本仓库 | `grep -rn "触达\|拿电话\|gbox\|jubox\|多轮" docs`；`ls django/hrp`；阅读 `firstcall`/`leads`/`workbench`/`integrations/llm.py`/`audit`/`accounts.scoping` | 仅有逐字稿/案例库/首轮沟通文档提及场景；无任何 outreach 实现；已有 `firstcall`（电话接通后 5 节点）、`leads`（职位线索）、FakeLLM/OpenAI 兼容适配器、UI 审计与金路径脚本可复用 |
| L0.6 | vc-ymode 资产库 | `GET /api/assets/search?text=模型/对齐/输出/调研/服务端/独立/走查/验收/快照/审计`、`-G tags=验证闭环,需求拆解,上下文与约束`、`-G origin=调研`；`/api/assets/search?tags=...` | 命中资产 44/24/25/26/42/33/28/20/36/45/23 等与 lesson 302/303/301（见 §2）；MCP `search_assets`/`search_modules` 当时返回空（本地 vc-ymode dev 曾因 SQLite 句柄报 500，重启后 HTTP API 恢复；本轮检索记录用 HTTP 结果） |
| L0.7 | vc-ymode 模块库 | `GET /api/modules?text=触达 邮件 序列 外联 outreach` | `{"modules":[]}` — **模块库未命中：触达 / 邮件序列 / 外联 / outreach** |
| L1 | Web 搜索（英文） | `jubox headhunter multi-round outreach email LinkedIn 20-30% phone number`；`Juicebox recruiting sequences email LinkedIn phone reply rate case study`；`Jobox recruiting headhunting multi-round outreach phone number conversion`；`open source multi-channel outreach sequence email LinkedIn personalization github`；`github open source cold email sequence personalization self-hosted Django`；`github OpenOutreach LinkedIn automation open source license` | 口述标杆高度疑似 **Juicebox**（官方 outreach 页/帮助文档显示其支持 email+LinkedIn+phone 多步序列、AI Composer 个性化、回复/漏斗统计、SOBO 发件身份）；未检索到「20–30% 拿到电话」的一手来源；外部候选见 §3 |
| L1 主源复核 | GitHub API | `api.github.com/repos/{moaljumaa/linki,outreachai-hq/outreachai,Makeph/coldforge,eracle/OpenOutreach,darkzOGx/open-cold-email,Axomble/Inroad,sgomez-dev/claude-skills,zubair-trabzada/ai-sales-team-claude,lowkeyparanoia/Champ_mail,PaulleDemon/Email-automation,Nevie-global/openoutbound}` | license / stars / pushed_at 见 §3（2026-12-28 实际返回） |

> 说明：外部搜索摘要中的商业/二手数字（如回复率、价格、转化率）仅作线索，不作为验收依据；本项目默认不依赖任何外部服务商。

## 2. P1 vc-ymode 经验/模块库检索（检索 → 决策）

| kind | id | 标题 | 决策 | convertedTo / reason | 用于 |
|---|---|---|---|---|---|
| asset | 44 | AI 只预判不判定：模型输出由服务端强制对齐并重置判定字段 | applied | AC-2：固定轮次结构由服务端生成；basis_fact_ids 白名单；依据由服务端从事实表派生；模型不得自动确认序列 | 任务 2 |
| lesson | 303 | AI 只预判不判定要靠服务端强制对齐兜底 | applied | AC-2：畸形/缺轮次/缺标题正文 → ModelOutputError→502 不落行；非法 basis 丢弃 | 任务 2 |
| asset | 24 | 关键断言要做临时副本破坏验证，证明测试真的会转红 | applied | AC-1/AC-2/AC-3/AC-4/AC-5：关键断言做破坏验证并记录 exit 1 | 任务 5 |
| asset | 25 | 独立走查用隔离临时库 + 只读文档的 fresh 子会话 | applied | OC-1：独立走查协议（隔离 SQLite + fresh_agent docs_only + 假模型/mock 网关） | 任务 5 |
| asset | 46 | 独立走查首轮 FAIL + 复验 PASS 比自测 50 条更有价值：应默认把它当门而不是备份 | applied | OC-1/AC-10：独立走查作为必过门并预留复验轮次 | 任务 5 |
| asset | 26 | 验收由实现者自写自跑且不绑定发布门，全绿会稳定掩盖使用者结果失败 | applied | OC-1/AC-10：用户验收 + `release:check` + `submit_stage_gate(deliverable)` | 任务 5 |
| asset | 42 | UI 审计快照必须用 test settings 渲染，避免 debug_toolbar 混入产物 | applied | AC-8/AC-9：审计脚本继续用 `config.settings.test` 渲染快照 | 任务 4 |
| asset | 33 | 调研：反 AI-slop 设计质量门：硬约束分层 + 确定性检测比更长提示词有效 | applied | AC-7..AC-10：新页面只用 tokens/既有组件类，审计器确定性检查 + 负例 | 任务 4 |
| asset | 28 | 拆解：Nutlope/hallmark｜确定性检查与渲染验证 | applied | AC-8/AC-9：沿用三把 UI 确定性审计器 + 固定视口渲染 | 任务 4 |
| asset | 20 | 验证命令不接管道：退出码会被 tail 吞掉 | applied | AC-5/AC-6：验证命令直接看退出码、`set -euo pipefail` | 任务 5 |
| asset | 36 | 调研：产品发现框架补强结果契约的『谁/时刻/进展/非目标』 | applied | OC-1/非目标：JTBD 式「谁/时刻/入口/产出」写进契约与设计；非目标逐条写理由 | 任务 1 |
| asset | 45 | 调研：猎聘猎头发布职位线索挖掘 + AI 全网比对还原匿名雇主：开源复用与落地方案调研 | applied | 设计/任务 1/2：复用其导入优先/信任边界/夹具验收的调研结构与状态机范式 | 任务 1 |
| lesson | 301 | 移动审计的键盘遮挡与 200% 字号溢出要修在页面机制上 | applied | AC-9：新表单控件纳入 200% 根字号/窄视口快照与键盘机制 | 任务 4 |
| lesson | 302 | 独立走查文档要先与实际渲染对齐 | applied | OC-1/AC-10：交付文档的步骤/选择器与真实页面逐项核对后再用于独立走查 | 任务 5 |
| asset | 23 | 编号与计数写死在正文，必然随台账增长漂移 | rejected | 本 phase 文档不维护易漂移的资产计数/编号区间 | — |
| lesson | 309 | 结构化解析要定主备优先级：搜索卡字段优先，详情只补 JD 并格式化兜底 | rejected | 本场景无外部页面解析（不抓取/不登录），不适用 | — |

> 模块库未命中（`search_modules` / `/api/modules` 空）：触达 / 邮件序列 / 外联 / outreach。

## 3. P3 外网候选池（已做零基比较，见 `2026-12-28-outreach-zero-based.json`）

| 候选 | 地址 | License | Stars | 最近 push | 匹配点 | 缺口 / 淘汰理由 | 结论 |
|---|---|---|---|---|---|---|---|
| **Linki** | https://github.com/moaljumaa/linki | Source-available（GitHub API `NOASSERTION`，Linki Sustainable Use License） | 212 | 2026-11-03 | 多渠道序列（LinkedIn+Email+Phone）、延迟/步骤编排、A/B 模板池、funnel、AI 草稿 | 非 OSI 许可；Node.js 22 + 服务器端领英登录/浏览器自动化（违反不登录/不自动操作社交平台）；无 Django 栈契合 | **淘汰**（仅参考多轮步骤/漏斗设计） |
| **OutreachAI** | https://github.com/outreachai-hq/outreachai | Apache-2.0 | 0 | 2026-12-28 | LinkedIn+Email+CRM、AI 个性化、A/B 主题行、人工审阅队列 | Next.js/Prisma + Chrome 扩展注入领英页面自动加好友/发私信；需外部 AI key；0 star 早期项目；违反非目标 | **淘汰** |
| **OpenOutreach** | https://github.com/eracle/OpenOutreach | Apache-2.0 | 4,151 | 2026-12-24 | Python、多轮连接请求/跟进、状态工作流 | Playwright/stealth 抓取并自动操作领英（违反不抓取/不自动操作非目标）；无邮件多轮/依据对齐/工作台 | **淘汰** |
| **coldforge** | https://github.com/Makeph/coldforge | MIT | 7 | 2026-12-04 | 本地优先、单 SQLite、序列/延迟/回复即停/限流/发送窗口、MIT | 仅邮件、CLI/MCP 无 Django 工作台/UI/权限/审计；模板降级而非证据对齐；接入需另起运行时 | **淘汰**（参考「回复即停/仅 dry-run 默认」保护） |
| **ai-sales-team-claude（cold outreach skill）** | https://github.com/zubair-trabzada/ai-sales-team-claude | MIT | 1,675 | 2026-03-27 | 冷触达序列方法论：每轮换角度、不编造个性化、退出触发、A/B 主题行、LinkedIn 触点 | 提示词技能非可运行系统；销售场景且通用模板；无数据模型/对齐/权限/UI | **淘汰**（仅借方法论写进提示词/对齐设计） |
| **claude-skills / cold-outreach** | https://github.com/sgomez-dev/claude-skills | MIT | 2 | 2026-10-01 | 多触点序列 cadence（D1/D3/D6/D10/D15）、每轮一个目标、禁止 bare bump、2 个主题备选、退出触发、不编造 | 提示词技能；无运行系统；默认 5 轮/15 天与本场景 D1/D3/D5/D7 不同，需裁剪 | **淘汰**（仅参考退出触发/主题 A/B） |
| **Open Cold Email** | https://github.com/darkzOGx/open-cold-email | MIT | 11 | 2026-12-14 | 自托管冷邮件、序列、统一收件箱、warmup | Next.js/TS + Prisma + Postgres + Redis + BullMQ，与 Django 栈不符；仅邮件；太重且无触达个性化依据对齐 | **淘汰** |
| **Inroad** | https://github.com/Axomble/Inroad | Apache-2.0 | 2 | 2026-12-21 | 自托管冷邮件序列/预热/回复分类/停发 | Go + Postgres + Redis + React；仅邮件；Pre-1.0；栈不符 | **淘汰** |
| **ChampMail** | https://github.com/lowkeyparanoia/Champ_mail | 无 LICENSE（API `license: null`） | 0 | 2026-06-24 | FastAPI+React、知识图谱个性化、内置邮件引擎 | 无 LICENSE 不可复用/商用；AGPL 依赖生态；需 FalkorDB/Redis/外部 AI key；无触达证据对齐 | **淘汰** |
| **Juicebox（商业标杆）** | https://juicebox.ai/outreach · https://docs.juicebox.ai/welcome-kit-reach-out-to-candidates | 商业 SaaS | — | — | 多步序列 email+LinkedIn+phone、AI Composer 个性化、回复/漏斗统计、SOBO 发件、90 天防重复联系提示 | 商业闭源，不能作为代码依赖；口述「20–30% 拿到电话」无一手来源；仅作产品形态参考与场景理解依据 | **参考，不选型** |

**零基比较（`docs/research/2026-12-28-outreach-zero-based.json`，维度权重：许可 0.25 / 栈契合 0.25 / 能力匹配 0.3 / 维护 0.2；候选含非旧资产）**

| 维度(权重) | 自研 hrp/outreach | coldforge | Linki | OutreachAI | OpenOutreach |
|---|---|---|---|---|---|
| 许可(0.25) | 5 | 5 | 2 | 4.5 | 4.5 |
| 栈契合(0.25) | 5 | 1.5 | 1 | 1 | 1.5 |
| 能力匹配(0.3) | 4.5 | 2 | 3.5 | 3 | 2 |
| 维护(0.2) | 4.5 | 4 | 3.5 | 2 | 3.5 |
| **加权分** | **4.75** | 3.03 | 2.50 | 2.68 | 2.80 |

→ 选定自研 `hrp/outreach`；只复用本仓库既有 LLM 适配器、权限/审计、模板/tokens/审计器与金路径脚本范式。零基校验命令：`node <vc-ship>/scripts/zero-based-reuse.mjs docs/research/2026-12-28-outreach-zero-based.json` → `通过（候选 5 个，维度 4 个，winner=本仓库自研 hrp/outreach（Django 纵切））`。

## 4. 关键事实与反例边界

- **口述标杆（待核）**：逐字稿 01:23:30–01:26:40：温老师称美国某公司（口述「jubox/gbox」）第 1/3/5/7 日多轮邮件、内容变化、基于人选关注点/动力阻力模型个性化，100 人约 20–30 拿到电话。公开检索 Juicebox 的产品特征（多步序列、AI 个性化、漏斗统计、发件身份建议）吻合；**20–30% 与公司对应关系未获一手证实**，不写入验收 KPI。
- **场景边界**：不登录/不自动操作领英或 GitHub、不抓取/枚举邮箱电话；顾问只输入已知信息与公开素材；社交触达只产出可复制文案并由顾问人工记录。→ 这样规避账号封禁、平台 ToS 与个人信息合规风险。
- **防止 AI 编造个性化**：模型可能编造「看到你最近发表的 X」、引用不存在的事实或直接声称已确认/已发送。服务端强制：4 轮结构与渠道/天偏移由服务端生成；`basis_fact_ids` 白名单；依据文本（标题/摘要/URL）只从数据库事实派生；无事实时依据恒空并标「通用」；序列/轮次状态只能由顾问动作推进；SMTP 默认关闭且失败不落事件。
- **无效条件**：若后续接真实 LLM，仍不保证文案质量/回复率；需另做真实样本评测（judgment 契约）。若后续要自动发邮件，需运营配置 SPF/DKIM/DMARC、发送窗口与频控——不在本 phase 非目标内自动启用。
- **不做的替代方案**：不做转介绍/绕前台/假扮客户话术生成（合规与信任风险）；不做邮箱/电话查找或猜测服务。

## 5. 模块拆分（纵切，不按技术层拆）

| 模块 | 职责 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 |
|---|---|---|---|---|---|
| `outreach-domain` | `OutreachTarget` / `OutreachFact` / `OutreachSequence` / `OutreachTouch` / `OutreachEvent` 模型与迁移；目标/事实校验；4 轮固定规格；序列版本化；确认/编辑/发送/结果状态机；停止后续轮次；漏斗统计；审计；admin | `web-crud`（偏离：Django 模板/HTMX 既有栈） | 单测 → AC-1/AC-3；联调 → AC-4；E2E → AC-5 | `accounts` scoping、`audit`、`integrations.llm` | `outreach-ui`、验收脚本 |
| `outreach-ai` | 提示词构造（严格 grounded/不编造/每轮换角度/退出触发/长度）/ `FakeLLMClient.outreach_sequence` 节点 / 服务端对齐 `alignment.py`（轮次、basis 白名单、server 派生依据、邮件/社交字段规则、截断、状态重置） / 错误类 | 不适用（领域内 AI 边界，随对齐与单测锁定） | 单测 → AC-2；E2E → AC-5 | `hrp.integrations.llm` | `outreach-domain`、mock 网关 |
| `outreach-sender` | `EmailSender` 协议 + `DisabledEmailSender`（默认拒绝）+ `SmtpEmailSender`（env 显式开启，stdlib smtplib；密码仅从 env 读）；`send_email_touch` 服务（仅 confirmed 序列 email pending 轮次；失败不落事件/不改状态）；可注入 fake | 不适用（适配层，随单测锁定） | 单测 → AC-3；E2E 默认关闭负例 → AC-5 | stdlib `smtplib`/`email`、`outreach-domain` | `outreach-domain`、`outreach-ui` |
| `outreach-ui` | `/outreach/` 列表（统计+筛选）、`/outreach/new/` 新建、`/outreach/<pk>/` 详情（事实增删、生成、4 轮卡片+依据、编辑、确认、发送、结果记录）；导航/首页卡片；seed_demo/render_ui_snapshots 扩展；`DESIGN.md` 签名 | `ui-web`（UI-2 surface；沿用既有 warm-tactile 案卷台 tokens） | 行为测试 → AC-4；金路径 → AC-5；三把审计+视觉评审 → AC-7..10 | `outreach-domain`、`outreach-ai`、`outreach-sender`、`workbench` base/CSS | 顾问（浏览器）、snapshot/审计脚本 |
| `outreach-verify` | `scripts/verify_outreach_flow.sh`、mock 网关 `outreach_sequence` 节点、UI 审计页面扩展、破坏验证、使用与验收文档、独立走查入口 | 不适用（验收工具，非产品代码） | 脚本 → AC-5；被 OC-1 独立走查复用 | 全模块 + mock 网关 | 作者/独立走查者/用户 |

拆分维度：按纵切（领域+AI 对齐 / 发送适配器 / 工作台 UI / 验收工具）；不按技术层拆。三判据：单一业务能力（目标→多轮触达→结果记录）/ 一会话装得下 / 依赖可 mock（LLM、SMTP 均可注入）。

## 6. 诚实边界

- 未验证：真实 LLM 生成文案的质量/回复率/拿电话率；真实 SMTP 外发到达率（不实发、不配置 DNS）；真实社交平台发送（非目标）；「20–30%」标杆数字（无一手来源）。
- 待后续：若运营要启用 SMTP，需要补 SPF/DKIM/DMARC、域名预热、发送窗口、退订/频率治理；若要用真实模型评估文案质量，需另立 judgment 契约（双评/盲评/结果追踪）。
- 风险：FakeLLM 只验证协议与对齐/状态机，不验证语言质量；真实 LLM 可能输出低质量文案，但所有输出必须经人工审阅确认后才发送，且依据受服务端对齐约束。
