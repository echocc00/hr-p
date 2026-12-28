---
status: current
date: 2026-12-28
phase: 2026-12-28-lead-mining
project_id: 103
---

# 复用调研与拆分方案：职位线索挖掘（猎聘猎头发布 + AI 全网比对还原雇主） · 2026-12-28

> 输入：用户 2026-12-28 指令「场景：职位线索挖掘（爬猎聘『猎头发布』职位 + AI 全网比对 JD 还原匿名雇主）……先充分理解这个场景的需求 背景 目标，调用 VC-ship，完成从调研到开发落地整个过程」；逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（00:05:20–00:17:54、00:54:18–01:01:08、01:10:29–01:16:43）。
> 用户对齐答复（ask_user `ask_08e85db0ea20f73de0f9589b`）：① 数据源＝导入优先 + 可插拔抓取适配器（默认关闭，不实抓）；② LLM/搜索先设计框架留接口（默认本地假模型/假搜索夹具，后续提供 LLM 网关再用当前环境模型或 env 切换）；③ stage_target＝`deliverable`；④ 原型材料暂不提供，先用合成夹具。
> 检索日期：2026-12-28。外部候选事实以 GitHub API / 仓库 README / LICENSE / 官方页面为主源；二手评测仅作线索。

## 0. 结论

1. **没有可整体复用的「猎聘猎头发布职位线索挖掘」现成整轮子**：`silie666/job-crawler`（含猎聘列表抓取）**无 LICENSE** 且 2024-04 后无更新；`jxhsjxhs/dsh-job-lasso`（MIT，0 star，2026-11-12）是 DSH 插件，README 明说「只读搜索结果页、不抓 JD 正文、不评分 JD」，且只面向远程岗；Apify 上的 Liepin Scraper 是付费托管 Actor（$1.76/1000 jobs 起），无源码许可、合规责任在调用方，不适合作为本项目依赖。
2. **不引入任何新增第三方依赖**：本仓库 Django 5.2.20 工作台 + `hrp/integrations/llm.py`（OpenAI 兼容 + 本地 FakeLLM）+ 三把 UI 审计器 + 隔离金路径脚本已是成熟底座；新增 `hrp/leads` 纵切领域层，全部用标准库（`csv/json/html.parser/urllib`）实现。
3. **推荐落地路径（P4 已按用户对齐口径定版）**：
   - 导入优先：支持「粘贴文本 / CSV / JSON / HTML 快照（schema.org JobPosting JSON-LD 优先，回退正文）」四种取数；按外部 ID / URL / 规范化指纹去重；缺标题或 JD 正文拒绝入库。
   - AI 比对留接口：`SearchProvider` 协议（默认 `FakeSearchProvider` 夹具；设 `HRP_LEAD_SEARCH_BASE_URL` 走通用 HTTP JSON 搜索网关）+ 复用 `hrp/integrations/llm.py`（默认 `FakeLLMClient` 新增 `lead_match` 节点；设 `HRP_LLM_BASE_URL` 走真实网关）。规则特征抽取 + 关键词/短语重合给出**服务端确定性匹配分**，LLM 只输出「候选雇主 + 置信度 + 命中点 + 证据 URL」，服务端强制对齐：公司名必须能在该次搜索结果文本中找到（找不到丢弃）、置信度只允许 高/中/低、证据 URL 必须 ∈ 本次搜索结果白名单、模型不得直接确认雇主。
   - 猎聘抓取适配器：`crawl_liepin()` 默认关闭（`HRP_LIEPIN_ENABLED=0`；开启需 `HRP_LIEPIN_COOKIE`），每日上限默认 50（`HRP_LIEPIN_DAILY_LIMIT`），按库内当日 `liepin_crawler` 导入量计数，到限停止并提示；解析器/抓取器以协议注入，测试用夹具，不做验证码绕过/代理池/账号池。
   - 工作台纵切：`/leads/` 线索库列表（筛选/统计）→ `/leads/import/` 导入 → `/leads/<pk>/` 详情（JD 特征、开始比对、候选雇主卡片：置信度/匹配分/命中点/证据链接 → 确认/排除、手工确认、优先级）→ 一键转案件（带入 JD 并回链）。
4. **不宣称匹配准确率/召回率**：本 phase 无真实样本集，AI 只做候选预判，最终雇主由顾问确认；准确率评测另立 judgment 契约。

## 1. 检索范围与记录（L0 → L3）

| 层 | 渠道 | 查询 / 命令 | 结果 |
|---|---|---|---|
| L0 | 个人轮子库 | `python3 scripts/lib-check.py`；`sh scripts/lib-search.sh --kw 猎聘/招聘/JD/爬虫/搜索引擎/线索` | 校验通过（1 条既有提醒：fastapiadmin 缺验证状态）；**未命中**职位线索挖掘；本次候选写入 `library/pool/职位线索挖掘.md` |
| L0.5 | 本仓库 | `grep 猎聘|猎头发布|职位线索|liepin`；`ls django/hrp` | 仅逐字稿/旧文档提及场景，无任何 `leads`/猎聘取数实现；已有 Django workbench、`firstcall` 5 节点链路、`integrations/llm.py`、UI 三把审计、两条金路径脚本 |
| L0.6 | vc-ymode 资产库 | `search_assets`（"职位线索 猎聘 猎头发布 爬虫 JD 比对 匿名雇主 线索挖掘" + 验证闭环/对齐关键词）；`search_modules` | 无直接命中；相关可复用经验见 §2；模块库未命中（职位线索挖掘 / 搜索适配器 / JD 匹配） |
| L1 | Web 搜索（中文） | `猎聘 爬虫 github 猎头发布 职位 抓取`；`猎聘 爬虫 反爬 50条 限流`；`Bocha API 博查 联网搜索 API 价格 Tavily Serper 中国 对比 2026` | 命中 `silie666/job-crawler`、`jxhsjxhs/dsh-job-lasso`、Apify Liepin Scraper、若干反爬经验文与搜索 API 评测（见 §3/§4） |
| L1 | Web 搜索（英文） | `github liepin job scraper crawler python`；`github job description similarity matching deduplicate job postings open source` | 命中 `NLP-duplicateJob`、`duplicate-job-detection`、`Job-Hunter` 等（见 §3） |
| L1 主源复核 | GitHub API | `api.github.com/repos/{silie666/job-crawler,jxhsjxhs/dsh-job-lasso,LSLCS/NLP-duplicateJob,singhstack/duplicate-job-detection,SIDDHANTH-THAKURI/Job-Hunter,sandeep-logs/job-hunter}` | license / stars / pushed_at 见 §3（2026-12-28 实际返回） |

> 说明：外部搜索摘要中的商业/二手数字（如价格、功能宣称）仅作线索，不作为验收依据；本项目默认不依赖任何外部服务商。

## 2. P1 vc-ymode 经验/模块库检索

检索词：`独立走查 验收 证据 审计 快照 测试 破坏验证 发布门`；`LLM 预判 对齐 模型输出 不可信 服务端 白名单`；以及标签 `验证闭环` / `上下文与约束` / `需求拆解`。

| kind | id | 标题 | 决策 | convertedTo / reason | 用于 |
|---|---|---|---|---|---|
| lesson | 285 | AI 只预判不判定：模型输出由服务端强制对齐并重置判定字段 | applied | AC-2：候选公司须见于搜索结果文本（否则丢弃）、置信度枚举强制、证据 URL 白名单、匹配分服务端重算、模型不得自动确认 | 任务 2 |
| asset | 24 | 关键断言要做临时副本破坏验证，证明测试真的会转红 | applied | AC-1/AC-2/AC-3/AC-5：交付前对对齐/去重/限流等关键断言做破坏验证并记录 exit 1 | 任务 6 |
| asset | 25 | 独立走查用隔离临时库 + 只读文档的 fresh 子会话 | applied | OC-1：独立走查协议（隔离 SQLite + fresh_agent docs_only + 假搜索/假 LLM） | 任务 6 |
| asset | 26 | 验收由实现者自写自跑且不绑定发布门，全绿会掩盖结果失败 | applied | OC-1/AC-10：用户验收 + `release:check` + `submit_stage_gate(deliverable)` | 任务 6 |
| asset | 28 | 拆解：Nutlope/hallmark｜确定性检查与渲染验证 | applied | AC-7/AC-8/AC-9：沿用三把 UI 确定性审计器 + 固定视口渲染 | 任务 5 |
| asset | 33 | 调研：反 AI-slop 设计质量门：硬约束分层 + 确定性检测 | applied | AC-7..AC-10：新页面只用 tokens/既有组件类，审计器确定性检查 + 负例 | 任务 5 |
| lesson | 278 | 字号令牌统一的真实验收面在「200% 根字号 × 窄视口 × 原生控件」 | applied | AC-9：移动审计保留 200% 根字号 + 窄视口探针，新表单控件纳入页面快照 | 任务 5 |
| lesson | 297 | 模板生成器的默认框架版本偏离 LTS 目标时要显式钉回并锁死 | applied | AC-6：继续钉 Django 5.2.20 / Python 3.14，不升级不新增依赖 | 任务 4 |
| lesson | 298 | UI 审计快照必须用 test settings 渲染，避免 debug_toolbar 混入产物 | applied | AC-8/AC-9：审计脚本继续用 `config.settings.test` 渲染快照 | 任务 5 |
| lesson | 299 | 独立走查只给交付文档，走查摩擦当成文档待打磨清单 | applied | AC-5/OC-1：交付 `docs/leads/使用与验收.md` 并记录独立走查摩擦 | 任务 4/6 |
| asset | 20 | 验证命令不接管道：退出码会被 tail 吞掉 | applied | AC-6/AC-5：验证命令用 `set -o pipefail` 或直接看 `$?` | 任务 6 |
| asset | 35 | 调研：前端代码规则可判定：规则文件库 + 本地规范快照 + 动效性能硬断言 | rejected | 沿用既有 `tokens.css/workbench.css` 与 UI 审计器，不新建规则文件库 | — |
| asset | 23 | 编号与计数写死在正文，必然随台账增长漂移 | rejected | 本 phase 文档不维护易漂移的资产计数/编号区间 | — |

> `search_modules` 未命中（**模块库未命中：职位线索挖掘 / 猎聘导入 / 搜索适配器 / JD 匹配**）。

## 3. P3 外网候选池（已写入 wheel-first `library/pool/职位线索挖掘.md`）

| 候选 | 地址 | License | Stars | 最近 push | 匹配点 | 缺口 / 淘汰理由 | 结论 |
|---|---|---|---|---|---|---|---|
| **silie666/job-crawler** | https://github.com/silie666/job-crawler | **无 LICENSE**（API `license: null`） | 16 | 2024-04-24 | Go，含 boss/智联/51job/猎聘列表爬虫，cookie 配置 | 无 license 默认保留所有权利，不可复用/商用；停更 2 年+；只看列表与基础筛选 | **淘汰** |
| **jxhsjxhs/dsh-job-lasso** | https://github.com/jxhsjxhs/dsh-job-lasso | MIT | 0 | 2026-11-12 | 每天搜猎聘/BOSS/LinkedIn 等，按画像打分，本地存储；有猎聘源 | DSH 插件（Node 22），非本栈；README 明确只读搜索结果页、不抓 JD 正文、不评分 JD；只面向远程岗 | **淘汰**（仅参考其「限速/冷却/本地存储」做法） |
| **Apify Liepin Scraper（GetAScraper / memo23）** | https://apify.com/getascraper/liepin-scraper | 商业托管 Actor（无开源许可） | — | 2026-11-26 更新 | 关键词×城市、薪资/招聘者字段，无需登录 | 付费按条计费（$1.76/1000 jobs 起）；数据经第三方；合规责任与稳定性不可控 | **淘汰**（仅作字段结构参考） |
| **NLP-duplicateJob** | https://github.com/LSLCS/NLP-duplicateJob | **无 LICENSE** | 0 | 2025-04-02 | JD 文本 embedding + ANN 去重（阈值 0.85） | 无 license；依赖 sentence-transformers + FAISS 重型栈 | **淘汰**（仅参考「阈值化相似度」思路） |
| **singhstack/duplicate-job-detection** | https://github.com/singhstack/duplicate-job-detection | **无 LICENSE** | 0 | 2024-06-21 | GloVe + Milvus 去重演示 | 无 license；依赖 Docker/Milvus/GloVe，演示级 | **淘汰** |
| **SIDDHANTH-THAKURI/Job-Hunter** | https://github.com/SIDDHANTH-THAKURI/Job-Hunter | **无 LICENSE** | 1 | 2026-05-12 | 抓 Seek/LinkedIn/Indeed + Claude 打分 + 本地 dashboard | 无 license；依赖 Apify 抓取与 Anthropic；面向求职者非猎头 | **淘汰** |
| **sandeep-logs/job-hunter** | https://github.com/sandeep-logs/job-hunter | MIT | 1 | 2026-12-15 | Python 多源职位抓取、0–100 加权打分、跨源去重、Excel 跟踪 | 面向求职者简历匹配；非全景搜索比对匿名雇主；无猎聘 | **淘汰**（仅参考加权打分维度） |
| **搜索 API：博查 / Tavily / Serper / DeepSeek Search** | 官网见 §4 | 商业 API | — | — | 中文/通用网页搜索，可为「全网比对」提供召回 | 本 phase 用户明确先留接口不接真实网关；不选定供应商 | **待定（接口预留）** |
| **猎聘官方/公开页** | https://www.liepin.com | 站点条款约束 | — | — | 猎头发布职位源 | 反爬实测 50–60 条/天告警；不能绕过验证码；默认不实抓 | **接口预留 + 导入优先** |

**记分卡（0–5，权重：许可 0.25 / 维护 0.15 / 能力匹配 0.35 / 栈契合 0.25；候选含 1 个非旧资产 ≥3 项；非 winner 已写淘汰理由）**

| 维度(权重) | 现成整轮子（job-lasso / job-crawler 最佳） | 本仓库自研 `hrp/leads` + 适配器 |
|---|---|---|
| 许可(0.25) | 2.0（MIT 但仅 dsh 插件；job-crawler 无 license 直接 0） | 5.0（自有代码，无新增依赖） |
| 维护(0.15) | 2.0（0 star / 停更 2 年） | 5.0（随仓库维护） |
| 能力匹配(0.35) | 1.5（只抓列表/不抓 JD/不做匿名雇主比对） | 4.5（导入↔比对↔确认↔线索库↔转案件全链） |
| 栈契合(0.25) | 1.0（Go / Node DSH 插件，与 Django 不同栈） | 5.0（Django 5.2 + 既有 tokens/LLM 适配器） |
| **加权分** | **1.63** | **4.83** → 选定自研 |

> 唯一自研 token 用于「匿名 JD → 候选雇主证据对齐 + 人工确认线索状态机」；其余（Django CRUD、LLM 适配器、UI 审计、金路径脚本范式）全部复用本仓库既有实现。

## 4. 关键事实与反例边界

- **猎聘反爬**：业务方亲测每天约 50–60 条即告警（逐字稿 00:59:21）；二手经验（CSDN 多篇）一致指出高频/session/指纹触发 403/429，降速与轮换代理只能缓解，且平台会按账号/IP/行为特征联动风控。→ **本 phase 不实抓、不做绕过验证码/代理池**，适配器默认关闭、硬性每日上限 50 可调、开启需显式环境变量与 Cookie；失败可读中文提示。
- **搜索 API 国内可用性**：二手评测（博客园 2026-04-23 实测文、威多 AI 2026-12-23 评测）称博查（Bocha）在国内直连稳定、中文优先，Tavily/Serper/Exa 国内可达性有波动，DeepSeek Search/Fetch 价格低（元/千次成功请求）。均属 A/B 级二手信息，**本 phase 不依赖任一家**，只定义 `SearchProvider` 通用 HTTP JSON 契约（`POST {base_url}` 带 `Authorization: Bearer <key>`，请求 `{"query","limit"}`，响应 `{"results":[{title,url,snippet,content?,company?}]}`）。
- **LLM 网关**：复用既有 `hrp/integrations/llm.py`（`HRP_LLM_BASE_URL` / `HRP_LLM_API_KEY` / `HRP_LLM_MODEL` / `HRP_LLM_TIMEOUT`；默认 `FakeLLMClient`）。用户答复「后续提供 LLM 或先用当前环境大模型」→ 本 phase 默认假模型可端到端验收，真实网关仅 env 切换；若后续提供 OpenAI 兼容网关，无需改业务代码。
- **「AI 还原雇主」的可靠性边界（反例）**：LLM 可能编造公司名、给出来源不存在的 URL、或把「同行业同标题」误判为同一公司；因此服务端必须强制：公司名必须出现在本次搜索结果文本里、证据 URL 必须来自本次搜索结果、匹配分由确定性规则重算、最终状态只能由顾问确认；任何一条不满足则丢弃该候选/标低置信度。没有这些约束，模型幻觉会直接把错误雇主写进线索库（这正是温老师说的「准确率」难点）。
- **失效条件**：若后续接真实全网搜索但结果片段太短（无 JD 正文），规则分与 LLM 依据都会弱化 → 需要搜索网关返回 `content` 字段或增加网页正文抓取（Fetch）适配器，再重评准确率（需真实样本集与 judgment 契约）。

## 5. 模块拆分（纵切，不按技术层拆）

| 模块 | 职责 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 |
|---|---|---|---|---|---|
| `leads-domain` | `LeadPost` / `LeadMatchRun` / `EmployerCandidate` 模型与迁移；四种导入与去重；JD 特征/查询构建/规则评分；LLM/Search 对齐；状态机与转案件；审计；`leads` 管理后台注册 | `web-crud`（偏离：Django + 既有模板/HTMX 栈） | 单测 → AC-1/2/3；联调 → AC-4/5 | `cases`（转案件）、`accounts` data_scope、`audit`、`integrations.llm` | `leads-ui`、验收脚本 |
| `leads-adapters` | `SearchProvider`（Fake + 通用 HTTP JSON）、`FakeLLMClient.lead_match` 节点、`crawl_liepin()` 默认关闭 + 每日上限 + 可注入 fetcher/parser | 不适用（适配层，随 domain 测试） | 单测 → AC-3；金路径 → AC-5 | `hrp/integrations/llm.py`、stdlib `urllib` | `leads-domain`、验收脚本 |
| `leads-ui` | 工作台 `/leads/` 列表、`/leads/import/` 导入、`/leads/<pk>/` 详情与候选确认/改优先级/转案件；首页统计与导航；`render_ui_snapshots` / `seed_demo` 扩展；`DESIGN.md` 新页面签名 | `ui-web`（UI-2 surface；沿用现有 warm-tactile 案卷台设计系统） | 行为测试 → AC-4；金路径 → AC-5；三把审计+视觉评审 → AC-7..10 | `workbench` base/组件/CSS、`leads-domain` | 顾问（浏览器） |
| `leads-verify` | `scripts/verify_lead_mining_flow.sh`、UI 审计页面扩展、使用与验收文档、独立走查入口 | 不适用（验收工具） | AC-5 + 被 OC-1 独立走查复用 | 全模块 + mock LLM 网关 | 作者/独立走查者/用户 |

拆分维度：按纵切（领域+适配器 / 工作台 UI / 验收工具）；三判据（单一业务能力 / 一次会话装得下 / 依赖可 mock：LLM、搜索、猎聘 fetcher 均可注入）。

## 6. 诚实边界

- 未验证：真实猎聘页面 DOM（无登录态与实抓）、真实搜索 API 与真实 LLM 的匹配准确率；本 phase 只验证「夹具/假模型下链路可跑通 + 对齐/权限/降级/审计/UI」。
- 待后续：真实网关接入后用小样本（需温老师提供脱敏 JD 与已确认雇主）做校准评测（另立 judgment 契约，双人标注一致性 + 命中率/误报率），不在本 phase 宣称准确率。
- 风险：导入格式由顾问手工/脚本准备，若猎聘页面字段与快照解析假设不符，需要在拿到真实 HTML 后只调 `lead_import` 解析器，不改领域/页面。
