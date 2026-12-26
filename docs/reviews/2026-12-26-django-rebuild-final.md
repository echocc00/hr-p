---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
---

# 交付报告：Django 5.2 + Unfold 骨架重建（phase `2026-12-26-django-rebuild`）· 2026-12-26

> 契约：#61（project 103，`stageTarget=toolchain`，`uiScope=surface`，`riskLevel=medium`，`executionMode=mixed`）。
> 阶段宣称：**只宣称 `toolchain`（工具链就绪）**，不宣称 pilot_kit / deliverable。业务闭环留后续 phase。
> 本报告是 Task 6 的汇总证据；逐项原始报告见 `docs/reviews/2026-12-26-django-rebuild-*`，设计/计划见 `docs/plans/2026-12-26-django-rebuild{,-design}.md`，复用调研见 `docs/research/2026-12-26-django-rebuild-reuse.md`。

## 1. 交付物地图

| 交付物 | 路径 |
|---|---|
| 新 Django 工程（Python 3.14 + Django 5.2.20 LTS + django-unfold 0.113.0 + psycopg[binary] 3.3.11） | `django/`（旧 `backend/`、`frontend/` 未改动、未删除、未 import） |
| 11 域模型与迁移（accounts/audit/rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations） | `django/hrp/*/models.py` + `django/hrp/*/migrations/` |
| 行级 data_scope 与只追加审计 | `django/hrp/accounts/{scoping,services}.py`、`django/hrp/audit/{models,services,signals}.py` |
| 工作台页面骨架（登录/首页/案件列表/案件详情 6 步/首轮沟通/rubric）+ HTMX 片段 + tokens CSS | `django/hrp/workbench/**`、`django/hrp/static/workbench/css/{tokens,workbench}.css` |
| Unfold 后台（各域 ModelAdmin，AuditLog 只读） | `django/hrp/*/admin.py` |
| 设计契约与冷启动文档 | `django/DESIGN.md`、`django/README.md` |
| 种子数据 / 快照命令 | `django/hrp/workbench/management/commands/{seed_demo,render_ui_snapshots}.py` |
| 金路径脚本 / 三把 UI 审计脚本 | `scripts/verify_django_skeleton_flow.sh`、`scripts/verify_django_ui_audit.sh` |
| 审计与评审报告 | `docs/reviews/2026-12-26-django-rebuild-{ui-source.md,ui-source.json,ui/,mobile/,ui-review.md,ui-rubric.json}` |
| 设计与计划 | `docs/plans/2026-12-26-django-rebuild.md`、`docs/plans/2026-12-26-django-rebuild-design.md` |
| 复用调研 | `docs/research/2026-12-26-django-rebuild-reuse.md` |

提交链：`2e7e1b8`（Task 1 骨架）→ `c72aa7f`（Task 2 范围/审计）→ `86d7179`（Task 3 全蓝图模型）→ `c53d104`（Task 4 页面骨架/后台）→ `33a856e`（Task 5 金路径/审计/评审）→ 本报告提交（Task 6 文档+迁移补齐）。

## 2. 验收矩阵（AC-1 ~ AC-9、OC-1）

全部命令在仓库根执行（`django/` 下命令已标出），取证时间 2026-12-26 Task 6 复跑。

| 判据 | 命令 | 实际输出 | 证据文件 | 结论 |
|---|---|---|---|---|
| AC-1 | `cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run pytest -q && uv run ruff check --no-fix .`（+ `ruff format --check .`） | `System check identified no issues (0 silenced)`；迁移 OK；`46 passed, 23 warnings in 0.57s`；`All checks passed!`；`91 files already formatted` | 本报告 §2 + `django/tests/` | PASS（self） |
| AC-2 | `cd django && uv run python manage.py makemigrations --check --dry-run` 与 `uv run pytest -q tests/test_domain_models.py` | `No changes detected`；`6 passed in 0.30s`（含 3 个唯一约束负例） | `django/tests/test_domain_models.py` | PASS（self） |
| AC-3 | `cd django && uv run pytest -q tests/test_data_scope.py tests/test_audit.py` | `14 passed, 2 warnings in 0.38s`（含 scope 1/2/3/superuser/匿名、`team=None`+scope=2 退化、批量 update/delete 越权、AuditLog 只追加、`log_event` 脱敏、登录失败信号） | `django/tests/test_data_scope.py`、`django/tests/test_audit.py` | PASS（self） |
| AC-4 | `cd django && uv run pytest -q tests/test_admin.py` | `6 passed, 4 warnings in 0.37s`（INSTALLED_APPS[0]=unfold、`/admin/login/` 200 且含 unfold 静态、staff 可进、非 staff 被拒、AuditLog 只读） | `django/tests/test_admin.py` | PASS（self） |
| AC-5 | `cd django && uv run pytest -q tests/test_workbench_skeleton.py` | `9 passed, 9 warnings in 0.38s`（未登录 302、6 步 `data-step`、`aria-current`、`hx-get/hx-target`、片段不含 `<html`、404/403、空态、rubric、首轮沟通占位、htmx/alpine 静态 + `x-data`） | `django/tests/test_workbench_skeleton.py` | PASS（self） |
| AC-6 | `bash scripts/verify_django_ui_audit.sh source` | `PASS source`：扫描 25 个文件，0 high / 0 medium / 2 low（`a11y.no-dark-mode`、`slop.hover-everything`），报告落盘 | `docs/reviews/2026-12-26-django-rebuild-ui-source.md` / `.json` | PASS（self） |
| AC-7 | `bash scripts/verify_django_ui_audit.sh design` | `PASS design`：4 页 × 6 视口（360/390/768/1024/1440/1920）截图齐全；0 Blocker / 0 High / 0 Medium；2 low（login、case_detail 的 `type.scale-unstepped`；home、case_list 为 0） | `docs/reviews/2026-12-26-django-rebuild-ui/{login,home,case_list,case_detail}/` | PASS（self） |
| AC-8 | `bash scripts/verify_django_ui_audit.sh mobile` | `PASS mobile`：4 页均 0 findings（含安全区、键盘、200% 字号渲染） | `docs/reviews/2026-12-26-django-rebuild-mobile/*` | PASS（self） |
| AC-9 | `bash scripts/verify_django_ui_audit.sh review`（+ 负向对照：空报告/空 rubric 必须 exit 1） | `PASS review ... (截图引用 11 张，六轴评分通过 judge-rubric --check)`，exit 0；空报告对照 exit 1 | `docs/reviews/2026-12-26-django-rebuild-ui-review.md`、`...-ui-rubric.json`（六轴 23/30） | PASS（self） |
| OC-1 | fresh verifier `docs_only` 独立走查（bg_b640a603，2026-12-26） | **PASS**：10 步内、约 2–3 分钟；所有断言实测通过（详见 §3） | 本报告 §3（走查原文摘要） | PASS（independent） |

辅助复跑（非独立证据，仅作者自测）：

- `bash scripts/verify_django_skeleton_flow.sh` → `ALL CHECKS PASSED (17 checks)`：未登录 302 → 登录 302 → 首页/列表/详情/HTMX 片段/首轮沟通/rubric 200 → scope=1 不泄露他组案件 → 404 → 非 staff 进后台 302 → `server.log` 无 500。

## 3. OC-1 独立走查（fresh verifier，docs_only）

- **actor**：fresh verifier（独立子会话，仅读 `django/README.md` + `django/DESIGN.md`；未读 `django/hrp/**/*.py`、`django/tests/**`、`scripts/**`；未跑作者脚本；未改仓库任何文件）。
- **environment**：`django/`；`runserver 127.0.0.1:9199 --noreload`；隔离方式 `DATABASE_URL=sqlite:///<mktemp -d 临时目录>/oc1.sqlite3` + `DJANGO_SETTINGS_MODULE=config.settings.local` + `PYTHONDONTWRITEBYTECODE=1`；未触碰 `django/db.sqlite3` 与旧栈 Docker；结束已清理（端口关闭、临时目录删除）。
- **steps**（10 步内完成）：读 README+DESIGN → `uv sync`（Resolved 119）→ `migrate --noinput` 全 OK → `seed_demo` 连跑 2 次输出一致（幂等）→ 启动 runserver → 未登录 `/`、`/cases/` 均 302 到 `/login/` 且 `/login/` 200 → 取 cookie+CSRF POST `/login/`（`demo_consultant`）302 到 `/` → 登录后 `/` 200、`/cases/` 200 仅见 `C-DEMO-001`（`C-DEMO-002` 0 次，scope=1 生效）→ `/cases/1/` 200 且 `data-step` 6 键各 1、`aria-current="step"` 1 处、`hx-get=`/`hx-target="#step-panel"` 各 6 处 → `/htmx/cases/1/step/diagnosis/` 200（无 `<html`）+ 其余 5 个步骤片段均 200 且无 `<html` → `/cases/1/first-call/` 200 含「后续 phase 实现」、`/rubric/` 200 含「猎头辅导评分表」→ 负例 `/cases/999999/` 404、`/admin/` 302 到 `/admin/login/`、`/admin/login/` 200 含 `unfold` 12 处 → 清理。
- **elapsedMinutes**：约 2–3 分钟（契约 bound：≤10 步、≤5 分钟 → 满足）。
- **friction**（4 条轻微，均不阻断验收，转后续文档打磨）：① README 未给隔离 SQLite 的 `DATABASE_URL` 写法（需 `sqlite:///绝对路径` 三斜杠）；② 快速开始用 `runserver 8000` 未提 `--noreload`；③ README 未提供 curl 级 CSRF 登录示例（浏览器场景无此问题）；④ local settings 启用了 Debug Toolbar（仅影响响应体积）。
- **output / verdict**：**PASS** — 302/200/404、6 步骨架键数、HTMX 片段、首轮沟通、rubric、Unfold 后台入口、种子幂等、隔离清理全部有实测证据；服务端日志无 500。

## 4. 负例对照与破坏验证

| 类型 | 手段 | 结果 |
|---|---|---|
| 破坏验证（AC-1/AC-3） | 把 `django/hrp/accounts/scoping.py` 中 `if scope >= DataScope.ALL:` 改为 `>` | `tests/test_data_scope.py` 立即转红：`test_scope_all_sees_everything FAILED`（1 failed, 9 passed）；`git checkout --` 恢复后 10 passed |
| 负例（AC-2/AC-3/AC-4/AC-5） | 唯一约束重复插入、跨组/仅本人越权读写、批量写越权、AuditLog update/delete、登录失败密码不落库、非 staff 进后台、未登录访问、他组案件详情 403、不存在案件 404、空库空态 | 全部由 `django/tests/` 覆盖并通过（见 §2 AC-2~AC-5 条目） |
| 负向对照（AC-9） | 用空报告 / 空 rubric 跑 `verify_django_ui_audit.sh review` | exit 1（校验器不是恒真） |
| 负例（OC-1） | 未登录访问受保护页 302；不存在案件 404；非 staff 进 `/admin/` 302 | 独立走查实测通过 |

## 5. UI 审计与视觉评审要点

- 三把审计器：source 0 high/0 medium/2 low；design 0 Blocker/0 High/0 Medium（2 low：login `type.scale-unstepped` 14→18、case_detail 14→16→18）；mobile 全 0。
- 视觉评审结论：**Ship with fixes（骨架阶段通过，遗留均为 low）**；六轴 23/30（Philosophy 4 / Hierarchy 4 / Execution 4 / Specificity 4 / Restraint 4 / Variety 3）；首屏落点：案件标题 → 当前步「诊断」高亮节点与「当前」徽标 → 步骤面板说明条；每屏 accent 仅 1 组；不通用（绑定 6 步猎头辅导流程与 seed 数据）。
- 评审期间已修复的发现（详见 `...-ui-review.md` 与提交 `33a856e`）：title 中点 `·`（slop.middot）、`text-wrap: balance` + `::selection`、删除未用模板静态、移除表格行 hover、登录页文案补齐（修复 page.not-rendered）、skip-link 与链接触控最小 44px、`--text-xl` 收到 1.125rem、mobile 安全区 padding 全局化 + `viewport-fit=cover`、导航开关移入 `<nav>` 且 `aria-controls` 指向 `#rail-links`。
- 未使用 waiver；遗留 low 全部记录在评审报告并说明保留理由。

## 6. 未验证 / 不在本阶段范围

| 项 | 分类 | 说明 |
|---|---|---|
| 生产部署与 PostgreSQL 真库启动 | boundary（不在本 phase） | 本 phase 只到 toolchain；production settings 缺 `DATABASE_URL`/`POSTGRES_DB` 抛 `ImproperlyConfigured` 有测试，但未在真实 PG 上联调（contract nonGoal） |
| Celery/Redis worker 与后台任务 | boundary（不在本 phase） | `use_celery=n`，nonGoal |
| 业务闭环（LLM/ASR、首轮要点生成与对齐、诊断/提纲/判定逻辑、录音转写） | boundary（不在本 phase） | 页面为占位骨架并明确标注「后续 phase 实现」 |
| 旧库数据迁移 / 旧 `backend/`、`frontend/` 删除 | boundary（不在本 phase） | nonGoal；旧代码保留对照 |
| 暗色主题 | boundary | source 审计 low `a11y.no-dark-mode`；DESIGN.md 只声明浅色，后续另立任务 |
| `type.scale-unstepped`（login/case_detail） | boundary | design 审计 low；骨架阶段保留字号阶梯，后续 phase 统一调整 |
| README 的 4 条走查摩擦 | boundary | 不影响验收；后续文档打磨（隔离 `DATABASE_URL` 写法、`--noreload`、curl 登录示例、Debug Toolbar 提示） |
| 生产静态资源收集（`collectstatic`）与白名单/压缩 | boundary | 本 phase 未跑生产构建；快照用 `--insecure` + Django 自带静态服务 |

## 7. 阶段结论

- AC-1 ~ AC-9：全部 pass（self，命令可复跑，报告与截图已落盘）。
- OC-1：pass（independent，fresh agent docs_only 走查，10 步内 / 约 2–3 分钟 / 无阻断摩擦）。
- 当前阶段：**toolchain 达标**（阶段门以 `submit_stage_gate(103, "toolchain")` 结果为准）；后续 pilot_kit / deliverable 需另立 phase 契约覆盖业务闭环与生产部署。
