# 2026-12-31 审计全量整改记录

> 对应仓库内审计报告 [2026-12-29-vc-audit-hrp.md](2026-12-29-vc-audit-hrp.md) 的 F1–F14，以及 2026-12-31 外部复核（外部报告原文不纳入本公开仓库）。
> 本记录只写本项目整改事实、验证命令/结果与未验证边界；相关决策见 [../decisions.md](../decisions.md) D36–D42。

## 1. 结论摘要

- 整改按 ① 包装层 / ② 安全代码 / ③ 资源与并发 / ④ 边界与跨库 / ⑤ 文档与隐私 / ⑥ 配置与部署 六组完成。
- F1–F14 状态：**已修 10 项**（F1、F2、F4、F5、F6、F8、F9、F10、F13、F14）、**部分 3 项**（F3、F7、F12）、**保留 1 项**（F11）。其中 F1、F2 已在本轮之前的提交中修复（当前基线 `2820f72` 已包含），本轮复核确认并记入本记录，未再改动代码。
- 验证基线：Django 全量 **494 passed**（审计时 410 passed，新增 84 条回归/负例测试）；`ruff`、`mypy`、`manage.py check`、`makemigrations --check`、5 个隔离验收脚本全绿。
- 破坏性/需知变更：旧 FastAPI 栈移出 `main`（冻结 tag/分支保留）；`docs/reviews` 609 张 png 删除（保留 md/json）；根 `LICENSE` 改专有许可；旧栈遗留密钥轮换提醒（见 §6）。

## 2. 逐项状态（F1–F14）

| 编号 | 级别 | 状态 | 落点与要点 | 验证 |
|---|---|---|---|---|
| F1 | High | 已修（`2820f72` 已含，本轮复核） | `django/config/settings/base.py` 自助注册默认关闭：`ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", False)`；allauth 适配器与注册入口按默认拒绝 | `django/tests/test_accounts_registration.py`（默认 False、适配器拒绝、注册端点拒绝、显式开启才允许） |
| F2 | High | 已修（`2820f72` 已含，本轮复核） | `django/hrp/outreach/sender.py` STARTTLS 显式传 `ssl.create_default_context()`（校验证书与主机名） | `django/tests/test_outreach_sender.py` 断言 `CERT_REQUIRED` 与 `check_hostname is True` |
| F3 | High | 部分 | 已上：长任务并发闸（全局 2 / 单用户 1、槽位 TTL 300s（第二轮起默认 360s，见 [2026-12-31-remediation-round2.md](2026-12-31-remediation-round2.md)）、Redis Lua 原子释放、缓存故障 fail-open），覆盖 firstcall 节点生成、社交检索、线索比对、链接导入抓取、触达序列生成、触达邮件发送、自动查找联系方式共 7 个调用点；登录限速（账号 5 次 / IP 20 次 / 300s，429 + `Retry-After`，fail-open）；触达目标行锁与自动查找采纳/忽略原子复核；gunicorn timeout 默认 330s。**未做**：后台任务/队列化、请求总时长预算、缩短 Maigret 默认超时（60s）与站点数（500） | `django/tests/test_long_task_concurrency.py`、`django/tests/test_login_throttle.py`、`tests/test_outreach_services.py`、`tests/test_outreach_lookup_services.py`；生产 gunicorn 冒烟见 §4.1 |
| F4 | Low | 已修 | 5 个来源模块接入 `logging`；未受控异常对外只返回固定安全文案（原始信息只记日志，traceback 仅 debug 级）；受控 `OutreachError`/`SearchError.message` 保留 | `django/tests/test_outreach_lookup_services.py::test_run_lookup_handles_unexpected_source_exception`、`test_outreach_lookup_public_web.py::test_search_and_fetch_unexpected_errors_are_sanitized`、`test_outreach_lookup_providers.py`、`test_leads_adapters.py`（脱敏断言）；`test_firstcall_chain_llm.py`（错误响应体不泄露断言） |
| F5 | Medium | 已修 | `django/hrp/leads/link_import.py` 实现 DNS pinning：单次解析并校验全部 IP 后，固定连接到已校验公网 IP（保留 Host/SNI 与证书校验）；显式 `ProxyHandler({})` 禁用环境代理；重定向逐跳校验并拒绝跳私网 | `django/tests/test_leads_url_import.py` 新增 `test_validate_public_url_rejects_mixed_private_dns_result`、`test_pinned_connection_uses_validated_ip_and_original_host`、`test_open_url_rejects_redirect_to_internal_address`；未做在线利用复现 |
| F6 | Medium | 已修 | 新增 `django/hrp/integrations/http.py::read_limited`（默认 5MB 上限、分块循环读上限+1、超限抛 `ResponseTooLargeError`），接入 LLM、搜索、第三方联系方式适配器 | `django/tests/test_integrations_http.py`：分块读取、恰好等于上限、超限拒绝三组 `read_limited` 用例，以及 5 类适配器（LLM / HTTP 搜索 / 博查 / HTTP 联系方式 / PDL）超限响应参数化测试 |
| F7 | Medium | 部分 | 已补：`django/.env.example` 默认 Fake 可复制、`django/.env.production.example` 生产模板（空占位）、邮件后端可切换（默认 Django SMTP，仅显式选 `anymail.backends.mailgun.EmailBackend` 才要求 `MAILGUN_*`）、HSTS 默认一年可配、`django/gunicorn.conf.py`、根 `Dockerfile`/`.dockerignore`、`django/staticfiles/.gitkeep`、部署文档。**未实测**：真实反向代理 HTTPS/完整生产编排（本机已完成 Docker 镜像构建与容器冒烟，隔离容器连接真实 PostgreSQL 17 + Redis，并验证 `docker stop` 优雅退出） | `check --deploy`（仅冒烟测试密钥 W009）、`collectstatic` 169 文件、production 设置 + gunicorn 冒烟、Docker 构建与真实 PostgreSQL 17/Redis 容器冒烟（见 §4.1） |
| F8 | Low | 已修 | `django/config/settings/local.py` 先加载本地 `.env`（支持 `HRP_DISABLE_LOCAL_ENV=1` 跳过与 `HRP_LOCAL_ENV_FILE` 指定替代文件），`overwrite=False`，之后才导入 `base`；`production` 不经 local 加载 | `django/tests/test_settings_local.py`（subprocess 验证 `.env` 的 `DATABASE_URL` 与注册开关生效、禁用开关生效） |
| F9 | Medium | 已修 | 电话校验统一为 `django/hrp/outreach/constants.py::is_valid_phone_number`（仅数字/空格/+/-/括号，7–20 位数字、最长 32 字符），手工记录、自动查找采纳与网页抽取三处复用同一函数 | `django/tests/test_outreach_services.py::test_record_phone_obtained_rejects_invalid_numbers`（`---`、`+()`、`123`、`123456`、超长数字、非法字符）；采纳/抽取入口复用同一函数 |
| F10 | Medium | 已修 | 社交检索失败按类型返回 400/503/504/502/429（输入/不可用/超时/上游或格式/并发），HTMX 失败片段带 `X-HTMX-Error-Fragment: 1`；整页与 HTMX 均按错误状态码返回 | `django/tests/test_firstcall_social_search.py`：服务层断言 502/503/504，视图层断言 400/503/429 与 `X-HTMX-Error-Fragment` |
| F11 | Medium | 保留 | 未做跨 app 边界重构（`workbench/views.py` 拆分、共享抓取/校验模块下沉、私有 helper 跨模块 import 清理）。理由：改动面大、回归风险高，超出本轮审计修复边界；建议另立重构任务，先定义共享接口与包边界检查再迁移 | — |
| F12 | Medium | 部分 | 已补：`.github/workflows/ci.yml`（SQLite lint/test、PostgreSQL 17 test、`.env.example` 复制冒烟）、mypy 清零（162 个源文件 0 错误）并纳入 CI 与 `make typecheck`、应用代码 logging 接入、`staticfiles/.gitkeep` 消除 pytest 目录警告。**未做**：模板覆盖率仍为 0%，未加覆盖率元检查；`check --deploy` 未纳入 CI | 本地 `ruff`/`mypy`/`pytest`；CI 实际运行见 §5 未验证边界 |
| F13 | High | 已修 | 根 `README.md`、`django/README.md`、`docs/README.md`、`Makefile`、`scripts/` 对齐 Django 栈；旧 FastAPI 栈移出 `main`（冻结 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`）；新增 `LICENSE`；`docs/reviews` 截图瘦身 + `docs/screenshots/` 3 张展示图；历史文档标注历史状态（`docs/security/upstream-tracking.md`、`eval/README.md` 等） | `git grep` 入口文档核对；`make verify` 5 脚本 PASS；本记录 §4 |
| F14 | Low | 已修 | `lookup_summary(run)` 在 `django/hrp/outreach/lookup_services.py` 落地并供 `workbench/outreach_views.py` 详情上下文使用（`run_id`/`sources`/`source_labels`/`errors`/`error_count`/`candidate_count`） | `django/tests/test_outreach_lookup_services.py` |

## 3. 本轮追加修复（原 F1–F14 之外）

- 模板/服务层链接 scheme 统一：新增 `django/hrp/integrations/urls.py`（`is_http_url`/`validate_http_url`）与 `templatetags/url_tags.py`，模板动态 `href` 仅输出 http/https；导入与服务层同步校验，避免 `javascript:` 链接。
- CSP：新增 `django/hrp/integrations/csp.py` 中间件并加入 `MIDDLEWARE`；`script-src 'self' 'unsafe-eval'`（不含 script `unsafe-inline`，保留 `unsafe-eval` 供 Alpine；`style-src` 保留 `unsafe-inline`）；模板内联脚本外置为 `theme-init.js`/`workbench.js`。
- `X-Request-ID` 安全：`django/hrp/audit/services.py` 与 `audit/signals.py` 对请求头值截断至 64 字符，防止超长头放大审计字段。
- Maigret 子进程环境变量白名单：`django/hrp/firstcall/social_search.py` 只传递白名单变量（保留 PATH/HOME/TMPDIR/LANG/代理/CA 等），不继承应用密钥。
- `seed_demo` 守卫：`DEBUG=False` 且未传 `--force` 时抛 `CommandError`；6 个 verify 脚本与测试显式传 `--force`；local 开发脚本 `DEBUG=True` 不受影响。
- mock 网关（`scripts/mock_llm_gateway.py`、`mock_asr_gateway.py`）默认只绑 `127.0.0.1`；`scripts/verify_django_ui_audit.sh` 去除硬编码本机路径，`UI_DESIGN_DIR` 为空时清晰报错。
- Dockerfile 运行期修正：设置 `UV_NO_SYNC=1` 并在 CMD 使用 `uv run --no-sync`，避免容器启动时重新同步虚拟环境、下载 dev 依赖（ruff/mypy/sphinx 等）；`exec uv run --no-sync gunicorn ...` 把 `sh` 替换为 `uv run`（PID 1 为 `uv run`，gunicorn master 为其子进程）；实测 `docker stop -t 35`（`gunicorn graceful_timeout=30` 大于 Docker 默认 10s 停止超时，故显式给足超时）耗时不足 1 秒（整秒计时为 0）以 ExitCode=0 退出，日志含 `Handling signal: term` / `Worker exiting` / `Shutting down: Master`（`uv run` 会转发 SIGTERM）。
- 登录限速接线：新增 `django/hrp/accounts/login_throttle.py`（账号 5 次 / IP 20 次 / 300s，429 + `Retry-After`，缓存故障 fail-open），通过 signals（账号维度）与中间件（IP 维度）生效。
- 隐私清理与旧密钥提醒：见 §6。

## 4. 验证命令与结果

```bash
# 1) 全量 pytest（隔离本地 .env，使用 test settings）
cd django && HRP_DISABLE_LOCAL_ENV=1 uv run pytest -q
# → 494 passed（无 staticfiles 目录警告）

# 2) 静态检查
cd django && uv run ruff check --no-fix . && uv run ruff format --check . && uv run mypy hrp config
# → All checks passed! / 166 files already formatted / Success: no issues found in 162 source files

# 3) Django 系统检查与迁移漂移
cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check
cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py makemigrations --check --dry-run
# → System check identified no issues (0 silenced) / No changes detected

# 4) 5 个隔离金路径验收脚本（仓库根目录）
make verify
# → verify_django_skeleton_flow.sh、verify_firstcall_chain_flow.sh、verify_lead_mining_flow.sh、
#   verify_outreach_flow.sh、verify_outreach_lookup_flow.sh 全部 PASS
```

### 4.1 配置与部署本机冒烟（未读取、未修改真实 `django/.env`）

- **`.env.example` 复制冒烟**：将 `django/.env.example` 复制到临时目录并设 `HRP_LOCAL_ENV_FILE` 指向该副本、`DATABASE_URL` 指向临时 SQLite，依次执行 `manage.py check`（0 issues）→ `migrate` → `seed_demo`（演示数据就绪）；`shell` 断言 `DEBUG=True`、数据库为 SQLite、LLM 为 `FakeLLMClient`、搜索为 `FakeSearchProvider`；第三方联系方式默认 `auto` 未配置时抛出可读提示（按设计不回退 Fake）。
- **生产设置**：`HRP_DISABLE_LOCAL_ENV=1 DJANGO_SETTINGS_MODULE=config.settings.production` + 临时假值环境变量（不设 `MAILGUN_*`）执行 `manage.py check --deploy` → 仅 `security.W009`（冒烟用短测试密钥），无 HSTS/HTTPS 告警；显式设 `DJANGO_EMAIL_BACKEND=anymail.backends.mailgun.EmailBackend` 时因缺 `MAILGUN_API_KEY` 报 `ImproperlyConfigured`（预期）。
- **`collectstatic`**：production 设置下 `collectstatic --noinput` → 169 static files copied，489 post-processed，WhiteNoise manifest 生成成功。
- **Gunicorn**：production 设置 + 临时 SQLite（`DJANGO_SECURE_SSL_REDIRECT=false`）执行 `gunicorn -c gunicorn.conf.py config.wsgi:application` → 启动无错误；`GET /login/` 返回 200 且响应带 CSP 头；静态 CSS 返回 200（41954 bytes）。冒烟后已清理 `django/staticfiles/` 生成物，仅保留 `.gitkeep`。
- **Docker 镜像与容器（真实 PostgreSQL 17 + Redis）**：本机 `docker build -t hrp-smoke:20261231 .` 构建成功（`python:3.14-slim` + uv 0.13.10，`uv sync --frozen --no-dev --no-install-project`）；在专用 Docker 网络启动隔离的 `postgres:17-alpine`（`PostgreSQL 17.12`）与 `redis:7-alpine`，应用容器随机映射 `127.0.0.1::8000`（不占用本机 8000，不触碰本机已有 Postgres/Redis 容器）并注入假环境变量：CMD 自动执行 `collectstatic`（169 static files copied，489 post-processed）并由 gunicorn 监听（2 workers，PID 1 为 `uv run --no-sync gunicorn …`，gunicorn master 为其子进程），日志无运行期依赖下载、无错误；镜像 `/app` 下无 `.env` 文件；容器内 `manage.py check` 0 issues、`migrate --noinput`（含仅 PostgreSQL 执行的迁移）成功、`seed_demo --force` 成功，`ENGINE=django.db.backends.postgresql`、`SELECT version()` 为 PostgreSQL 17.12、`DEBUG=False` 且默认 `FakeLLMClient`/`FakeSearchProvider`（注：该默认行为已在第二轮整改改为生产 fail-closed，容器冒烟需显式 `HRP_ALLOW_FAKE=1`，见 [2026-12-31-remediation-round2.md](2026-12-31-remediation-round2.md)）；Redis 正向断言：容器内 `cache.set/get` 往返成功，并在 `redis-cli -n 1 KEYS` 查到 `:1:hrp_smoke_key`，失败登录后查到限速键 `:1:hrp:login:fail:pair:*` 与 `:1:hrp:login:fail:ip:*`；HTTP 冒烟：不带 `X-Forwarded-Proto` 的 `/login/` 返回 301 跳转 HTTPS，带头时 `/login/` 返回 200（含 CSP 与 `Strict-Transport-Security` 头）、带 CSRF 的真实登录 POST 返回 302 到 `/` 且 `django_session` 表新增 1 行、携会话 `GET /` 返回 200（页面含 `demo_consultant`/工作台/退出登录）、`/admin/login/` 返回 200、静态 CSS 返回 200（41954 bytes）；`docker stop -t 35 hrp-smoke`（`graceful_timeout=30` 大于默认 10s 停止超时，故给足超时）返回 0、耗时不足 1 秒（整秒计时为 0）、容器 `ExitCode=0`、`OOMKilled=false`，gunicorn 日志输出 `Handling signal: term` / `Worker exiting` / `Shutting down: Master`。冒烟后已删除本次容器、网络与镜像。

## 5. 未验证边界

- **GitHub Actions**：本地无法实际运行 GitHub runner；`.github/workflows/ci.yml`（SQLite lint/test、PostgreSQL 17、`.env.example` 冒烟）实际执行结果需推送后在 GitHub 确认。
- **真实生产栈**：未做完整生产编排（反向代理 HTTPS、进程编排/平台 secret 注入）；数据库与缓存已用隔离 Docker 容器 PostgreSQL 17 + Redis 连通验证；`check --deploy` 仅本机冒烟、未纳入 CI。
- **Docker**：根 `Dockerfile` 与 `.dockerignore` 已在本机完成镜像构建与容器启动冒烟，连接真实 PostgreSQL 17 与 Redis 并验证 `docker stop` 优雅退出；反向代理 HTTPS（仅以 `X-Forwarded-Proto` 模拟）与完整生产编排未演练。
- **真实浏览器 CSP 交互**：未在真实浏览器手工点测 HTMX/Alpine/Unfold admin 在 CSP 下的交互；仅验证 CSP 响应头、静态资源 200 与 pytest 模板/契约测试。
- **真实 Maigret**：验收脚本使用假 maigret；子进程环境变量白名单仅由单测覆盖，未跑真实 Maigret。
- **真实外部服务**：未调用真实 LLM 网关、博查搜索、People Data Labs 或付费联系方式服务（全部 Fake/本地）。

## 6. 隐私、体积与破坏性变更

- **旧栈移出 `main`**：`backend/`、`frontend/`、`docker/` 已删除（暂存区删除），冻结副本保留在 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`；不改写 git 历史。
- **旧栈遗留密钥**：旧 `frontend/web/.env` 中曾跟踪的 `VITE_LOCK_ENCRYPT_KEY` 已随 `frontend/` 从 `main` 移除，但历史提交仍可检索；若该值曾用于任何真实环境，请视为已暴露并轮换。`django/.env` 未纳入版本控制、未读取未修改。
- **公开仓库隐私清理**：本人姓名统一改为「业务顾问」；本机绝对路径改为相对路径或通用占位；本地私有资料路径改为「本地资料，未随仓库分发」说明；`.gitignore` 保留本地私有资料目录忽略规则。
- **仓库瘦身**：`docs/reviews` 下 609 张 png 删除，保留 md/json（目录约 1.5MB）；3 张代表图放 `docs/screenshots/` 供 README 展示。
- **许可证**：根新增 `LICENSE`（专有许可，All rights reserved，版权人 2026）。
- 对应决策见 [../decisions.md](../decisions.md)：D1 标记 `被取代 → D36`，新增 D36–D42。

## 7. 保留项与后续建议

- **F11（保留）**：跨 app 边界重构未做；后续建议先定义共享接口（公网抓取/Provider/电话邮箱校验下沉）与包边界检查，再拆 `workbench` 视图。
- **F3（部分）**：同步请求线程内执行长任务尚未队列化；当前由并发闸、单用户并发 1、槽位 TTL 300s（第二轮起默认 360s，见 [2026-12-31-remediation-round2.md](2026-12-31-remediation-round2.md)）与 gunicorn timeout 330s 约束，后续可引入后台任务队列并设任务总预算。
- **F12（部分）**：模板覆盖率仍为 0%，后续可为 coverage 增加「已渲染模板覆盖率 > 0」元检查，或明确将模板从统计中排除并在文档声明；`check --deploy` 可加入 CI 的独立 job。
