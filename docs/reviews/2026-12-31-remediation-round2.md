# 2026-12-31 第二轮审计整改记录

> 针对第二轮外部复核（对象 `echocc00/hr-p@5cd75982`，本轮整改前 HEAD 为 `da9bb76`）的「建议修复顺序 ①–⑤」。外部报告原文不纳入公开仓库；本记录只写本项目整改事实、验证命令/结果与未验证边界。相关决策见 [../decisions.md](../decisions.md) D43–D46。

## 1. 结论摘要

- 按建议顺序 ①–⑤ 全部完成：① 部署加 `migrate`、生产 Fake fail-closed、production 强制 `DEBUG=False`；② 登录限速路径从 `ADMIN_URL` 派生、可信代理 `X-Forwarded-For` 客户端 IP 解析并接入审计 IP；③ gunicorn `forwarded_allow_ips` 默认白名单与文档禁直连 8000；④ 导入条数上限、第三方候选/错误文本截断、槽位 TTL 与 gunicorn timeout 对齐；⑤ 文档小项与历史断链。
- 容器冒烟实测补充发现并修复审计项 ③ 的隐藏缺口：Django `SECURE_PROXY_SSL_HEADER` 会无条件采信 `X-Forwarded-Proto`（gunicorn 的 `forwarded_allow_ips` 只控制其自身 scheme/转发处理，仍会把该头透传给 WSGI），仅改 gunicorn 配置时直连对端带 `X-Forwarded-Proto: https` 仍返回 200。新增 `TrustedProxyHeadersMiddleware`（`MIDDLEWARE` 首位）对不可信直连对端删除 `X-Forwarded-*` 头后，默认白名单下伪造 XFP 返回 301。
- 补充整改（方案 B，见 §7）：手动导入的 `来源` 为非 URL 纯文本平台标签（如 `来源：猎聘`）时置空 `source_url` 并按内容指纹去重；危险 scheme、畸形链接与疑似 URL 仍整批 400。
- 验证基线：Django 全量 **546 passed**（第一轮 494；第二轮 ①–⑤ 完成时 525，补充方案 B 的 21 条测试后 546）；`ruff check` / `ruff format --check` / `mypy` / `manage.py check` / `makemigrations --check` / 5 个隔离金路径脚本全绿。重建 Docker 镜像后用隔离 PostgreSQL 17 + Redis 容器实测：启动自动 `migrate`、默认白名单拒绝伪造 XFP、生产默认 Fake fail-closed 可读报错、可信代理下 HTTPS/CSRF 登录、审计 IP 与 Redis 限速键、`docker stop` 优雅退出。
- 未改动：git 历史（完整 clone 仍约 276MB）、`LICENSE`（专有）、README 嵌入的 1440×6303 长截图（保留完整页面截图）。

## 2. 逐项状态（建议修复顺序 ①–⑤）

| 项 | 状态 | 落点与要点 | 验证 |
|---|---|---|---|
| ① 部署加 `migrate` + 生产禁静默回退 Fake + production 强制 `DEBUG=False` | 已修 | `Dockerfile` CMD 默认先 `migrate --noinput`（`HRP_SKIP_MIGRATE=1` 可跳过，多副本部署单独跑一次迁移）再 `collectstatic --noinput` + `exec gunicorn`；`config/settings/production.py` 强制 `DEBUG = False` 且 `ALLOW_FAKE_PROVIDERS = env.bool("HRP_ALLOW_FAKE", default=False)`；新增 `hrp/integrations/runtime.py::fake_providers_allowed()`（base/local/test 默认 `True`）；未配置真实服务且不允许 Fake 时 `get_llm_client()` 抛 `LLMError`、`get_search_provider()` 抛 `SearchError`（`search_provider_status()` 返回可读状态）、`HRP_CONTACT_PROVIDER=fake` 抛 `LookupSourceError`，错误提示显式 `HRP_ALLOW_FAKE=1`；`django/README.md`、`.env.production.example`、`.env.example` 同步说明 | `tests/test_settings_production.py`（子进程验证 `DJANGO_DEBUG=true` 仍 `DEBUG=False`、默认 `ALLOW_FAKE_PROVIDERS=False`、`HRP_ALLOW_FAKE=1` 放开、`HRP_TRUSTED_PROXY_IPS` 解析）；`tests/test_integrations_runtime.py`（三类适配器 fail-closed、显式允许恢复 Fake、搜索状态可读消息）；容器冒烟见 §4.2 |
| ② 登录限速路径从 `ADMIN_URL` 派生 + 可信代理客户端 IP | 已修 | `login_throttle.login_paths()` 从 `settings.ADMIN_URL` 派生后台登录路径并保留 `/login/`、`/accounts/login/`，中间件改用 `login_paths()`；`base.py` 新增 `TRUSTED_PROXY_IPS`（`HRP_TRUSTED_PROXY_IPS`，默认 `127.0.0.1,::1`，支持单 IP/CIDR）；`login_throttle.client_ip()` 仅当 `REMOTE_ADDR` 在可信代理内才采信 `X-Forwarded-For`，从右向左跳过可信代理取首个非可信 IP，畸形值回退 `REMOTE_ADDR`；`audit/signals.py` 审计 IP 复用 `client_ip()` | `tests/test_login_throttle.py`（`login_paths()` 随 `override_settings(ADMIN_URL="secret-admin/")` 变化、自定义后台路径中间件 429、可信/不可信 XFF、多跳、CIDR、畸形 XFF 回退、按 XFF 分桶、不可信对端伪造 XFF 不能绕过 IP 限速）；`tests/test_audit.py`（审计 IP 取可信 XFF / 忽略不可信 XFF）；容器冒烟见 §4.2 |
| ③ `FORWARDED_ALLOW_IPS` 默认白名单 + 文档禁直连 8000 | 已修（含实测补强） | `gunicorn.conf.py` 的 `forwarded_allow_ips` 默认改为 `127.0.0.1,::1`（可用 `FORWARDED_ALLOW_IPS` 配反代 IP/CIDR）；新增 `hrp/integrations/proxy_headers.py::TrustedProxyHeadersMiddleware` 并置于 `MIDDLEWARE` 首位：直连对端不在 `TRUSTED_PROXY_IPS` 内时删除 `X-Forwarded-{For,Host,Port,Proto}` 头；`django/README.md` 写清反代两处白名单配套（`FORWARDED_ALLOW_IPS` / `HRP_TRUSTED_PROXY_IPS`）、禁直连 8000 与 Docker 网桥对端说明 | `tests/test_trusted_proxy_headers.py`（不可信删除头、可信保留头、`SECURE_PROXY_SSL_HEADER` + `SECURE_SSL_REDIRECT` 下伪造 XFP 仍 301、可信代理 XFP 200、无头 301）；容器冒烟见 §4.2 |
| ④ 导入条数上限 + 第三方候选/错误文本截断 + 槽位 TTL 对齐并暴露 env | 已修 | `leads/importers.py` 新增 `MAX_IMPORT_ITEMS = 200`，在 `_validate_items` 及 paste/csv/json 解析前提前拒绝（整批 400、零落库；HTML 走 `_validate_items`）；`outreach/lookup_providers.py` 新增 `MAX_PROVIDER_CANDIDATES = 100` 并在 `_dedupe` 统一截断；Bocha 业务码与第三方 `kind` 错误文本截断至 80 字符；`leads/link_import.py::validate_link_url` 增加 500 长度上限与控制字符/空白拒绝；`long_tasks.DEFAULT_SLOT_TTL_SECONDS = 360`（大于 gunicorn timeout 330s），`.env.production.example` 暴露 `HRP_LONG_TASK_SLOT_TTL` 并注明 360s | `tests/test_leads_import.py`（paste/csv/json/html 超限拒绝、JSON 200 条边界通过）；`tests/test_leads_views.py`（超限 POST 400 保留表单且零落库）；`tests/test_leads_adapters.py`（Bocha 超长业务码截断）；`tests/test_outreach_lookup_providers.py`（`kind` 截断、候选截断 100）；`tests/test_leads_url_import.py`（超长/空白/控制字符链接拒绝）；`tests/test_long_task_concurrency.py`（默认 TTL 360） |
| ⑤ 文档小项（电话 3–32、setup-local、firstcall 旧文档、README 494@v0.2.0、历史断链） | 已修 | `docs/outreach/使用与验收.md` 电话改为「7–20 位数字，可含空格/+/-/括号，最长 32 字符」；`scripts/setup-local.sh` 对齐 `.env.example` 复制说明并更新测试数；`docs/firstcall/使用与验收.md` 顶部标注历史（旧 FastAPI 栈口径）并指向 `docs/firstcall-chain/使用与验收.md`；README 验收标题改「当前基线」并同步测试数（494→525，补充方案 B 后 546；阶段表新增本轮行）；`docs/fastapiadmin` 7 处断链修复（`brand/...` 相对路径、同目录 `DESIGN-SPEC.md`、tokens 说明改为现行 `tokens.css` 指向） | 相对链接扫描 0 处断链；`grep` 核对电话/测试数/标题；`scripts/setup-local.sh` 与 README 说明一致 |

## 3. 变更文件

- **部署与配置**：`Dockerfile`、`django/config/settings/base.py`、`django/config/settings/production.py`、`django/gunicorn.conf.py`、`django/.env.example`、`django/.env.production.example`、`django/README.md`。
- **运行期与安全**：`django/hrp/integrations/runtime.py`（新）、`django/hrp/integrations/proxy_headers.py`（新）、`django/hrp/integrations/llm.py`、`django/hrp/integrations/long_tasks.py`、`django/hrp/accounts/login_throttle.py`、`django/hrp/audit/signals.py`。
- **导入与外部边界**：`django/hrp/leads/importers.py`、`django/hrp/leads/link_import.py`、`django/hrp/leads/search_providers.py`、`django/hrp/outreach/lookup_providers.py`。
- **测试**：`django/tests/test_settings_production.py`（新）、`test_integrations_runtime.py`（新）、`test_trusted_proxy_headers.py`（新）、`test_login_throttle.py`、`test_audit.py`、`test_leads_import.py`、`test_leads_views.py`、`test_leads_url_import.py`、`test_leads_adapters.py`、`test_outreach_lookup_providers.py`、`test_long_task_concurrency.py`。
- **文档**：`README.md`、`docs/README.md`、`docs/decisions.md`、`docs/reviews/2026-12-31-remediation.md`、`docs/reviews/2026-12-31-remediation-round2.md`（本文件）、`docs/leads/使用与验收.md`、`docs/outreach/使用与验收.md`、`docs/firstcall/使用与验收.md`、`docs/fastapiadmin/DESIGN-SPEC.md`、`docs/fastapiadmin/UI-ENGINEERING-SPEC.md`、`scripts/setup-local.sh`。

## 4. 验证命令与结果

### 4.1 本地检查与隔离金路径

```bash
# 1) 全量 pytest（隔离本地 .env，test settings）
cd django && HRP_DISABLE_LOCAL_ENV=1 uv run pytest -q
# → 546 passed（含 §7 方案 B 的 21 条测试）

# 2) 静态检查与类型
cd django && uv run ruff check --no-fix . && uv run ruff format --check . && uv run mypy hrp config
# → All checks passed! / 171 files already formatted / Success: no issues found in 164 source files

# 3) Django 系统检查与迁移漂移
cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check
cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py makemigrations --check --dry-run
# → System check identified no issues (0 silenced). / No changes detected

# 4) 5 个隔离金路径验收脚本（仓库根目录）
make verify
# → verify_django_skeleton_flow.sh（20 checks）、verify_firstcall_chain_flow.sh（19 checks）、
#   verify_lead_mining_flow.sh（14 checks）、verify_outreach_flow.sh（18 checks）、
#   verify_outreach_lookup_flow.sh（14 checks）全部 PASS，exit 0

# 5) 生产设置 check --deploy（假 env，短测试密钥）
cd django && HRP_DISABLE_LOCAL_ENV=1 DJANGO_SETTINGS_MODULE=config.settings.production \
  DJANGO_SECRET_KEY=<测试密钥> DJANGO_ADMIN_URL=admin/ DJANGO_ALLOWED_HOSTS=example.com \
  DATABASE_URL=postgres://u:p@127.0.0.1:5432/hrp uv run python manage.py check --deploy
# → 仅 security.W009（测试密钥过短），无 HSTS/HTTPS 等告警
```

### 4.2 Docker 镜像与真实 PostgreSQL 17 + Redis 容器冒烟

- **构建**：`docker build -t hrp-smoke:round2 .` 成功（使用 `python:3.14-slim` + uv 0.13.10；`.env` 不打进镜像）。
- **隔离依赖服务**：专用网络 `hrp-smoke-net`（`172.19.0.0/16`），`postgres:17-alpine`（tmpfs、无卷，实测 `PostgreSQL 17.12`）与 `redis:7-alpine`（不持久化）；未触碰本机已有 `hrp-*` 容器与卷。
- **启动自动 migrate**：应用容器默认 CMD 首次启动即在日志中输出 `Apply all migrations` 并逐条 `Applying ... OK`，随后 `169 static files copied to '/app/staticfiles', 489 post-processed.`，约 3–4 秒后 gunicorn 2 workers `Booting worker`；再次启动输出 `No migrations to apply.`。`HRP_SKIP_MIGRATE=1` 分支：不带数据库的临时容器（`DATABASE_URL` 指向不可达地址）约 3 秒启动成功，日志输出 `169 static files copied to '/app/staticfiles', 489 post-processed.` 与 2 个 worker `Booting worker`、无任何 `migrate`/`Operations to perform`/`No migrations to apply` 记录，`docker stop -t 35` 耗时 1 秒、`ExitCode=0`、`OOMKilled=false`。`seed_demo --force` 成功；容器内 `manage.py check` 0 issues；`DB_ENGINE postgresql`、`SELECT version()` 为 PostgreSQL 17.12、`DEBUG False`、`ALLOW_FAKE True`（显式 `HRP_ALLOW_FAKE=1`）、`TRUSTED ['127.0.0.1', '::1']`、`LLM FakeLLMClient`、`SEARCH fake`。
- **生产默认 fail-closed（未设 `HRP_ALLOW_FAKE` 的临时容器）**：`DEBUG False ALLOW_FAKE False`；`search_provider_status()` 返回 `(False, '未配置真实公开搜索服务…请显式设置 HRP_ALLOW_FAKE=1')`；`get_llm_client()` 抛 `LLMError: 未配置真实 LLM 网关（HRP_LLM_BASE_URL）；如仅本地演示请显式设置 HRP_ALLOW_FAKE=1`。
- **默认代理白名单（未设 `FORWARDED_ALLOW_IPS` / `HRP_TRUSTED_PROXY_IPS`）**：宿主机经随机映射端口 `127.0.0.1::8000` 访问，对端为 Docker 网桥网关 `172.19.0.1`（不在默认白名单）：`GET /login/` 不带 XFP 返回 **301**；带 `X-Forwarded-Proto: https` 仍返回 **301**（中间件清除不可信转发头后无法绕过 SSL 跳转）。
- **可信代理配置（`FORWARDED_ALLOW_IPS=172.19.0.0/16`、`HRP_TRUSTED_PROXY_IPS=172.19.0.0/16`）**：`GET /login/` 无 XFP 301、带 XFP 200 且含 CSP 与 HSTS 头；`GET /admin/login/` 200；带 CSRF + `Origin`/`Referer` 的真实 `POST /login/`（`demo_consultant`）返回 302 到 `/` 且下发 `__Secure-sessionid`；携会话 `GET /` 返回 200（页面含 `demo_consultant`/工作台/退出登录）；错误密码登录返回 200；`X-Forwarded-For: 198.51.100.9` 下审计 `login_failed` 与 `login_success` 的 `ip_address` 均为 `198.51.100.9`，`django_session` 1 行；Redis `db1` 存在 `:1:hrp:login:fail:ip:2ba3fdf22d357ae981aa678cb39463c2`（`sha256("198.51.100.9")[:32]`）与 `:1:hrp:login:fail:pair:3c010e7054128d773c5958779a82ce1c`（`sha256("198.51.100.9|demo_lead")[:32]`）且带 TTL；`GET /static/workbench/css/tokens.css` 200（7562 bytes）。
- **优雅停止**：`docker stop -t 35 hrp-smoke` 返回 0、耗时 1 秒（默认白名单容器与可信代理容器均验证），容器 `ExitCode=0`、`OOMKilled=false`，gunicorn 日志输出 `Handling signal: term` / `Worker exiting` / `Shutting down: Master`。
- **清理**：已删除本轮 `hrp-smoke` / `hrp-smoke-pg` / `hrp-smoke-redis` 容器、`hrp-smoke-net` 网络与 `hrp-smoke:round2` 镜像；未读取或修改真实 `django/.env`，冒烟使用临时假密钥与临时口令。

## 5. 未验证边界与未处理项

- **真实反向代理**：未部署真实 nginx/Caddy 终止 TLS；容器冒烟用 `X-Forwarded-Proto` / `X-Forwarded-For` 请求头 + 可信代理白名单模拟反代链路。
- **真实外部服务**：未调用真实 LLM 网关、博查搜索、People Data Labs 或付费联系方式服务；冒烟使用 `HRP_ALLOW_FAKE=1` 或断言可读配置错误。
- **CI**：本轮未改动 `.github/workflows/ci.yml`，亦未在本地运行 GitHub Actions；`check --deploy` 仍未纳入 CI。
- **未列入 ①–⑤ 的其余 L 类提示项（本轮未改）**：crawler 抓取 pin/重定向校验、admin ModelAdmin URL 校验、`edit_touch` / `delete_fact` / `run_lookup` 行锁、SMTP 在行锁/事务内发送、git 历史瘦身（完整 clone 约 276MB）、`LICENSE` 专有许可、README 嵌入长截图（1440×6303 保留）。
- **既有保留项**：第一轮整改记录 §5/§7 中的未验证边界与保留项（F11 架构重构、F3 队列化、模板覆盖率、真实浏览器 CSP 交互、真实 Maigret）状态不变。

## 6. 对应决策

见 [../decisions.md](../decisions.md)：D43（部署启动迁移、生产 Fake fail-closed 与强制关闭 DEBUG）、D44（反向代理信任链、登录限速路径派生与客户端 IP）、D45（导入/外部响应边界与文档同步）、D46（非 URL 来源标签窄置空与去重影响）。

## 7. 补充整改：非 URL 来源标签窄置空（方案 B）

- **规则**：手动导入（paste/csv/json/html）的 `来源` 值在 `_validate_items` 校验：
  - `is_http_url` 通过 → 原样保留；
  - 否则若为纯文本平台/渠道标签（`MAX_SOURCE_LABEL_LENGTH = 50`；不含 ASCII scheme `^[A-Za-z][A-Za-z0-9+.-]*:`，不含 `: / \ ? # @ .` 等 URL 标记，如「猎聘」「BOSS直聘」「内推」「猎聘 内推」「猎聘：某猎头」）→ 置空 `source_url`；
  - 其余（`javascript:`/`data:`/`file:`/`ftp:`/`mailto:`、`http://`/`https:///no-host` 等畸形链接、`www.`/域名/带 `/` 的疑似链接、超长文本）→ 仍整批 400，错误文案提示「平台名请填『发布猎头』或删除来源行」。
- **作用域**：`parse_posts` 仅对 `paste`/`csv`/`json`/`html` 传入 `allow_plain_source_label=True`（`liepin_crawler` 保持严格）；`validate_items` 公开入口与 `fetch_url_posts` 保持严格（不静默置空）；`compute_dedup_key` 不变，置空发生在去重键计算之前。
- **去重影响（已确认并固化为测试）**：有 `外部ID` 时仍走 `ext:` 键（与链接导入同 ID 可跨格式去重）；无 `外部ID` 且来源被置空时退化为 `fp:sha256(title|city|publisher|description)`，与同一职位 URL 导入的 `url:` 键不在同一键空间，同团队可能两行；原文 `来源：猎聘` 仍保留在 `raw_text`，`source_url` 为空。
- **验证**：`django/tests/test_leads_import.py` 新增 21 条参数化/服务级用例（paste/csv/json/html 纯文本来源置空、六种标签接受、七种疑似链接/超长值仍拒、链接导入严格路径仍拒、`external_id` 优先级跨格式去重、置空后指纹键落库/重复导入计 `duplicates`、URL 键与指纹键两行差异）；全量 546 passed。
- **文档**：`docs/leads/使用与验收.md` 增补来源字段规则与去重提示；决策见 D46。
