---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
---

# 方案 A1 新 Django 工程（全蓝图 + 页面骨架）实施计划 · 2026-12-26

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> **Route Card（code-flow L3）**：`level=L3`；`chain=[wheel-first, ui-design(UI-2 surface), vc-design, writing-plans, TDD, vc-test, vc-ship stage gate, record_review]`；`uiScope=surface`；`skipped=[Celery worker]`；`stop=[不可逆操作, 安全边界, 计划外副作用, 计划全坏]`；`executionMode=mixed`。
> **契约**：`contracts #61`（project 103，phase `2026-12-26-django-rebuild`，`stageTarget=toolchain`）；**设计**：`docs/plans/2026-12-26-django-rebuild-design.md`；**复用调研**：`docs/research/2026-12-26-django-rebuild-reuse.md`。

**Goal:** 在仓库内新目录 `django/` 用 cookiecutter-django + Unfold 落出方案 A1 的新工程骨架：全蓝图 11 域模型与迁移、账号/团队/行级 `data_scope`/只追加审计基座、Unfold 后台、Django 模板 + HTMX 的顾问工作台页面骨架（含三把 UI 审计），并通过 `toolchain` 阶段门。

**Architecture:** cookiecutter-django 2026.12.24 生成工程（Python 3.14 / Django 5.2.20 LTS / uv），`accounts`（重命名自模板 `users`，扩展 User + Team/Role/DataScope）与 `audit` 组成权限与审计基座；9 个业务域 app（rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations）落模型与迁移；`workbench` app 提供模板/HTMX 页面骨架与 tokens CSS；Unfold 注册后台；验收脚本在仓库根 `scripts/verify_django_*.sh`。

**Tech Stack:** Python 3.14.10、Django 5.2.20（LTS）、django-unfold 0.113.0、psycopg[binary] 3.3.11、pytest 9.2 + pytest-django 0.14、ruff 0.17、HTMX/Alpine（Unfold 自带静态）、SQLite（测试/本地默认）+ PostgreSQL 16（生产设置）、uv、Docker `python:3.14-slim`（仅保留 Dockerfile）。

**Spec:** `docs/plans/2026-12-26-django-rebuild-design.md`（契约 #61）；复用调研 `docs/research/2026-12-26-django-rebuild-reuse.md`；再对比报告 §7.2/§10.5。

## Global Constraints

- 新工程只在 `django/` 目录；**不改旧 `backend/`、`frontend/`**（保留对照）；不 import 旧代码。
- Python `==3.14.*`；`django==5.2.20`（显式固定，覆盖模板默认 6.0.11）；`django-unfold==0.113.0`；`psycopg[binary]==3.3.11`（不用 `psycopg[c]`）；`use_celery=n`、`rest_api=None`、`use_async=n`、`use_docker=n`（本轮**不生成 Dockerfile**，容器化/上线留后续 phase）。
- `INSTALLED_APPS` 首位必须是 `unfold`；`AUTH_USER_MODEL="accounts.User"`。
- 测试不依赖外部 PostgreSQL：`config/settings/test.py` 在未设置 `DATABASE_URL` 时默认 SQLite（文件/内存），生产设置仍用 PostgreSQL。
- 敏感信息：不把真实 `.envs` 内容/密钥提交；`keep_local_envs_in_vcs=n`；报告中不打印凭据。
- 不新增未评估的第三方依赖；不引入 Node/前端构建链（HTMX/Alpine 用 Unfold 自带静态；CSS 手写 tokens）。
- UI：`uiScope=surface`（UI-2），必须过三把审计器 + 六视口截图评审（AC-6..9）；所有颜色/字号/间距/圆角/动效经 tokens，不写 `transition: all`，有 `prefers-reduced-motion` 回退。
- 只宣称 `toolchain`（工具链就绪），不写「试点件/可交付」。
- 平台约束：macOS arm64 开发；测试/脚本在仓库根执行；脚本内不写死实例 id 或机器临时路径（用 `mktemp`、环境变量覆盖 `UI_CHECK_SCRIPT`/`UI_AUDIT_DIR`/`NODE_PATH` 默认值）。

## Review Focus

1. 越权读/写：scope=1 用户拿到他人案件详情必须 403（列表不出现），批量 update/delete 不能影响不可见行——最容易漏的是「对象不存在 vs 无权」混淆成 500/404/403 不一致。
2. 审计只追加：`AuditLog` 必须拒绝 `save()`（已有 pk）、`QuerySet.update()`、`QuerySet.delete()`；登录失败不得把明文密码写进审计载荷。
3. 未登录/非 staff 访问：`/cases/`、`/cases/<id>/`、`/rubric/`、`/admin/` 的跳登录 vs 被拒行为要符合预期（302 到登录；普通用户进 admin 被拒）。
4. 空数据/不存在：无案件、无 rubric、不存在案件 id 时页面应是空态或 404，不允许 500 或模板报错。
5. UI 跨视口：390 宽度下侧栏/表格/进度轨不造成页面横向滚动；表单控件有 label；`:focus-visible` 可见；触控目标 ≥44。

---

### Task 1: walking skeleton（工程骨架 + accounts/audit 最小可跑 + 登录后首页）

**Files:**
- Create: `django/`（cookiecutter-django 生成：`manage.py`、`config/`、`hrp/`、`pyproject.toml`、`uv.lock`、`README.md`、`.gitignore`；`use_docker=n` 不生成 Dockerfile）
- Modify: `django/pyproject.toml`（`django==5.2.20`、`psycopg[binary]==3.3.11`、`django-unfold==0.113.0`）、`django/config/settings/base.py`（`unfold` 首位、`LOCAL_APPS`、`AUTH_USER_MODEL`、`LOGIN_URL`/`LOGIN_REDIRECT_URL`、`TEMPLATES` 上下文处理器）、`django/config/settings/test.py`（SQLite 默认）、`django/config/urls.py`
- Create: `django/hrp/accounts/`（重命名自 `hrp/users/`；`models.py` 扩展为 Team/Role/User）、`django/hrp/workbench/`（`apps.py`、`views.py`、`urls.py`、`templates/workbench/base.html`、`home.html`、`login.html`）、`django/tests/test_smoke.py`
- Delete: cookiecutter 示例 `hrp/users/views.py`、`hrp/users/urls.py`、`hrp/templates/users/`、`hrp/templates/pages/`（改由 workbench 承接首页）

**Interfaces:**
- Consumes: 无（首任务）。
- Produces: `hrp.accounts.models.User`（`AUTH_USER_MODEL="accounts.User"`，含 `team`、`role`、`data_scope`）；`hrp.workbench.urls`（namespace `workbench`）；`config.settings.test` 无 `DATABASE_URL` 时 SQLite；`django/DESIGN.md` 与 `hrp/static/workbench/css/{tokens,workbench}.css`（后续任务继承样式）。

- [x] **Step 1: 生成工程并固定依赖**

```bash
# 固定模板源与 commit（仓库外临时目录）：cookiecutter-django 2026.12.24 = c05a986
git clone https://github.com/cookiecutter/cookiecutter-django.git /tmp/hrp-cookie-src
git -C /tmp/hrp-cookie-src checkout c05a9863250ee5bb3e332816bc6d0d610baed320
uvx --python 3.14 cookiecutter /tmp/hrp-cookie-src --no-input -o /tmp/hrp-django-gen \
  project_name="HRP" project_slug=hrp description="HRP 猎头 AI 辅导工作台（Django）" \
  author_name="HRP" author_email="dev@example.com" domain_name="example.com" \
  open_source_license="Not open source" username_type=username timezone=Asia/Shanghai \
  use_docker=n postgresql_version=16 rest_api=None use_async=n use_celery=n use_whitenoise=y \
  cloud_provider=None mail_service="Other SMTP" frontend_pipeline=None use_sentry=n ci_tool=None \
  keep_local_envs_in_vcs=n
# 将生成目录移入仓库：生成结果 <output>/hrp/ 的内容放到仓库 django/（排除 .venv/.envs/__pycache__/staticfiles）
mkdir -p /Users/mac/soft/AI/minimax/project/hr-p/django
rsync -a --exclude .venv --exclude .envs --exclude __pycache__ --exclude staticfiles \
  /tmp/hrp-django-gen/hrp/ /Users/mac/soft/AI/minimax/project/hr-p/django/
```
改 `django/pyproject.toml`：`django==6.0.11` → `django==5.2.20`、主依赖 `psycopg[c]==3.3.11` → `psycopg[binary]==3.3.11`、主依赖加 `django-unfold==0.113.0`；删除 dev 组重复 `psycopg[binary]==3.3.11`。改 `django/hrp/users` → `django/hrp/accounts`，全局替换 `hrp.users`→`hrp.accounts`、`users:`→`accounts:`（模板/测试内），`AUTH_USER_MODEL = "accounts.User"`，`LOCAL_APPS = ["hrp.accounts"]`，`INSTALLED_APPS = ["unfold", *DJANGO_APPS, *THIRD_PARTY_APPS, *LOCAL_APPS]`；`config/settings/local.py` 与 `test.py` 在未设 `DATABASE_URL` 时默认 SQLite（local 文件 `db.sqlite3`、test `:memory:`），`production.py` 保持 PostgreSQL 且缺 `DATABASE_URL`/`POSTGRES_DB` 时启动即报错。执行 `cd django && uv sync`。

- [x] **Step 2: 写失败测试（walking skeleton）**

`django/tests/test_smoke.py`：
```python
import pytest
from django.urls import reverse
from django.test import Client

pytestmark = pytest.mark.django_db

def test_login_page_ok(client):
    r = client.get("/login/")
    assert r.status_code == 200
    assert "登录" in r.content.decode()

def test_home_requires_login(client):
    r = client.get("/")
    assert r.status_code == 302 and "/login/" in r["Location"]

def test_home_ok_after_login(client, django_user_model):
    user = django_user_model.objects.create_user(username="u1", password="pass12345")
    client.force_login(user)
    r = client.get("/")
    assert r.status_code == 200
    assert "u1" in r.content.decode()
```
- [x] **Step 3: 运行确认失败**：`cd django && uv run pytest -q tests/test_smoke.py`（预期 FAIL：`/login/` 404 或模板缺失）。
- [x] **Step 4: 实现配置/模型/视图/模板**
  - `accounts/models.py`：`Team(name, code unique, city, parent=FK self null, is_active, created_at/updated_at; self_and_descendant_ids())`；`Role(name, code unique, data_scope 1/2/3, description)`；`User(AbstractUser)` 保留 `name` 并加 `team=FK(Team,null,related_name="members")`、`role=FK(Role,null,related_name="users")`、`data_scope=PositiveSmallInteger(choices 1/2/3, default=1)`；`get_absolute_url` 返回 `/`。
  - `config/settings/base.py`：`LOGIN_URL="login"`、`LOGIN_REDIRECT_URL="workbench:home"`、`TEMPLATES` 上下文处理器改 `hrp.accounts.context_processors.allauth_settings`；`UNFOLD={"SITE_TITLE":"HRP 管理后台","SITE_HEADER":"HRP 管理后台"}`；`config/settings/test.py`：无 `DATABASE_URL` 时 `DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"}}`。
  - `workbench/views.py`：`HomeView(LoginRequiredMixin, TemplateView)`、`LoginView(auth_views.LoginView)`（`template_name="workbench/login.html"`）；`workbench/urls.py`（`app_name="workbench"`，`"" → home`、`login/ → login (name="login")`、`logout/ → logout (name="logout")`，后续任务在同一文件扩展 case/rubric 路由）；`config/urls.py` 仅 `path("", include("hrp.workbench.urls"))`、`path(settings.ADMIN_URL, admin.site.urls)`、`path("accounts/", include("allauth.urls"))`，不再单独注册 `name="login"`，移除 `users/` include 与 `pages/home.html`；`config/settings/base.py`：`LOGIN_URL="workbench:login"`、`LOGIN_REDIRECT_URL="workbench:home"`。
  - `templates/workbench/base.html`（rail 导航 + `{% block content %}` + 静态 CSS/HTMX/Alpine 引入）、`home.html`、`login.html`（`<form method="post">{% csrf_token %}{{ form.as_p }}` 或手写带 label 的字段）。
  - `django/DESIGN.md`（视觉契约：macro workbench / style enterprise-dense / pairing 系统字体栈（偏离说明）/ signature 6 步进度轨 / tokens 摘要）。
- [x] **Step 5: 跑绿并提交**：`cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py migrate --noinput && uv run pytest -q tests/test_smoke.py`（pytest 经 `pyproject.toml` 的 `--ds=config.settings.test` 取测试设置）；然后 `cd .. && git add django && git commit -m "feat(django): scaffold A1 Django 5.2 + Unfold skeleton with workbench home"`（生成的大文件如 `.venv`/`.envs`/`db.sqlite3`/`staticfiles` 不入库）。

---

### Task 2: accounts-scope + audit-trail（数据范围 1/2/3 + 只追加审计）

**Files:**
- Create: `django/hrp/accounts/scoping.py`、`django/hrp/accounts/services.py`、`django/hrp/audit/{__init__,apps,models,services,signals}.py`、`django/hrp/cases/{__init__,apps,models}.py`（最小 `Case`：`team`/`owner`/`code`/`title`/`stage`/`created_at`/`updated_at`，`objects = ScopedQuerySet.as_manager()`）、`django/tests/test_data_scope.py`、`django/tests/test_audit.py`
- Modify: `django/config/settings/base.py`（`LOCAL_APPS` 加 `hrp.audit`、`hrp.cases`）；迁移由 `makemigrations accounts audit cases` 生成

**Interfaces:**
- Consumes: `accounts.models.{User,Team,Role}`（Task 1）。
- Produces:
  - `ScopedQuerySet.for_user(user) -> QuerySet`（scope 1=`owner=user`；2=`team in user.team.self_and_descendant_ids() | owner=user`；3/superuser=全部；匿名=none）
  - `accounts.services.can_access(user, obj) -> bool`；`assert_can_access(user, obj, action="view") -> True`（失败写审计并 raise `django.core.exceptions.PermissionDenied`）；`bulk_update_for_user(user, model, ids, **fields) -> int`；`bulk_delete_for_user(user, model, ids) -> int`
  - `audit.models.AuditLog`（只追加：`save()` 已有 pk / `QuerySet.update` / `delete` 均 raise `PermissionError`）；`audit.services.log_event(*, actor, action, obj=None, before=None, after=None, request_id="", ip_address=None) -> AuditLog`
  - `audit.signals`：`user_login_failed` → `action="login_failed"`（仅 username，不存密码）；`user_logged_in` → `login_success`

- [x] **Step 1: 写失败测试**（`tests/test_data_scope.py` + `tests/test_audit.py`，覆盖：两团队各 2 用户各 2 案件；scope=1 只见自己；scope=2 见本组及子组；scope=3 见全部；superuser 见全部；`assert_can_access` 越权 403 且写审计；`bulk_update_for_user`/`bulk_delete_for_user` 不影响他组行；`AuditLog` 改/删/批量 update/delete 均 raise；`log_event` 对 `password`/`token`/`secret`/`api_key` 字段脱敏；`user_login_failed` 写审计且不含明文密码；`makemigrations --check` 用于字段漂移）。
  - **决定**：Task 2 用最小 `cases.Case`（`hrp/cases/models.py`：`team`/`owner`/`code`/`title`/`stage`/`created_at`/`updated_at`，`objects = ScopedQuerySet.as_manager()`）作为 scoping 测试对象；`scoping` 泛型接收任意含 `owner`/`team` 字段的模型；Task 3 只补全 `Case` 字段与唯一约束并加其余域模型。语义补充：`bulk_update_for_user`/`bulk_delete_for_user` 只作用于 `for_user()` 可见行，不可见 id 被过滤不计入返回值；`assert_can_access` 失败写 `permission_denied` 审计后 raise `PermissionDenied`（视图 403）；`scope=2` 且 `user.team is None` 时退化为 `scope=1`（仅本人），不报错。
- [x] **Step 2: 跑红**：`cd django && uv run pytest -q tests/test_data_scope.py tests/test_audit.py`（预期 ImportError/AttributeError）。
- [x] **Step 3: 实现** `scoping.py`、`services.py`、`audit/*`、迁移（`uv run python manage.py makemigrations accounts audit cases`）。
- [x] **Step 4: 跑绿**：`cd django && uv run python manage.py migrate --noinput && uv run pytest -q tests/test_data_scope.py tests/test_audit.py`。
- [x] **Step 5: 提交**：`git add django && git commit -m "feat(django): data_scope scoping, append-only audit and login-failure signal"`。

---

### Task 3: domain-blueprint（11 域模型与迁移）

**Files:**
- Create: `django/hrp/{rubric,cases,diagnosis,callprep,recording,verdict,firstcall,feedback,integrations}/`（`__init__.py`、`apps.py`、`models.py`、`migrations/0001_initial.py`、`admin.py`）
- Modify: `django/hrp/cases/models.py`（补 `Candidate`、`Resume` 与 `Case` 唯一约束 `(team, code)`）、`django/config/settings/base.py`（`LOCAL_APPS` 全量）
- Create: `django/tests/test_domain_models.py`

**Interfaces:**
- Consumes: `accounts.models.{User,Team}`、`audit`（Task 2）。
- Produces（模型名与关键字段，与设计 §3 一致）：
  - `rubric.RubricVersion(name, version, status[draft/published/archived], checksum, published_at, created_by, created_at, updated_at)` 唯一 `(name, version)`；`rubric.RubricCriterion(version FK related_name="criteria", key, title, description, weight, order, is_required)` 唯一 `(version, key)`
  - `cases.Case(team, owner, code, title, jd_text, stage[...], status[active/archived], created_at, updated_at)` 唯一 `(team, code)`；`cases.Candidate(case OneToOne related_name="candidate", name, company, position, phone, email, source)`；`cases.Resume(candidate FK related_name="resumes", file_name, raw_text, parsed JSON, is_primary, uploaded_at)`
  - `diagnosis.Diagnosis(case FK related_name="diagnoses", version, summary, status[draft/confirmed], created_by, created_at)`；`diagnosis.DiagnosisItem(diagnosis FK related_name="items", dimension, finding, evidence, suggestion, decision[pending/adopted/edited/dismissed], order)`
  - `callprep.CallPrep(case FK related_name="callpreps", version, status[draft/confirmed], created_by, created_at)`；`callprep.CallPrepItem(callprep FK related_name="items", section, content, order)`
  - `recording.Recording(case FK related_name="recordings", uploaded_by, file_name, duration_seconds, status[uploaded/transcribing/transcribed/failed], created_at)`；`recording.Transcript(recording OneToOne related_name="transcript", text, segments JSON, language, created_at)`
  - `verdict.Verdict(case FK related_name="verdicts", round_no, decision[advance/hold/reject], summary, reason, confirmed_by, created_at)`
  - `firstcall.FirstCallMaterial(case FK related_name="first_call_materials", source_type[web/internal/resume/jd], title, content, url, created_by, created_at)`；`firstcall.FirstCallBrief(case FK related_name="first_call_briefs", version, status[draft/confirmed], payload JSON, created_by, created_at)` 唯一 `(case, version)`；`firstcall.FirstCallPoint(brief FK related_name="points", kind[motivation/resistance], key, name, basis, light_question, deep_question, hit_signal, leverage, decision[pending/hit/ruled_out/uncertain], strength, evidence_quote, order)` 唯一 `(brief, kind, key)`
  - `feedback.Feedback(case FK related_name="feedbacks", author FK, content, rating, created_at)`
  - `integrations.IntegrationConfig(provider[llm/asr/oss/other], name, endpoint, api_key_env, is_enabled, created_at, updated_at)`（只存 env 变量名，不存密钥）

- [x] **Step 1: 写失败测试** `tests/test_domain_models.py`：每个域模型可创建并且 `_meta.label` 存在；唯一约束负例（`RubricCriterion` 同 version 同 key 重复 `IntegrityError`；`FirstCallBrief` 同 case 同 version 重复 `IntegrityError`；`Case` 同 team 同 code 重复 `IntegrityError`）；`makemigrations --check` 无遗漏（由 AC-2 命令单独跑）。
- [x] **Step 2: 跑红**：`cd django && uv run pytest -q tests/test_domain_models.py`（预期 ImportError/表不存在）。
- [x] **Step 3: 实现模型与迁移**：写各域 `models.py`（`TextChoices` 枚举、`created_at/updated_at`、`ordering`、`__str__`、`related_name`），`uv run python manage.py makemigrations`，`LOCAL_APPS` 加入 11 个 app。
- [x] **Step 4: 跑绿**：`cd django && uv run python manage.py migrate --noinput && uv run pytest -q tests/test_domain_models.py && uv run python manage.py makemigrations --check --dry-run`（No changes detected）。
- [x] **Step 5: 提交**：`git add django && git commit -m "feat(django): full-blueprint domain models and migrations"`。

---

### Task 4: workbench-skeleton + admin-unfold（页面骨架 + HTMX + Unfold 注册 + UI tokens）

**Files:**
- Create: `django/hrp/workbench/{steps.py,urls.py,views.py}`、`templates/workbench/{base,home,case_list,case_detail,_step_panel,first_call,rubric_list,login}.html`、`django/hrp/static/workbench/css/{tokens.css,workbench.css}`、`django/hrp/workbench/management/commands/{seed_demo.py,render_ui_snapshots.py}`、`django/tests/test_workbench_skeleton.py`、`django/tests/test_admin.py`
- Create: `django/hrp/*/admin.py`（各域 ModelAdmin；`audit.admin.AuditLogAdmin` 只读）
- Modify: `django/config/urls.py`（workbench 路由挂在根 `""`；`/cases/...`、`/login/`、`/logout/` 由 `workbench/urls.py` 提供）、`django/README.md`（冷启动文档：`uv sync`→`migrate`→`seed_demo`→`runserver`、种子账号说明仅本地）

**Interfaces:**
- Consumes: `Case.objects.for_user(user)`、`assert_can_access`、`log_event`（Task 2/3）；`accounts` 模型。
- Produces（URL 名与模板 contract）：
  - `workbench:home` `/`；`workbench:case_list` `/cases/`；`workbench:case_detail` `/cases/<int:pk>/`；`workbench:step` `/htmx/cases/<int:pk>/step/<str:step>/`（返回 `_step_panel.html` 片段）；`workbench:first_call` `/cases/<int:pk>/first-call/`；`workbench:rubric_list` `/rubric/`；`workbench:login` `/login/`；`workbench:logout` `/logout/`
  - `STEPS = [("profile","建档"),("diagnosis","诊断"),("callprep","提纲"),("communication","沟通"),("verdict","判定"),("feedback","反馈")]`（定义在 `hrp/workbench/steps.py`）
  - 页面骨架必须含：`data-step="<key>"` ×6、当前步 `aria-current="step"`、`hx-get`/`hx-target`/`hx-swap`、`<label for>` 表单控件、`prefers-reduced-motion` 回退、无固定像素宽度布局
  - `seed_demo` 管理命令：创建 2 个团队 / 3 个用户 / 2 个案件（幂等 get_or_create，用户名 `demo_consultant` 等；文档写明测试密码仅本地种子用，不用于生产）

- [x] **Step 1: 写失败测试** `tests/test_workbench_skeleton.py`（`/cases/` 未登录 302 到 `/login/`；登录后 `/cases/` 200 且只列可见案件、`data-step` 出现 6 次键；`/cases/<id>/` 200 且含 6 步 `data-step` + `hx-get` + `aria-current`；HTMX 片段 200 且返回局部模板（不含 `<html`）；不存在的案件 404；他组/他人案件详情 403、列表不出现；`/rubric/` 200 空态与有数据态；`/cases/<id>/first-call/` 200 含「后续 phase 实现」占位；`/` 空库 200；`base.html` 含 `unfold/js/htmx/htmx.js`、`unfold/js/alpine/alpine.js` 与至少 1 处 `x-data`）。`tests/test_admin.py`：`INSTALLED_APPS[0]=="unfold"`、`/admin/login/` 200 且含 `unfold` 静态、`get_template("admin/login.html").origin` 含 `unfold`；staff 登录 `/admin/` 200 且含注册模型名；非 staff 被拒；`AuditLog` admin 只读（`has_add_permission/has_change_permission/has_delete_permission` 为 False）。
- [x] **Step 2: 跑红**：`cd django && uv run pytest -q tests/test_workbench_skeleton.py tests/test_admin.py`。
- [x] **Step 3: 实现**
  - `tokens.css`（三层 token：`--palette-*`、`--color-*`、`--space-*`、`--text-*`、`--radius-*`、`--duration-*`、`--ease-*`、state ramp `--color-surface-hover/-active`、`--color-border-focus` 等，`@media (prefers-reduced-motion: reduce)` 回退）；`workbench.css`（全用 `var(--…)`；macrostructure workbench：左侧 rail + 主区，390 折叠为顶部条；signature 6 步进度轨；无固定 px 宽度；`:focus-visible` 可见 outline；触控目标 `min-block-size: 44px`）。
  - `views.py`（全部 `LoginRequiredMixin`；列表/详情用 `for_user`；无权对象 raise `PermissionDenied` 前 `log_event`；`HX-Request` 片段返回 partial）、`urls.py`、模板与 `base.html`。
  - `admin.py`：各域注册（`unfold.admin.ModelAdmin`；`UserAdmin(auth_admin.UserAdmin, ModelAdmin)`；`AuditLogAdmin` `has_add/change/delete_permission=False`、`list_display`、只读字段）。
  - `seed_demo.py`。
- [x] **Step 4: 跑绿**：`cd django && uv run python manage.py migrate --noinput && uv run pytest -q tests/test_workbench_skeleton.py tests/test_admin.py`。
- [x] **Step 5: 提交**：`git add django && git commit -m "feat(django): workbench HTMX skeleton pages, design tokens and Unfold admin"`。

---

### Task 5: verify-toolchain（种子/金路径脚本 + UI 快照与三把审计器 + 评审报告）

**Files:**
- Create: `django/hrp/workbench/management/commands/render_ui_snapshots.py`（test client 渲染登录页与登录后页面快照；把 `/static/` 改写成 `http://127.0.0.1:<port>/static/`；写 `--out` 目录）
- Create: `scripts/verify_django_skeleton_flow.sh`（隔离临时 SQLite + migrate + seed_demo + runserver 随机端口 + curl 金路径：未登录 302、登录页 200、登录后 `/`、`/cases/`、`/cases/<id>/`、`/cases/<id>/first-call/`、`/rubric/`、`/admin/login/`；断言 6 步键/骨架/无 500）
- Create: `scripts/verify_django_ui_audit.sh`（子命令 `source|design|mobile|review|all`：生成快照 → 启本地静态（`collectstatic` 到临时目录 + `python3 -m http.server`；若快照静态加载失败则回退起 live `runserver`）→ 调 ui-design 三把审计器 → 落报告到 `docs/reviews/2026-12-26-django-rebuild-ui-source.md`、`docs/reviews/2026-12-26-django-rebuild-ui/`、`docs/reviews/2026-12-26-django-rebuild-mobile/`；`UI_DESIGN_DIR`/`UI_CHECK_SCRIPT`/`NODE_PATH` 可用环境变量覆盖；`review` 校验评审报告含必需章节（截图路径/六轴评分/首屏落点/accent 统计/是否通用/遗留清单）且引用截图文件存在，缺失即非零退出——该校验同时作为 AC-9 否定对照）
- Create: `docs/reviews/2026-12-26-django-rebuild-ui-review.md`（评审结论：截图路径、六轴评分、首屏落点、accent 数量、是否通用、遗留问题）

**Interfaces:**
- Consumes: Django 工程与页面骨架（Task 1–4）；`ui-design` scripts（`ui-source-audit.mjs`、`design-audit.mjs`、`mobile-audit.mjs`）；全局 Playwright（`NODE_PATH=/Users/mac/.local/lib/node_modules`）。
- Produces: 可复跑的验收脚本（AC-6/7/8/9 与 OC-1 辅助）；`render_ui_snapshots` 管理命令。

- [x] **Step 1: 写脚本**（先写 `render_ui_snapshots` 与其单元测试，再写 shell；脚本不打印凭据、不修改开发库）。
- [x] **Step 2: 运行并修复审计发现**：`bash scripts/verify_django_ui_audit.sh all`（跑三把审计器；按报告修复工作台模板/CSS 后重跑，直到无未处理 Blocker/High；把发现与修复记入评审报告）。同时 `bash scripts/verify_django_skeleton_flow.sh` 跑通。
- [x] **Step 3: 写视觉评审**：打开 6 视口截图查看（必要时用图像工具看 PNG），按 Gate 3 填写 `docs/reviews/2026-12-26-django-rebuild-ui-review.md`。
- [x] **Step 4: 跑绿/证据留档**：记录命令与关键输出（`docs/reviews/` 报告与截图文件入库）。
- [x] **Step 5: 提交**：`git add django scripts docs/reviews && git commit -m "test(django): skeleton gold-path script, UI snapshots, three audits and visual review"`。

---

### Task 6: 分层测试 + 独立走查 + 阶段门 + 收尾

**Files:**
- Modify: `docs/plans/2026-12-26-django-rebuild.md`（勾选、偏差记录）、`docs/README.md`（地图）、`docs/decisions.md`（决策）
- Create: `docs/reviews/2026-12-26-django-rebuild-final.md`（终审：分层结论、破坏验证、未验证清单）

**Interfaces:**
- Consumes: Task 1–5 全部产物。
- Produces: vc-test 证据（`record_evidence`）、`complete_task`、`submit_stage_gate(projectId=103, stage="toolchain")` pass、`record_review` 教训。

- [x] **Step 1: 分层验证**：L1 模块契约（AC-1/2/3/4）；L2 联调（AC-5 + 金路径脚本 AC-…）；L3 场景 E2E/首次使用（OC-1 辅助脚本）；L3.5 独立走查（fresh verifier，docs_only，隔离临时目录 + SQLite，记录步骤/耗时/摩擦/输出）；破坏验证（改坏 1 处测试断言/代码，确认测试变红后恢复）。
- [x] **Step 2: 独立走查**：派 fresh `verifier` 子代理只读交付文档（`django/README.md` + 运行说明），按 OC-1 步骤执行并返回 walkthrough（actor/environment/steps/elapsedMinutes/friction/output/contextIsolation/dataUsed）。
- [x] **Step 3: 记录证据/任务/阶段门**：`record_evidence`（AC-1..AC-9 + OC-1，UI oracle 带 artifact）；`complete_task`；`submit_stage_gate` → `toolchain` pass；`npm run release:check -- --project 103`。
- [x] **Step 4: 收尾**：`record_review`（目标/实际/差距 + ≥1 条教训）、处理 `nextActions`/`curation`/`stageClaimCheck`；更新 `docs/README.md`、`docs/decisions.md`；跑 `docs-check.sh --finish`；轮子库 `lib-update --status 已落地 --bump-reuse` 与方案归档。

---

## 自审记录（写计划时自查）

- **Spec 覆盖**：OC-1→Task 4/6；AC-1→Task 1/6；AC-2→Task 3；AC-3→Task 2；AC-4→Task 4；AC-5→Task 4；AC-6/7/8/9→Task 5；验收脚本与报告→Task 5/6。无缺口。
- **步骤扫描**：所有任务都有「写测试→跑红→实现→跑绿→提交」；生成/配置步骤并入对应任务（避免独立文档/脚手架任务）。
- **类型一致**：`for_user` / `assert_can_access` / `bulk_update_for_user` / `bulk_delete_for_user` / `log_event` / `STEPS` / URL 名与设计 §3 一致；`Case` 首建在 Task 2、补全在 Task 3（已在 Task 2 说明）。
- **Review Focus 对应测试**：越权读/写→Task 2 test_data_scope；审计只追加→Task 2 test_audit；未登录/non-staff→Task 4 test_workbench_skeleton/test_admin；空态/404→Task 4；UI 跨视口→Task 5 design/mobile audit。
- **比例**：计划聚焦决策与接口，未粘贴大段实现代码；实现细节留给执行者按测试与契约完成。
