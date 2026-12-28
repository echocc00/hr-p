---
status: current
date: 2026-12-28
phase: 2026-12-28-lead-mining-fetch
project_id: 103
---

# 调研：猎聘「猎头发布」职位实抓通道（开源项目 / 官方 MCP / 公开接口 / 第三方 API） · 2026-12-28

> 输入：用户 2026-12-28 追加指令「导入的时候要支持导入链接，实抓猎聘这个功能要支持，调研下有没项目支持，或者提供 api 接口，我理解应该是有的，就像抖音也是防爬的，但也有项目做，或者提供接口出来」。
> 检索日期：2026-12-28。外部事实以官方页面、GitHub API/仓库文件与 2026-12-28 实际 HTTP 探测为主；二次资料只作线索。本轮未接入任何第三方付费服务或猎聘官方 MCP。

## 0. 结论

1. **有公开可用的猎聘 PC 搜索接口（免登录）**：`POST https://api-c.liepin.com/api/com.liepin.searchfront4c.pc-search-job`，请求体 `mainSearchPcConditionForm.jobKind="1"` 即筛选「猎头发布」职位（链接形如 `/a/<id>.shtml`；`jobKind="2"` 为企业直招 `/job/<id>.shtml`）。2026-12-28 实测（上海 + 量化 + jobKind=1）返回 42 张卡片，含标题、城市、薪资、经验/学历、发布猎头（如「肖先生 / 猎头顾问」）与匿名公司名（如「某上海基金/证券/期货公司」）。
2. **详情页可取到 JD 正文**：猎聘详情页（如 `https://www.liepin.com/a/83265277.shtml`）200 返回约 31KB HTML，包含 `application/ld+json` 的 `JobPosting`（标题/正文/城市/经验/学历/发布时间/匿名公司/职位 ID）与正文锚点 `<dd data-selector="job-intro-content">`；发布猎头在 HTML 转义 JSON 的 `recruiterName` 字段，薪资在 `<meta name="description">` 的「薪资…」片段（JSON-LD 的 `baseSalary` 只有 `unitText`，无金额）。
3. **官方 MCP 不适合本需求**：`https://open-agent.liepin.com/mcp/user`（Streamable HTTP）`tools/list` 匿名可见，工具 `search-jobs` / `user-search-job` 只有关键词/城市/经验/学历/公司性质/薪资/公司名/页码等参数，**没有 jobKind（猎头发布）筛选，也没有 JD 详情接口**；`tools/call` 无 token 返回 401，需在 `https://www.liepin.com/mcp/server` 登录获取 `x-user-token`（60 次/分，90 天有效）。本 phase 不接入，仅记录。
4. **开源项目只能借鉴实现，没有可直接依赖的整轮子**：`rockbenben/ai-job-search-cn`（MIT）的 `.agents/skills/liepin-search` 提供了 CLI、夹具与 URL 参考，标注仅供个人低频使用；其余仓库或无人维护、或 license 为 GPL/AGPL/无 license；第三方付费 API（Apify、Anysite）按量计费且合规责任在调用方。按仓库约束「不新增第三方依赖」，本 phase 用标准库 `urllib.request` 实现公开接口 + 详情页解析。
5. **本仓库落地边界（契约 #67 nonGoals）**：实抓默认关闭（`HRP_LIEPIN_ENABLED` 默认 0）、每日上限默认 50、最小请求间隔默认 1500ms、Cookie 可选；只抓公开列表与详情页 JD；**不绕过验证码/登录风控、不使用代理池/账号池**，遇挑战页立即停止且不落半成品；不承诺猎聘接口长期稳定。

## 1. 官方渠道：猎聘 MCP

| 项 | 实测 / 记录 |
|---|---|
| 端点 | `https://open-agent.liepin.com/mcp/user`（Streamable HTTP） |
| `tools/list` | 匿名可返回；工具含 `search-jobs`、`user-search-job` |
| 参数 | `jobName` / `address` / `workExperience` / `eduLevel` / `compNature` / `salaryFloor` / `salaryCap` / `salaryKind` / `companyName` / `page` |
| `tools/call` 无 token | 401：`Client error '401 Unauthorized' for url 'http://open-api.tongdao.cn/mcp/search-job'` |
| 鉴权 | 需 `x-user-token`：在 `https://www.liepin.com/mcp/server` 登录获取，60 次/分，90 天有效 |
| 缺口 | 无 `jobKind` 猎头发布筛选、无职位详情/JD 正文接口；需个人登录态 |
| 结论 | **不接入**（非目标）；实抓走公开 PC 搜索接口 + 详情页 |

## 2. 公开 PC 搜索接口（本 phase 实抓通道）

### 2.1 请求

```http
POST https://api-c.liepin.com/api/com.liepin.searchfront4c.pc-search-job
Content-Type: application/json
Origin: https://www.liepin.com
Referer: https://www.liepin.com/
X-Client-Type: web
X-Fscp-Version: 1.1
X-Requested-With: XMLHttpRequest
X-Fscp-Std-Info: {"client_id": "40108"}
X-Fscp-Trace-Id: <uuid>
User-Agent: <Chrome UA>
Cookie: <可选；HRP_LIEPIN_COOKIE>
```

```json
{
  "data": {
    "mainSearchPcConditionForm": {
      "city": "020",
      "dq": "020",
      "pubTime": "",
      "currentPage": 0,
      "pageSize": 40,
      "key": "量化",
      "suggestTag": "",
      "workYearCode": "0",
      "compId": "",
      "compName": "",
      "compTag": "",
      "industry": "",
      "salary": "",
      "jobKind": "1",
      "compScale": "",
      "compKind": "",
      "compStage": "",
      "eduLevel": ""
    },
    "passThroughForm": {"scene": "init", "skeyword": "量化", "sfrom": "search_job_pc"}
  }
}
```

### 2.2 实测观察（2026-12-28）

- 上海 `020` + 关键词「量化」+ `jobKind=1`：返回 42 张卡片（含 `jobCardList`，`flag=1`）。卡片字段：`job.jobId/jobKind/title/dq/salary/requireWorkYears/requireEduLevel/link/refreshTime`、`comp.compName`（匿名，如「某上海基金/证券/期货公司」）、`recruiter.recruiterName/recruiterTitle`（如「肖先生 / 猎头顾问」）。
- `job.link` 形如 `https://www.liepin.com/a/<id>.shtml`（猎头发布）；企业直招为 `/job/<id>.shtml`，`jobKind="2"`。实抓只保留 `jobKind == "1"` 的卡片。
- `currentPage` 从 **0** 起；`pageSize` 服务端固定约 40 条（另含 2 条推广位）。`pagination` 中的 `totalPage` / `hasNext` 在实测中不可信（如 42 条时 `hasNext=false` 但 `totalPage=10`），本实现不依赖 `pagination` 判断翻页，只按请求页码与卡片是否为空停止。
- 城市码映射示例：北京 `010`、上海 `020`、天津 `030`、广州 `050020`、深圳 `050090`、南京 `060020`、杭州 `070020`、合肥 `080020`、福州 `090020`、成都 `280020`；未收录城市可直接传猎聘城市码。

## 3. 详情页解析（实测 2026-12-28）

- 页面：`https://www.liepin.com/a/83265277.shtml` 200 / 约 31KB（HTML），另有 `/job/<id>.shtml` 企业直招页。
- `application/ld+json` 含 `@type: JobPosting`：`title`、`description`（JD 正文，可能含裸换行导致 `json.loads` 失败，本实现已做控制字符转义兼容）、`hiringOrganization.name`（匿名公司，不应作为发布方）、`identifier.value`（jobId）、`jobLocation.address.addressLocality`、`experienceRequirements`、`educationRequirements`、`datePosted`、`url`；`baseSalary` 在猎头页只有 `unitText`，**无金额**。
- 正文锚点：`<dd data-selector="job-intro-content">…</dd>`（JSON-LD 缺失时的回退）。
- 发布猎头：HTML 转义 JSON 中的 `"recruiterName":"肖先生"` 与 `"recruiterTitle":"猎头顾问"`。
- 薪资：`<meta name="description" content="…薪资50-80k·24薪,…">`；搜索卡 `job.salary` 优先，详情页 meta 兜底。
- 解析优先级：`JSON-LD JobPosting` → 标题/正文/城市/薪资/ID → `job-intro-content` 回退；`hiringOrganization.name` 只存 `raw_payload.masked_company`，`publisher` 取发布猎头名（猎头页）。

## 4. 反爬与页面边界（不绕过）

- `https://www.liepin.com/robots.txt` 含 `Disallow: /*?*`、`/user/`、`/hunter/*` 等；`api-c.liepin.com/robots.txt` 404。本实现只发低频、少量的公开列表与详情请求，不抓用户/简历/联系方式，不自动投递。
- 详情页高频访问会被 302 到 `https://wow.liepin.com/t.../transit.html`（约 1.3KB 的验证/跳转挑战页）。本实现识别 `wow.liepin.com` 或 `transit.html` → 立即停止并抛 `CrawlError(429)`，**不落任何半成品**。
- 软 404：HTTP 200 但含「此页面似乎不存在 / 我们找遍了所有地方」且无职位锚点 → `skipped` 继续。
- 停招页：含「该职位已暂停招聘」且无 `job-intro-content` → `skipped` 继续。
- 无任何验证码识别、代理池、账号池或登录态轮换逻辑；`HRP_LIEPIN_COOKIE` 仅为可选环境变量，只读不落库不打印。

## 5. 开源项目与第三方 API 对比（2026-12-28 检索）

| 候选 | 许可 | 观察（本次核对） | 结论 |
|---|---|---|---|
| `rockbenben/ai-job-search-cn` | MIT | 约 60★，2026-12-25 push；`/.agents/skills/liepin-search` 含 CLI、`url-reference.md`、城市码、夹具；标注仅供个人低频使用 | **借鉴**（URL 结构、城市码、夹具形状），不引入其运行依赖 |
| `TheQY71/liepin-scraper` | MIT | 0★，2026-07-14 push；小仓库 | 借鉴思路，不直接依赖 |
| `Meteorkid/liepin-scraper` | GPL-3.0 | 1★，2026-12-15 push；GPL 不适合并入本仓库 | 不采用 |
| `jolie-z/jobhunter-ai` | AGPL-3.0 | 68★；AGPL 传染性 | 不采用 |
| `jolie-z/Auto-JobHunter` | NOASSERTION | 91★；license 不明 | 不采用 |
| `hhd-git-code/job-crawler` | 无 license | 1★；无许可默认保留所有权利 | 不采用 |
| `silie666/job-crawler` | 无 license | 含猎聘列表抓取，2024-04 后无更新 | 不采用 |
| Apify `getascraper/liepin-scraper` | 商业托管 | 约 $1.76/1000 jobs，支持 headhunter posts，需 token | 不接入（付费第三方、无源码许可） |
| Anysite `api.anysite.io/api/liepin/jobs/search` / `/api/liepin/jobs` | 商业托管 | 20 credits / 40 results；5 credits / job；kind=company/headhunter | 不接入（付费第三方） |

## 6. 本仓库实现映射

| 能力 | 位置 |
|---|---|
| URL 校验与 SSRF 防护（仅 http/https；拒绝私网/环回/链路本地/云元数据/file/ftp；重定向逐跳校验；10s 超时与 2MB 上限） | `django/hrp/leads/link_import.py` |
| 通用 HTML JSON-LD `JobPosting` 与猎聘详情解析、挑战/软 404/停招识别 | `django/hrp/leads/importers.py`（`parse_liepin_detail_html`、`detect_liepin_page_problem`） |
| 链接导入服务与整批校验（`source_kind="url"`，复用去重与审计） | `django/hrp/leads/services.py`、`importers.validate_items` |
| 猎聘低频实抓（搜索 API + 详情页、`jobKind=1`、每日上限、间隔、挑战即停、去重、可注入 fetcher） | `django/hrp/leads/crawler.py` |
| 管理命令 | `django/hrp/leads/management/commands/crawl_liepin_leads.py` |
| 工作台入口 `/leads/import/`（格式含「链接导入」） | `django/hrp/workbench/views.py`、`templates/workbench/lead_import.html` |
| 离线测试 | `django/tests/test_leads_url_import.py`、`django/tests/test_leads_crawler.py`、`django/tests/test_leads_views.py` |
| 实抓 smoke 记录 | `docs/leads/使用与验收.md` §4（2026-12-28 实测 fetched=2 imported=2） |

## 7. 风险与限制

- 猎聘接口/页面结构可能随时变更；解析锚点集中在一处，变更时只调解析器与夹具，不承诺长期稳定。
- 匿名公司名不可作为真实雇主；匹配仍由 JD 特征 + 搜索 + 顾问确认完成。
- 实测为 2026-12-28 单次低频调用，不代表高频/长期可用性；若遇风控挑战页会立即停止并如实报错。
- 仅用于个人低频线索收集；不抓简历/联系方式，不做投递或外发，不绕过验证码与登录风控。

## 8. 来源

- 猎聘官方 MCP：`https://open-agent.liepin.com/mcp/user`；token 获取页 `https://www.liepin.com/mcp/server`（2026-12-28 实测 `tools/list` 与无 token `tools/call` 401）。
- 猎聘公开 PC 搜索接口：`https://api-c.liepin.com/api/com.liepin.searchfront4c.pc-search-job`（2026-12-28 实测）。
- 猎聘详情页：`https://www.liepin.com/a/83265277.shtml`（2026-12-28 实测 200）。
- `https://www.liepin.com/robots.txt`（2026-12-28 读取）。
- GitHub 仓库：`https://github.com/rockbenben/ai-job-search-cn`、`TheQY71/liepin-scraper`、`Meteorkid/liepin-scraper`、`jolie-z/jobhunter-ai`、`jolie-z/Auto-JobHunter`、`hhd-git-code/job-crawler`、`silie666/job-crawler`（GitHub API 元数据与仓库文件，2026-12-28）。
- 第三方 API：Apify `getascraper/liepin-scraper`；Anysite `https://api.anysite.io/api/liepin/jobs/search` 与 `/api/liepin/jobs`（2026-12-28 查得，未接入）。
