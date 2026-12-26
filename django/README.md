# HRP 工作台（Django 新工程）

HRP 猎头 AI 辅导工作台的方案 A1 新工程骨架：Django 5.2 LTS + cookiecutter-django + Unfold 后台 + Django 模板 / HTMX / Alpine 顾问工作台页面骨架。本阶段只到「工具链就绪」（全蓝图模型 + 页面骨架），业务闭环留后续 phase。

## 快速开始（本地冷启动）

要求：Python 3.14、[uv](https://docs.astral.sh/uv/)、无需 PostgreSQL（本地默认 SQLite）。

```bash
cd django
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo
uv run python manage.py runserver 8000
```

浏览器打开 <http://127.0.0.1:8000/>，未登录会跳转到 `/login/`。

### 演示账号（仅本地种子用）

`seed_demo` 幂等创建 2 个团队 / 3 个用户 / 2 个案件 / 1 个评分表版本：

| 用户名 | 数据范围 | 说明 |
|---|---|---|
| `demo_consultant` | 仅本人（scope=1） | 只见自己负责的案件 |
| `demo_lead` | 本小组及以下（scope=2） | 见本组及子组案件 |
| `demo_admin` | 全部（scope=3，staff + superuser） | 可进入 `/admin/` 管理后台 |

默认密码：`demo-pass-12345`（可用环境变量 `HRP_DEMO_PASSWORD` 覆盖）。**该密码仅用于本地演示种子，不得用于任何生产/共享环境。**

## 页面与路由

| 路径 | 说明 |
|---|---|
| `/login/`、`/logout/` | 登录 / 登出（Django auth） |
| `/` | 工作台首页（可见案件数、评分表版本数） |
| `/cases/` | 按 `data_scope` 过滤的案件列表 |
| `/cases/<id>/` | 案件详情：6 步进度轨（`data-step` ×6、当前步 `aria-current="step"`）+ HTMX 步骤面板 |
| `/htmx/cases/<id>/step/<step>/` | HTMX 局部片段（步骤面板） |
| `/cases/<id>/first-call/` | 首轮沟通骨架（占位，后续 phase 实现） |
| `/rubric/` | 评分表版本列表 |
| `/admin/` | Unfold 管理后台（仅 staff；审计日志只读） |
| `/accounts/` | django-allauth 路由（保留，与 `/login/` 不冲突） |

## 测试与检查

```bash
cd django
uv run pytest -q
uv run ruff check --no-fix .
DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check
DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py makemigrations --check --dry-run
```

验收脚本（在仓库根目录执行）：

```bash
bash scripts/verify_django_skeleton_flow.sh      # 隔离 SQLite + 种子 + 金路径 curl 检查
bash scripts/verify_django_ui_audit.sh all       # 三把 UI 审计 + 快照
```

## 配置说明

- `config/settings/local.py`：本地默认 SQLite（`django/db.sqlite3`），设置 `DATABASE_URL` 可切到其他库。
- `config/settings/test.py`：未设 `DATABASE_URL` 时默认内存 SQLite，测试不依赖外部 PostgreSQL。
- `config/settings/production.py`：PostgreSQL + Redis，必须提供 `DJANGO_SECRET_KEY` 与 `DATABASE_URL`（或 `POSTGRES_DB` 等），缺失即启动报错。
- 敏感配置不提交；不提供 Dockerfile / Celery / 前端构建链（本轮非目标）。

## 设计 tokens 与 UI 契约

见 `django/DESIGN.md`（enterprise-dense、6 步进度轨 signature、tokens 唯一来源 `hrp/static/workbench/css/tokens.css`）。
