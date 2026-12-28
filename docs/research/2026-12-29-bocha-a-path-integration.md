---
status: current
date: 2026-12-29
phase: 2026-12-28-outreach-lookup
---

# 方案：博查（Bocha）Web Search 接入 A 路公开网页（2026-12-29）

> 输入：用户要求整理博查 A 路接入方案：字段映射、10 条真实查询验收样例及失败判定，供拿到 Key 后实测。
> 当前状态：**2026-12-29 已用用户提供的 Key 完成首轮真实验收（10 条查询 + 3 次补充/复核调用，共 13 次调用），并已实现 `BochaSearchProvider` 与 A 路接入，A 路 4 项集成检查通过（本地 mock 博查响应，经真实 `collect_public_web_candidates` 链路）**。Key 未写入仓库、文档或输出；实测结果与接口事实已回填到 §2.2、§4.3、§4.4、§7。生产启用仍待 ToS 4.1 与证据落库合规确认。
> 来源（2026-12-29 复核）：
> - 官方 Web Search API 文档：https://bocha-ai.feishu.cn/wiki/RXEOw02rFiwzGSkd9mUcqoeAnNK（页面最近修改 11-16）
> - 官方 API 定价：https://bocha-ai.feishu.cn/wiki/JYSbwzdPIiFnz4kDYPXcHSDrnZb（页面最近修改 06-03）
> - 控制台：https://open.bocha.cn ；服务协议：https://open.bochaai.com/terms-of-service
> - 官方 LangChain 示例（飞书）：https://bocha-ai.feishu.cn/wiki/XXCsw2Dyjiny8OkJl0KcWjyOnDb
> - 参数补充（第三方镜像文档，仅作参考）：https://docs.console.zenlayer.com/api-reference/cn/ai/mcpg/web-search/bochaai
> - 前期调研与现有代码：`docs/research/2026-12-28-search-gateway-integration.md`、`django/hrp/leads/search_providers.py`、`django/hrp/outreach/lookup_public_web.py`

## 0. 结论（先看这里）

1. 博查 Web Search 是通用网页搜索接口，作为 A 路「搜索网关」后端；只返回候选网页（标题、链接、片段、摘要），不直接提供邮箱/电话。A 路仍按现有逻辑：社交平台链接只记候选、不抓站内页；非社交链接走 SSRF 安全抓取并明示抽取。
2. **实测结论（2026-12-29）**：10 条样例均返回 HTTP 200 且响应结构可解析（`data.webPages.value`）；正向 9 条按 §4.1 口径全部通过，但 Q07（李佳琦/美腕）仅靠 `summary` 顺带提及命中，属于弱相关，单独记为质量观察；Q10 返回无关结果但无异常；按 §4.4 达到 API/字段验收 Go。`BochaSearchProvider` 已实现并通过 A 路 4 项集成检查（本地 mock 博查响应，经真实 A 路链路验证）；ToS 合规确认前暂不启用生产。
3. 核心字段映射：`name → title`、`url → url`、`snippet → snippet`、`summary → content`（请求 `summary: true`）、`company` 留空（`siteName` 是来源网站名，不等于雇主，不映射）；`title` 为空或 `url` 非 http/https 的条目丢弃；A 路每次 `limit=5`。
4. 整批门槛与实测结果：技术结构 10/10 成功且可解析（已通过）；正向 9 条至少 8 条达到各自通过线且 Q01、Q02、Q09 必须通过（按口径 9/9 通过；Q07 弱相关需观察）；Q10 负例不报错/崩溃（已通过）；A 路集成 4 项全过（本地 mock 验证，已通过）。任一硬失败按 §6 判定，不静默回退假数据。
5. 验收成本：首轮实际 13 次调用（10 条样例 + 2 次结构/摘要复核 + 1 次空结果探测），按目录价 ¥0.036/次约 ¥0.468；官方定价页列 Web Search API「免费试用 1000 次、0 元、3 个月」，实际扣费与资格以控制台为准。

## 1. 搜索契约与 A 路调用链（代码事实）

- 契约（`django/hrp/leads/search_providers.py`）：
  - `get_search_provider()`：`HRP_LEAD_SEARCH_PROVIDER=bocha` 时返回 `BochaSearchProvider`（endpoint 默认 `https://api.bocha.cn/v1/web-search`，`HRP_LEAD_SEARCH_BASE_URL` 可覆盖；Key 取 `HRP_LEAD_SEARCH_API_KEY`，缺 Key 不回退 Fake）；未设置或其它值时保持旧逻辑：默认 `FakeSearchProvider`，设置 `HRP_LEAD_SEARCH_BASE_URL` 后使用 `HttpSearchProvider`。
  - `BochaSearchProvider.search(query, limit)`：`POST /v1/web-search`，body 为 `{"query","freshness":"noLimit","summary":true,"count":clamp(limit,1,50)}`，Header 带 `Authorization: Bearer <key>`；解析 `data.webPages.value`，映射 `name→title`、`url→url`、`snippet→snippet`、`summary→content`、`company=""`，过滤空 `title` 与非 http/https `url`；超时 `HRP_LEAD_SEARCH_TIMEOUT`（默认 10 秒）；错误按 §3.4 映射且消息不含 Key。
  - `HttpSearchProvider.search(query, limit)`：`POST base_url`，body 为 `{"query","limit"}`，有 `HRP_LEAD_SEARCH_API_KEY` 时带 `Authorization: Bearer <key>`；超时 `HRP_LEAD_SEARCH_TIMEOUT`（默认 10 秒）。
  - 响应要求 `{"results": [...]}`；每条只取 `title/url/snippet/content/company`（转字符串并 strip）；`title` 为空或 `url` 非 http/https 的条目丢弃；返回前 `limit` 条。
  - 失败抛 `SearchError`（默认 HTTP 502）：HTTP 错误「搜索网关返回错误（HTTP xxx），请稍后重试」、连接/超时「搜索网关连接失败或超时，请稍后重试」、结构异常「搜索网关返回结构不符合预期…」。
- A 路（`django/hrp/outreach/lookup_public_web.py`）：
  - `SEARCH_LIMIT = 5`；`_collect_search_hits` 的 query 为 `姓名 公司 职位` 空格拼接（空项跳过），调用 `provider.search(query, limit=5)`。
  - 搜索结果先做 http/https 与 URL 去重；社交平台域名（`SOCIAL_DOMAINS`）只走 `_candidate_from_url` 记待确认候选（带平台标签），**不抓站内页**；非社交链接进入抓取队列，顾问贴入的非社交链接优先，单次最多抓 5 条。
  - 搜索异常只追加 `公开搜索失败：{message}` 到错误列表，不阻断贴入链接的抽取；候选证据 `_evidence(title, snippet)` 取 `title｜snippet`（截 200 字）；`snippet` 为空时 `_collect_search_hits` 已回退取 `content`。
  - 所有候选都只是「待人工核实」，不会自动采纳或写入目标。
- 影响面提醒：`get_search_provider()` 同时被线索比对（`django/hrp/leads/services.py`）使用；把环境变量切到博查后，线索比对的搜索也会切到博查。首版验收只覆盖 A 路；若要保持线索比对不变，后续应拆分 provider 选择配置或单独回归验证线索比对。

## 2. 博查 Web Search API 关键事实与待核实点

### 2.1 请求

| 项 | 内容 | 核实状态 |
|---|---|---|
| Endpoint | 官方 API 文档写 `POST https://api.bocha.cn/v1/web-search`；公开教程/云市场页也见 `https://api.bochaai.com/v1/web-search` | 2026-12-29 实测确认 `.cn` 可用（HTTP 200）；`.bochaai.com` 未测试 |
| Header | `Authorization: Bearer {API KEY}`、`Content-Type: application/json` | 官方文档确认 |
| `query` | string，必填，用户的搜索词 | 官方文档确认 |
| `freshness` | string，可选；`noLimit`（默认）、`oneDay`、`oneWeek`、`oneMonth`、`oneYear`、`YYYY-MM-DD..YYYY-MM-DD`、`YYYY-MM-DD`；官方推荐 `noLimit` | 官方文档确认 |
| `summary` | boolean，可选；`true` 显示文本摘要（公开教程称返回长摘要） | 实测 `summary=true` 返回约 300–800 字摘要；默认值未单独验证 |
| `count` | integer，可选；1–50，默认 10；实际返回条数可能小于 `count` | 实测 `count=5` 返回 4–5 条，确认实际可少于 `count`；1–50 范围未逐一验证 |
| `include` / `exclude` | string，可选；按域名限定/排除，多个用竖线或逗号分隔，最多 100 个 | 官方定价页确认支持指定网站范围；具体参数细节来自第三方镜像文档，首版不使用 |
| 分页 | 官方简介称支持分页；公开教程示例使用 `page: 1` | 请求参数细节未核实；首版不传分页参数，只取第一页 |

### 2.2 响应

- 官方文档称兼容 Bing Search API；网页字段含 `name`（标题）、`url`（链接）、`snippet`（片段）、`summary`（摘要）、`siteName`（网站名称）、`siteIcon`、`datePublished`（发布时间）；图片字段含 `contentUrl/hostPageUrl/width/height`；Web Search 暂未开放视频搜索。
- **2026-12-29 实测确认（10 条真实查询，`https://api.bocha.cn/v1/web-search`）**：
  - 成功响应 `HTTP 200`，顶层键为 `code/data/log_id/msg`，`code=200`（整数），`msg=null`；`data` 键为 `_type/images/queryContext/videos/webPages`；`webPages` 键为 `someResultsRemoved/totalEstimatedMatches/value/webSearchUrl`；10 条均可从 `data.webPages.value` 取到列表。
  - 条目实际键含 `cachedPageUrl/dateLastCrawled/datePublished/displayUrl/id/isFamilyFriendly/isNavigational/language/name/siteIcon/siteName/snippet/summary/url`；抽查 Q02/Q07 共 10 条，`name/url/snippet/summary/siteName` 均非空，`datePublished` 与 `dateLastCrawled` 均存在且非空；`summary=true` 时 `summary` 约 300–800 字，`snippet` 约 100 字。
  - 请求 `count=5` 时多数返回 5 条，Q09 返回 4 条（确认实际返回可少于 `count`）；10 条均未触发 429/5xx，单次耗时约 0.56–0.76 秒。
- **仍未验证**：`https://api.bochaai.com/v1/web-search` 是否同样可用；401/403/429/5xx 与业务错误体格式；真正的空结果结构（Q10 与随机串探测仍返回 5 条无关结果，`value: []` 形态未直接观察到）；`include/exclude` 与分页参数。

### 2.3 价格与限速（官方定价文档，2026-12-29 复核）

- Web Search API 目录价 **¥0.036/次**；按量付费与资源包并存。资源包列有：免费试用 1000 次、0 元、3 个月；体验包 1000 次 3.6 元；标准包 1000 次 36 元。
- 限速按充值分层：Tier 0（¥0）1 QPS / 30 QPM / 1000 QPD；Tier 1（¥10）5 QPS / 200 QPM / 10000 QPD；更高档见官方页。
- 验收探针按 ≥1.1 秒间隔串行（约 0.9 QPS），低于 Tier 0 的 1 QPS / 30 QPM；若仍遇 429，记录并退避后重试，不并发压测。

## 3. 字段映射与适配方案

### 3.1 请求参数映射（A 路每次）

| A 路输入 | 博查参数 | 取值 | 说明 |
|---|---|---|---|
| `query = 姓名 公司 职位` | `query` | 原样传入 | 不截断、不改写；空项已由 A 路拼接时跳过 |
| `limit = 5` | `count` | `min(max(limit, 1), 50)` | A 路固定 5；其他调用方按契约上限 50 |
| 固定 | `summary` | `true` | 开启长摘要；调用费用口径见 §2.3、§7 |
| 固定 | `freshness` | `"noLimit"` | 官方推荐；人物/机构信息混合历史与近期内容，限时窗口可能漏召回 |
| 不传 | `page` / `include` / `exclude` | — | 首版只取第一页、不做域名限定；避免引入未核实参数 |

### 3.2 响应字段 → 内部搜索结果映射

| 博查返回字段 | 内部键 | 处理规则 | A 路用途 |
|---|---|---|---|
| `name` | `title` | `str().strip()`；为空则丢弃整条 | `hit["title"]`；候选证据标题；线索比对 |
| `url` | `url` | `str().strip()`；仅保留 http/https（复用 `_valid_url` 语义）；否则丢弃 | `hit["url"]`；社交判断、去重、抓取队列、候选 `source_url` |
| `snippet` | `snippet` | `str().strip()`；可为空 | `hit["snippet"]` 首选证据片段 |
| `summary` | `content` | `str().strip()`；可为空 | `snippet` 为空时由 A 路 `or` 回退；线索比对拼入证据文本 |
| `siteName` | `company` | **不映射**，`company` 固定为 `""` | 来源网站名不是雇主名，避免污染 `company` 语义；A 路不使用 `company` |
| `siteIcon` / `datePublished` / `dateLastCrawled` / `displayUrl` / `id` | — | 丢弃 | 当前内部搜索契约无对应字段 |

- 映射后每条始终包含 5 个字符串键：`title/url/snippet/content/company`，与现有 `HttpSearchProvider` 的 `_item` 契约一致。
- 跳过非 dict 条目；丢弃 `title` 为空或 `url` 非 http/https 的条目；按博查返回顺序保留前 `limit` 条；URL 去重由 A 路 `_collect_search_hits` 再做。
- 不把 `summary` 伪装成 `snippet`：保持字段语义，A 路已支持 `snippet` 为空时回退 `content`。若实测发现 `snippet` 过短影响证据可读性，作为单独决策再评审，不在首版暗中改映射。
- 若走「薄网关」形态（不改应用代码，让现有 `HttpSearchProvider` 指向本地网关），网关按上表输出 `{"results": [...]}` 即可，映射规则完全一致。

### 3.3 响应包装解析规则（已实现，按实测修正）

> 2026-12-29 实测：成功响应均使用 `data.webPages.value`，未出现顶层 `webPages.value` 形态；首版按 `data.webPages.value` 解析即可，暂不增加顶层兜底。

1. 非 JSON 对象 → `SearchError("搜索网关返回结构不符合预期")`。
2. HTTP 2xx 后检查业务码：若存在 `code` 且不为 200（整数 200；字符串 `"200"` 可归一），按业务错误处理；实测成功响应 `code=200`（整数）。
3. 取 `data.webPages.value`；`data` 非对象、`webPages` 非对象、`value` 非 list → 结构错误，**不得吞成空列表**。
4. 无结果形态仍未实测（Q10 与随机串探测均返回 5 条无关结果）；适配器仍要求 `value` 为 list（空 list 即返回 `[]`），对缺少 `webPages`/`data` 等形状先保持报错，除非后续实测确认另有合法空结果形态。
5. 顶层 `webPages.value` 兜底本轮未出现，首版不必兼容；若后续实际数据出现该形态，再按实测记录扩展。

### 3.4 错误映射（`SearchError`，默认 `status=502`）

| 场景 | 建议消息 | 行为 |
|---|---|---|
| 未配置 Key（`HRP_LEAD_SEARCH_PROVIDER=bocha` 且 `HRP_LEAD_SEARCH_API_KEY` 为空） | `搜索网关未配置 API Key，请检查配置` | 不发请求、不回退 Fake/演示数据 |
| HTTP 401/403 | `搜索网关鉴权失败，请检查 API Key 配置` | 不重试；不打印 Key |
| HTTP 429 | `搜索网关请求过于频繁，请稍后重试` | 可退避 1 次；仍失败则抛错 |
| 其他 HTTP 非 2xx | `搜索网关返回错误（HTTP {code}），请稍后重试` | 与现有 `HttpSearchProvider` 风格一致 |
| 连接失败 / 超时 / OSError | `搜索网关连接失败或超时，请稍后重试` | 同现有 |
| 非 JSON | `搜索网关返回结构不符合预期` | 同现有 |
| 业务 `code != 200` | `搜索网关返回错误（业务码 {code}），请稍后重试`（实测后按 401/403/429/余额不足细化） | 不把原始响应或 Key 拼进消息；如需排障只记录安全日志 id |
| 缺少 `data.webPages.value` / 列表类型不对 | `搜索网关返回结构不符合预期（缺少 webPages.value 列表）` | 不得静默返回空 |

- Key 只从服务端环境变量读取；不落库、不打印、不写审计、不进入异常消息。
- A 路会把失败显示为 `公开搜索失败：{message}`，不阻断顾问贴入链接的抽取。

### 3.5 适配器接入点（已实施）

- 新增 `BochaSearchProvider`（放在 `django/hrp/leads/search_providers.py`，与 `HttpSearchProvider` 同级）：
  - `name = "bocha"`；构造参数含 `api_key`、`base_url`（默认 `https://api.bocha.cn/v1/web-search`）、`timeout`（默认 10 秒）。
  - `search(query, limit=5)` 按 §3.1 发请求、§3.2 映射、§3.3 解析、§3.4 抛错；用 stdlib `urllib`（不新增依赖）。
- 环境变量：

| 变量 | 说明 |
|---|---|
| `HRP_LEAD_SEARCH_PROVIDER` | 新增；设为 `bocha` 启用博查；未设置或其它值时保持旧逻辑（有 `HRP_LEAD_SEARCH_BASE_URL` 走 `http_json`，否则 Fake） |
| `HRP_LEAD_SEARCH_API_KEY` | 博查 API Key；仅来自 env |
| `HRP_LEAD_SEARCH_BASE_URL` | 可选覆盖博查 endpoint；`provider=bocha` 时校验 http/https，默认 `https://api.bocha.cn/v1/web-search` |
| `HRP_LEAD_SEARCH_TIMEOUT` | 超时秒数，默认 10；复用现有变量 |

- `get_search_provider()` 选择顺序：先看 `HRP_LEAD_SEARCH_PROVIDER=bocha` → `BochaSearchProvider`；否则沿用现有逻辑。`provider=bocha` 但没有 Key 时返回 provider 对象，由 `search()` 抛可读错误（不静默回退 Fake）。
- 单测（只用本地 mock，**不发真实网络请求**）：
  - 请求：endpoint、`Authorization`、`Content-Type`、body 的 `query/freshness/summary/count`、`count` 截断 1–50、不传分页。
  - 映射：正常字段映射；`snippet` 空时 content 回退；`siteName` 不写入 `company`；空 `title`/非 http(s) `url`/非 dict 丢弃；顺序与 `limit` 截断。
  - 响应与错误：`data.webPages.value` 正常、顶层兜底（如实测确认）、`code != 200`、缺包装、非 JSON、HTTP 401/403/429/500、超时/连接失败、未配 Key；断言消息不含 Key。
  - 配置：`get_search_provider()` 旧行为不变；`PROVIDER=bocha` 生效；未配 Key 不回退 Fake。
  - A 路集成：社交 URL 不传入 fetcher；非社交抓取上限 5；候选证据为 `title｜snippet`；搜索失败时贴入链接仍被处理。
- 代码改动后的工程门：
  ```bash
  cd django
  uv run pytest -q
  uv run ruff check --no-fix .
  uv run ruff format --check .
  uv run python manage.py check
  uv run python manage.py makemigrations --check --dry-run
  cd ..
  bash scripts/verify_outreach_lookup_flow.sh
  bash scripts/verify_outreach_flow.sh
  ```

## 4. 10 条真实查询验收样例

### 4.1 判定口径

- **查询词**：必须与 A 路 `_collect_search_hits` 拼出的字符串完全一致（`姓名 公司 职位`，单空格）。这 10 条在附录 A 中按该格式固定。
- **有效结果**：响应条目经 §3.2 映射后，`title` 非空且 `url` 为 http/https，按原顺序取前 5 条。
- **强相关命中**：对条目 `title + url + snippet + summary` 做小写包含判断，必须**同时**出现「姓名」与「机构/职位锚点」之一（各条锚点见附录 A）。只有姓名、没有锚点记为弱相关，不计入通过。
- **通过 / 失败**：
  - 通过 = 满足该条通过线，且没有触发 §6 的 F1–F3（接口/结构/映射）失败。
  - 失败 = 触发该条失败判定，或任一 F1–F3；实测前结果栏留空，不得预填“通过”。
- 人物角色为公开常见表述，仅用于公开网页搜索验收，不采集、不存储其联系方式；若实测时任职已变化，仍按姓名 + 机构锚点评定，不因职位变化判 API 失败。

### 4.2 样例总表

| 编号 | 类别 | 查询词（= A 路 query） | 考察点 | 通过线 | 失败判定（触发任一即该条失败；通用技术失败见 §6） |
|---|---|---|---|---|---|
| Q01 | 中文企业家基线 | `雷军 小米集团 董事长` | 中文高知名度人物、官网/百科/媒体覆盖 | 有效 ≥3；强相关 ≥2，且至少 1 条在 top3 | 有效 <3；或强相关 <2；或强相关均不在 top3 |
| Q02 | 金融保险高管 | `马明哲 中国平安 董事长` | 金融高管 + 公司简称 | 有效 ≥2；top3 有 ≥1 条强相关 | 有效 <2；或 top3 无强相关 |
| Q03 | 公募基金经理 | `张坤 易方达基金 基金经理` | 重名约束、基金垂直信息 | 有效 ≥2；top3 有 ≥1 条强相关；top1 不是明确无关同名实体 | 有效 <2；或 top3 无强相关；或 top1 为与易方达/基金经理无关的其他同名张坤 |
| Q04 | 私募基金经理 | `但斌 东方港湾 基金经理` | 私募/相对长尾的公开信息 | 前 5 有 ≥1 条强相关 | 前 5 无强相关 |
| Q05 | PE/VC 合伙人 | `沈南鹏 红杉中国 创始合伙人` | 机构 + 合伙人；中英混合召回 | 前 5 有 ≥1 条强相关 | 前 5 无强相关 |
| Q06 | 科研机构负责人 | `颜宁 深圳医学科学院 院长` | 机构官网/学术新闻 | 前 5 有 ≥1 条强相关 | 前 5 无强相关 |
| Q07 | 直播/社交人物 | `李佳琦 美腕 主播` | 直播/MCN 覆盖、社交链接候选 | 前 5 有 ≥1 条强相关；若返回社交 URL，只记录是否可被 A 路归一（非硬性） | 前 5 无强相关；或 A 路抓取社交 URL（集成阶段） |
| Q08 | 英文国际人物 | `Linus Torvalds Linux kernel creator` | 英文召回、GitHub 链接候选 | 有效 ≥2；top3 有 ≥1 条强相关 | 有效 <2；或 top3 无强相关 |
| Q09 | 重名歧义 | `张磊 高瓴资本 创始人` | 同名消歧（不同行业同名人物干扰） | top3 有 ≥1 条强相关；前 5 中明确错误同名实体 ≤2；top1 不得为明确错误同名 | top3 无强相关；或 top1 为明确错误同名；或前 5 错误同名 ≥3 |
| Q10 | 负例（不存在人物） | `顾清和 星渊虚构科技有限公司 首席占星师` | 空结果/低相关稳健性 | API 与映射正常：返回 0 条或无关结果均可（若官方以非 200 业务码表示无结果，记录并在适配器中识别为空列表）；A 路无 `公开搜索失败` | 异常/超时；未识别的响应结构；空结果被当成 502 报错；崩溃 |

### 4.3 实测记录表（2026-12-29 已回填）

| 编号 | HTTP / 业务 code | 包装路径 | 返回条数 | 有效（取 5） | 强相关名次 | 社交 URL 观察 | 判定（通过/失败） | 备注 |
|---|---|---|---|---|---|---|---|---|
| Q01 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | `m.toutiao.com/article/...`（今日头条文章，A 路会记社交候选、不抓取；非个人主页） | 通过 | 新华网/精灵数据/中华网/小米 CDN/重庆日报；summary 304–800 字 |
| Q02 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | 无 | 通过 | 和讯/中金在线/搜狐/澎湃/中国日报；覆盖金融高管 |
| Q03 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | 无 | 通过 | 搜狐/点掌财经/凤凰/东方财富/腾讯；top1 为张坤与易方达相关报道 |
| Q04 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | 无 | 通过 | 东方财富名家页/腾讯/财新/网易/雪球；覆盖私募 |
| Q05 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | 无 | 通过 | 投资界/创业邦/搜狐/新浪/OFweek；覆盖红杉中国 |
| Q06 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | `www.toutiao.com/article/...`（今日头条文章，同 Q01） | 通过 | 头条/澎湃/中国教育在线/新浪/科学网；覆盖深圳医学科学院 |
| Q07 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2（仅 summary） | 无 | 通过（弱相关） | title/snippet 均无李佳琦/美腕；仅第 1、2 条 summary 顺带提及（天猫双11、助农“李佳琦式”）；无美腕、无社交主页链接；严格人工口径可判弱命中 |
| Q08 | 200 / 200 | data.webPages.value | 5 | 5 | 1,2,3,4,5 | 无 | 通过 | Linux.com/搜狐/CSDN 两篇/搜狗百科；未返回 GitHub URL |
| Q09 | 200 / 200 | data.webPages.value | 4 | 4 | 1,2,3,4 | 无 | 通过 | 返回 4 条（少于 count=5）；4 条均为张磊+高瓴相关，无明确错误同名 |
| Q10 | 200 / 200 | data.webPages.value | 5 | 5 | — | 无 | 通过 | 返回 5 条无关结果（天眼查/搜狐/腾讯/投资界等），无目标人物/虚构公司，不崩溃、无错误；空结果形态未触发 |

补充说明：

- 额外 3 次调用：Q02 响应用于结构/字段诊断（不重复计入验收）、Q07 复核用于确认 `summary` 弱命中、随机串探测用于尝试观察空结果形态（仍返回 5 条无关结果）；均未落盘原始响应。
- 可复现性：查询词与附录 A 一致；Q01–Q10 的输出仅用于本次人工判定，不保存完整原始响应。
- Q07 若按更严口径（要求 `title` 或 `snippet` 直接出现姓名与机构/职位锚点），则不算通过；此时正向仍为 Q01–Q06、Q08–Q09 共 8/9 通过，且 Q01、Q02、Q09 通过，仍达到 §4.4 的 ≥8/9 门槛。

### 4.4 整批 Go / No-Go 门槛

- **技术结构（硬门槛）**：实测 10/10 成功（HTTP 200 + 业务 `code=200`），全部从 `data.webPages.value` 解析；无 429/5xx/超时；单次耗时约 0.56–0.76 秒。**通过**。
- **相关性**：按 §4.1 口径 Q01–Q09 全部达到各自通过线（9/9），Q01、Q02、Q09 均通过；其中 Q07 仅靠 `summary` 顺带提及（title/snippet 无目标主体），记为弱相关质量观察。若按更严口径，Q07 不通过，仍为正向 8/9 通过，达到 ≥8 门槛。**通过（Q07 观察项）**。
- **负例**：Q10 返回 5 条无关结果，无异常/结构错误；符合“0 条或无关结果均可”。**通过**。
- **A 路集成**：`BochaSearchProvider` 已实现并接入 `get_search_provider()`；§5 第 6 步 4 项检查已通过（`django/tests/test_outreach_lookup_public_web.py` 的 `test_bocha_a_path_check1_query_and_limit`、`check2_social_results_not_fetched`、`check3_fetch_cap_and_pasted_priority`、`check4_evidence_snippet_with_summary_fallback` 及 401/429/网络错误不阻断贴入链接的用例；本地 mock 博查响应，不走真实 API）。Provider 单测见 `django/tests/test_leads_adapters.py`。定向 49 passed、全量 `pytest -q` 403 passed，ruff check/format、`manage.py check`、迁移检查与两个隔离验收脚本均通过。
- **密钥与合规**：本轮 Key 只经进程环境传入，未写入仓库、文档或输出；ToS 第 4.1 条与结果/证据落库的合规确认仍未完成（见 §7），生产启用前需确认。
- **阶段结论**：API 与字段映射验收 **Go**；`BochaSearchProvider` 与 A 路集成 4 项检查 **已通过（mock 验证）**；生产启用仍待 ToS 4.1 与证据落库合规确认。未确认前不启用博查作为生产搜索源，保留现有 Fake/网关配置；不得为凑通过修改判定口径。

## 5. 拿到 Key 后的实测步骤

> 执行状态（2026-12-29）：第 1–6 步已完成（第 1–3 步真实验收见 §2.2、§4.3；第 4 步 `BochaSearchProvider` 与单测、第 5 步配置文档、第 6 步 A 路 4 项集成检查均已完成，其中第 6 步为本地 mock 验证）；第 7 步生产启用待 ToS/合规确认后执行。下列步骤保留为复验/后续实施清单。

**前置与边界**

- Key 只由服务端环境变量提供（探针用 `BOCHA_API_KEY`，落地后用 `HRP_LEAD_SEARCH_API_KEY`），不写入仓库、文档、工单、命令行参数或聊天记录；探针不落盘原始响应，只把 top5 摘要打印到终端供人工判定。
- 测试查询使用公开知名人物/虚构负例，不用于建立个人档案或批量收集数据；不访问/抓取社交平台站内页；ToS 第 4.1 条与隐私合规见 §7。
- 探针只发 `POST /v1/web-search`，不发社交平台请求，不调用 A 路抓取。

1. **确认接口与 smoke（先只跑 Q01，1 次调用）**
   - 在服务端环境注入 `BOCHA_API_KEY`（不要写进命令或仓库）；按附录 A 用一次性方式运行（不落盘）：
     ```bash
     cd /Users/mac/soft/AI/minimax/project/hr-p
     python3 - Q01 <<'PY'
     # 此处粘贴附录 A 脚本全文后执行
     PY
     ```
     也可把附录 A 临时放在仓库外文件运行（`python3 /path/outside/repo/bocha_probe.py Q01`），不要提交到仓库。
   - 记录并确认：实际可用 endpoint（`.cn` / `.bochaai.com`）、HTTP 与业务 `code`、顶层结构、`webPages.value` 路径、`name/url/snippet/summary/siteName/datePublished/dateLastCrawled` 实际出现情况、耗时。
   - 若实际包装不是 `data.webPages.value`（或业务码规则不同），**先停下**，把实际结构补进 §2.2/§3.3 与附录 A 的解析，再继续；不要把 10 条全跑完才发现结构不符。
2. **跑完 10 条真实查询**
   - 运行附录 A 全部样例（脚本内置 ≥1.1 秒间隔，共 10 次调用），逐条查看 top5 的标题、URL、片段与摘要长度。
   - 对 Q07 记录是否出现社交平台 URL（如微博/知乎/抖音/小红书/B站等），并人工确认是否属于平台域名；不要在此时打开或抓取这些社交链接。
   - 对 Q10 记录无结果时的真实返回结构（空 `value`、缺字段还是业务错误码），这是 §3.3 第 4 条的依据。
3. **填写 §4.3 记录表并按 §4.4 判定**
   - 只填汇总指标、名次、判定与备注；不把完整原始响应批量保存进仓库或文档。
   - 触发任何失败时按 §6 登记，不要改口径凑通过。
4. **若 Go：实现 `BochaSearchProvider` 与单测**
   - 按 §3.5 实现；只写本地 mock 测试，不在 `pytest` 里发真实请求；运行 §3.5 的工程门命令。
5. **更新配置文档**
   - 在 `docs/outreach/自动查找使用与验收.md` 的环境变量表补充 `HRP_LEAD_SEARCH_PROVIDER` 与博查说明；不改 A 路业务/UI/数据库字段。
6. **A 路集成验证（隔离环境；不写生产库）**
   - 用本地 stub fetcher 记录“本应抓取的 URL”，通过 `collect_public_web_candidates` 传入真实 `BochaSearchProvider`（仅跑 1–2 条样例即可）或在单测中 mock provider；确认 4 项：
     1. 搜索 query 确为 `姓名 公司 职位` 拼接，`limit=5`；
     2. 返回的社交平台 URL 只生成候选、**没有**传给 fetcher；
     3. 非社交 URL 加入抓取队列不超过 5 条，贴入的非社交链接优先；
     4. 候选证据为 `title｜snippet`（snippet 为空时取 content）；模拟 401/429/超时只产生 `公开搜索失败：…` 错误，不阻断贴入链接的候选抽取。
   - 不持久化原始搜索结果；临时测试目录/数据库用完清理。
7. **生产启用（Go 且合规确认后）**
   - 服务端环境配置：
     ```dotenv
     HRP_LEAD_SEARCH_PROVIDER=bocha
     HRP_LEAD_SEARCH_API_KEY=由服务端环境注入
     # 可选：HRP_LEAD_SEARCH_BASE_URL=https://api.bocha.cn/v1/web-search
     HRP_LEAD_SEARCH_TIMEOUT=10
     ```
   - 不要把 Key 写入仓库、`.env` 提交物或文档；轮换/泄露时按应急流程更换。A 路仍为人工触发，每次自动查找最多 1 次搜索（¥0.036）。

## 6. 失败判定与处置

| 编号 | 类别 | 判定条件（触发任一） | 处置 |
|---|---|---|---|
| F1 | 接口/鉴权/可用性 | 10 条中出现 401/403/429/5xx、连接失败/超时、余额不足或业务码表示鉴权/限流；未配 Key 却发请求 | 该条判失败；整批判 No-Go，先排查 Key/endpoint/限速/余额；不并发或循环重试 |
| F2 | 响应结构 | 非 JSON；业务 `code != 200` 且非已确认的无结果码；缺少 `data.webPages.value`（或实测确认的合法空结果形态）；`value` 非 list | 该条判失败；记录真实包装与业务码；先修解析器/补事实，未修复前不启用 |
| F3 | 字段映射 | 丢弃规则失效（空 title 或非 http(s) url 被保留）；返回超过 `limit`；`summary` 丢失；把 `siteName` 写入 `company` 造成语义偏差；合法 `snippet/summary` 未进入证据 | 判失败；按 §3.2 修正实现/网关后重测；这是代码问题，不算博查质量失败 |
| F4 | 相关性与消歧 | 单条未达到通过线；Q01/Q02/Q09 失败；正向失败 ≥2 条；结果全为同名/无关实体 | 单条判失败；整批按 §4.4 判 No-Go 或记录后评估查询改写/域名限定/换供应商；不得放宽口径 |
| F5 | A 路集成 | 社交 URL 被传给 fetcher；非社交抓取 >5 条；搜索失败阻断贴入链接；候选证据不是 `title｜snippet`（含回退）；错误信息含 Key 或堆栈 | 集成验收失败；修正实现并补测试；不得启用 |
| F6 | 负例处理 | Q10 出现异常/超时/未识别结构/崩溃，或空结果被报成 `公开搜索失败`/502 | 判失败；按 Q10 实测结构修复空结果识别并重测 |
| F7 | 安全与合规 | Key 出现在输出/日志/仓库/审计；批量保存原始响应；ToS 4.1 未确认即用于生产 | 立即停止；如泄露则轮换 Key；未确认合规前不启用生产 |

本轮实测未触发 F1/F2/F3/F6；F4 出现 Q07 弱相关观察（见 §4.3）；F5（A 路集成）已通过本地 mock 集成检查（未用真实 Key 跑完整 A 路抓取链路）；F7 的 ToS 合规确认仍待完成。

## 7. 未核实项与风险

1. **接口与字段（部分已验证，仍有未核实项）**：2026-12-29 实测确认 `https://api.bocha.cn/v1/web-search` 可用，成功响应为 `code=200` + `data.webPages.value`，条目含 `name/url/snippet/summary/siteName/datePublished/dateLastCrawled` 等字段（详见 §2.2）。仍未验证：`https://api.bochaai.com/v1/web-search` 域名、401/403/429/5xx 与业务错误体格式、真正的空结果结构、`include/exclude` 与分页；本轮无错误响应样本。
2. **注册与免费额度**：本轮 Key 由用户提供，未登录控制台核对注册方式、是否实名、免费试用 1000 次/3 个月是否发放与实际扣费；均以控制台为准。
3. **`summary=true` 的成本/时延/响应体量**：实测单次耗时约 0.56–0.76 秒，`summary` 约 300–800 字；官方按次计费页未单列摘要加价（未核实是否存在额外规则），实际账户扣费以控制台账单为准。
4. **中文/国内平台覆盖**：本轮 Q07（李佳琦/美腕）top5 无美腕与个人主页，仅第 1、2 条 `summary` 顺带提及，覆盖弱；Q01/Q06 只出现今日头条文章 URL（A 路会按 `toutiao.com` 记为“今日头条”社交候选，但并非个人主页）；博查不保证覆盖微信、微博、知乎、小红书、抖音等站内资料。
5. **ToS 第 4.1 条**：服务协议禁止「从博查搜索服务中抓取、挖掘或收集数据」、干扰服务、规避付费机制；A 路会把候选标题/片段/来源 URL 作为证据写入候选表。生产启用前应向博查/法务确认常规查询与候选证据留存是否被允许、是否需要额外授权；不批量沉淀原始搜索结果、不转售、不共享 Key。
6. **PIPL/隐私合规**：查询会把真实姓名、公司、职位发给第三方；验收只用公开人物与虚构负例。生产使用前需完成隐私评估、告知/授权与数据留存边界确认；本文件不构成法律意见。
7. **共享 provider 的影响**：`get_search_provider()` 也被线索比对使用。2026-12-29 已完成回归验证（`django/tests/test_leads_adapters.py` 的 `test_match_lead_uses_bocha_provider_when_env_enabled`、`test_match_lead_bocha_errors_return_502_without_leftovers`）：启用博查后线索比对可按 `get_search_provider()` 正常检索、字段映射、URL 去重、经 LLM 对齐落库（`run.provider="bocha"`，快照与错误不含 Key）；401/429/连接失败按 502 返回且无 run/候选残留。注意事项：线索比对每次最多发起 4 条查询（`MAX_SEARCH_QUERIES`），即最多 4 次博查调用；本地 `FakeLLMClient` 与 `scripts/mock_llm_gateway.py` 仅按结果 `company` 字段分组，而博查映射 `company=""`，因此本地假模型下产物为 0 候选；真实 LLM 已在隔离环境实测可产出非零候选并落库（详见 §7.1）。若要保持线索比对搜索源不变，后续仍可拆分 provider 选择配置。
8. **A 路边界不变**：不抓取社交平台站内页、不绕登录/验证码/robots、不猜测/拼接邮箱；博查只增加候选页来源，不改变上述边界与「只出待核实候选」的信任边界。
9. **Key 安全**：本轮 Key 只经进程环境传入，未写入仓库、文档或输出；验收使用后建议到控制台轮换/重新生成，并仅配置到服务端环境变量。

### 7.1 真实 LLM 线索比对验证记录（2026-12-29）

- **目的与环境**：确认启用博查后线索比对经真实 LLM 能产出非零候选并落库。使用隔离临时目录 + 临时 SQLite（未读写 `django/db.sqlite3`），配置经仓库外 env 文件注入（`HRP_LEAD_SEARCH_PROVIDER=bocha`、`HRP_LLM_BASE_URL=https://api.minimaxi.com/v1`、`HRP_LLM_MODEL=DeepSeek-Flash`）；未落盘原始搜索/模型响应，未记录任何 Key。
- **运行 1（诊断）**：线索标题「大模型算法工程师（猎头发布）」、城市北京；`provider=bocha`、`llm_provider=gateway`、4 条查询、`result_count=15`、耗时 8.25s、`candidate_count=0`，run 正常落库。该轮未捕获原始模型输出，0 候选原因未定性（可能受标题中「（猎头发布）」影响查询质量或模型判断）。
- **运行 2（确认非零候选）**：线索标题「大模型算法工程师」、城市北京、同 JD；4 条查询为 `北京 大模型算法工程师 招聘`、`大模型算法工程师 pytorch`、`北京 pytorch transformer`、`大模型算法工程师 cuda 公司`；`provider=bocha`、`llm_provider=gateway`、`result_count=15`、耗时 19.79s、`candidate_count=4`，真实模型输出 4 个候选且全部通过服务端对齐落库：

| 排名 | 候选公司 | 置信度 | 匹配分 | 状态 | 证据数 |
|---|---|---|---|---|---|
| 1 | 滴滴 | medium（中） | 80 | pending | 1 |
| 2 | 字节跳动 | low（低） | 75 | pending | 2 |
| 3 | 小米科技 | low（低） | 75 | pending | 1 |
| 4 | 潞晨科技 | low（低） | 75 | pending | 2 |

- **质量观察**：该次博查结果含明显无关的本地生活招聘页（如「北京烤鸭京新广场招聘信息」「盐田金地大百汇招聘信息」），模型依据结果页面文本仍产出如「滴滴」（来自「北京海淀区滴滴新橙海大厦附近招聘信息」）等候选。链路可产出非零候选，但候选相关性与噪声明显受搜索排名影响，仍必须由顾问人工核实；标题带「（猎头发布）」时出现 0 候选，建议导入/建单时清洗标题或后续优化查询构造。仅 1 次成功样本，不构成准确率或稳定性结论。

## 附录 A：10 条验收探针（只读环境变量，不落盘）

> 说明：脚本使用 Python 3 标准库；Key 只从 `BOCHA_API_KEY` 读取，不写入代码或输出；每条请求间隔 1.1 秒，不保存原始响应。默认跑全部 10 条；传编号参数可只跑指定条目（例如 `python3 - Q01 <<'PY'`）。`strong_ranks` 为按 §4.1 关键词规则计算的强相关名次，仅作辅助，最终以人工核对 top5 为准。2026-12-29 已用真实 Key 运行通过（结果见 §4.3）；Q07 说明该关键词规则会把仅在 `summary` 中顺带提及的情况计入，需人工复核。

```python
#!/usr/bin/env python3
"""博查 Web Search 10 条 A 路验收探针：只读 env、不发社交平台请求、不落盘。"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ENDPOINT = os.environ.get(
    "BOCHA_ENDPOINT", "https://api.bocha.cn/v1/web-search"
).strip()
API_KEY = os.environ.get("BOCHA_API_KEY", "").strip()
if not API_KEY:
    raise SystemExit("请先在服务端环境设置 BOCHA_API_KEY；不要写入仓库或命令行参数")

SAMPLES = [
    {
        "id": "Q01",
        "query": "雷军 小米集团 董事长",
        "name": "雷军",
        "anchors": ("小米",),
    },
    {
        "id": "Q02",
        "query": "马明哲 中国平安 董事长",
        "name": "马明哲",
        "anchors": ("平安",),
    },
    {
        "id": "Q03",
        "query": "张坤 易方达基金 基金经理",
        "name": "张坤",
        "anchors": ("易方达", "基金经理"),
    },
    {
        "id": "Q04",
        "query": "但斌 东方港湾 基金经理",
        "name": "但斌",
        "anchors": ("东方港湾",),
    },
    {
        "id": "Q05",
        "query": "沈南鹏 红杉中国 创始合伙人",
        "name": "沈南鹏",
        "anchors": ("红杉", "sequoia", "hongshan"),
    },
    {
        "id": "Q06",
        "query": "颜宁 深圳医学科学院 院长",
        "name": "颜宁",
        "anchors": ("深圳医学科学院", "院长"),
    },
    {
        "id": "Q07",
        "query": "李佳琦 美腕 主播",
        "name": "李佳琦",
        "anchors": ("美腕", "美one", "主播"),
    },
    {
        "id": "Q08",
        "query": "Linus Torvalds Linux kernel creator",
        "name": "Linus Torvalds",
        "anchors": ("linux", "kernel"),
    },
    {
        "id": "Q09",
        "query": "张磊 高瓴资本 创始人",
        "name": "张磊",
        "anchors": ("高瓴", "hillhouse", "创始人"),
    },
    {
        "id": "Q10",
        "query": "顾清和 星渊虚构科技有限公司 首席占星师",
        "name": "",
        "anchors": (),
    },
]


def extract_items(payload):
    if not isinstance(payload, dict):
        return None, "响应不是 JSON 对象"
    if "code" in payload and payload.get("code") not in (200, "200"):
        return None, (
            f"业务码非 200: {payload.get('code')} "
            f"msg={str(payload.get('msg') or '')[:120]}"
        )
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("webPages"), dict):
        web = data["webPages"]
    elif isinstance(payload.get("webPages"), dict):
        web = payload["webPages"]
    else:
        return None, (
            "缺少 webPages；顶层 keys=%s data_type=%s"
            % (sorted(payload.keys()), type(data).__name__)
        )
    value = web.get("value")
    if not isinstance(value, list):
        return None, "webPages.value 不是列表"
    return value, ""


def map_item(item):
    if not isinstance(item, dict):
        return None
    title = str(item.get("name") or "").strip()
    url = str(item.get("url") or "").strip()
    snippet = str(item.get("snippet") or "").strip()
    summary = str(item.get("summary") or "").strip()
    scheme = urllib.parse.urlsplit(url).scheme
    if not title or scheme not in ("http", "https"):
        return None
    return {
        "title": title,
        "url": url,
        "snippet": snippet,
        "content": summary,
        "company": "",
    }


def strongly_related(sample, item):
    if not sample["name"]:
        return False
    text = " ".join(
        [item["title"], item["url"], item["snippet"], item["content"]]
    ).lower()
    return sample["name"].lower() in text and any(
        anchor.lower() in text for anchor in sample["anchors"]
    )


def main():
    wanted = set(sys.argv[1:])
    samples = [s for s in SAMPLES if not wanted or s["id"] in wanted]
    for index, sample in enumerate(samples):
        if index:
            time.sleep(1.1)
        body = json.dumps(
            {
                "query": sample["query"],
                "freshness": "noLimit",
                "summary": True,
                "count": 5,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            ENDPOINT,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json",
            },
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                status = response.status
                raw = response.read()
            elapsed = int((time.monotonic() - started) * 1000)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                print(f"{sample['id']} HTTP {status} {elapsed}ms JSON 解析失败: {exc}")
                continue
            raw_items, error = extract_items(payload)
            if error:
                print(f"{sample['id']} HTTP {status} {elapsed}ms 失败: {error}")
                continue
            mapped = [
                item
                for item in (map_item(raw_item) for raw_item in raw_items)
                if item
            ][:5]
            strong_ranks = [
                str(rank)
                for rank, item in enumerate(mapped, 1)
                if strongly_related(sample, item)
            ]
            print(
                f"\n{sample['id']} HTTP {status} {elapsed}ms "
                f"raw={len(raw_items)} valid={len(mapped)} "
                f"strong_ranks={','.join(strong_ranks) or '-'} "
                f"query={sample['query']}"
            )
            for rank, item in enumerate(mapped, 1):
                print(f"  {rank}. {item['title'][:80]} | {item['url'][:120]}")
                print(
                    f"     snippet={item['snippet'][:100]!r} "
                    f"summary_len={len(item['content'])}"
                )
        except urllib.error.HTTPError as exc:
            elapsed = int((time.monotonic() - started) * 1000)
            detail = exc.read().decode("utf-8", "replace")[:300]
            print(f"{sample['id']} HTTP {exc.code} {elapsed}ms 失败: {detail}")
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.monotonic() - started) * 1000)
            print(f"{sample['id']} 连接/超时失败 {elapsed}ms: {exc}")
    print("\n完成：未落盘原始结果；请把汇总指标填回 §4.3 / §7。")


if __name__ == "__main__":
    main()
```
