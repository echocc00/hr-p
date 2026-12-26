---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
tasks: []
---

# 设计文档：方案 A1 新 Django 工程（全蓝图设计 + 页面骨架） · 2026-12-26

> 需求卡：在仓库内新目录 `django/` 用 cookiecutter-django + Unfold 搭出方案 A1 工程：落全蓝图 11 域模型与迁移、账号/团队/行级 `data_scope`/只追加审计基座、Unfold 后台、Django 模板 + HTMX + Alpine 的顾问工作台页面骨架。
> 关联：结果契约 `contracts #61`（project 103，phase `2026-12-26-django-rebuild`，`stage_target=toolchain`，`uiScope=surface`）；再对比报告 `docs/research/2026-12-26-refactor-from-scratch-recompare.md`（§7.2 蓝图 / §10.5 实跑）；复用调研 `docs/research/2026-12-26-django-rebuild-reuse.md`；计划 `docs/plans/2026-12-26-django-rebuild.md`；设计契约 `django/DESIGN.md`。
> 经验/模块检索：`search_assets` 命中 265/267/270/259/268/266/261/280/281/256/269/285（决策见 §2 复用清单）；`search_modules` 无命中（模块库未命中：Django 工作台/数据范围/审计）。

## 1. 顶层（L0）

- **一句话需求**：把已选定的方案 A1（Django 5.2 LTS + cookiecutter-django + Unfold + 模板/HTMX）落成可运行、可测试的新工程骨架，业务闭环留后续 phase。
- **谁在什么时刻用**：实施/交付工程师在新工程首次拉起与骨架评审时；后续 phase 的开发者在此骨架上填业务。
- **边界**：
  - 负责：工程骨架与配置；全蓝图 11 域模型与迁移；`accounts`（User/Team/Role/DataScope）；行级 `data_scope` 1/2/3 与批量写校验；只追加 `AuditLog`（登录失败/权限拒绝）；Unfold 管理后台；工作台页面骨架（登录、首页、案件列表、案件详情 6 步、首轮沟通、rubric 列表、HTMX 步骤片段）；种子数据与验收/审计脚本。
  - 不负责：LLM/ASR 调用、首轮要点生成/对齐、诊断/提纲/判定业务逻辑、录音转写；Celery/Redis worker；旧库迁移；旧 `backend/`/`frontend/` 删除；多租户 Tenant；生产上线。
- **结果契约对齐**：`stage_target = toolchain`；`originalRef` = 再对比报告 §7.2 蓝图 + §5 WBS A0–A3/A5 + `docs/wheel-first-方案-20261125.md:32,33,49-51,752`。
  - 原方案阶段门对照：WBS A0（预检 spike，§10.5 已完成）→ A1 项目骨架 / A2 领域模型 / A3 认证授权审计后台 / A5 页面骨架（**本 phase 覆盖**）；A4 业务服务与 AI 链路、A5 真实交互、A6 上线（**不在本 phase**，留后续 phase 契约）。本 phase 只对照到「工具链就绪」阶段门，不再宣称试点件/可交付。
  - OC 表：

| id | 角色 | 时刻 | 入口 | 输入 | 任务 | 产出 | 时限/步骤 | 验证 by |
|---|---|---|---|---|---|---|---|---|
| OC-1 | 实施/交付工程师 | 新工程首次拉起与骨架评审时 | 工作台 `/`、`/cases/`、`/cases/<id>/`、`/rubric/` 与 `/admin/` | `django/` + 初始化文档 + 种子命令 | 按文档启动 → 登录 → 逐页打开骨架 → 访问 Unfold 后台 | 各页 200 且含 6 步骨架区块与导航；admin 域模型可访问；无 500；未登录访问受保护页 302 | ≤10 步、≤5 分钟 | independent（fresh-agent 走查） |

- **成功标准（SC）**：
  - SC-0（结果型 / OC-1）：实施者按交付文档从零启动新工程后，在浏览器里走通「登录 → 首页 → 案件列表 → 案件详情 6 步骨架 → 首轮沟通骨架 → rubric 列表 → Unfold 后台」全链路（≤10 步 / ≤5 分钟，无 500/模板错误）。
  - SC-1（工件型 / AC-1/2/3/4）：`check`/`migrate`/`pytest`/`ruff` 全绿；11 域模型与迁移无遗漏；越权与批量写负例生效、审计只追加；Unfold 后台非 staff 被拒。
  - SC-2（工件型 / AC-5）：工作台骨架测试通过（登录 200 + 6 步骨架标识 + HTMX `hx-*` 属性 + 未登录 302）。
  - SC-3（工件型 / AC-6/7/8/9）：三把 UI 审计器（source/design/mobile）与六视口截图视觉评审落盘，无未处理高严重度发现。
- **非目标 / 不做**：
  1. 不做业务闭环实现（LLM/ASR、要点生成、诊断/提纲/判定、录音转写）——留后续 phase；骨架只放占位并标注。
  2. 不做 Celery/Redis worker——本阶段无后台任务，`use_celery=n`。
  3. 不迁移旧库、不删旧代码——旧 `backend/`/`frontend/` 保留对照，切换完成后再删（删除属不可逆操作）。
  4. 不做多租户 Tenant 层——单租户多用户，预留 `team_id`/`owner_id` 缝。
  5. 不做生产部署/云主机上线——本轮 `use_docker=n` 不生成 Dockerfile（容器化/上线留后续契约）。
- **约束**：Python 3.14；Django **5.2.20 LTS**；django-unfold **0.113.0**；PostgreSQL（生产）/ SQLite（测试无 `DATABASE_URL` 时）；模板 + HTMX + Alpine（Unfold 自带静态）；`uv` 管理依赖；零保留旧代码（不 import 旧 `backend/`）。
- **非功能**：
  - 性能：pytest < 60s；页面无 N+1（骨架列表 select_related）；无前端构建链。
  - 安全：生产 `DEBUG=False`；`SECRET_KEY` 无默认值（cookiecutter 生产设置拒绝缺失）；登录保护默认 `@login_required`；行级 `data_scope` 统一在 QuerySet/服务层；审计只追加；生产不暴露 `/ops`。
  - 数据可靠性：`ATOMIC_REQUESTS=True`；迁移可重放；`makemigrations --check` 零漂移。
  - 可观测：审计表记录 actor/action/object/时间/request_id；骨架页面在 `<title>`/头部显示当前用户与团队。
- **核心差异化（创新预算）**：来源可追溯与默认安全基座（`data_scope` 三档 + 批量写保护 + 只追加审计）作为默认规则写进新底座；本阶段 0 个 innovation token 花在通用件（cookiecutter/Django auth/Unfold/HTMX 全 boring）。

### Acceptance Plan（QOS `qualityPlan`，与契约 #61 一致）

| criterionId | oracleType | method（命令/走查协议） | data | negativeControls（≥1 可失败对照） | independence | bound | passRule |
|---|---|---|---|---|---|---|---|
| OC-1 | independent_walkthrough | fresh-agent 独立走查（docs_only）：按文档启动隔离环境→登录→逐页打开→Unfold 后台；辅助脚本 `bash scripts/verify_django_skeleton_flow.sh` | 隔离 SQLite + 种子数据 | 未登录访问受保护页必须 302（不得 200）；不存在案件必须 404；空库页面是空态非报错 | independent | ≤10 步、≤5 分钟 | 10 步内完成；各页 200 含 6 步骨架；无 500 |
| AC-1 | example | `cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run pytest -q && uv run ruff check --no-fix .` | SQLite 测试库 + 合成数据 | 破坏测试断言必须变红；未使用导入 ruff 必须报错 | self | pytest < 60s | exit 0；0 failed/0 error；ruff 无错误 |
| AC-2 | example | `cd django && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q tests/test_domain_models.py` | 模型元数据断言 + 合成对象 | 加字段不生成迁移必须报变化；重名唯一约束必须被拒 | self | pytest < 60s | No changes detected；断言全过 |
| AC-3 | property | `cd django && uv run pytest -q tests/test_data_scope.py tests/test_audit.py` | 两团队×各 2 用户×各 2 案件 | scope=1 读他人为空/403；scope=2 读他组被拒；批量写不越权；AuditLog 禁改禁删；登录失败写审计且密码不入日志 | self | pytest < 60s | 全过，负例全部生效 |
| AC-4 | example | `cd django && uv run pytest -q tests/test_admin.py` | staff/普通用户/合成案件 | 非 staff 被拒；未登录跳登录；未注册模型不出现 | self | pytest < 60s | 全过 |
| AC-5 | example | `cd django && uv run pytest -q tests/test_workbench_skeleton.py` | 种子案件 + Django test client | 未登录 `/cases/` 302；删 6 步之一测试必须红；HTMX 片段缺 hx-* 测试必须红 | self | pytest < 60s | 全过 |
| AC-6 | ui_source_audit | `bash scripts/verify_django_ui_audit.sh source`（ui-design `ui-source-audit.mjs` 扫描 `django/`） | 工作台模板/CSS/DESIGN.md/tokens | 未用 token 的固定 px 宽必须报 drift；`transition: all` 必须报出 | self | audit < 30s | floor/Blocker/High 为 0，或已修复/waiver 有记录 |
| AC-7 | ui_design_audit | `bash scripts/verify_django_ui_audit.sh design`（`design-audit.mjs` 6 视口） | 登录页/首页/案件列表/详情快照 + 本地静态 | 固定宽度致 390 横向滚动必须报出；缺 label 必须报出 | self | audit < 90s | 6 视口截图齐全；无未处理 Blocker/High |
| AC-8 | ui_mobile_audit | `bash scripts/verify_django_ui_audit.sh mobile`（`mobile-audit.mjs`） | 登录/首页/案件列表/详情快照 | root font-size 固定 px 或缺 viewport meta 必须报出；无安全区固定底栏必须报出 | self | audit < 90s | 报告落盘；无未处理 Blocker/High |
| AC-9 | ui_visual_review | `bash scripts/verify_django_ui_audit.sh review`（人工看 6 视口截图 + Gate 3 评审落 `docs/reviews/2026-12-26-django-rebuild-ui-review.md`；`review` 子命令校验报告必需章节与截图引用存在，缺失即非零退出） | 6 视口截图 | 未看截图写通过必须判失败；缺首屏落点/accent 数量/是否通用必须判失败 | self | 评审 < 10 分钟 | 评审报告含截图路径、六轴、首屏落点、accent 统计、遗留清单 |

> 过程工件（P0）：`qualityPlan.routeCard` = `{level: "L3", chain: ["wheel-first","ui-design(UI-2 surface)","vc-design","writing-plans","TDD","vc-test","vc-ship stage gate","record_review"], uiScope: "surface", skipped: [Celery worker], stop: [四停]}`；`executionMode = "mixed"`（主会话实现 + 独立子代理走查/评审）。
> 质量画像：`changeClasses=["deterministic"]`、`riskLevel="medium"`、`vcShipVersion="v8"`、`uiScope="surface"`（UI-2，已调用 `ui-design`）。
> 测试六规则：真实入口 AC-5/OC-1（真实 HTTP/浏览器路由，不 mock 成功链路）；负例对照见上表；边界/空态见 §4 场景；独立用例 OC-1（fresh-agent，docs_only）；反 Goodhart（不以测试数/构建绿当结果，OC-1 走查与 AC-7 截图为准）；失败即停（core 未过不进阶段门）。

#### UI-SPEC（UI-2 surface，≤1 页）

- **模式**：Operate（内部工具），谁/何时：顾问每天多次在案件处理空档打开；核心任务：从案件列表进入案件详情，一眼看清 6 步走到哪一步、下一步该做什么。
- **三行声明**：方向 = `workbench` 宏观结构（左侧导航 rail + 主区）× `enterprise-dense` 视觉（hairline 边、紧凑行、几乎无阴影）｜影响文件 = `django/hrp/workbench/templates/**`、`django/hrp/static/workbench/css/tokens.css`、`workbench.css`、`django/DESIGN.md`｜怎么验 = `design-audit` 6 视口 + `mobile-audit` + `ui-source-audit`，390/1440 无横向滚动、可见 focus、对比度达标。
- **视觉契约（四轴 + signature）**：macro `workbench`（rail 220px + 主工作区，390 时 rail 折叠为顶部条）｜category `productivity-tool`｜style `enterprise-dense`（Carbon/Polaris 家族，浅灰底 `#EEEEEE`、白面 `#FFFFFF`、墨字 `#161616`、单一 accent 蓝 `#0D57E0`、hairline `#C6C6C6`、radius 0/2px、无 rest shadow）｜pairing `plex-family`（**偏离**：离线/无外网字体下载，使用系统字体栈 `-apple-system, "Segoe UI", "PingFang SC", "Noto Sans SC", sans-serif`，token `--font-text` 统一定义，理由写入 DESIGN.md）｜**signature** = **案件 6 步进度轨**：6 个步骤节点常显、当前步 accent 左边条 + semibold、已完成步 muted 且带 ✓、未来步淡灰；量测条件 = 1440 一屏 6 步同排可见、390 换行或横向内滚但**页面本身** `scrollWidth ≤ innerWidth + 1`。
- **tokens**：三层（primitive `--palette-*` → semantic `--color-*`/`--space-*`/`--text-*`/`--radius-*`/`--duration-*`/`--ease-*` → component 极少），状态 ramp（hover/active/disabled/focus）一次定义；一律读 token，组件不写裸色/裸 px 字号。
- **状态与响应式**：default / hover / focus-visible / disabled / loading（骨架占位条）/ empty（无案件/无 rubric 空态文案）/ error（表单错误提示）；断点 390 / 768 / 1440；无固定像素宽度布局（`min-width: 0`、`flex-wrap`、`max-inline-size`）。
- **可及性与文案**：所有 input/select 有 `<label for>`；icon-only 按钮有 `aria-label`；触控目标 ≥44×44（390）；`:focus-visible` 可见 outline；对比度正文 ≥4.5:1；主按钮动词明确（「登录」「打开案件」），空态给行动（「还没有案件，先运行种子命令或在 admin 创建」）；状态不只靠颜色（当前步有 `aria-current="step"` + 文字「当前」）。
- **UI 验收断言**：① 390/1440 `document.documentElement.scrollWidth <= innerWidth + 1`；② 6 步骨架节点全带 `data-step` 且当前步有 `aria-current="step"`；③ 表单控件都有 label 关联、键盘 Tab 可达；④ 无 `transition: all`，有 `prefers-reduced-motion: reduce` 回退（AC-5/6/7/8/9 覆盖）。
- **证据计划**：`ui_source_audit`（AC-6 报告 `docs/reviews/2026-12-26-django-rebuild-ui-source.md`）、`ui_design_audit`（AC-7 目录 `docs/reviews/2026-12-26-django-rebuild-ui/` + 6 视口截图）、`ui_mobile_audit`（AC-8 目录 `docs/reviews/2026-12-26-django-rebuild-mobile/`）、`ui_visual_review`（AC-9 `docs/reviews/2026-12-26-django-rebuild-ui-review.md`，self 评审）。
- **标准卡**：`ui-web`（requiredVerification：390/1440 无横向滚动 + UI-01..UI-12 适用断言 + 状态齐全 + 可访问名/focus-visible + 动效回退 + 与 DESIGN.md 一致 → 落 AC-5/6/7/8/9）。

## 2. 模块清单（L1）

| 模块 name | 职责一句话 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 | 复用来源 | 三判据 |
|---|---|---|---|---|---|---|---|
| `scaffold-config` | 工程骨架：cookiecutter 生成、Django 5.2.20 固定、settings 拆分、SQLite test/local 默认、Unfold 首位 | 不适用（工程装配，非产品能力） | AC-1（check/migrate/pytest/ruff） | 无 | 全部模块 | cookiecutter-django 2026.12.24（已选） | ✅✅✅ |
| `accounts-scope` | User/Team/Role/DataScope + 行级范围 QuerySet/服务层 + 批量写校验 | `web-crud`（偏离：Django ORM，非 Next.js/Drizzle；按 web-crud 的 service 单测+route 测试+冒烟落点） | AC-3（越权/批量写属性测试） | scaffold-config | workbench-skeleton、admin-unfold、case 模型 | 自研（蓝图基座；guardian 暂不引入） | ✅✅✅ |
| `audit-trail` | 只追加 `AuditLog` + 登录失败/权限拒绝信号 + 禁改禁删 | `web-crud`（偏离：同上） | AC-3（audit 测试） | scaffold-config、accounts-scope | workbench、admin | 自研 | ✅✅✅ |
| `domain-blueprint` | 11 域模型与迁移（rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations 等） | `web-crud`（偏离：Django ORM） | AC-2（元数据断言 + makemigrations --check） | scaffold-config、accounts-scope | workbench-skeleton、admin-unfold | 自研（需求来自旧业务文档） | ✅✅✅ |
| `workbench-skeleton` | 顾问工作台页面骨架（登录/首页/案件列表/详情 6 步/首轮沟通/rubric）+ HTMX 片段 + tokens CSS | `ui-web`（UI-2） | AC-5（页面测试）+ AC-6/7/8/9（三审计器+视觉评审） | scaffold-config、accounts-scope、domain-blueprint | 顾问（后续 phase 填充） | Django 模板 + Unfold 自带 HTMX/Alpine + enterprise-dense tokens | ✅✅✅ |
| `admin-unfold` | Unfold 后台注册域模型（AuditLog 只读）+ 非 staff 拒绝 | `web-crud`（偏离：Django admin） | AC-4 | scaffold-config、accounts-scope、domain-blueprint | 管理员 | django-unfold 0.113.0 | ✅✅✅ |
| `verify-toolchain` | 种子命令、金路径脚本、UI 快照与审计包装脚本、评审报告 | `cli-tool`（偏离：Python/Django 管理命令+shell，不引 typer） | AC-1/5 + OC-1 辅助（真实 HTTP/退出码） | 全部模块 | 实施者、独立走查者 | 自研脚本 + ui-design 审计器 | ✅✅✅ |

拆分维度：按领域纵切（工程装配 / 权限基座 / 审计 / 领域模型 / 工作台 / 后台 / 验收工具），不按技术层拆。

### 复用清单（检索 → 决策）

| origin | targetKind | targetId | 命中标题 | decision | convertedTo / reason | consumer |
|---|---|---|---|---|---|---|
| 调研 | asset | 265 | 反 AI-slop 设计质量门：硬约束分层 + 确定性检测 | applied | AC-6/7/8/9（固定视口 + 确定性审计器）+ UI-SPEC 证据计划 | 设计 §1 UI-SPEC、design/plan |
| 调研 | asset | 267 | 前端代码规则可判定 / 动效硬断言 | applied | AC-6（源码审计）+ DESIGN.md（`prefers-reduced-motion`、只动 transform/opacity） | 设计 §1 UI-SPEC |
| 调研 | asset | 270 | 设计知识数据化 provenance/新鲜度 | rejected | 本阶段不引入外置设计数据/知识库，无消费场景 | — |
| 调研 | asset | 268 | 产品发现框架补强结果契约 | rejected | 目标/非目标已由契约 #61 锁定，骨架阶段不引入发现框架 | — |
| 调研 | asset | 266 | 设计评审 severity + approval bar + 假阳性过滤 | applied | AC-9 视觉评审报告格式（严重度 + 通过门槛 + 遗留清单） | 设计 §1 AC-9 |
| 调研 | asset | 269 | 技能评测方法 | rejected | 不适用于本工程骨架交付 | — |
| 拆解 | lesson | 259 | interface-design 产品界面设计规则 | applied | UI-SPEC：组件意图 + token 单源（DESIGN.md） | 设计 §1 UI-SPEC |
| 拆解 | lesson | 261 | emil 动效决策顺序与 token | applied | DESIGN.md 动效 token（duration/ease）+ 只动 transform/opacity + 回退 | 设计 §1 UI-SPEC |
| 拆解 | lesson | 256 | impeccable 确定性 slop 检测引擎 | rejected | 不集成外部引擎，按 ui-design 三把审计器执行 | — |
| 复盘 | lesson | 280 | waiver 不能绕过把 waived 当新增项 | applied | AC-6/7/8 优先修复，waiver 必须带证据与理由记录 | 计划验收段 |
| 复盘 | lesson | 281 | 契约里写死实现前缀会与审计器约束冲突 | applied | AC-6..9 用 `scripts/verify_django_ui_audit.sh` 包装、报告路径固定，不写机器实例 id | 设计 §1 Acceptance Plan |
| 复盘 | lesson | 285 | AI 只预判不判定 / 服务端强制对齐 | rejected | 骨架阶段无 LLM 生成/对齐；留后续 phase 继承 | — |
| 平台模块 | none | — | search_modules 无命中（django/工作台/权限/审计） | rejected | 模块库未命中：模块库无 Django 相关 tested/verified 模块 | — |

## 3. 组件与数据流（L2）

- **模块内部组件**：`scaffold-config`（settings base/local/production/test + `config/urls.py`）；`accounts-scope`（`models.py`、`scoping.py`（`ScopedQuerySet`/`scope_filter_q`/`ancestor_team_ids`）、`services.py`（`assert_can_access`/`bulk_*`））；`audit-trail`（`models.AuditLog`、`services.log_event`、`signals` 登录失败 + 权限拒绝中间件/装饰器）；`domain-blueprint`（各域 `models.py` + 迁移）；`workbench-skeleton`（`views.py`、`urls.py`、`templates/workbench/*.html`、`static/workbench/css/{tokens,workbench}.css`）；`admin-unfold`（各域 `admin.py` + `UNFOLD` 配置）；`verify-toolchain`（`hrp/workbench/management/commands/seed_demo.py`、仓库根 `scripts/verify_django_*.sh`）。
- **跨模块数据流**：浏览器 → `workbench` URL → `@login_required` 视图 → `ScopedQuerySet.for_user(request.user)` 过滤 → 模板渲染（HTMX 片段走同一视图/片段模板）→ 业务写操作只经 `services`（范围校验 + 审计）→ `AuditLog` 只追加。Unfold admin 直接用 Django ModelAdmin 权限（staff/superuser），与工作台账号同一 `accounts.User`。
- **外部依赖边界**：DB（SQLite test/local，PostgreSQL prod）；静态资源（WhiteNoise + Unfold 自带 htmx/alpine）；不接外部网络/LLM/对象存储（本阶段无）。
- **域口径**：11 域 = 9 个业务域（rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations）+ accounts + audit。行级 `data_scope` 直接作用于 `cases.Case`（有 `owner`/`team`），其余业务域模型经 `case` 外键归属继承可见性，不额外冗余 owner/team 字段。
- **登录/路由约定**：登录页 `/login/`（`workbench:login`，Django `LoginView`）、登出 `/logout/`（`workbench:logout`）；`LOGIN_URL="workbench:login"`、`LOGIN_REDIRECT_URL="workbench:home"`；allauth 的 `/accounts/` 保留不冲突。

## 4. 场景与验收（L3）

| 场景 id | 类型 | WHEN | THEN | 承接模块 | 验收断言 |
|---|---|---|---|---|---|
| S-1 | 正常 | 顾问登录后打开 `/cases/` 与某案件详情 | 200；列表只显示可见案件；详情含 6 步进度轨（`data-step` ×6，当前步 `aria-current="step"`） | workbench-skeleton、accounts-scope | AC-5、OC-1 |
| S-2 | 正常（HTMX） | 在案件详情点击某步骤（hx-get） | 返回局部模板 200，含对应步骤骨架内容；`hx-target`/`hx-swap` 存在 | workbench-skeleton | AC-5 |
| S-3 | 权限 | 未登录访问 `/`、`/cases/`、`/cases/<id>/`、`/rubric/` | 302 到登录页（`/login/?next=...`） | workbench-skeleton | AC-5、OC-1 负例 |
| S-4 | 权限（数据范围） | scope=1 用户访问他人案件；scope=2 用户访问他组案件；批量 update/delete 跨团队 | 列表不出现；已存在的他组案件详情 403；批量 update/delete 仅作用于可见行（不可见 id 被过滤且计数不含）；`team=None` 且 scope=2 退化为 scope=1；不泄露他组数据 | accounts-scope | AC-3 |
| S-5 | 权限（后台） | 普通用户（非 staff）访问 `/admin/`；未登录访问 `/admin/` | 非 staff 被拒（302/403）；未登录跳 admin 登录 | admin-unfold | AC-4 |
| S-6 | 异常 | 访问不存在的案件 `/cases/999999/` | 404（不是 500） | workbench-skeleton | OC-1 负例 |
| S-7 | 边界（空库） | 无任何案件/rubric 数据时访问列表页 | 200 + 空态文案（含行动提示），无异常 | workbench-skeleton | AC-5、OC-1 负例 |
| S-8 | 数据一致性 | 尝试 `AuditLog.objects.update(...)` / `.delete()`；登录失败写审计 | update/delete 被拒（只追加）；登录失败记录 action 且不含密码明文 | audit-trail | AC-3 |
| S-9 | 首次使用/冷启动 | 实施者按 `django/README.md` 从零（uv sync→migrate→seed_demo→runserver）登录并逐页访问 | ≤10 步 / ≤5 分钟内完成；各页 200；admin 可见域模型；无模板/静态 404 | 全模块 | OC-1（independent 走查） |
| S-10 | UI 质量 | 6 视口渲染登录页/首页/案件列表/详情；源码扫描 | 无 390 横向滚动；label 关联；focus-visible 可见；无 `transition: all`；审计报告落盘 | workbench-skeleton | AC-6/7/8/9 |

**上线才暴露的问题（必答）**

| 问题 | 答案 / 落点 |
|---|---|
| 数据迁移 | 新工程新迁移链，无旧库迁移；`makemigrations --check` 零漂移；部署时 `manage.py migrate` 为发布步骤（后续上线 phase） |
| 配置与密钥 | `config/settings/{local,production,test}.py`；`SECRET_KEY`、`DATABASE_URL` 从环境变量读，无硬编码；`test.py` 无 `DATABASE_URL` 默认 SQLite；`.envs/` 不入库 |
| 外部回调/重试幂等 | 本阶段无外部回调/任务；预留 `firstcall`/`integrations` 模型字段，后续 phase 接入时加幂等键 |
| 冷启动/初始化 | `django/README.md` 写明从零初始化步骤 + `seed_demo` 幂等种子命令；OC-1 首次使用走查覆盖 |
| 运行中旧实例/重启 | 本阶段只本地 runserver/测试，无运行中实例；T4 完成后重启 dev server 并烟测新页面 200、无 console error、截图（AC-7 截图） |
| 权限/鉴权 | `@login_required` 保护工作台；`data_scope` QuerySet 过滤 + 服务层对象校验；admin 仅 staff；登录失败审计 |
| 数据边界（空/超长/并发） | 空态页面（S-7）；字段 `max_length` 与文本域；`ATOMIC_REQUESTS=True`；无并发写逻辑本阶段 |

## 5. 13 项一致性自检

| # | 检查项 | 结果 | 说明 |
|---|---|---|---|
| 1 | 顶层成功标准有模块承接 + 含结果型 SC | 过 | SC-0/OC-1 由全部模块承接；SC-1..3 对应 AC |
| 2 | 结果契约 active（stage_target/originalRef/OC 齐全） | 过 | 契约 #61 active，stage_target=toolchain，OC-1/AC-1..9 |
| 3 | 每个模块三判据 | 过 | §2 表末列全为 ✅✅✅ |
| 4 | 每个模块有接口契约 | 过 | §3 与模块卡契约（见计划任务卡 Interfaces） |
| 5 | 跨模块契约有消费方与测试 | 过 | accounts-scope 被 workbench/admin/domain 消费；audit 被写操作消费；AC-3/4/5 覆盖 |
| 6 | 每个场景有模块与验收断言 | 过 | §4 S-1..S-10 全部映射模块与 AC/OC |
| 7 | 场景含首次使用/冷启动 | 过 | S-9 + OC-1 independent walkthrough |
| 8 | 非功能有落点 | 过 | §1 非功能 → AC-1/3/5、DESIGN.md tokens |
| 9 | 失败模式有降级/处理 | 过 | 登录失败审计（S-8）、越权拒绝（S-4）、404（S-6）、空态（S-7）、审计禁改（S-8） |
| 10 | 选型有标准卡且 requiredVerification 落地 | 过 | web-crud/ui-web/cli-tool 卡已引，偏离写明，落 AC-1..9 |
| 11 | 每模块有测试层级与验收命令 | 过 | AC-1..9 命令 + 计划任务卡 verifyMethod |
| 12 | 上线才暴露清单已答 | 过 | §4 表 7 项全答 |
| 13 | 复用有落点 + 不跨阶段宣称 | 过 | §2 复用清单 applied/rejected 齐；只宣称 toolchain，不写试点/可交付 |
