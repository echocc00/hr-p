---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
---

# 复用调研与拆分方案：hr-p 方案 A1（Django + cookiecutter-django + Unfold + 模板/HTMX）· 2026-12-26

> 输入：用户选定「Django + cookiecutter-django + Unfold（+模板/HTMX）」，范围「全蓝图设计+页面骨架」，新工程落仓库内新目录、旧代码暂留对照。
> 关联：再对比报告 `docs/research/2026-12-26-refactor-from-scratch-recompare.md`（§7.2 蓝图 / §10.5 实跑）；契约 `contracts #60`（project 103，phase `2026-12-26-django-rebuild`，`stage_target=toolchain`）；设计 `docs/plans/2026-12-26-django-rebuild-design.md`；计划 `docs/plans/2026-12-26-django-rebuild.md`。
> 证据口径：外部版本/星数/日期均为 2026-12-26 抓取或本机实跑（见再对比报告 §9/§10.5）；本文件标【推测】【待确认】的项未验证。

## 1. 需求卡

- **一句话需求**：在仓库内新目录 `django/` 用 cookiecutter-django + Unfold 搭出方案 A1 的新工程，落齐全蓝图（11 个业务域）的领域模型与迁移、账号/团队/行级 `data_scope`/只追加审计基座、Unfold 管理后台、Django 模板 + HTMX + Alpine 的顾问工作台页面骨架，并带可重复的测试与 UI 轻量机检。
- **成功标准（结果型，OC-1）**：按交付文档初始化后，实施者可登录工作台看到首页、案件列表、案件详情 6 步骨架（建档/诊断/提纲/沟通/判定/反馈）与首轮沟通骨架、rubric 列表，并在 Unfold 后台看到已注册的全部域模型；全程无 500/模板错误。
- **工件型验收**：AC-1 工程骨架质量门（check/migrate/pytest/ruff）；AC-2 11 域模型与迁移；AC-3 账号/团队/data_scope/审计；AC-4 Unfold 后台；AC-5 工作台骨架（HTMX 片段 + 登录闸门）；AC-6/7/8 三把 UI 审计器（ui-source-audit / design-audit / mobile-audit）；AC-9 六视口截图视觉评审（uiScope=surface/UI-2，已调用 ui-design）。
- **技术栈约束**：Python 3.14；Django **5.2.20 LTS**（报告推荐，覆盖模板默认 6.0.11）；django-unfold **0.113.0**；PostgreSQL（生产）/ SQLite（测试）；模板 + HTMX + Alpine；Linux 云主机部署方向（本阶段不做上线）；20–50 人、单租户多用户、小组级隔离 + 审计留痕；PII 合规、不打印/不回显敏感正文。
- **核心差异化（innovation token，保留给业务闭环 phase）**：证据可追溯（来源/依据指向材料，不凭空判定）+ 只追加审计 + 数据范围默认安全；本阶段不花 token 自研通用件——标准件全部选 boring 方案（cookiecutter-django / Django auth / Unfold / HTMX）。
- **本版不做（非目标 ≥3）**：
  1. 不做业务闭环实现（LLM/ASR 调用、首轮要点生成与对齐、诊断/提纲/判定业务逻辑、录音转写）——留后续 phase；
  2. 不做 Celery/Redis worker——骨架阶段无后台任务，后续 phase 接入；
  3. 不迁移旧库、不删除旧 `backend/`/`frontend/`——保留对照，切换完成后再删；
  4. 不做多租户 Tenant 层——单租户多用户，预留 `tenant_id` 缝即可；
  5. 不做生产部署/云主机上线——只保留工程内 Dockerfile，上线另立契约。

## 1.5 已具备能力清单（模板/轮子自带，只调用不重建）

| 能力 | 载体（SDK / 模块 / 路由） | 本项目用法 |
|---|---|---|
| 工程骨架与 12-Factor 配置 | cookiecutter-django 2026.12.24（commit `c05a986`） | `config/settings/{base,local,production,test}.py`、`.envs/`、`pyproject.toml`、`uv.lock` |
| 自定义 User + 密码/会话/权限 | Django `django.contrib.auth` + cookiecutter 的 `users` app | `AUTH_USER_MODEL="accounts.User"`（自定义扩展，不复用模板默认 users 模型） |
| 管理后台主题与组件 | django-unfold 0.113.0 | `INSTALLED_APPS` 首位；ModelAdmin 基类；静态资源自带 Alpine/HTMX |
| HTMX / Alpine 运行时 | `static/unfold/js/htmx/htmx.js`、`static/unfold/js/alpine/alpine.js`（Unfold 0.113.0 自带） | 工作台模板引用静态路径，不新增 JS 依赖 |
| 静态资源管线 | WhiteNoise + `CompressedManifestStaticFilesStorage`（production） | collectstatic / 生产静态服务 |
| 测试基线 | pytest 9.2.0 + pytest-django 0.14.0（模板自带） | `tests/`；`config.settings.test` 默认 SQLite（本阶段新增） |
| 容器基础 | `python:3.14-slim`（Docker Hub 实测 digest `sha256:6d1ef73b…`） | Dockerfile（模板 `use_docker=n` 后按 §10.5 配方补） |

## 2. 整轮子调研

**渠道四态**：① 本仓库（`backend/` 旧 FastAPI 栈不适用；`docs/research` 两份对比报告与 §10.5 spike 记录）；② vc-ymode 资产库（`search_assets` 命中 265/267/270/259 等，均为方法论/UI 规则，无 Django 脚手架资产）；③ 轮子库（`lib-search.sh --kw django/cookiecutter/htmx/admin`：仅命中旧栈 `fastapiadmin` 与淘汰候选，无 Django 整轮子）；④ 外网（GitHub/PyPI/Docker Hub，已核实数据见报告 §9/§10.5）。

**结论**：找到整轮子 —— **cookiecutter-django（2026.12.24，commit `c05a986`）+ django-unfold 0.113.0**（记分 32/35，过线）；分支 `None`（不做 SPA）。模板不是业务系统，只提供工程骨架/认证/测试基线，业务模型与工作台按蓝图自建（不花 innovation token）。

| 项目 | 地址 | 记分摘要 | 判定 |
|---|---|---|---|
| cookiecutter-django 2026.12.24 | github.com/cookiecutter/cookiecutter-django | 维护 5（2026-12-26 有推送）·社区 5（13,650★）·License 5（BSD-3）·文档 5（README 可照跑）·栈匹配 5（Django/Python3.14/PG）·改造成本 4（默认 6.0.11 需固定 5.2.20；`psycopg[c]` 需 `binary`）·产物形态 3（模板自带 settings/users/pytest/Docker 文件，已 §10.5 实跑） | **选定**（整轮子/脚手架） |
| FastapiAdmin | github.com/fastapiadmin/FastapiAdmin | 栈冲突（FastAPI+Vue3），零保留前提已弃用 | 淘汰（旧栈） |
| django-unfold 0.113.0 | github.com/unfoldadmin/django-unfold | 零件（后台主题）：维护 5（3,802★，2026-12-26 活跃）·License 5（MIT）·文档 4·匹配 5（Django 5.2/6.0/6.1，Python≥3.13，已 §10.5 实跑）·产物形态 5（admin 模板/静态/组件） | **选定**（零件） |
| django-guardian 3.5.4 | github.com/django-guardian/django-guardian | 分类器支持到 Django 6.0（含 5.2），Python 3.10–3.14 | 暂不选：本阶段自建 `data_scope`（更贴合 1/2/3 语义），对象级授权后续按需再评估 |
| django-simple-history 3.13.0 | github.com/jazzband/django-simple-history | 分类器 Django 5.2/6.0；模型历史可做 admin 审计补充 | 暂不选：本阶段审计用自建只追加 `AuditLog`，避免未验证依赖 |
| django-tenants 4.1.3 | github.com/django-tenants/django-tenants | 多租户 schema 方案，本阶段单租户不需要 | 淘汰（非目标） |

**Boring technology 预算**：本阶段 0 token——cookiecutter-django、Django auth、Unfold、HTMX/Alpine（Unfold 自带）、SQLite(test)/PostgreSQL(prod) 全为成熟标准件；`data_scope` 与审计属蓝图既定自建基座（在 B 方案同样要自建）。

## 3. 模块清单与拆分依据

| 模块 | 职责一句话 | 拆分依据（三判据） |
|---|---|---|
| `scaffold-config` | 工程骨架：cookiecutter 生成、Django 5.2.20 固定、settings 拆分、SQLite test 默认、Unfold 首位、Dockerfile | ✅单一能力（工程装配） ✅一会话 ✅依赖可 mock |
| `accounts-scope` | 账号/团队/角色/行级 `data_scope`（1/2/3）统一 QuerySet/Manager + 服务层校验（含批量写） | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `audit-trail` | 只追加 `AuditLog` + 登录失败/权限拒绝信号 + 禁止 update/delete | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `domain-blueprint` | 全蓝图 11 域模型、关系/约束/枚举与迁移（rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations） | ✅领域模型组 ✅一会话 ✅迁移可跑 |
| `workbench-skeleton` | 顾问工作台模板骨架：登录、首页导航、案件列表、案件详情 6 步骨架、首轮沟通骨架、rubric 列表；HTMX 局部片段；CSS tokens | ✅单一界面能力 ✅一会话 ✅依赖可 mock |
| `admin-unfold` | Unfold 管理后台注册（用户/团队/角色、案件、审计只读、rubric 等）与非 staff 拒绝 | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `verify-toolchain` | 验收工具：种子命令、金路径脚本 `verify_django_skeleton_flow.sh`、UI 快照与 `ui-check.mjs` 包装脚本、审计报告 | ✅验收工具 ✅一会话 ✅不依赖业务实现 |

拆分维度：**按领域纵切**（工程装配 / 权限基座 / 审计 / 领域模型 / 工作台 / 后台 / 验收工具），不按技术层拆（避免「传声筒模块」）；每模块职责单一且可单独测试。

## 4. 模块卡

### 模块：scaffold-config（标准件）
- 边界：负责生成并固定新 Django 工程骨架与配置；不负责业务模型与页面。
- 契约：`django/manage.py`、`config/settings/{base,local,production,test}.py`、`pyproject.toml`（Python 3.14 / Django 5.2.20 / Unfold 0.113.0 / psycopg[binary]）。
- 候选与记分：cookiecutter-django 32/35（选定）；手写 Django 工程（淘汰：重复造 settings/auth/test 基线）。
- 选型：cookiecutter-django 2026.12.24，接入形态 **依赖（生成后锁定提交）**。
- 定制点（≤3）：① `psycopg[c]`→`psycopg[binary]`（避开 pg_config）；② `django==5.2.20` 显式固定；③ `config.settings.test` 无 `DATABASE_URL` 时默认 SQLite，`INSTALLED_APPS` 首位 `unfold`。
- 粒度自检：✅✅✅

### 模块：accounts-scope（核心基座，自建）
- 边界：负责 User 扩展（team/role/data_scope/mobile）、Team 层级、Role 权限映射与行级范围过滤（含批量写）；不负责页面按钮显隐。
- 契约：`accounts.models.{User,Team,Role,DataScope}`；`ScopedQuerySet.for_user(user)`；`services.assert_can_access(user, obj, action)`；`bulk_update/bulk_delete` 过范围。
- 候选与记分：django-guardian 3.5.4（对象级授权，5 维 4 达标；但 1/2/3 行级语义仍需自建）→ 暂不引入；FastapiAdmin 零库复用（旧栈，不可用）。
- 选型：**自研**（蓝图既定基座，自建成本 ≤1 天，随业务测试锁定语义）。
- 定制点（≤3）：① `data_scope` 三档（1 仅本人 / 2 本小组及以下 / 3 全部）；② 组织层级（Team.parent 自关联+祖先链）；③ 超级用户/管理员例外与审计联动。
- 粒度自检：✅✅✅

### 模块：audit-trail（核心基座，自建）
- 边界：负责只追加审计（actor/action/object_type/object_id/before/after/request_id/时间/IP）与登录失败/权限拒绝记录；不负责业务事件流。
- 契约：`audit.models.AuditLog`（只追加）；`audit.services.log(...)`；Django `signals`（login failed）与权限拒绝钩子；模型 `save/delete` 禁止改写。
- 候选与记分：django-simple-history 3.13.0（模型字段历史，非操作审计；暂不选）；Phase 1 旧栈事件表思路（仅作需求参考）。
- 选型：**自研**（只追加模型 + 服务函数）。
- 定制点（≤3）：① 禁止 update/delete（save/delete raise）；② 敏感字段不进审计载荷（密码/token 脱敏）；③ 登录失败与权限拒绝写审计。
- 粒度自检：✅✅✅

### 模块：domain-blueprint（领域模型，自建）
- 边界：负责 11 域模型与迁移落库；不负责业务 service/LLM 调用。
- 契约：`cases.Case/Candidate/Resume`、`diagnosis.Diagnosis/DiagnosisItem`、`callprep.CallPrep/CallPrepItem`、`recording.Recording/Transcript`、`verdict.Verdict`、`firstcall.FirstCallMaterial/FirstCallBrief/FirstCallPoint`、`feedback.Feedback`、`rubric.RubricVersion/RubricCriterion`、`integrations.IntegrationConfig`、`accounts`/`audit` 见上；统一 `owner`/`team` 外键与 `created_at/updated_at`。
- 候选与记分：无外部整轮子；按旧业务需求清单与蓝图建模（旧代码仅作需求证据，不复用代码）。
- 选型：**自研**（模型层，Django ORM 标准件）。
- 定制点（≤3）：① 软删字段；② 状态枚举用 `TextChoices`；③ 关键唯一约束（同团队案件编号/同案件版本号）。
- 粒度自检：✅✅✅

### 模块：workbench-skeleton（模板/HTMX 骨架，自建 + Unfold 静态）
- 边界：负责顾问工作台页面骨架与登录闸门；不负责真实业务交互（生成/保存/录音）。
- 契约：路由 `/`（首页导航）、`/cases/`（案件列表）、`/cases/<id>/`（6 步骨架）、`/cases/<id>/first-call/`（首轮沟通骨架）、`/rubric/`（rubric 列表）；HTMX 片段 `/htmx/case/<id>/step/<step>/`；模板继承 `workbench/base.html`。
- 候选与记分：Django 模板 + HTMX + Alpine（Unfold 自带 `htmx.js`/`alpine.js`，5 维 5/5）；旧 Vue3 SPA（淘汰：零保留前提 + 多一套构建链）。
- 选型：**Django 模板 + HTMX/Alpine（Unfold 自带静态）+ enterprise-dense tokens CSS（DESIGN.md 契约）**。
- 标准卡：`ui-web`（UI-2 surface，已调用 `ui-design`；差别：视觉方向取自 `ui-design` 目录 enterprise-dense + workbench macrostructure）。
- 定制点（≤3）：① 响应式 CSS（390/1440，无横向滚动）；② `hx-get/hx-target/hx-swap` 步骤片段；③ 只读骨架占位（明确标注「后续 phase 实现」）。
- 粒度自检：✅✅✅

### 模块：admin-unfold（Unfold 后台，依赖）
- 边界：负责域模型注册到 Unfold 与只读审计；不负责顾问工作台。
- 契约：`/admin/`，`unfold.admin.ModelAdmin` 子类；`AuditLog` 只读（has_add/change/delete=False）。
- 候选与记分：Unfold 0.113.0（5 维 5/4/5/5/5 通过）；Django 默认 admin（无现代主题，淘汰）。
- 选型：Unfold 0.113.0，接入形态 **依赖**。
- 定制点（≤3）：① `INSTALLED_APPS` 首位 `unfold`；② `UserAdmin(auth_admin.UserAdmin, ModelAdmin)`；③ `UNFOLD` 站点名。
- 粒度自检：✅✅✅

### 模块：verify-toolchain（验收工具，自建脚本）
- 边界：负责种子数据、金路径 HTTP 脚本、UI 快照与 ui-check 包装、审计报告；不负责产品逻辑。
- 契约：`scripts/seed_demo.sh`、`scripts/verify_django_skeleton_flow.sh`、`scripts/verify_django_ui_check.sh`、`docs/reviews/2026-12-26-django-rebuild-ui-audit.md`。
- 选型：**自研脚本**（Python/标准库 + Playwright/ui-check.mjs 已有工具）。
- 定制点（≤3）：① 隔离临时 SQLite 目录与随机端口（不碰开发库）；② 脚本不打印凭据；③ UI 快照静态 URL 改写以便 file:// 机检。
- 粒度自检：✅✅✅

## 5. walking skeleton 定义

- **贯穿层**：浏览器/模板（UI）→ Django URL/View（HTTP）→ ORM 模型（DB，SQLite 测试库）→ Unfold admin。
- **第一个端到端功能**：Task 1 生成并固定工程骨架 → 建 `Team`/`User` → 登录工作台首页 → `manage.py check/migrate` 通过 → 首页 200 含导航与当前用户名。
- **CI/测试最低标准**：`cd django && uv run pytest -q` 全绿 + `uv run ruff check --no-fix .` 无错误；不新增 CI 平台依赖。

## 5.5 影响面声明

| 目录/模块 | 被引用计数 | 是否触及 shared/core | 直接/间接/运行时影响 |
|---|---|---|---|
| `django/`（新目录） | 0（新增） | 否（独立新工程） | 仅新增；不修改旧 `backend/`/`frontend/` |
| `docs/plans/`、`docs/research/`、`docs/reviews/` | 文档 | 否 | 新增设计/计划/报告/地图 |
| `scripts/`（仓库根） | 存量脚本同目录 | 否 | 新增 `verify_django_*.sh`、`seed` 包装，不改旧脚本 |
| `docs/README.md`/`docs/decisions.md` | 新建 | 否 | docs-init 生成，后续补充索引 |

## 5.6 爆炸半径预判

| 变更点 | 目录权重 × 操作系数 | 等级 |
|---|---|---|
| `django/` 新工程（~60 文件，新增 0.8） | 低 | 低（新增独立目录，无旧代码引用） |
| 仓库根 `scripts/` 新增验收脚本 | 低 | 低（不改既有脚本） |
| 文档更新 | 低 | 低 |

## 6. 实施顺序与依赖

| 顺序 | 模块 | 依赖 | 并行可? | 轮子来源 |
|---|---|---|---|---|
| T1 | scaffold-config（walking skeleton） | 无 | 否 | cookiecutter-django + Unfold + §10.5 配方 |
| T2 | accounts-scope + audit-trail | T1 | 否（共用 accounts/audit app） | 自研（蓝图基座） |
| T3 | domain-blueprint（11 域模型 + 迁移） | T1、T2 | 否 | 自研（Django ORM） |
| T4 | workbench-skeleton + admin-unfold | T1–T3 | 否 | Django 模板 + Unfold 自带 HTMX/Alpine |
| T5 | verify-toolchain（种子/金路径脚本/UI 快照与报告） | T1–T4 | 部分（脚本可并行草拟） | 自研脚本 + ui-check.mjs |
| T6 | 分层测试 + L3.5 独立走查 + 阶段门 | T1–T5 | 走查独立子代理 | vc-test |

## 7. 风险与 spike 清单

| 风险 | 模块 | 对策（spike/降级/换轮子） |
|---|---|---|
| cookiecutter 默认 Django 6.0.11、`psycopg[c]` 无 pg_config 编译失败 | scaffold-config | 已 §10.5 实跑验证：固定 `django==5.2.20`、`psycopg[binary]`；`uv sync` 后 dev 组才齐 |
| `config.settings.test` 默认要 PostgreSQL | scaffold-config | test settings 无 `DATABASE_URL` 时回退 SQLite 内存/文件库（生产仍 PG）；文档写明 |
| HTMX/Alpine 资源来源 | workbench-skeleton | 直接用 Unfold 0.113.0 自带 `unfold/js/htmx/htmx.js`、`unfold/js/alpine/alpine.js` 静态路径（已确认文件存在） |
| `ui-check.mjs` / ui-design 审计器需登录态 & Playwright 解析 | verify-toolchain | 用 Django test client 渲染登录后页面快照（HTML），静态 URL 改绝对本地服务；`NODE_PATH` 指向全局 playwright（1.66.1 已装，实测 design-audit 可出 6 视口截图） |
| Django 5.2.20 vs 模板默认 6.0.11 行为差异 | scaffold-config | §10.5 已实测 5.2.20 通过 check/migrate/collectstatic/22 tests；本阶段所有测试在 5.2.20 跑 |
| 旧代码保留对照引起混淆 | 全模块 | 新工程全部在 `django/` 独立目录；旧 `backend/`/`frontend/` 不动，不留 import 交叉 |

## 7.1 原型与生产分离（Cleanroom）

- 一次性原型：`/tmp/hrp-cookie-spike/hrp_spike`（仓库外临时 spike，仅验证 cookiecutter+Unfold+容器路径，不入库）。
- 生产实现 `django/` 从本方案与 §10.5 实证重建，不引用原型目录/代码；`cleanroom-check.sh` 无 prototype/ 目录 → N/A。

## 7.5 门禁约束登记

| 约束 | 适用交付物类型 |
|---|---|
| QOS 契约 #61（`stageTarget=toolchain`，`changeClasses=deterministic`，`uiScope=surface`） | 本 phase 全部 AC/OC 与证据 |
| UI-2 surface：三把审计器（ui_source_audit/ui_design_audit/ui_mobile_audit）+ ui_visual_review + UI-SPEC + 标准卡 ui-web | 工作台页面骨架模块 |
| 每条 UI oracle 证据必须带 artifact（报告/截图路径） | AC-6..AC-9 |
| `routeCard`（L3、uiScope=surface、executionMode=mixed） | 计划头/证据 |

## 7.6 退出方案（换轮子 / 回滚）

| 若选型失败 | 回退到什么 | 迁移成本 | 触发条件 |
|---|---|---|---|
| cookiecutter-django 生成骨架失败 | 临时 spike `/tmp/hrp-cookie-spike/hrp_spike`（已跑通，可直接改造） | 低（新建目录，无旧代码依赖） | `uv sync`/`migrate`/`pytest` 无法通过 |
| Django 5.2.20 与 Unfold/模板冲突 | 改用 6.1.4（§10.5 已实测通过，但需记录偏离） | 低 | 5.2.20 出现不兼容阻断 |
| HTMX 骨架无法满足后续交互 | 转 A-SPA（报告 §0.3：Django Ninja + SPA） | 中 | 后续 phase 的 3 天 spike 失败 |

## 8. 诚实边界

- **事实**：cookiecutter-django 2026.12.24 / Django 5.2.20 / Unfold 0.113.0 / Python 3.14.10 的组合已在 §10.5 本地实跑（check/migrate/collectstatic/22 pytest 通过）；Unfold 静态目录含 `htmx.js`、`alpine.js`；`ui-check.mjs` 脚本存在（vc-ymode skill 内），Playwright 1.66.1 可用。
- 【待确认】登录后页面快照 + `ui-check.mjs`（file:// + 本地静态）能否无 FAIL，需实际跑 AC-6 验证——不在设计文档里预判通过。
- 【待确认】11 域模型的具体字段/枚举依据旧业务需求文档归纳，后续业务 phase 可能调整字段（迁移链可演进的正常成本）。
- 【待确认】PostgreSQL 生产迁移：本阶段测试跑 SQLite；Django 5.2.20 对 PG 的兼容已在 §10.5 容器实跑 migrate 验证（无业务表）。
