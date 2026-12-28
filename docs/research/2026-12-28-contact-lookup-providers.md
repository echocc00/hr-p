---
status: current
date: 2026-12-28
phase: 2026-12-28-outreach-lookup
---

# 调研：自动查找邮箱/电话/社交主页（A 公开网页 + B 第三方数据 + C Maigret）与金融领域服务商 · 2026-12-28

> 输入：用户 2026-12-28 指令「我想实际测试下整个完整的过程，比如我给了一个名字后，后续完整的过程，怎么拿到电话，怎么拿到邮箱，怎么通过其他的社交平台联系到」→ 选择「先补自动查找能力再测」→ 数据来源「A 公开网页抓取 + B 接第三方搜索/数据 API + C 复用 Maigret，三者都做；调研哪些服务商，可以先关注金融领域」→ 电话边界「a d c 都做，c 调研相关的服务商」。
> 口径说明：Q2 的选项只有 a/b/c（a 自动查邮箱/社交+电话人工记录；b 允许提取公开工作电话；c 对接第三方电话数据），「a d c 都做」按 **a+b+c 全做** 理解（保留电话人工记录 + 提取公开工作电话 + 对接第三方电话数据），已在契约 `originalRef` 与本文件明确标注为假设。
> 检索日期：2026-12-28。优先官方产品页/API 文档/定价页/法规原文；官方页未给出或抓取失败的标「未核实」；**本轮无任何服务商 API Key，所有第三方服务均未做真实调用验证**；报价随汇率/合同变化，仅供立项比较。

## 0. 结论（先看这里）

1. **A（公开网页抓取）自建最合适**：复用既有 `hrp/leads/link_import.py` 的 SSRF 安全抓取（仅公网 http/https、拒绝内网/回环/元数据、重定向逐跳复检、超时、2MB 上限、内容类型白名单），只抽取公开页面中**明示**的邮箱/电话/社交链接（`mailto:`/`tel:`/页面文本/外链），不猜测、不拼接、不绕过登录/验证码；**明确不抓取 LinkedIn/社交平台站内页面**（LinkedIn 官方条款禁止爬虫/机器人采集，见 §4.2）。页面来源 = 顾问贴入的公开链接 + 既有搜索网关（`HRP_LEAD_SEARCH_BASE_URL`，未配置时仅用本地演示搜索夹具，结果标注演示）。
2. **B（第三方联系人数据 API）可插拔接入**，推荐两条路线：
   - **自助/低门槛（先试点）**：FullEnrich（邮箱 1 credit、手机 10 credits、Pro $55/月 1000 credits、50 免费试用 credits，官方页自述 GDPR/CCPA/SOC2）、Apollo（People Enrichment 1–9 credits/人，手机 8 credits 且异步 webhook/poll，API 访问按其定价页 FAQ 属 Custom 套餐）、Lusha（免费 40 credits/月、自助套餐、API/MCP 共用 credit，官方页含 GDPR/CCPA/SOC2/ISO 27701 标签）、Hunter（邮箱为主：Email Finder 找到才扣 1 credit，无电话强项）、People Data Labs（Person Enrichment 按匹配计费，输入姓名/公司/邮箱/手机/社交主页，输出含邮箱/电话/社交档案；首轮官方定价页抓取 403，2026-12-28 二次核实见 §7：Free 100 credits/月且联系方式打码、Pro $98/月起含 350 credits）。**首选组合（2026-12-28 更新）：PDL Pro 为首个购买对象（已有内置适配器、同步返回）；FullEnrich 作为手机号优先备选（异步 API 需新增适配器）；只用邮箱场景补 Hunter。**
   - **金融垂直/企业合同（第二梯队，需询价）**：S&P Capital IQ Pro / Capital IQ **Professionals** 数据集（官方 Marketplace：3,200 万+ 专业人物档案、含 contact information、支持 API/Cloud/Feed；2025-09 Capital IQ Pro 版本说明称扩展了私募市场关键专业人士的 email contact 信息）；PitchBook（私募资本人物数据 + API/Data Feed 为独立合同增购项；隐私政策提到平台包含 business email / business phone）；Preqin（Enterprise Data Solutions 有 Feeds API 与 Operational API；第三方 OpenAPI 目录显示 Investor/InvestmentConsultant/ServiceProvider 有 Contact 接口、地址含 tel，官方页未直接核实接口清单）。三者均为销售合同制、无公开价、非自助试用，建议作为金融细分（PE/VC/投资人/顾问/被投企业）覆盖的补充，而不是首发自助接入。
3. **C（社交平台检索）复用既有 Maigret 适配器**（`hrp/firstcall/social_search.py`，MIT，已固定安全参数：默认 top500、`--no-autoupdate --no-recursion --exclude-tags porn,dating`、禁用 `--ai`/`--cloudflare-bypass`）。限制不变：**只接受用户名/邮箱前缀，不支持中文姓名直查**（首轮记录：本机未安装；2026-12-28 已隔离安装 0.6.7 并实测，见 §7 与 `docs/research/2026-12-28-maigret-verification.md`；不可用时返回可读错误）；国内平台覆盖有限（站点库仅含 Weibo/Zhihu/Douban/Bilibili，不含小红书/抖音/脉脉/微信/快手/今日头条）。因此 UI 需要单独的「候选用户名」输入框并明确提示。
4. **电话服务商调研（Q2-c）**：能同时给手机号+邮箱的以 FullEnrich、Apollo、Lusha、People Data Labs 为主；欧洲/英国强合规姿态与人工验号是 Cognism（Diamond Data；官方定价页未公示价格，第三方评测估算年费约 $15k–25k，**未核实**）；金融垂直电话仍以 S&P Capital IQ / PitchBook / Preqin 的联系人字段为主但偏企业合同。**建议先用 FullEnrich/Lusha 的自助额度小样本验证命中率与合规，再决定是否上 Cognism/ZoomInfo/金融垂直合同**。
5. **合规红线（工程侧提示，不构成法律意见）**：PIPL 要求合法、正当、必要、最小范围（Art.5/6，2021-11-01 施行），处理候选人信息需合法性基础、告知与最小化，使用境外服务商还涉及跨境提供规则；LinkedIn 条款禁止爬虫/自动化采集/绕过限制；第三方数据须遵守其条款与授权范围（如 Apollo 定价页 FAQ 写明仅限内部业务使用，对外产品化/转售需单独协议）。因此本阶段**所有自动查找结果都只作为「待人工核实候选」**，不自动采纳、不自动发送、不自动成为事实依据；每条候选展示来源与原始链接并留审计。

## 1. 检索范围与方式

| 项 | 内容 |
|---|---|
| 检索日期 | 2026-12-28 |
| 方法 | `web_search` + `web_fetch` 官方页面/API 文档/定价页/法规原文；页面正文以 2026-12-28 抓取到的内容为准；未取得 API Key，未做任何真实 API 调用/账号注册/试用 |
| 参考文件 | `docs/research/2026-12-27-social-platform-reuse.md`（Maigret 复用与安全参数）、`django/hrp/leads/link_import.py`（SSRF 安全抓取）、`django/hrp/leads/search_providers.py`（搜索网关范式）、`django/hrp/firstcall/social_search.py`（Maigret 适配器） |

## 2. 候选服务商对比（B 第三方数据 / Q2-c 电话）

### 2.1 可自助/低门槛

| 服务商 | 官方来源（访问 2026-12-28） | 能力与官方口径 | 价格（官方页可见部分） | 电话 | 适配评估 / 风险 |
|---|---|---|---|---|---|
| **FullEnrich** | https://fullenrich.com/pricing | 瀑布式补全（页面写 20+ 数据源）、800M people / 50M companies、Work Email / Personal Email / Mobile Phone / Reverse Email、API + MCP、邮箱/电话验证 | Pro $55/月 1,000 credits（年付 $49/月、$588/年）；1000 credits ≈ 1000 work emails（1 credit/条）或 100 mobiles（10 credits/条）；500 credits $29/月；免费试用 50 credits；页脚标注 GDPR & CCPA compliant、SOC 2 Type II | 手机 10 credits/条、支持电话验证 | **首选试点**：一个 API 同时覆盖邮箱+手机+企业/人物补全；按条计费可小样本试；注意 credit 单价与数据命中率需实测，官方页自述的合规标签不等于我方合规 |
| **Apollo.io** | https://www.apollo.io/pricing ；https://docs.apollo.io/reference/people-enrichment | People Enrichment `POST api/v1/people/match`（1–9 credits/人：人口/邮箱 1 credit + 返回手机再 +8 credits）；手机为异步（webhook 或 `poll_only`）；`match_confidence` high/medium/low/none；可 reveal personal emails/phone；支持 waterfall | 定价页只列 Free/Basic/Professional/Custom，FAQ 写明 API access 在 Custom 套餐；credits 团队共享、不结转 | 有（8 credits，异步） | 功能匹配，但**API 需 Custom 套餐**（自助套餐未必含 API），接入前需确认合同；定价页 FAQ 写明仅限内部业务使用，对外/转售需单独协议 |
| **Lusha** | https://www.lusha.com/pricing/ | 免费档 40 credits/月；Starter/Pro/Premium 自助 + Scale；Workspace/扩展/API/MCP 共用 credit 余额；Starter 起含 waterfall enrichment；合规标签 GDPR/CCPA/SOC2/ISO 27701；支持 Do Not Call list（Scale） | 免费 40 credits/月；其余档位页面为动态组件未抓取到具体数字（搜索摘要提到的 $37.45/月起为二手，**未核实**） | 有（手机/直拨） | 自助+免费额度适合试点；具体单条电话扣费与 API 条款需注册后确认 |
| **People Data Labs** | https://docs.peopledatalabs.com/docs/reference-person-enrichment-api ；https://www.peopledatalabs.com/pricing（首轮 403；二次核实见 §7） | Person Enrichment `POST https://api.peopledatalabs.com/v5/person/enrich`，一对一匹配、按匹配计费；输入支持 name/company/location/school/email/phone/profile/linkedin 等；输出含邮箱、电话、社交档案；免费 100 次/分、付费 1,000 次/分；未命中 404 | 2026-12-28 二次核实（官方页，详见 §7）：Free 100 credits/月且联系方式打码；Pro $98/月起含 350 records（$0.28/credit，阶梯价见 §7）；成功匹配（200）扣 1 credit、未命中（404）不扣 | 有（输出 phone_numbers） | 同步、字段最像「人物档案（含社交）」，适合姓名+公司一次查多类信息；企业/自助入口与报价需实际注册确认；国内网络访问与合规需评估 |
| **Hunter.io** | https://hunter.io/pricing ；https://hunter.io/api | Email Finder / Domain Search / Email Verifier；按找到的邮箱计费（未找到不扣）；API 返回 person/company 档案（示例 person.phone 为 null） | 官方定价页只抓到 credits 规则（Email Finder 1 credit/找到的邮箱、未找到免费、验证 0.5 credit/验证成功）；套餐价未见（搜索摘要 $34/月 为二手，**未核实**） | 弱（非电话库） | 仅作**邮箱补全/验证**备选；需要公司域名，纯姓名无法直接查 |
| **Cognism** | https://www.cognism.com/pricing（本次抓取未解析出价格） | 第三方评测与厂商口径称 Diamond Data 人工验号手机、GDPR 优先、Notify 通知；有 API/MCP（第三方目录表述，**未核实**） | 官方定价页未公示；第三方评测估算 US $15k–25k/年、UK £12k+（**未核实**，仅作预算量级） | 强（欧洲/EMEA 手机，人工验号） | 欧洲合规敏感场景/电话外呼重点候选，但销售合同制、门槛高；本次不首发接入 |
| **ZoomInfo** | https://www.zoominfo.com/pricing（本轮未重新抓取） | 大型 B2B 联系人/电话库 | 企业报价（前序检索结论，**未核实**） | 强 | 企业级，默认不纳入首版适配 |

### 2.2 金融垂直/企业级（「先关注金融领域」）

| 服务商 | 官方来源（访问 2026-12-28） | 与金融猎头相关的覆盖/能力 | 价格/接入 | 结论 |
|---|---|---|---|---|
| **S&P Capital IQ Pro / Capital IQ Professionals** | http://www.marketplace.spglobal.com/en/datasets/professionals-(23) ；https://www.capitaliq.spglobal.com/releasenotes/announcements/september-2025-s-p-capital-iq-pro-release-notes | Marketplace 页面：Professionals 数据集覆盖 32,000,000+ 人物（6M+ 活跃专业人士 + 30M+ 欧洲 SME 专业人士），字段含 biography、**contact information**、education、compensation、affiliations、board memberships；数据来自公开文件（年报/公告/新闻稿）；交付渠道含 API/Cloud/Feed。2025-09 版本说明：Private Markets 扩展了关键专业人士的 **email contact** 信息，并增加 Employee Movement | 无公开自助价，企业合同/询价；API 为交付渠道之一 | **金融垂直覆盖最权威候选**，但非自助、价格不透明；适合作为团队已有 Capital IQ 订阅时的数据补充，或后续企业采购 |
| **PitchBook** | https://pitchbook.com/products/direct-access-data ；https://pitchbook.com/data ；https://pitchbook.com/privacy-policy | 页面称覆盖 private companies, investors, professionals；提供 PitchBook API 与 Data Feed（按需查询/付费）；隐私政策说明平台会展示 business email、business phone 等个人信息，并支持 EEA/UK/CH 数据主体反对收录 | 销售合同制；API 为独立增购项（第三方集成文档称 PB-Token + credits，**官方文档未直接核实**） | 私募资本（PE/VC/投资人/被投企业）人物覆盖强；适合金融赛道重点客户，但合同门槛高 |
| **Preqin** | https://www.preqin.com/products/enterprise-data-solutions ；https://www.preqin.net.cn/data/our-data ；https://apis.io/apis/preqin/preqin-investor-api（第三方转载 OpenAPI） | 官方：覆盖 35,000+ 机构/65,000+ 基金/18,000+ 投资者（中文页口径）；Enterprise Data Solutions 提供 Feeds API 与 Operational API，支持 OAuth2/Basic。第三方 OpenAPI 目录显示 Investor / InvestmentConsultant / ServiceProvider 有 Contact / address 接口（address 含 tel），但**未从官方站直接核实** | 企业合同；无公开价 | 适合 LP/GP/投资顾问/服务机构层面的机构与联系人线索；需商务验证 API 范围与字段 |
| **探迹科技（Tungee）** | https://www.tungee.com/product/sales | 官方页：3 亿+ 市场主体、900 万+ 工厂、5000 万+ 网店、1300 万+ 渠道、3 亿+ 招投标公告；维度含工商、招聘、人脉、推广、产品、资质；产品含 AI 拓客/触达/CRM | 页面为联系电话与注册入口，无公开 API/价格 | 国内 To B 拓客数据供应商，偏企业/销售线索；对**金融持牌机构个人**邮箱/电话的覆盖未验证，需商务确认 |
| 企查查 / 天眼查 | 本轮未做官方核实 | 工商注册信息为主 | — | **未核实**，本阶段不接 |

> 判断：金融猎头关注的是券商/期货/基金/银行/信托/PE-VC 等机构中的专业人士。「通用 B2B 联系人库（Apollo/FullEnrich/PDL/Lusha）覆盖金融行业但细分深度有限；金融垂直数据在 S&P Capital IQ / PitchBook / Preqin 更权威但企业合同且未必给个人邮箱/手机」。本阶段实现**可插拔适配层**（通用 HTTP JSON 网关 + People Data Labs 适配 + 演示夹具），后续签约任一家即可通过 env 切换，不把未签约服务写死为唯一依赖。

## 3. 三路来源的落地方案（A/B/C）

### A. 公开网页抓取（自建，无新增依赖）
- **输入**：目标姓名/公司/职位 + 顾问贴入的公开链接（最多 5 条，每行一条）+ 既有搜索网关返回的候选链接（`HRP_LEAD_SEARCH_BASE_URL`；未配置时用 `FakeSearchProvider` 本地夹具，结果标「演示搜索」）。
- **安全**：复用 `link_import` 的 `validate_public_url`/重定向复检/大小/超时/内容类型白名单（拒绝 `file://`、内网/回环/保留地址、链接账号密码、超过 2MB、非 html/xhtml/plain/json）；**抓取前跳过 LinkedIn 等社交平台域名**（只把它们当外链提取，不抓站内）；每次最多 5 个 URL；不携带 Cookie、不登录、不绕过验证码。
- **抽取**：页面中 `mailto:` 邮箱、文本邮箱正则、`tel:` 与明显电话格式（含中国区号/座机/手机形态）、`linkedin.com/in/...`、`github.com/<user>` 及其他常见社交域名链接；结果去重、标注来源页面 URL 与上下文片段；**不做邮箱模式猜测/拼接**。
- **待核实**：全部存为候选（status=pending），不自动写目标字段。

### B. 第三方数据 API（可插拔）
- 统一接口：`ContactProvider.enrich(target) -> list[LookupCandidateData]`（字段：kind/value/label/source_url/evidence/confidence?）。
- 适配器（stdlib urllib，不新增依赖）：
  1. `FakeContactProvider`（**仅在显式 `HRP_CONTACT_PROVIDER=fake` 时启用**，夹具数据，标签「演示数据」；避免未配置时伪造真实结果）；
  2. `HttpJsonContactProvider`（通用网关：`HRP_CONTACT_PROVIDER_BASE_URL` + `HRP_CONTACT_PROVIDER_API_KEY`，POST JSON `{name, company, position, email, linkedin_url, github_url}` → `{results:[{kind,value,label,source_url,evidence}]}`；可对接自建代理或任意服务商）；
  3. `PeopleDataLabsProvider`（`HRP_PDL_API_KEY` 启用；`POST {HRP_PDL_BASE_URL:-https://api.peopledatalabs.com}/v5/person/enrich`，`X-Api-Key` 头；映射 `data.emails[].address`、`data.phone_numbers[]`、`data.profiles[]` 与 `linkedin_url/github_url`；未命中 404 返回空；超时/HTTP 错误返回可读错误）。
- 选择逻辑：`HRP_CONTACT_PROVIDER` 显式指定优先（`fake|http_json|pdl`）；`auto`（默认）时：有 `HRP_PDL_API_KEY` → pdl；否则有 `HRP_CONTACT_PROVIDER_BASE_URL` → http_json；否则不运行并提示「未配置第三方数据服务」。

### C. 社交平台检索（复用 Maigret）
- 复用 `hrp.firstcall.social_search.search_accounts`（子进程、固定安全参数、只读、不落库）。
- 输入：顾问在表单填的「候选用户名」（逗号分隔，最多 3 个）；若为空则从目标邮箱前缀 / GitHub 链接 / 领英链接 slug 推导（仅 ASCII 用户名；中文姓名不推导并提示）。
- 输出：候选主页（site + url + 待核实说明）→ 存为 `kind=social` 候选；Maigret 未安装/超时/失败 → 来源级可读错误，不影响其他来源。

### 电话（Q2：a+b+c）
- a 保留：现有「记录拿到电话」手工录入不变；
- b 公开网页：A 抽取页面明示的公开工作电话，作为 `phone` 候选；
- c 第三方：B 适配器返回的 `phone` 候选（PDL/通用网关/FullEnrich 等）；
- **采纳电话**：校验电话号码格式（复用 `PHONE_RE`）→ 写 `target.phone` 并调用 `record_phone_obtained`（状态=已拿电话、剩余 pending 轮次 skipped、写事件与审计，事件 detail 注明来源）；候选标记 adopted。
- **采纳其他社交主页**（非领英/GitHub）：写入 `OutreachTarget.social_profiles`（`{platform,url}` 列表），页面展示可点击链接供顾问人工联系；领英/GitHub 候选直接写入 `linkedin_url`/`github_url`。

## 4. 合规与风险（工程提示，非法律意见）

### 4.1 PIPL（中国《个人信息保护法》）
- 官方原文（中国网信网 2021-08-20 发布）：https://www.cac.gov.cn/2021-08/20/c_1631050028355286.htm ；施行日期 2021-11-01（第七十四条）。
- 第五/六条：处理个人信息应遵循合法、正当、必要、诚信，目的明确合理、与处理目的直接相关、影响最小、最小范围。
- 本次落地控制：人工触发、只查公开页面/授权第三方数据、结果待人工核实、不自动外呼/发信、不做自动化决策、不采集无关第三人信息、审计留痕、可删除候选；使用境外服务商（PDL/Apollo 等）时涉及跨境提供合规评估，**应在接入真实服务前由团队/法务确认合法性基础、告知与数据出境路径**。

### 4.2 LinkedIn 平台条款
- 官方帮助页「Prohibited software and extensions」：https://www.linkedin.com/help/linkedin/answer/a1341387 （2026-12-28 抓取）：禁止使用爬虫、机器人或浏览器插件抓取/复制服务数据（含职业档案），禁止未授权自动化访问、绕过访问控制/限制，禁止未经内容所有者同意通过第三方（含搜索工具/数据聚合器）复制/使用/分发服务信息。违规可能导致账号受限。
- 落地控制：**不抓取/不自动登录/不绕过 LinkedIn**；LinkedIn 链接只作为候选链接展示，由顾问人工打开。

### 4.3 第三方数据条款与合规姿态
- Apollo 定价页 FAQ：数据仅限内部业务使用，用于外部产品/与客户共享/转售需另行协议（https://www.apollo.io/pricing）。
- FullEnrich 页面标注 GDPR & CCPA compliant、SOC 2 Type II；Lusha 页面标注 GDPR/CCPA/SOC2/ISO 27701 与 Do Not Call list（Premium/Scale）；Cognism 第三方评测称 GDPR 优先与 DNC 筛查——**均为厂商自述/二手评测，需在采购前索取 DPA、数据来源说明与退出机制**。
- 工作时间/工作邮箱在 GDPR 下仍可能构成个人数据（需合法利益评估与告知），本阶段不宣称合规完成。

## 5. 选型与实施建议（对应本阶段实现）

| 模块 | 选定 | 理由 | 放弃/暂缓 |
|---|---|---|---|
| A 公开网页 | 复用 `link_import` 安全抓取 + 自写抽取器 | 零依赖、SSRF 防护现成、可控合规边界 | 不抓 LinkedIn/社交站内、不做反爬绕过、不猜邮箱 |
| B 第三方 | 可插拔：`HttpJsonContactProvider` + `PeopleDataLabsProvider` + 显式 `FakeContactProvider`（演示） | 无 Key 时也能以本地 mock 证明协议；未来签约 FullEnrich/Lusha/Apollo 可经通用网关或新增适配接入 | 暂不写死 FullEnrich/Lusha/Apollo 私有协议（未签约、字段未实测）；金融垂直 API 需企业合同 |
| C 社交 | 复用 `firstcall.social_search`（Maigret 子进程） | 已有安全参数与测试范式；不改依赖 | 不装/不引入其他 OSINT 工具；不按姓名直查 |
| 电话 | a 手工记录 + b 公开页电话 + c 第三方电话候选，统一采纳流程 | 满足用户 a+b+c 全做 | 不自动拨号、不抓取非公开个人电话 |
| UI | 目标详情页新增「自动查找联系方式」面板 + 候选列表（来源、待核实、采纳/忽略） | 与既有触达案卷同一入口 | 不新增独立页面 |

## 6. 未核实项（交付时必须保留标注）

1. 服务商报价未在官方页全部核实：PDL 与 FullEnrich 官方价已于 2026-12-28 二次核实（见 §7）；Cognism（未公示）、Lusha 具体档位价、Hunter 套餐价仍未核实；
2. 服务商真实 API 字段/限流/错误码未实测（无 API Key）；
3. 服务商对**中国金融行业候选人**（券商/期货/基金/银行/信托/PE-VC）的覆盖率、邮箱/手机命中率与准确性未验证；
4. 金融垂直 API（S&P Capital IQ、PitchBook、Preqin）的接口清单、字段级权限与合同价格未核实（PitchBook 认证/Preqin OpenAPI 细节来自第三方文档）；
5. 探迹、企查查、天眼查对个人联系方式的覆盖与合规性未核实；
6. Maigret 实际联网检索在目标网络环境下的可用性、耗时与误报率未验证（首轮记录：本机未安装，测试使用假二进制；2026-12-28 已在本机隔离安装 0.6.7 并实测，见 §7 与 `docs/research/2026-12-28-maigret-verification.md`）；
7. PIPL/GDPR/平台 ToS 的最终合规判断需法务确认，本文件不构成法律意见。

## 7. 后续补充（2026-12-28 二次核实：可购买第三方与官方价格）

> 背景：用户验收后要求「具体选哪家第三方、能获取哪些信息，评估后自行开通账号并购买 Key」。以下为 2026-12-28 对官方页面的二次核实，**未调用真实 API（无 Key）**，价格与字段以官方页展示为准，采购前请以注册后控制台实际报价与合同为准。

### 7.1 People Data Labs（PDL，推荐首选）

- **为什么首选**：本仓库已有内置适配器 `PeopleDataLabsProvider`（`django/hrp/outreach/lookup_providers.py`，`POST {HRP_PDL_BASE_URL}/v5/person/enrich`，请求头 `X-Api-Key`，`HRP_CONTACT_PROVIDER=auto` 或 `pdl` 即启用），同步返回，不需要新增适配器代码。
- **官方价格**（官网 pricing 页与帮助中心，2026-12-28）：
  - Free：**100 credits/月**，但**联系方式打码**（emails / phone / address 为 obfuscated 状态，不返回可用 contact data）。
  - Pro（自助）：**$98/月起含 350 records**（约 $0.28/credit）。
  - 按量阶梯：月度 Person Enrichment & Search Tier 1（350–2,500 credits）$0.28/credit，Tier 2（2,501–5,000）$0.265，Tier 3（5,001–8,333）$0.25；年付 Tier 1（4,200–30,000）$0.224/credit 起。
  - 计费口径（帮助中心）：Person Enrichment 成功匹配（HTTP 200 且有 profile）扣 1 credit，未命中（404）不扣。
- **可获取的信息**：输入 `name` / `company` / `profile`（LinkedIn URL）/ `email` 等；成功时返回人物档案，映射到本系统候选的字段：
  - `emails[].address` → 邮箱候选（email）
  - `phone_numbers[]` → 电话候选（phone）
  - `profiles[]`（LinkedIn / GitHub / 其他社交 URL）与 `linkedin_url` / `github_url` → 领英 / GitHub / 其他社交主页候选
  - 另有姓名、职位、公司、地区、技能等档案字段（本系统目前只落上述联系方式候选，其余不写入目标）。
- **开通与配置步骤**：注册 <https://www.peopledatalabs.com> → 控制台复制 API Key → 在运行环境设置 `HRP_PDL_API_KEY=<Key>`（可选 `HRP_CONTACT_PROVIDER=pdl`，或保持 `auto`）；无需改代码。
- **未核实/风险**：对国内金融行业候选人覆盖率与字段准确性未验证；免费档不能验证可用联系方式（打码）；价格币种/税费/发票与是否支持中国大陆主体开户需在注册时确认；PIPL 合规需法务确认。

### 7.2 FullEnrich（备选，手机号优先）

- **官方价格**（官网 pricing 页 JSON-LD 与正文，2026-12-28）：免费试用 **50 credits**；Pro 套餐 **500 credits/月 $29**、750 credits $42.75、**1,000 credits/月 $55**、最高 100,000 credits/月 $3,500；按字段扣费：**work email 1 credit、personal email 3 credits、mobile phone 10 credits**。
- **可获取的信息**（官方数据字典）：`contact_info.work_emails[].email`、`personal_emails[].email`、`phones[].number/region/line_type/line_status`、`social_profiles.professional_network.url`（LinkedIn URL），以及职业、公司等档案详情；认证 `Authorization: Bearer <API_KEY>`。
- **为什么不作首选**：官方 API 为**异步批量 Enrichment**（Start Bulk Enrichment → Get Result 或 webhook，官方推荐 webhook），与当前同步的 `HttpJsonContactProvider` / `PeopleDataLabsProvider` 模式不直接匹配，需要新增专用适配器或轮询网关；且按手机号 10 credits 计费，单条手机成本高于 PDL 的 1 credit/record（在 PDL 返回手机的前提下）。
- **适用场景**：如果首选目标是**手机号命中率**，可作为第二家候选；采购前需确认异步回调接入工作量与 webhook 可达性。

### 7.3 其他候选的取舍

- Lusha：免费 40 credits/月、自助套餐（具体档位价本轮未核实）。
- 不建议首发：Apollo（People Enrichment API 需 Custom 套餐、手机异步查询），Cognism / ZoomInfo（销售合同），S&P Capital IQ / PitchBook / Preqin（金融垂直企业合同）。

### 7.4 关联文档与未变项

- Maigret 安装与真实检索验证：`docs/research/2026-12-28-maigret-verification.md`。
- 搜索网关真实服务接入调研：`docs/research/2026-12-28-search-gateway-integration.md`。
- 本轮未发起任何真实付费 API 调用、未购买 Key、未修改项目依赖或服务商相关代码。
