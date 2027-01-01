# HRP 工作台（Django 工程）

HRP 猎头 AI 辅导工作台的现行工程：Django 5.2 LTS + cookiecutter-django 项目结构 + Unfold 管理后台 + Django 模板 / HTMX / Alpine 顾问工作台。当前版本 `v0.2.0`（tag `v0.2.0-django-rebuild`）；旧 FastAPI + Vue 栈已从 `main` 移除，冻结在 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`。

- **已交付、可在工作台使用**：职位线索挖掘（`/leads/`）、案件首轮深度沟通 5 节点链路（`/cases/<id>/first-call/`）、多轮个性化触达（`/outreach/`）、自动查找联系方式（触达目标详情页）；底座含账号 / 团队 / 行级 `data_scope` / 只追加审计 / Unfold 后台。
- **模型与页面骨架已就绪（业务闭环待深化）**：`rubric`、`diagnosis`、`callprep`、`recording`、`verdict`、`feedback` 领域模型与后台已落库；`/rubric/` 目前只有评分表版本列表；案件 6 步面试骨架（建档 → 诊断 → 提纲 → 沟通 → 判定 → 反馈）为骨架态。

## 快速开始（本地冷启动）

要求：Python 3.14、[uv](https://docs.astral.sh/uv/)、无需 PostgreSQL（本地默认 SQLite）。不建 `.env` 也能直接跑（默认 FakeLLM + 本地搜索夹具）；也可以 `cp .env.example .env`，模板默认就是 Fake 本地模式、密钥全为空占位符。

```bash
cd django
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo
uv run python manage.py runserver 8000
```

浏览器打开 <http://127.0.0.1:8000/>，未登录会跳转到 `/login/`。也可以用仓库根的 Makefile：`make setup` / `make dev` / `make test` / `make verify`。

### 演示账号（仅本地种子用）

`seed_demo` 幂等创建 2 个团队 / 3 个用户 / 2 个案件 / 1 个评分表版本 / 2 个职位线索 / 1 个触达目标：

| 用户名 | 数据范围 | 说明 |
|---|---|---|
| `demo_consultant` | 仅本人（scope=1） | 只见自己负责的案件 |
| `demo_lead` | 本小组及以下（scope=2） | 见本组及子组案件 |
| `demo_admin` | 全部（scope=3，staff + superuser） | 可进入 `/admin/` 管理后台 |

默认密码：`demo-pass-12345`（可用环境变量 `HRP_DEMO_PASSWORD` 覆盖）。**该密码仅用于本地演示种子，不得用于任何生产/共享环境。**

## 页面与路由

完整路由定义见 [`hrp/workbench/urls.py`](hrp/workbench/urls.py)（40 条）；带动作的路径为 POST（表单 / HTMX，带 CSRF）。

| 路径 | 说明 |
|---|---|
| `/login/`、`/logout/` | 登录 / 登出（Django auth） |
| `/` | 工作台首页（可见案件数、评分表版本数等统计） |
| `/cases/`、`/cases/<id>/` | 按 `data_scope` 过滤的案件列表 / 案件详情（首轮链路入口 + 6 步进度轨） |
| `/cases/<id>/first-call/` | 首轮深度沟通 5 节点链路主页面 |
| `/cases/<id>/first-call/nodes/<node>/generate/` | 生成某个节点（① 简历分析 → ② 网搜事实 → ③ 动力/阻力分析 → ④ 沟通要点 → ⑤ 结构化话术） |
| `/cases/<id>/first-call/materials/add/`、`materials/<id>/delete/` | 添加 / 删除内线材料 |
| `/cases/<id>/first-call/social-search/` | 社交平台公开主页线索检索（Maigret，只作候选） |
| `/cases/<id>/first-call/talking-points/judgments/` | 话术要点逐点判定（命中 / 排除 / 待确认） |
| `/cases/<id>/interview/` | 面试辅导（6 步骨架） |
| `/htmx/cases/<id>/step/<step>/` | 6 步进度轨 HTMX 局部片段（骨架态） |
| `/rubric/` | 评分表版本列表（只读） |
| `/leads/`、`/leads/import/`、`/leads/<id>/` | 职位线索列表 / 导入 / 详情 |
| `/leads/<id>/match/` | 触发 AI 全网比对还原候选雇主 |
| `/leads/<id>/candidates/<cid>/confirm/`、`candidates/<cid>/exclude/` | 确认 / 排除候选雇主 |
| `/leads/<id>/confirm-manual/`、`priority/`、`exclude/`、`convert/` | 手工确认雇主、优先级、排除线索、一键转案件 |
| `/outreach/`、`/outreach/new/`、`/outreach/<id>/` | 多轮触达列表 / 新建目标 / 详情 |
| `/outreach/<id>/facts/add/`、`facts/<fid>/delete/`、`generate/` | 新增 / 删除已知事实素材、生成固定 4 轮序列 |
| `/outreach/<id>/touches/<tid>/edit/`、`sequences/<sid>/confirm/`、`touches/<tid>/send/`、`send-email/` | 编辑单轮、确认序列、标记已发 / 系统发邮件 |
| `/outreach/<id>/reply/`、`phone/`、`decline/` | 记录回复、拿到电话（停止剩余轮次）、对象拒绝 |
| `/outreach/<id>/lookup/`、`lookup/candidates/<cid>/adopt/`、`dismiss/` | 自动查找联系方式（A 公开网页 / B 第三方数据 / C 社交检索）与候选采纳 / 忽略 |
| `/admin/` | Unfold 管理后台（仅 staff；审计日志只读） |
| `/accounts/` | django-allauth 路由（保留，与 `/login/` 不冲突） |

## 测试与检查

```bash
cd django
uv run pytest -q                                  # 当前基线 614 passed
uv run ruff check --no-fix .
uv run ruff format --check .
uv run mypy hrp config                            # 类型检查（已纳入 CI）
DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check
DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py makemigrations --check --dry-run
```

隔离金路径验收脚本（在仓库根目录执行，各自起临时 SQLite / 假网关，不碰 `django/db.sqlite3`）：

```bash
bash scripts/verify_django_skeleton_flow.sh      # 骨架主流程（20 checks）
bash scripts/verify_firstcall_chain_flow.sh      # 首轮深度沟通 5 节点链路（19 checks）
bash scripts/verify_lead_mining_flow.sh          # 职位线索挖掘（14 checks）
bash scripts/verify_outreach_flow.sh             # 多轮个性化触达（18 checks）
bash scripts/verify_outreach_lookup_flow.sh      # 自动查找联系方式（14 checks）
bash scripts/verify_django_ui_audit.sh all       # 可选：三把 UI 审计 + 快照（需外部 ui-design 技能脚本，设置 UI_DESIGN_DIR 后才可跑；默认 make verify 不包含它）
```

CI 见仓库根 `.github/workflows/ci.yml`：SQLite 上跑 ruff / mypy / check / makemigrations / pytest；PostgreSQL 17 service 上跑 pytest 与 `migrate_safe` 冒烟（真实 PG 分支）；`.env.example` 复制后的 `check → migrate → seed_demo` 冒烟；生产设置 `check --deploy`、gunicorn 代理白名单（含 CIDR）冒烟；Docker 镜像构建 + 实际启动容器（等待 `healthy`、校验 301/400 状态码、默认 CMD 迁移日志、`HRP_SKIP_MIGRATE` 与自定义 `GUNICORN_BIND`/健康检查）。

## 配置说明

- `config/settings/local.py`：本地默认 SQLite（`django/db.sqlite3`）；若存在 `django/.env` 会**先于 base 导入**自动加载（进程环境变量优先；设 `HRP_DISABLE_LOCAL_ENV=1` 可跳过；`HRP_LOCAL_ENV_FILE` 可指定替代文件），因此 `DATABASE_URL`、`DJANGO_EMAIL_BACKEND`、`DJANGO_ACCOUNT_ALLOW_REGISTRATION` 等写在 `.env` 里也会生效。默认 `DEBUG=True`、LocMem 缓存、console 邮件。
- `config/settings/test.py`：未设 `DATABASE_URL` 时默认内存 SQLite，测试不依赖外部 PostgreSQL。
- `config/settings/production.py`：PostgreSQL + Redis + WhiteNoise 压缩 manifest 静态资源。必填 `DJANGO_SECRET_KEY`、`DATABASE_URL`（或 `POSTGRES_DB` 等 `POSTGRES_*`）、`DJANGO_ADMIN_URL`；`DJANGO_ALLOWED_HOSTS` 可配（默认 `["example.com"]`）；HSTS 默认一年（`DJANGO_SECURE_HSTS_SECONDS` 可调）；邮件默认 Django SMTP（`EMAIL_HOST` / `EMAIL_PORT` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` / `EMAIL_USE_TLS`），选 `DJANGO_EMAIL_BACKEND=anymail.backends.mailgun.EmailBackend` 时才要求 `MAILGUN_API_KEY` / `MAILGUN_DOMAIN`（可选 `MAILGUN_API_URL`）。缺必填项启动即报错。
- 默认关闭公开注册：`ACCOUNT_ALLOW_REGISTRATION` 默认 `False`（需要时设 `DJANGO_ACCOUNT_ALLOW_REGISTRATION=1`）。
- **`.env.example` 默认就是 Fake 本地模式**（不含真实网关地址与真实 key，密钥均为空占位符）；可直接 `cp .env.example .env` 后按注释取消注释切换真实 LLM / 博查 / 第三方 / 发送等。
- 敏感配置不提交（`.env` 已被 `.gitignore` 排除）；生产变量模板见 `django/.env.production.example`。

## 生产部署（模板，已做 PostgreSQL 17/Redis 与临时 Nginx 反代链容器冒烟；真实云主机与完整编排未演练）

仓库提供部署配套：根目录 `Dockerfile` / `.dockerignore`、`django/gunicorn.conf.py`、`django/.env.production.example`。

```bash
# 1) 注入生产环境变量（参照 django/.env.production.example，切勿把真实值提交进仓库）
cd django
# 2) 数据库迁移（每个版本在发布时执行一次；PostgreSQL 下 migrate_safe 会用 advisory lock 串行化多副本）
uv run python manage.py migrate_safe --noinput
# 3) 收集静态资源（WhiteNoise 压缩 manifest 需要；Dockerfile 启动时也会自动执行）
uv run python manage.py collectstatic --noinput
# 4) 启动 WSGI 服务（gunicorn 默认 timeout 330s，长任务槽位 TTL 默认 360s 配套）
uv run gunicorn -c gunicorn.conf.py config.wsgi:application
```

- 反向代理（nginx/Caddy）终止 HTTPS，并把 `X-Forwarded-Proto: https` 传给上游；已启用 `SECURE_PROXY_SSL_HEADER` / SSL 跳转 / Secure Cookie / HSTS。**不要直接公网暴露 8000**：`gunicorn.conf.py` 的 `FORWARDED_ALLOW_IPS` 默认只信任 `127.0.0.1,::1`，请设为反代 IP/CIDR；同时用 `HRP_TRUSTED_PROXY_IPS` 配置应用侧可信代理，默认 `127.0.0.1,::1`。应用侧 `TrustedProxyHeadersMiddleware` 会对不在 `HRP_TRUSTED_PROXY_IPS` 内的直连对端删除 `X-Forwarded-*` 头（防止伪造 `X-Forwarded-Proto` 绕过 SSL 跳转、伪造客户端 IP），并对可信代理用 `X-Forwarded-For` 解析客户端 IP（登录限速与审计共用）。容器端口映射经 Docker 网桥时，对端地址是网桥网关/代理地址，请按实际地址配置这两处白名单。**白名单只列真实反代 IP/CIDR，不要填整个容器网段**（例如 `172.19.0.0/16`），否则网段内任意主机都能伪造 `X-Forwarded-*`；双栈连接时 IPv4-mapped 地址（`::ffff:`）会归一为 IPv4 再匹配。2027-01-01 已用临时 Nginx 容器（80/443 双监听 + 自签证书）演练反代链：Nginx 侧使用 `proxy_set_header Host $http_host;`、`proxy_set_header X-Forwarded-Proto $scheme;`、`proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`（不要透传客户端传入的 `$http_x_forwarded_*`），两处白名单只填 Nginx 地址；伪造 `X-Forwarded-Proto`/`X-Forwarded-For` 经反代与直连上游均被拒（见 `docs/reviews/2027-01-01-remediation-round3.md` §4.3）。
- 生产配置强制 `DEBUG=False`（忽略 `DJANGO_DEBUG`）；外部服务适配器默认 fail-closed：未配置 `HRP_LLM_BASE_URL` / 真实搜索时会返回可读配置错误，不会静默回退 Fake；仅演示环境显式设置 `HRP_ALLOW_FAKE=1` 才允许 Fake LLM / Fake 搜索 / `HRP_CONTACT_PROVIDER=fake`。
- 生产缓存默认走 `REDIS_URL` 的 django-redis：长任务并发闸槽位、登录限速计数与登录失败/成功信号都依赖共享缓存（Redis 故障时并发闸与限速 fail-open 并记录日志）。
- 容器构建：`docker build -t hrp .`（基于 `python:3.14-slim@sha256:6d1ef73b…`（按 digest 固定）+ uv 锁文件安装，非 root 用户运行并带 HTTP 健康检查；CMD 默认先 `migrate_safe --noinput`（PostgreSQL advisory lock 防多副本并发迁移）、再 `collectstatic`、最后 gunicorn）。多副本部署建议设 `HRP_SKIP_MIGRATE=1`（支持 `1/true/yes/on`，忽略首尾空白与大小写）并单独执行一次迁移（可用独立迁移 job），按你的平台补 secret 注入即可。
- 健康检查（`HEALTHCHECK` → `python -m hrp.healthcheck`）：探活地址取自 `GUNICORN_BIND`（支持 `host:port`、`[::]:port` 与 `unix:/path` socket，缺省 `0.0.0.0:8000`），`Host` 头取 `DJANGO_ALLOWED_HOSTS` 的首项（去掉前导点；为 `*` 或未配置时回退 `example.com`）。仅 HTTP 2xx/3xx 判为健康；400（如 `DisallowedHost`）、403、404、5xx 与连接失败均判不健康。**修改 `GUNICORN_BIND` 端口或改为 unix socket 时健康检查会自动跟随**，只需保证 `DJANGO_ALLOWED_HOSTS` 首项是容器可接受的主机名（否则会因 400 不健康）。
- `migrate_safe` 锁策略：PostgreSQL 下用 `pg_try_advisory_lock` 每 0.5s 轮询，默认最多等待 60s（`HRP_MIGRATE_LOCK_TIMEOUT` 秒可覆盖，`0` 表示只尝试一次）；等待期间输出提示，超时抛 `CommandError` 且不执行迁移。解锁为 best-effort（`pg_advisory_unlock` 异常或返回 `false` 仅记 warning），不会覆盖原始迁移异常。

## 设计 tokens 与 UI 契约

见 `django/DESIGN.md`（enterprise-dense、6 步进度轨 signature、各业务页面 Signature、tokens 唯一来源 `hrp/static/workbench/css/tokens.css`）。

## 设计与验收文档

- 首轮深度沟通 5 节点链路：`docs/firstcall-chain/使用与验收.md`、`docs/plans/2026-12-26-firstcall-chain-design.md`
- 职位线索挖掘：`docs/leads/使用与验收.md`、`docs/plans/2026-12-28-lead-mining-design.md`
- 多轮个性化触达：`docs/outreach/使用与验收.md`、`docs/plans/2026-12-28-outreach-design.md`
- 自动查找联系方式：`docs/outreach/自动查找使用与验收.md`、`docs/plans/2026-12-28-outreach-lookup-design.md`
- 代码与安全审计（历史 F1–F14）：`docs/reviews/2026-12-29-vc-audit-hrp.md`
- 2026-12-31 审计整改记录（逐项状态、验证与未验证边界）：`docs/reviews/2026-12-31-remediation.md`、`docs/reviews/2026-12-31-remediation-round2.md`
- 2027-01-01 第三轮审计整改记录：`docs/reviews/2027-01-01-remediation-round3.md`
- 2027-01-01 第四轮审计整改记录：`docs/reviews/2027-01-01-remediation-round4.md`
