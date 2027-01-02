# OC-1 独立走查证据 —— 市场信号判断 → 线索 → 触达（2027-01-03）

- **走查依据**：`docs/signals/使用与验收.md` §5（15 步，契约 #82 / OC-1，bound：≤15 步 / ≤8 分钟）。
- **走查方式**：fresh verifier（独立子会话，**docs-only**）：只读 `docs/signals/使用与验收.md` 与本轮隔离环境说明 `INFO.txt`，未读任何 `django/`、`scripts/`、`tests/`、其它 docs、git 历史或开发库；未改仓库文件；临时产物仅落 `/tmp/hrp-walk-*/walker/`。
- **走查环境**：隔离 runserver（临时 SQLite，`migrate` + `seed_demo --force`；`HRP_DISABLE_LOCAL_ENV=1`，不读 `django/.env`、不碰 `django/db.sqlite3`）+ 本地 mock LLM 网关（OpenAI 兼容，支持 `lead_judgment` 与 `MOCK_INVALID` 负例）；账号 `demo_consultant` / `walk_other`（team `east-1-a`，`data_scope=SELF`，预建）。
- **结论**：**PASS** —— 第二轮（文档修正后）15/15 步全部符合预期、耗时约 1.8 分钟、`server.log` 无 5xx。第一轮 14/15：唯一步骤 10 差异是**文档预期与步骤 9 设置自相矛盾**（非功能缺陷），已修正文档并重走查。

## 1. 两轮走查

| 轮次 | 时间（北京时间） | 依据文档 | 环境 | 结果 |
|---|---|---|---|---|
| 第 1 轮 | 01:06:12 → 01:08:16（约 2 分钟） | `docs/signals/使用与验收.md` @ `cd3ce90` | 隔离 runserver `127.0.0.1:50220` + mock 网关 `50221`；临时 SQLite `/tmp/hrp-walk-20270103010547/walk.sqlite3` | **14/15 PASS**：步骤 10 FAIL（文档预期「第 2 轮 D3 领英」vs 步骤 9「其余留空」按页面规则回落「D3 邮件」）；步骤 4 模型显示 `gateway · mock-llm-gateway`（环境为 mock 网关，非默认 `fake`） |
| 文档修正 | — | commit `95f21f0` `docs(signals): 修正 §5 独立走查预期并补充环境与摩擦说明` | — | 步骤 10 预期改为第 2 轮 D3 邮件（注明填社交链接时为 D3 领英/GitHub）；步骤 4 补模型分支与介入条件维度名；步骤 2/7 补说明；§5 补环境预置说明；§4 基线 746；§6.1 source audit 53 files |
| 第 2 轮 | 01:11:12 → 01:12:57（约 1.8 分钟） | `docs/signals/使用与验收.md` @ `95f21f0` | 隔离 runserver `127.0.0.1:51434` + mock 网关 `51435`；临时 SQLite `/tmp/hrp-walk-20270103011055/walk.sqlite3` | **15/15 PASS**，无 FAIL / BLOCKED，`server.log` 5xx=0 |

## 2. 第 2 轮逐步结果（对照 §5 预期）

| 步骤 | 结果 | 观察事实 |
|---|---|---|
| 1 | PASS | 登录后 `/signals/` 200：标题「市场信号」、4 张统计卡（`data-total=1`）、「新建市场信号」按钮、「筛选信号」面板、1 条演示信号（`data-signal-id=1`、状态「未判断」）；首页 `/` 有「市场信号」卡片、侧栏有「信号」入口 |
| 2 | PASS | 空原文 POST `/signals/new/` → 400，`data-signal-error`「请先提供线索原文或注明来源的口述。」；信号数 1→1（textarea 带 HTML `required`，服务端 400 用 curl 观察） |
| 3 | PASS | 新建信号 id=2 → 302 `/signals/2/?notice=created`，提示一致；`data-source-item` S1（原文）/ S2（客户背景）与「开始判断」按钮存在 |
| 4 | PASS | 开始判断 → 302 `?notice=run_generated`；run v1 `generated_pending_review`、「待审核」徽标、模型 `gateway · mock-llm-gateway`；摘要「范围未知 / 只核实决定性未知」、决定路径「（匿名／未识别）→ 先识别公司身份」、支持理由「引用 S1」、四类介入条件（需求/猎头合作/供应商准入/岗位授权，均未知）、下一步「材料核实 / 原始材料 / 主问题「这家公司是谁？」/ 引用 S1」、停止·重启条件「—」、限制 1 条、人工审核面板（采纳/驳回）；无转线索表单，线索数 2→2 |
| 5 | PASS | 备注「同意跟进」采纳 → 302 `?notice=adopted`；提示「已采纳该判断结果，可继续转为线索。」；状态已采纳、审核按钮消失、出现转线索表单 |
| 6 | PASS | 转线索（标题 `金路径期货 AI 团队信号`、确认雇主 `申江期货股份有限公司`、优先级高）→ 302 `/leads/3/`；线索标题/已确认雇主/优先级/原文一致；信号页出现 `data-lead-link`「打开关联线索 #3」、转线索表单消失 |
| 7 | PASS | 对演示信号 #1 先开始判断得到待审核运行（run id=2），POST `/signals/1/runs/2/convert-lead/` → 400「请先采纳该判断结果，再转为线索。」；线索数 3→3 |
| 8 | PASS | `/leads/3/`：「来源信号与触达」面板含 `data-source-signal`「信号 #2」；`data-lead-outreach-form`（`name` 必填，`position/email/linkedin_url/github_url/notes` 可选） |
| 9 | PASS | 建触达目标（陈工）→ 302 `/outreach/2/?notice=from_lead`；提示一致；公司=`申江期货股份有限公司`、职位=`金路径期货 AI 团队信号`；`data-source-lead`「来源线索：#3 金路径期货 AI 团队信号 · 信号 #2」；已知事实 2 条（`S1 · 用户输入`、`S2 · 用户背景`，可信度中） |
| 10 | PASS | 生成序列 → 302 `?notice=generate`；提示一致；序列 v1（草稿）+ 4 张轮次卡（D1/D3/D5/D7，均邮件；第 2 轮按规则回落邮件）；每轮 `data-touch-basis` 引用 S1/S2；无「通用（无事实依据）」；无 500 |
| 11 | PASS | `/signals/` 统计 `total=2 / pending=1 / adopted=1`；`?status=adopted` 仅筛出信号 #2；首页市场信号卡片同步为 2 |
| 12 | PASS | 含 `MOCK_INVALID` 信号 id=3 判断 → `?notice=run_revision`；需修订提示 + 6 条「结构错误：output 缺少字段 …」；无采纳/驳回按钮、无转线索表单 |
| 13 | PASS | `walk_other` 登录：`/signals/` 为空（`data-total=0`）；GET `/signals/2/` → 403；POST `/signals/2/run/` → 403 且运行数 1→1；`audit_auditlog` 新增 `permission_denied`（view / update） |
| 14 | PASS | 停 mock 网关后对信号 #1 判断 → `?notice=run_failed`；提示「判断失败：未产生可用结论，请稍后重试。」、可读失败原因、run v2 `failed`、无采纳/驳回按钮、无 500；恢复网关后 `/health` 200 |
| 15 | PASS | 已采纳 run1 记录反馈「这里应轻量核实公司主体」→ `?notice=feedback`；提示一致；列表显示「未改规则」；`signals_signalassessmentfeedback.rules_changed=0`，审核状态仍已采纳 |

**汇总**：PASS 15 / FAIL 0 / BLOCKED 0；`server.log` 状态码分布 200×32、302×15、400×3（步骤 2、步骤 7、走查者字段名失误重试）、403×2（步骤 13），**`" 5xx "` 计数 = 0**；4 段 Traceback 均为步骤 13 越权触发的预期 `Permission denied` WARNING。

## 3. 摩擦清单（第 2 轮，均为文档可读性 nit，不阻断）

1. §5 未列表单字段名：curl 走查需从页面 HTML 反查（新建字段 `material` 而非 `raw_material`；反馈字段 `feedback` 而非 `feedback_text`；审核 `note`+`decision`；转线索 `title/confirmed_company/priority/description`）。
2. 步骤 6 排版笔误：``「确认雇主」填 `申江期货股份有限公司」` `` 多一个 `」`。
3. 步骤 4 页面渲染为「停止 / 重启条件」（拆成停止条件/重启条件两项），与文档「停止/重启条件」仅空格差异。
4. 步骤 7 需先对演示信号 #1 点一次「开始判断」拿到待审核运行（多 1 次 HTTP 动作；文档已注明）。
5. 隔离环境配 mock 网关时模型行显示 `gateway · mock-llm-gateway`（非默认 `fake`；文档已注明分支）。
6. 页面注入 Django Debug Toolbar 的隐藏字段（`request_id`/`exclude_history`）与额外 `<form>`，curl 模拟时需挑选业务表单。
7. `audit_auditlog` 列名为 `action/object_type/object_id/before/after/request_id/ip_address/created_at`，无 `detail` 列；核对 `permission_denied` 查 `action` 与 `before/after`。
8. 步骤 14 停/起 mock 网关脚本路径只在 `INFO.txt` 给出（§5 仅指到 `scripts/verify_signal_chain_flow.sh` 的做法）。
9. 页面帮助文案「没有事实时每轮依据会标为『通用』」与步骤 10 断言「不出现『通用（无事实依据）』」措辞不一致，实际未出现。

## 4. 结论

- **第二轮 15/15 PASS**，满足 §5 走查通过标准（≤15 步 / ≤8 分钟；实际 15 步 / 约 1.8 分钟）；`server.log` 无 5xx。
- 第一轮发现的文档自相矛盾（步骤 10）已在 `95f21f0` 修正并以第二轮独立走查复验；非功能缺陷、未改产品代码。
- 隔离环境使用本地 mock 网关（非默认 FakeLLM）与合成脱敏数据；**真实 LLM 网关的语义质量 / 准确率不在本阶段范围**（契约 nonGoal）。

## 5. 用户确认（2027-01-03 01:16）

- 用户会话消息：「确认步骤 10 维持现文档口径：社交链接留空时回落邮件，产品不改，并据此定稿验收证据。」
- 即：步骤 10 的口径（步骤 9 留空领英/GitHub → 按页面规则「无社交链接回落邮件」→ 第 2 轮 D3 邮件；填写社交链接时为 D3 领英/GitHub）维持 `95f21f0` 的文档表述，**产品不改**；独立走查结论（第 2 轮 15/15 PASS）不变。
- 用户本次未重新执行 §5 走查；用户此前确认见 vc-ymode 证据 #145，独立走查见证据 #146，本条确认用于定稿验收证据。
