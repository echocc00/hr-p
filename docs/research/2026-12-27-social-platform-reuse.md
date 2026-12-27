---
status: current
date: 2026-12-27
phase: 2026-12-27-social-platform
---

# 复用调研与落地方案：网搜来源新增「社交平台」+ 跨平台账号搜索选型 · 2026-12-27

> 输入：用户 2026-12-27「网搜的来源类型加一个社交平台，看下怎么落地，先调研下相关的项目，应该是有根据关键字，邮箱，在全平台搜索的项目」。
> 范围：只做调研与落地方案评估（wheel-first P4 定版前停下等确认），本轮不改业务代码。
> 检索日期：2026-12-27。候选事实均来自 GitHub API / 仓库 README / LICENSE / data.json 主源，未采信第三方目录的二手数字。

## 0. 结论

1. **「网搜来源类型加一个社交平台」本身是零依赖小改**：只改 Django `firstcall` 的来源枚举（模型 choices + 常量 + 迁移 + 测试断言 + 验收文档），视图/模板/对齐/提示词都是按枚举动态取值的，**不需要新增第三方依赖**。建议值 `social_platform`、展示名「社交平台」（展示名可按需改为「网搜·社交平台」，最终由用户拍板）。
2. **「按关键字 / 邮箱在全平台搜索社交账号」没有「license 合规 + 活跃维护 + 支持邮箱 + 覆盖国内平台」四项同时满足的现成开源项目**：
   - 维护最好、覆盖最广的 **Maigret（MIT，42,250 star，2026-12-26 仍有提交）只支持用户名，不支持邮箱输入**；`--keywords` 只是在已找到的主页上做关键词高亮，不是按关键词搜全平台内容。
   - 能按邮箱查的 **Blackbird 没有 LICENSE 文件（license=null）**，默认保留所有权利，不可复用/商用，且站点库依赖已归档的 WhatsMyName；**Holehe 是 GPL-3.0 且 2024-09 后停更**、靠找回密码/注册接口探测；**socialscan（MPL-2.0）只有 11 个平台（7 个支持邮箱）**、也靠注册接口探测。三者都不适合 HR 场景落地。
   - 国内平台覆盖很弱：Maigret 上游仓库 `data.json` 约 30,151 条，国内站点仅少数（微博、知乎、B 站、百度、豆瓣、CSDN）；Sherlock 596 条里只有**豆瓣** 1 个；两者均**不含**小红书、抖音、脉脉、微信、快手、头条、简书、即刻。（实现期复核更正：0.6.7 内置 `data.json` 为 11,071 站点，默认 top 500 含 CSDN、微博、知乎、豆瓣、SegmentFault；详见文末《实现期复核修正》与 D21。）
3. **推荐落地路径**：
   - **第一步（建议先做）**：只新增来源类型「社交平台」，顾问手工录入社交平台材料（与现有五类来源一致，零依赖、可逆）。
   - **第二步（可选，需用户确认后再 spike）**：把 **Maigret 0.6.7（MIT）** 作为「人工触发的社交账号检索助手」放在 Django 进程外（独立 CLI/子进程），只输出候选主页链接，由顾问逐条确认后一键写入材料（`source_type=social_platform`），**不自动写入节点 2 事实、不自动入库**。
   - **不建议**：接 Holehe / socialscan / Linkook（注册接口探测或泄露库查询的 ToS/PIPL 风险）、自研全平台爬虫（维护成本与合规风险都高）。

## 1. 检索范围与记录（L0 → L1）

| 层 | 渠道 | 查询 / 命令 | 结果 |
|---|---|---|---|
| L0 | 个人轮子库 | `sh scripts/lib-search.sh --kw "社交平台"`、`--kw "OSINT"`、`--kw "邮箱"`、`--kw "用户名"`；`python3 scripts/lib-check.py` | **未命中**（库校验通过，仅 1 条既有提醒：fastapiadmin 缺验证状态）；本轮已把外网候选写入 `library/pool/社交平台搜索.md` |
| L0.5 | 本仓库 | `grep` `SOURCE_TYPES` / `web_person` / `source_type` / `osint` / `social` | 只有 `FirstCallMaterial.SourceType` 五类来源、`Candidate.email` 与 allauth socialaccount；**无跨平台账号搜索实现** |
| L0.6 | vc-ymode 资产库 | `curl 'http://localhost:3000/api/assets/search?text=社交平台%20OSINT%20邮箱%20搜索'` | `{"hits":[]}`（未命中） |
| L1 | GitHub / Web 搜索 | `open source OSINT tool find social accounts by username and email across platforms github`；`sherlock holmes vs maigret vs blackbird OSINT username email search github license activity`；`holehe email account enumeration github license`；`Social Analyzer whatsMyName github OSINT email username search platforms` | 命中 8 个主要候选（见 §3），逐个用 GitHub API + README/LICENSE/data.json 核实 |
| L1 主源复核 | GitHub API / raw 文件 | `api.github.com/repos/<owner>/<repo>`；README；`LICENSE.md`；`sherlock_project/resources/data.json`；`maigret/resources/data.json` | 见 §3 表与 §4 事实 |

> 检索噪声排除：第三方目录还提到 OSY、user-finder、Gotcha 等小项目，仅目录提及、未做主源核实，且能力与 Maigret/Sherlock 重叠，**未纳入候选池**。另有 `OSINTVerseHQ/Social-Media-OSINT-Tools-Collection`、`soxoj/osint-namecheckers-list` 等 awesome 清单，仅作线索源。

## 2. P0 本仓库已有实现与最小改动面（方案 A）

现状（Django 主栈 `django/`，旧 `backend/`、`frontend/` 不动）：

| 位置 | 现状 | 新增「社交平台」时的改动 |
|---|---|---|
| `django/hrp/firstcall/models.py:7-23` | `FirstCallMaterial.SourceType` 五类 + `source_type`（`max_length=20`） | 新增枚举值（如 `SOCIAL_PLATFORM = "social_platform", "社交平台"`）；生成新迁移（`AlterField` 改 choices，无数据迁移，存量行不受影响） |
| `django/hrp/firstcall/constants.py:54-67` | `SOURCE_TYPES` 元组 + `SOURCE_TYPE_LABELS` | 两处同步追加一项 |
| `django/hrp/firstcall/services.py:328-363` | `add_material` 校验 `source_type in SOURCE_TYPES`；快照写 `source_type` / `source_type_label` | 无需改（自动接受新值） |
| `django/hrp/firstcall/alignment.py:258`、`prompts.py` | 按材料动态取 `source_type`；`grep -n "网搜\|SOURCE_TYPE\|source_type"` 仅见提示词文案（如「暂无网搜材料」）与 `material.get("source_type")`，无枚举硬编码 | 无需改 |
| `django/hrp/workbench/views.py:136-138, 266` | `source_type_choices` 由 `SOURCE_TYPES` 生成；`FirstCallMaterialAddView` 接收 POST `source_type` | 无需改（下拉自动多一项） |
| `django/hrp/workbench/templates/workbench/_firstcall_chain.html:197, 217-219` | 列表徽标用 `m.get_source_type_display`；`<select id="material-source-type">` 循环 `source_type_choices` | 无需改（由模型/常量驱动） |
| `django/tests/test_firstcall_chain_align.py:67-73` | 断言 `SOURCE_TYPES` 五元组 | 更新期望元组 |
| `django/tests/test_domain_models.py:252-258` | 断言 `SourceType.choices` 五元组 | 更新期望元组 |
| `django/tests/test_firstcall_chain.py`、`test_firstcall_chain_views.py` | 材料增删/权限/快照测试 | 补一条：新值可录入、非法值仍 400、输出快照 label 为「社交平台」 |
| `docs/firstcall-chain/使用与验收.md` | 当前 Django 链路验收文档（§2 节点 2 输入、§5 步骤 3、§6 已知边界） | 同步来源类型文案；若做方案 B 需改 §6「不做自动联网搜索/爬虫」边界 |
| `docs/decisions.md` | D12 记录五类来源 | 追加一条决策记录（新来源类型 + 是否接检索助手） |

> 注：`docs/firstcall/使用与验收.md` 是旧 FastAPI 栈（`/coach/first-call`）文档，按约束不改旧栈；`docs/plans/2026-12-26-*.md` 为历史计划，不回改。
> 模型 `max_length=20` 对 `social_platform`（15 字符）与中文标签均足够；无需扩字段。

## 3. P3 外网候选池（已写入 wheel-first `library/pool/社交平台搜索.md`）

| 候选 | 地址 | License | Stars | 最近 push | 输入 | 匹配点 | 缺口 / 淘汰理由 | 结论 |
|---|---|---|---|---|---|---|---|---|
| **Maigret** | https://github.com/soxoj/maigret | MIT | 42,250 | 2026-12-26 | 用户名 / 平台 ID（无邮箱） | 维护最好；有 Python 库 + CLI + Web UI；JSON/CSV/HTML/MD；上游仓库 `data.json` 30,151 站点（0.6.7 内置 11,071，默认 top500；**实现期复核：0.6.7 无 `--confidence` 参数**，见文末） | 不支持邮箱输入；`--keywords` 仅高亮主页关键词；国内覆盖有限（见文末复核：top500 含 CSDN/微博/知乎/豆瓣/SegmentFault）；`--ai` 会把报告发外部 | **保留（已选定并落地，D21）** |
| **Sherlock** | https://github.com/sherlock-project/sherlock | MIT | 124,368 | 2026-12-26 | 用户名 | 最成熟活跃、轻量易嵌、CSV/XLSX/JSON | 仅用户名；596 站点（国内仅豆瓣）；不解析主页资料 | **保留（备选）** |
| **Blackbird** | https://github.com/antoniaci/blackbird | **无 LICENSE**（API `license: null`） | 11,423 | 2026-11-03 | 用户名 / **邮箱** | 能按邮箱查 600+ 站点；PDF/CSV 导出 | 无 license 默认保留所有权利，不可复用/商用；站点库依赖已归档的 WhatsMyName；AI 画像把站点名发第三方 | **淘汰**（仅人工参考） |
| **Holehe** | https://github.com/megadose/holehe | GPL-3.0 | 16,143 | 2024-09-10 | **邮箱** | 邮箱枚举 120+ 站点 | GPL-3.0 传染；停更 2 年+；靠找回密码/注册接口探测 → ToS/PIPL 风险 | **淘汰** |
| **social-analyzer** | https://github.com/qeeqbox/social-analyzer | AGPL-3.0 | 24,768 | 2026-11-08 | 用户名 | 1000+ 站点，CLI/API/Web | AGPL 网络传染默认避开；Node 运行时与 Django 栈不一致；仅用户名 | **淘汰** |
| **WhatsMyName** | https://github.com/WebBreacher/WhatsMyName | CC BY-SA 4.0（`LICENSE.md`） | 3,099 | 2026-11-09 | 用户名（数据集） | 站点检测规则数据集，被多工具引用 | **仓库 2026-11 已归档**（最终 691 站点不再维护）；CC 是内容许可非代码；仅用户名 | **淘汰** |
| **Linkook** | https://github.com/JackJuly/linkook | MIT | 1,058 | 2026-10-01 | 用户名（附带发现邮箱） | 递归发现关联账号/邮箱；Neo4j 导出 | 项目小；默认接 HudsonRock 泄露库（`--hibp` 需 HIBP 付费 key）→ HR 隐私风险高；邮箱不是输入 | **淘汰** |
| **socialscan** | https://github.com/iojw/socialscan | MPL-2.0 | 1,887 | 2026-10-28 | 用户名 / 邮箱 | 支持邮箱；可作 Python 库 | 仅 11 个平台（7 个支持邮箱）；直接探测注册/找回接口 → ToS/PIPL 风险；不能当全平台搜索 | **淘汰** |

## 4. 关键事实核验（主源证据，2026-12-27）

- **Maigret**：GitHub API `license=MIT`、`pushed_at=2026-12-26T10:48:32Z`、`stargazers=42250`；README 开头明确「collects a dossier on a person **by username only**」；docs 说明默认扫 Majestic Million top 500，`-a` 才扫全库；`--id-type` 支持 `username / qq_id / bilibili_id / gaia_id / vk_id / ok_id / steam_id / orcid` 等，**不含 email**。本轮在隔离 venv `/tmp/mg-wheel-spike` 用 **Python 3.14.10** 实装 `maigret 0.6.7` 成功（`--version` 输出 Python 3.14.10、aiohttp 3.14.5 等），`--help` 确认 `--keywords` 语义为「highlighting. e.g. --keywords tech python」。
- **Maigret 国内站点**（上游仓库口径；实现期复核更正见文末）：对上游 `maigret/resources/data.json`（30,151 条）按域名精确匹配：微博、知乎、Bilibili、百度（`tieba.baidu.com` 接口）、豆瓣、CSDN 各 1 条；小红书 / 抖音 / 脉脉 / 微信 / 快手 / 头条 / 简书 / 即刻均为 0。
- **Sherlock**：`license=MIT`、`pushed_at=2026-12-26T11:12:16Z`、`stargazers=124368`；`data.json` 596 条；按同一域名清单匹配仅命中豆瓣 1 条，其余 13 个国内目标均为 0。
- **Blackbird**：GitHub API `license: null`（仓库根目录无 LICENSE 文件）；README 支持 `--username` / `--email`；依赖 WhatsMyName 600+ 站点。
- **WhatsMyName**：GitHub API `archived: true`，描述写明「Archived Nov 2026. Final dataset of 691 websites... No longer maintained.」；根目录 `LICENSE.md` 为 CC BY-SA 4.0。
- **Holehe**：`license=GPL-3.0`、`pushed_at=2024-09-10`（停更）；README 说明通过找回密码/注册流程判断邮箱是否注册。
- **social-analyzer**：`license=AGPL-3.0`、`language=JavaScript`、`pushed_at=2026-11-08`。
- **Linkook**：`license=MIT`、`pushed_at=2026-10-01`、`stargazers=1058`；README 说明递归发现关联账号/邮箱，`--check-breach` 用 HudsonRock 数据库、`--hibp` 用 HIBP（需订阅 key）。
- **socialscan**：`license=MPL-2.0`、`pushed_at=2026-10-28`；README 平台表 11 个平台，其中 Instagram/Twitter/GitHub/Tumblr/Lastfm/Pinterest/Firefox 共 7 个支持邮箱；说明其通过直接查询平台注册服务器消除误报。

**由证据得到的三条判断**：

1. **「邮箱 → 全平台社交账号」目前没有 license 合规且维护活跃的开源整轮子**。能做的只有：邮箱前缀推导候选用户名（弱推导、可能误报）再交给只支持用户名的 Maigret/Sherlock，或使用不合规/停更的邮箱枚举工具（不建议）。
2. **「关键字」不是全平台内容搜索**。开源项目都是「标识符（用户名/平台 ID）→ 站点存在性」，Maigret 的 `--keywords` 只对已命中主页高亮关键词；真正的跨平台关键词内容搜索需要各平台搜索 API 或爬虫（X API 付费、国内平台多无公开搜索 API 且反爬/ToS 限制），不适合本产品自建。
3. **「全平台」名不副实，尤其国内平台**：Maigret 站点库国内主流覆盖很少（实现期复核：0.6.7 内置 11,071 站，top500 仅含 CSDN/微博/知乎/豆瓣/SegmentFault），不含小红书/抖音/脉脉/微信；实际招聘场景（候选人可能在上述平台活跃）需要顾问手工补充，工具只作线索辅助。

## 5. 落地方案

### 方案 A（建议先落地，零依赖）：仅新增来源类型「社交平台」

- 改动面见 §2：`models.py` 枚举 + 新迁移 + `constants.py` 两处 + 测试两处元组断言 + 新测试 + `docs/firstcall-chain/使用与验收.md` + `docs/decisions.md`。
- 行为：顾问在节点 2 录入表单的来源类型下拉多一项「社交平台」（值 `social_platform`），可信度仍为 高/中/低（默认中）；材料列表徽标显示「社交平台」；节点 2 输出 `facts[].source_type = "social_platform"`、`source_type_label = "社交平台"`，来源覆盖规则不变（服务端按材料覆盖）。
- 验收：本轮实跑 `uv run pytest -q` → 119 passed（2026-12-27）；改动后跑通全量 + 新断言、`makemigrations --check`、`ruff check/format`、金路径脚本；UI 审计不变（下拉只是多一项，不改布局）。
- 风险：极低、可逆（迁移仅改 choices，不删值）；存量历史材料值与展示不受影响。
- 命名假设：展示名取用户原话「社交平台」；若要与现有「网搜·个人」「网搜·公司」对齐，可改为「网搜·社交平台」——只改一处常量/choices 文案，需用户确认。

### 方案 B（可选，P4 待确认后再 spike）：Maigret 作为人工触发的检索助手

- 接入形态：**Adopt + 进程外调用（Wrap ≤50 行的适配层）**。不把 Maigret 作为 Django 进程内依赖导入（它会拉入数十个传递依赖且运行网络扫描），建议部署一个固定版本 `maigret==0.6.7` 的可执行环境，由 Django 管理命令/服务层以子进程调用，超时与并发受控。
- 交互：顾问输入候选人的公开用户名（或邮箱 `@` 前前缀推导出的候选用户名）→ 触发检索 → 展示候选主页链接列表（Maigret simple JSON 只导出 `Claimed`；0.6.7 无置信度字段，按站点 `rank` 排序并标「待人工核实」，实现期复核更正）→ **逐条人工确认**后，写入 `FirstCallMaterial(source_type="social_platform", credibility="中", title="社交平台·<站点>：<用户名>", url=<主页URL>, content=<线索摘要>)`。不自动写入 `FirstCallNode`，不改变「节点 2 只消费落库材料」的现有边界。
- 推荐调用参数（实现期已按真实 0.6.7 CLI 复核，见文末）：`maigret <username> --json simple --folderoutput <隔离临时目录> --no-autoupdate --no-recursion --no-color --no-progressbar --timeout 6 --top-sites 500 --exclude-tags porn,dating`；默认 top500 站点即可，不建议 `-a`（全库 11k 站点太慢且误报多）；**禁用 `--ai`**（会把报告发外部 API）、**禁用 `--cloudflare-bypass`**、不接代理/Tor、不启用 `--use-disabled-sites`、不启用 `--all-sites`。
- 验收门槛（实现期已复核）：
  1. 用固定测试用户名跑一次，确认 JSON 输出字段（`status.site_name/url/status`、`rank`、`site.alexaRank`；无 confidence）可解析；
  2. 单次检索耗时与失败/超时行为（需设置子进程超时，失败不落库）；
  3. 确认对公司网络与目标平台 ToS 的影响评估（低频、人工触发、只读公开页面、不登录、不探测注册/找回接口）；
  4. 确认国内站点规则在 2026-12 的可用性（`data.json` 随时会变，Maigret 也会自动更新站点库；实现固定版本 + 显式 `--no-autoupdate`，不依赖自动更新）。
- 风险/边界（以下合规判断为工程侧风险提示**【待确认】**，落地前需法务/合规确认）：
  - **【待确认】PIPL（个人信息保护法）**：处理候选人个人信息需有合法性基础、最小必要与告知；只采集候选人公开主页链接与摘要、只用于顾问人工判断，不存储无关第三方信息、不做自动化决策；保留操作审计。
  - **【待确认】平台 ToS**：Maigret 通过公开页面/公开 API 判断账号存在，不登录、不绕过验证码（除非开启 `--cloudflare-bypass`，我们禁用）；仍应在使用时遵守各平台条款并按需做法务评估。
  - **误报**：用户名可被他人复用，结果必须标注「线索，待人工核实」，不可写成事实。
  - **不支持邮箱**：若必须支持邮箱输入，只能「邮箱前缀 → 候选用户名（人工确认）→ Maigret」；不做邮箱账号枚举（Holehe/socialscan 方式）。
- 技术兼容：已在隔离 venv 实测 Python 3.14.10 安装 `maigret 0.6.7` 成功、`--version` / `--help` 正常；**实际网络检索未执行**（本轮不发起对第三方站点的自动查询），标【待确认】spike 项。

### 方案 C（不建议）：自研全平台关键词/邮箱搜索引擎或爬虫

- 维护成本高（平台页面与反爬频繁变化）、ToS 与合规风险大、误报与 PII 风险高；如业务确需深度背调，应采购合规的企业背调/尽调服务，而不是在系统内做开源抓取。

## 6. 记分卡与选型决策（wheel-first 格式）

**模块「网搜来源类型扩展」**：

- 选定：本仓库 `FirstCallMaterial.SourceType` 既有机制（Reuse，新增一个枚举值）
- 档位：Reuse
- 复用点：`django/hrp/firstcall/{models,constants}.py` + `workbench/views.py` 的 choices 生成；不引轮子
- 记分摘要：零依赖 / 改动 ≤10 文件 / 可逆；无新风险
- 放弃项：不引入任何第三方轮子（本需求只需枚举扩展）

**模块「跨平台社交账号检索（可选）」**：

- 选定：Maigret 0.6.7（https://github.com/soxoj/maigret），档位 Adopt + 进程外 Wrap（适配层 <50 行）
- 记分卡（整轮子 7 维）：维护度 5（2026-12-26 仍有提交）；社区规模 5（42,250 star / 3,506 fork / ≥131 contributors，GitHub API contributors 分页 last=131）；License 5（MIT）；文档 5（README + ReadTheDocs + 库用法）；技术栈匹配 4（Python 3.10+，3.14 实装通过；作为外部进程避免依赖膨胀）；改造成本 3（需子进程适配层 + 人工确认 UI；仅用户名）；产物形态 4（`--json simple/ndjson` 输出主页 URL，可映射为材料字段；具体字段 spike 确认）
- 通过线：license 达标 + 其余 6 维中 ≥4 维 ≥3 → 通过（6 维中 5 维 ≥3）
- 放弃项：Sherlock（国内仅豆瓣、不解析资料）；Blackbird（无 license）；Holehe（GPL + 停更 + 找回接口探测）；social-analyzer（AGPL + Node）；WhatsMyName（归档 + CC 数据集）；Linkook（泄露库查询 + 体量小）；socialscan（11 平台 + 注册接口探测）
- 定制点（≤3）：① 子进程适配与超时；② 结果只作候选链接、人工确认后写入材料；③ 固定版本 + 禁用外部 AI/自动更新等高风险开关

## 7. 待用户拍板 / 待验证

【待确认 1】来源类型展示名：`社交平台`（推荐，按用户原话）还是 `网搜·社交平台`（与现有「网搜·个人/公司」对齐）？值统一 `social_platform`。

【待确认 2】落地范围：
- **A. 只加社交平台来源类型**（推荐先做；零依赖，最小可逆）
- **B. A + Maigret 人工触发检索助手**（需先 spike：JSON 字段、耗时、国内站点可用性、合规确认）
- **C. 暂不改代码**（保留调研，之后再说）

【待验证（仅方案 B 需要）】Maigret 实际检索 JSON 字段与耗时、国内 6 站当前是否可用、候选人公开信息检索的合规口径。

## 8. 复现证据

```bash
# 1) 候选池（wheel-first）
cd /Users/mac/doc/Obsidian/nas/nas/_ai/skills/engineering/wheel-first
cat library/pool/社交平台搜索.md

# 2) GitHub 主源（本机 curl 对 raw.githubusercontent.com 曾报 SSL exit 35，改用 python urllib）
python3 - <<'EOF'
import json, urllib.request
req = urllib.request.Request("https://api.github.com/repos/soxoj/maigret", headers={"User-Agent": "Mozilla/5.0"})
d = json.load(urllib.request.urlopen(req, timeout=30))
print(d["stargazers_count"], d["pushed_at"], (d.get("license") or {}).get("spdx_id"))
EOF
# 其余 7 个候选同法

# 3) 国内站点覆盖（data.json 精确域名匹配，2026-12-27 实测）
#    maigret: total=30151；命中 Weibo/Zhihu/Bilibili/Baidu/Douban/CSDN 各 1；小红书/抖音/脉脉/微信/快手/头条/简书/即刻=0
#    sherlock: total=596；仅 Douban 1 条

# 4) Python 3.14 兼容性 spike（隔离 venv，未污染项目；spike 已清理）
uv venv /tmp/mg-wheel-spike --python 3.14
uv pip install --python /tmp/mg-wheel-spike/bin/python maigret
/tmp/mg-wheel-spike/bin/maigret --version   # maigret 0.6.7 / Python 3.14.10

# 5) 现有测试基线（2026-12-27 本轮实跑）
cd /Users/mac/soft/AI/minimax/project/hr-p/django && uv run pytest -q   # 119 passed
```

## 实现期复核修正（2026-12-27，Maigret 0.6.7 隔离 venv 实跑）

- CLI 复核：`maigret --help`（0.6.7）**没有** `--confidence` 参数（传入会报 `unrecognized arguments: --confidence` 并以退出码 2 结束）；`--json simple` 的 simple JSON 输出也无置信度字段，仅导出 `Claimed` 结果，每站含 `status.site_name/url/status`、`rank`、`site.alexaRank` 等。实现已移除 `--confidence` 与假置信度，改按 `rank` 排序并标注「待人工核实」。
- 数据集规模：0.6.7 内置 `maigret/resources/data.json` 为 **11,071** 站点（`--no-autoupdate` 时使用内置集；上文 30,151 为上游仓库最新 `data.json` 口径）。
- 中文站点覆盖（实测内置数据集 `ranked_sites_dict`）：默认 top 500 含 CSDN、微博、知乎、豆瓣、SegmentFault（另含镜像共 520 站）；top 2000 追加掘金、百度；B 站在内置数据中无 `alexaRank`，不在默认 top 内。
- 耗时实测：`--top-sites 10 --timeout 6` 约 7.6s 返回 5 条候选；`--top-sites 500 --timeout 6 --exclude-tags porn,dating` 约 28.5s 返回 47 条候选（`--json simple --folderoutput <隔离临时目录> --no-autoupdate --no-recursion --no-color --no-progressbar`）。
- 正则/排序提醒：报告 `site_name` 可能带镜像后缀（如 `GitHubGist [GitHub]`），按原样截断 80 字展示。
