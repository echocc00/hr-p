---
status: current
date: 2026-12-28
phase: 2026-12-28-outreach-lookup
---

# 调研：搜索网关接入真实搜索服务（2026-12-28）

> 输入：用户要求「搜索网关接真实的搜索服务怎么接，调研下」。
> 口径：本轮**没有购买/配置任何真实搜索 API Key，也没有做真实 API 调用**；以下价格与接口来自 2026-12-28 抓取的官方页面/公开文档，无法从官方页直接核实的已标「未核实」。价格与限流随厂商调整，开通前请以控制台为准。

## 0. 结论（先看这里）

1. **当前代码已有一个通用搜索网关契约**：`HttpSearchProvider`（`django/hrp/leads/search_providers.py`）向 `HRP_LEAD_SEARCH_BASE_URL` 发送 `POST`，body 为 `{"query","limit"}`，可选 `Authorization: Bearer $HRP_LEAD_SEARCH_API_KEY`；要求响应 `{"results":[{title,url,snippet,content,company}]}`（`title`、`url` 必填且 `url` 必须是 http/https）。A 路按「姓名 公司 职位」每次取 5 条（`SEARCH_LIMIT=5`），失败只显示「公开搜索失败：…」，不阻断贴入链接。
2. **两条接入路线**：
   - **薄网关（不改应用代码，最快）**：在 `scripts/` 起一个本地/内网服务，把任一家厂商的请求/响应翻译成上述 JSON 契约；应用只需配 `HRP_LEAD_SEARCH_BASE_URL`（+ 可选共享 `HRP_LEAD_SEARCH_API_KEY`）。适合先接一家做验证。
   - **厂商专用适配器（推荐长期）**：在 `hrp/leads/search_providers.py` 新增 `BochaSearchProvider` / `BraveSearchProvider` 等，用 `HRP_LEAD_SEARCH_PROVIDER` 选择，Key 只从 env 读取；无需中间服务，可直接加 mock 单测。
3. **推荐组合**：
   - **中文金融人选 / 国内社交平台线索** → 首选 **博查 Bocha Web Search API**（官方文档目录价 ¥0.036/次，国内可直连，返回 `name/url/snippet/summary/siteName/datePublished`）。
   - **英文 / Google 结果** → **Brave Search API**（$5/1,000 次，独立索引；注意官方 FAQ：要存储结果需订阅明确授予 storage rights 的方案）或 **Tavily**（Free 1,000 credits/月，$0.008/credit，basic 1 credit/次，结果带 `content` 摘要）。
   - **Serper** 可作 Google SERP 备选，但官方价格未直接核实（见 §2）且属 SERP 抓取类服务。
4. **不要新接入**：Google Custom Search JSON API 官方页明示「不对新客户开放」（现有客户 2027-01-01 停止）；Bing Web Search API 已于 2025-08-11 退役，新 Key 不可用。

## 1. 当前搜索网关契约（代码事实）

| 项 | 现状 |
|---|---|
| 选择逻辑 | 有 `HRP_LEAD_SEARCH_BASE_URL` → `HttpSearchProvider`；否则 `FakeSearchProvider`（本地夹具，默认对姓名查询返回空） |
| 请求 | `POST` base_url；header `Content-Type: application/json`；有 Key 时 `Authorization: Bearer <key>`；body `{"query": "...", "limit": 5}` |
| 响应要求 | JSON 对象且含 `results` 列表；每项取 `title/url/snippet/content/company`；`title` 为空或 `url` 非 http/https 的条目被丢弃；取前 `limit` 条 |
| 错误映射 | HTTP 错误 → `搜索网关返回错误（HTTP xxx）`；连接/超时 → `搜索网关连接失败或超时`；结构不对 → `搜索网关返回结构不符合预期` |
| A 路使用 | `lookup_public_web._collect_search_hits`：query = `姓名 公司 职位`；搜索结果中社交平台链接只作为候选（不抓站内页），其他公网链接交给 SSRF 安全抓取（每次最多 5 条） |
| 环境变量 | `HRP_LEAD_SEARCH_BASE_URL`、`HRP_LEAD_SEARCH_API_KEY`、`HRP_LEAD_SEARCH_TIMEOUT`（默认 10 秒）；超时秒数非法时回退 10 |

## 2. 候选服务商对比

### 2.1 博查 Bocha Web Search API（中文首选候选）

- 官方来源（访问 2026-12-28）：
  - API 文档：https://bocha-ai.feishu.cn/wiki/RXEOw02rFiwzGSkd9mUcqoeAnNK
  - API 定价：https://bocha-ai.feishu.cn/wiki/JYSbwzdPIiFnz4kDYPXcHSDrnZb
  - 控制台：https://open.bocha.cn
- 价格（官方定价文档）：Web Search API 目录价 **¥0.036/次**；支持按量付费与资源包；限速按账户累计充值分层（Tier 0 ¥0：1 QPS / 30 QPM / 1000 QPD；Tier 1 ¥10：5 QPS / 200 QPM / 10000 QPD；更高档见文档）。
- 接口（官方文档）：
  - `POST https://api.bocha.cn/v1/web-search`（文档当前写法；公开示例中也见 `https://api.bochaai.com/v1/web-search`，**两个域名并存，注册后以控制台示例为准**）
  - Header：`Authorization: Bearer {API KEY}`、`Content-Type: application/json`
  - body：`query`（必填）、`freshness`（可选，`noLimit`/`oneDay`/`oneWeek`/`oneMonth`/`oneYear`/日期范围）、`summary`（可选）、`count`（可选）
  - 响应：文档称兼容 Bing Search API，网页字段含 `name/url/snippet/summary/siteName/siteIcon/datePublished`；公开示例的包装为 `{"code":200,"data":{"webPages":{"value":[...]}}}`（**包装结构来自公开示例，未用真实 Key 验证**）
- 映射到我们的 `results`：`title=name`、`url=url`、`snippet=snippet`、`content=summary`、`company=siteName`（或留空）。
- 适配方式：新增专用 `BochaSearchProvider`（POST + Bearer，直接映射），或网关翻译。
- 注意：暂未实测中文姓名命中率；文档称“全网搜索”，但不保证覆盖国内社交平台站内页。

### 2.2 Brave Search API（英文/独立索引候选）

- 官方来源（访问 2026-12-28）：
  - 产品/定价页：https://brave.com/search/api/
  - Quickstart：https://api-dashboard.search.brave.com/documentation/quickstart
- 价格（官方页结构化报价 + 正文）：Search plan **$5 / 1,000 requests**，最高 50 QPS；免费额度按方案提供（官方 FAQ：即使只用免费 credits 也需绑定信用卡）。
- 接口（官方 Quickstart）：
  - `GET https://api.search.brave.com/res/v1/web/search?q=...`
  - Header：`X-Subscription-Token: <API_KEY>`、`Accept: application/json`
  - 响应：`{"web":{"results":[{"title","url","description","age",...}]}}`
- 映射：`title`、`url`、`snippet=description`、`content` 留空（或用额外端点补内容）。
- 适配方式：因为现有 `HttpSearchProvider` 是 POST，需专用适配器（GET + 自定义 Header）或网关转换。
- **重要限制（官方 FAQ）**：若需要**存储** API 返回结果（部分或全部），必须订阅明确授予 **storage rights** 的方案（目前需联系销售定制）；我们的候选/证据会落库，接入前需确认方案或调整存储策略。另：Brave 不对第三方网页内容授予权利，抓取链接需自行合规。

### 2.3 Tavily Search（AI 检索/摘要候选）

- 官方来源（访问 2026-12-28）：
  - 计费文档：https://docs.tavily.com/documentation/api-credits
  - Search API 文档：https://docs.tavily.com/documentation/api-reference/endpoint/search
- 价格（官方文档）：Free **1,000 credits/月**（无需信用卡）；Pay-as-you-go **$0.008/credit**；Project $30/4,000 credits；Basic Search **1 credit/次**、Advanced Search **2 credits/次**。
- 接口（官方文档）：
  - `POST https://api.tavily.com/search`
  - Header：`Authorization: Bearer tvly-YOUR_API_KEY`
  - body：`query`、`max_results`（默认 10，0–20）、`search_depth`（basic/fast/advanced）等
  - 响应：`results` 列表，含 `title`、`url`、`content`、`score` 等
- 映射：`title`、`url`、`snippet=content`（可截断）、`content=content`。
- 适配方式：现有 `HttpSearchProvider` 的 body 只有 `query/limit`，Tavily 需要 `max_results` 等字段，语义不完全一致 → 建议专用适配器或网关。
- 注意：偏 AI 检索与摘要；中文与国内平台覆盖未实测。

### 2.4 Serper（Google SERP 备选，价格未直接核实）

- 官方来源（访问 2026-12-28）：https://serper.dev/（首页示例响应为 `organic:[{title,link,snippet,position,...}]`）。
- 接口（公开示例/文档转述，未用 Key 实测）：`POST https://google.serper.dev/search`；Header `X-API-KEY`；body `{"q","num","gl","hl"}`；响应取 `organic[].title/link/snippet`。
- 价格：多个第三方页面（2026-12 转述自 serper.dev 首页）称：2,500 免费查询；Starter $50/50,000 credits（$1/1,000）、Standard $375/500,000、Scale $1,250/2.5M、Ultimate $3,750/12.5M（$0.30/1,000），付费 credits 6 个月有效。**官方页面动态渲染，本轮未直接核实价格**。
- 映射：`title`、`url=link`、`snippet`。
- 风险：Google SERP 抓取类服务，使用前需评估 Google 服务条款与数据合规；中文/国内平台覆盖有限。

### 2.5 已不可用/不推荐新接入

| 服务 | 官方来源（访问 2026-12-28） | 状态 |
|---|---|---|
| Google Custom Search JSON API | https://developers.google.com/custom-search/v1/overview | 官方页明确：仅适用于现有客户，服务将于 **2027-01-01 停止**，**不对新客户开放**；现有客户 100 次/天免费、超出 $5/1,000 |
| Bing Web Search API | https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement | 官方页：**2025-08-11 退役**，现有实例全部下线，不再提供给新客户注册（推荐改用 Azure AI Agents 的 Grounding with Bing Search） |

## 3. 建议的接入方案

### 3.1 环境变量（建议新增，保持向后兼容）

| 变量 | 说明 |
|---|---|
| `HRP_LEAD_SEARCH_PROVIDER` | 建议新增：`http_json`（现有默认）/`bocha`/`brave`/`tavily`；未设时保持现有行为（有 `BASE_URL` 走 `http_json`，否则 `FakeSearchProvider`） |
| `HRP_LEAD_SEARCH_API_KEY` | 厂商 Key（仅来自 env，不落库、不打印、不写审计） |
| `HRP_LEAD_SEARCH_BASE_URL` | 仅 `http_json` 网关使用（兼容现有部署） |
| `HRP_LEAD_SEARCH_TIMEOUT` | 超时秒数（默认 10） |

### 3.2 推荐实施顺序（博查优先）

1. 新增 `BochaSearchProvider`：`POST {base_url}/v1/web-search`，body `{"query": query, "count": min(max(limit, 1), 50), "freshness": "noLimit", "summary": True}`，Bearer Key；解析 `data.webPages.value`，对 `name/url` 做与现有 `HttpSearchProvider` 相同的过滤（非 http/https 丢弃），`snippet` 优先 `snippet`，`content` 取 `summary`。
2. 错误映射与现有保持一致：401/403 →「搜索网关鉴权失败，请检查 API Key 配置」；429 →「搜索网关请求过于频繁」；超时/连接失败 →「搜索网关连接失败或超时」；结构异常 →「搜索网关返回结构不符合预期」。
3. 单测：注入本地 HTTP mock / monkeypatch `urllib.request.urlopen`，覆盖 200 正常映射、401、429、超时、非 JSON、`data.webPages.value` 缺失、字段缺失过滤；**不在测试中发真实请求**。
4. 配好后 A 路无需改动：`lookup_public_web` 自动用新 provider 的 `search(query, limit=5)`；搜索结果里的社交平台链接会被记为待确认候选（不抓站内页），其他公网 URL 走 SSRF 安全抓取。

### 3.3 成本估算（仅按官方标价粗算）

| 场景 | 计算 | 约成本 |
|---|---|---|
| 博查 | 每次自动查找 1 次搜索 × ¥0.036 | **¥0.036/次**；1,000 次 ≈ ¥36 |
| Tavily | basic = 1 credit；Project 档 $30/4,000 credits 或 PAYG $0.008 | ≈ $0.0075–0.008/次；1,000 次 ≈ $7.5–8 |
| Brave | $5/1,000 requests（storage rights 方案另询价） | ≈ $0.005/次；1,000 次 ≈ $5 + 方案费用 |

> 估算不含重试、翻页与失败调用；博查/Serper/Tavily 的具体计费口径以控制台账单为准。

## 4. 未核实项

1. 全部候选均未用真实 Key 调用（无 Key），实际响应包装、错误码、限流与账号可用性以注册后为准；
2. 博查的两个接口域名（`api.bocha.cn` / `api.bochaai.com`）、免费额度、当前价格与 `count` 上限未在真实账号验证；
3. Brave「storage rights」方案的价格与是否适合本项目（会存储候选与证据）未核实，需联系 Brave 销售；
4. Serper 官方价格本轮未直接抓取（仅第三方转述 2026-12 数据）；
5. 各厂商对中文人名 + 公司/职位的命中率、重名干扰、国内社交平台链接覆盖率未实测；
6. 搜索结果的存储、个人信息处理与各厂商 ToS 合规性需法务确认，本文件不构成法律意见。
