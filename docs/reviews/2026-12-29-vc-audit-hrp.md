# hr-p 项目审计报告（vc-audit · 2026-12-29）

> 只读代码级审计；本报告留在项目目录作为证据锚点，可迁移教训见第 7 节并已写回 vc-ymode。
>
> **复核状态（2026-12-31 审计整改后）**：本报告是 2026-12-29 时点的历史审计快照，文中 F1–F14 的「现状」描述已过时。整改完成情况（已修/部分/保留项、验证结果与未验证边界）以 [2026-12-31-remediation.md](2026-12-31-remediation.md) 为准：
> - 已修：F1、F2、F4、F5、F6、F8、F9、F10、F13、F14；
> - 部分：F3（并发闸/单用户并发/登录限速/gunicorn 超时已上；后台队列化与任务总预算未做）、F7（生产配置/容器模板/gunicorn/collectstatic/部署文档已补，本机 Docker 构建与容器冒烟通过并连接真实 PostgreSQL 17 + Redis、验证 `docker stop` 优雅退出；完整生产编排与反代 HTTPS 未实测）、F12（CI/mypy/logging 已补；模板覆盖率与 `check --deploy` 未纳入）；
> - 保留未改：F11（跨 app 边界重构，超出本轮范围，见整改记录「保留项」）。

## 0. 审计对象与前提

| 项 | 内容 |
|---|---|
| 项目名 | hr-p（HRP 猎头 AI 辅导工作台） |
| 来源 | 本地仓库 `hr-p`；HEAD `a87993c` + 工作区 9 个未提交修改（`django/hrp/leads/search_providers.py`、`django/hrp/outreach/lookup_public_web.py`、`django/hrp/outreach/lookup_services.py`、`django/hrp/workbench/outreach_views.py`、`django/hrp/workbench/templates/workbench/outreach_detail.html` 及 4 个测试文件） |
| 版本 | `django/pyproject.toml` 0.1.0；Django 5.2.20；Python 3.14；gunicorn 27.0.1；pytest 9.2.0；coverage 7.18.0 |
| license | **proprietary**（`django/pyproject.toml:6` `license = { text = "Not open source" }`，仓库无 `LICENSE` 文件）——仅做结构判断，不复制代码 |
| 访问方式 | Django 顾问工作台 + Unfold Admin；本地 `runserver`（`http://127.0.0.1:8000/`）与隔离验收脚本；旧 `backend/`、`frontend/` 栈仍在仓库中 |

**目标与深度**：用户要求「重新系统、客观地审计这个项目」。按 vc-audit 默认档位执行 **C 深审**，覆盖全部 6 个域（架构与模块边界、接口与错误契约、测试与工程化、跨平台与部署、安全与资源边界、产品承诺与实现），产出可供本项目整改与下个项目复用。

**方法与边界**：全程只读，不修改项目源码；每条结论均来自本轮 fresh 读码或命令输出，前序 `docs/reviews/` 报告只作线索；两路独立 verifier 子审计（安全/部署、架构/契约/承诺）负责铺开扫描，主线程逐条复核了最关键的高风险发现（注册开关、SMTP 证书校验、请求线程长任务、电话校验分叉、社交检索 200；以及入口文档、跨 app 依赖、覆盖率与异常外泄）。未执行真实联网利用、未在生产栈（Postgres/Redis/gunicorn）启动。

**版本/平台适用性**：除特别注明外，全部结论基于 `a87993c` + 上述 9 个未提交改动的当前工作树，验证环境 macOS 27.3 / Python 3.14 / Django 5.2.20；涉及标准库行为（`smtplib` 证书校验）已在本机 Python 3.14 实测。

## 1. 结论摘要

Django 主栈本身可运行、可测试：全量 `pytest -q` **410 passed**，`ruff check` / `ruff format --check` / `manage.py check` / `makemigrations --check --dry-run` 均通过，5 个 Django 隔离验收脚本全部 PASS，Python 代码行覆盖 93%（6464 stmts / 464 missed）。但**入口文档与命令仍指向旧 FastAPI 栈**，**生产默认安全边界偏弱**（自助注册默认开启、SMTP 默认不校验证书、请求线程同步跑长耗时任务且无限流），**错误契约与输入校验在局部出现分叉**，**质量门停在「配置存在」而未闭环**（无 CI、mypy/coverage 未纳入常规门禁、模板覆盖恒为 0%、应用代码零 logging）。

| 域 | 结论 | 关键证据 |
|---|---|---|
| 安全与资源边界 | **有问题**：默认开放注册（需邮箱验证）、SMTP 证书不校验、请求线程长任务无限流、SSRF 时间窗、响应体无上限、异常原文入页面 | §2.1 F1–F6 |
| 跨平台与部署 | **有问题**：生产硬编码 Mailgun、`.env.example` 缺生产变量、无 Django 容器/gunicorn 配置、`staticfiles/` 缺失、HSTS=60s、`.env` 加载顺序 | §2.2 F7–F8 |
| 接口与错误契约 | **基本一致但局部破坏**：领域错误有 `message/status`，但社交检索失败返回 200；电话校验两套规则 | §2.3 F9–F10 |
| 架构与模块边界 | **有穿透**：`workbench/views.py` 680 行单体、跨 app 反向依赖 | §2.4 F11 |
| 测试与工程化 | **测试数量与门禁执行尚可，但工程化未闭环**：无 CI、无日志、模板覆盖 0% | §2.5 F12 |
| 产品承诺与实现 | **实现已远超文档**：根 README/Makefile 仍指旧栈，`django/README.md` 停在骨架期，设计承诺 `lookup_summary` 未落地 | §2.6 F13–F14 |

> 按 vc-audit 要求不给绝对分数/排名；以上为定性结论。

## 2. 分域发现

### 2.1 安全与资源边界

#### F1 [High] 默认开放自助注册，生产配置未关闭

- **位置**：`django/config/settings/base.py:296`、`django/config/urls.py:14`、`django/hrp/accounts/adapters.py:16-19`
- **证据**：`ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", True)`；`production.py` 未覆盖该项（grep 无命中）；`urls.py:14` 直接挂载 `path("accounts/", include("allauth.urls"))`；`AccountAdapter.is_open_for_signup` 直接返回该设置。
- **补充**：`base.py:302` `ACCOUNT_EMAIL_VERIFICATION = "mandatory"`，注册需完成邮箱验证，这降低但不能消除风险（邮件后端配置不当或攻击者使用可控邮箱仍能完成注册）；且新用户默认 `data_scope=SELF` 仍可访问仅要求登录的 `/leads/`、`/outreach/`，触发付费 LLM/搜索与 Maigret 子进程。
- **症状**：公网部署时若未显式设置 `DJANGO_ACCOUNT_ALLOW_REGISTRATION=False`，任意外网用户可注册、登录并进入 `/leads/`、`/outreach/`。
- **直接原因**：安全开关继承了 cookiecutter-django 模板的默认值 `True`，生产设置没有显式 fail-closed。
- **机制**：生产安全边界依赖「部署者记得关」而不是代码默认拒绝；`production.py` 只强制了 `SECRET_KEY`/数据库/Mailgun，未审计 allauth 注册开关。
- **过程原因**：缺少上线前检查门禁（`check --deploy` 不检查该开关），也没有针对认证入口的部署清单测试。
- **建议**：`production.py` 显式 `ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", False)`，或若需注册则引入邀请/白名单与注册审计。

#### F2 [High] SMTP 使用 STARTTLS 但默认不校验服务端证书

- **位置**：`django/hrp/outreach/sender.py:88`（`client.starttls()`，未传 `context`）
- **证据**：本机 Python 3.14 实测 `inspect.getsource(smtplib.SMTP.starttls)` 显示 `if context is None: context = ssl._create_stdlib_context()`；实测该 context `verify_mode: 0`、`check_hostname: False`。
- **症状**：启用 `HRP_OUTREACH_SEND_ENABLED=1` 后，SMTP 会话可被中间人劫持，`HRP_SMTP_USER/PASSWORD` 与邮件内容暴露；TLS 只加密、不认证服务器。
- **直接原因**：`starttls()` 省略了 `ssl.create_default_context()`。
- **机制**：安全发送通道用「看起来是 TLS」替代「校验证书的 TLS」，失败静默。
- **过程原因**：发送适配器的单测只覆盖成功/异常分支（`tests/test_outreach_sender.py` 13 个用例），没有断言 TLS context 的校验属性。
- **建议**：显式 `client.starttls(context=ssl.create_default_context())`，可选 `SMTP_SSL`；在 `tests/test_outreach_sender.py` 增加 context 参数断言。

#### F3 [High] 请求线程内同步执行长耗时外部调用，且无配额/并发限制

- **位置**：`django/hrp/firstcall/social_search.py:208-239`（Maigret 子进程默认 `DEFAULT_TIMEOUT_SECONDS = 60.0`、`DEFAULT_TOP_SITES = 500`，见 `:30,:32`）；`django/hrp/workbench/views.py:343-379`（视图同步调用）；`django/hrp/outreach/lookup_services.py:289-342` + `django/hrp/outreach/lookup_social.py:22,136`（最多 3 个用户名依次执行，叠加抓取/搜索）；`django/hrp/leads/link_import.py:25-27,262-277`（最多 20 个 URL × 每链接 10s）。
- **症状**：任一已登录用户（含 F1 的注册用户）可让单个请求占用 worker 数十秒至数分钟；gunicorn 默认 30s worker 超时会杀进程，服务可被拖垮；且无 per-user 频率限制与全局并发上限。
- **直接原因**：WSGI 同步视图内直接执行子进程与串行外部 HTTP 调用。
- **机制**：外部调用预算只有「单步超时」，没有「请求/任务总时长预算」，也没有限流与并发闸；视图层承担了编排职责。
- **过程原因**：验收脚本与单测以 Fake/短超时跑通金路径，未包含慢外部依赖下的资源压力用例；无 CI/压测门禁。
- **建议**：将 Maigret/抓取/搜索改为后台任务或队列执行；设置任务总预算、每用户频率上限与并发信号量；缩短默认子进程超时（配合后台化）；为视图增加「快速返回 + 入队」测试。

#### F4 [Low] 异常原文直出持久化与页面

- **位置**：`django/hrp/outreach/lookup_services.py:334-339`（`str(getattr(exc, "message", "") or exc)`）、`django/hrp/workbench/templates/workbench/outreach_detail.html:148`；`django/hrp/outreach/lookup_public_web.py:629`（`抓取失败（{exc}）`）；`django/hrp/outreach/lookup_social.py:142-143`；`django/hrp/leads/search_providers.py:273-275`；`django/hrp/outreach/lookup_providers.py:457-460`。
- **症状**：宽 `except Exception` 把原始异常文本写入 `OutreachLookupRun.errors` 并渲染给用户；未预期缺陷（如 `KeyError`/`TypeError`、内部主机/路径）可能泄露。
- **直接原因**：逐来源隔离失败时用 `str(exc)` 兜底，没有「对外安全消息」映射层。
- **机制**：错误处理目标是「单来源失败不阻断其他」，但没有同时约束「什么可以对外展示」。
- **过程原因**：`hrp/` 应用代码内 `logging.*` 使用为 **0 处**，原始异常没有别的落点，只能塞进 UI 数据结构。
- **建议**：未知异常对外返回固定文案，原始异常写入结构化日志/审计；页面只渲染白名单可读消息。

#### F5 [Medium] SSRF 校验与连接存在 DNS rebinding 时间窗

- **位置**：`django/hrp/leads/link_import.py:88-103`（`validate_public_url` 先用 `socket.getaddrinfo` 校验全部 IP）→ `:123-125,143-159`（`_open_url`/`_default_fetch` 以原域名调用 `opener.open`，连接时重新解析）；`django/hrp/outreach/lookup_public_web.py:616-641` 复用抓取并抽取候选；重定向处理器 `_SafeRedirectHandler.redirect_request`（`:107-115`）只校验新 URL，仍在连接时重新解析。
- **症状**：攻击者控制 TTL=0 的公网域名，可在「校验解析」与「连接解析」之间把结果换成 `127.0.0.1` 或 `169.254.169.254`；内网页面若被成功抓取，会被 `extract_candidates` 抽取为候选展示。
- **机制/过程原因**：校验与连接分离（TOCTOU），没有把连接固定到已校验 IP；测试只覆盖静态地址判断，无 DNS 变化用例。
- **建议**：解析后固定连接到已校验 IP（处理 `Host`/SNI），或将抓取放到无内网访问权限的出口代理；测试注入可变 DNS 验证不会二次解析。未做在线利用复现（§5）。

#### F6 [Medium] 外部适配器响应体读取无大小上限

- **位置**：`django/hrp/integrations/llm.py:432`、`django/hrp/leads/search_providers.py:106,208`、`django/hrp/outreach/lookup_providers.py:170,269` 均为 `response.read()`；对照 `django/hrp/leads/link_import.py:136`（`MAX_LINK_BYTES + 1`，2MB）与 `django/hrp/leads/crawler.py:228,273` 有上限。
- **症状/机制/过程原因**：同一仓库对外部响应体约束不一致——URL 导入与爬虫有上限，LLM/搜索/第三方适配器没有；provider 被入侵、错误配置为内网大文件服务或异常响应时可耗尽进程内存。缺统一的 HTTP 读取封装，新增适配器各写各的。
- **建议**：抽出统一的 `read_limited(response, max_bytes)` 并拒绝超限；为各适配器补超限响应测试。

### 2.2 跨平台与部署

#### F7 [Medium] 生产部署配置缺口：Mailgun 硬编码、无 Django 容器/gunicorn 配置、变量模板与静态资源不完整

- **位置**：`django/config/settings/production.py:57-58,107-116`；`django/config/settings/base.py:248-253`；`django/.env.example`；`django/staticfiles/`（不存在）；仓库根 `docker/`（只有 `backend.Dockerfile`、`frontend.Dockerfile`、`docker-compose.dev.yaml`，均指向旧栈）
- **证据**：`production.py:107-116` 固定 `EMAIL_BACKEND = "anymail.backends.mailgun.EmailBackend"`，并用无默认值的 `env("MAILGUN_API_KEY")`、`env("MAILGUN_DOMAIN")`；缺任一项启动即 `ImproperlyConfigured`，且覆盖了 base 的 `DJANGO_EMAIL_BACKEND`。`pytest` 输出 96 条 warning 全部来自 `No directory at: .../django/staticfiles/`；`production.py:58` `SECURE_HSTS_SECONDS = 60`（代码内 TODO 自述未提高）。`find django -iname '*gunicorn*'` 与 Procfile 均无命中——`gunicorn==27.0.1` 仅在依赖里，没有配置/启动文件（默认 worker timeout 30s），也没有 Django 的容器编排。
- **机制**：生产设置把单一供应商当唯一路径，配置失败是 import 时硬失败而非运行期可解释降级；静态资源收集（`collectstatic`）与 Django 容器配置未进入仓库与部署说明。
- **过程原因**：部署路径未被真实演练（本轮也未在 production 配置下启动验证）；仓库里唯一可用的 compose 仍是旧 FastAPI + Vue 栈。
- **建议**：邮件后端按环境可切换；补齐 `.env.example` 的生产必需变量（`DJANGO_SECRET_KEY`、`DJANGO_ALLOWED_HOSTS`、`DJANGO_ADMIN_URL`、`DATABASE_URL`/`POSTGRES_*`、`REDIS_URL`、Mailgun/SMTP 二选一）；补 Django 的 gunicorn 配置与容器部署文件，把 `collectstatic` 纳入部署步骤；HSTS 逐步提到 1 年。

#### F8 [Low] 本地 `.env` 自动加载顺序导致 base 期变量不生效

- **位置**：`django/config/settings/local.py:11-21` 与 `django/config/settings/base.py:57-67`（以及 base 中其他 `env(...)` 调用）
- **证据**：`local.py` 先 `from .base import *`，之后才 `env.read_env(".env", overwrite=False)`；而 `DATABASES`、`REDIS_URL`、`DJANGO_EMAIL_BACKEND`、`ACCOUNT_ALLOW_REGISTRATION` 等已在 base import 时求值。
- **症状**：在 `django/.env` 里写 `DATABASE_URL` 或 `REDIS_URL` 不会改变本地实际生效的设置（`local.py` 的 `if not os.getenv("DATABASE_URL")` 在 read_env 之后会跳过 SQLite 覆盖，但 base 已用默认 Postgres 配置算好了 `DATABASES`）；`HRP_*` 运行期变量不受影响。
- **建议**：在 `local.py` 顶部、导入 base 之前 read_env（或把 `.env` 加载移到 `config/settings/__init__.py` / base 顶部并由 `HRP_DISABLE_LOCAL_ENV` 控制）。

### 2.3 接口与错误契约

#### F9 [Medium] 电话校验两套规则，手工入口接受非号码字符串

- **位置**：`django/hrp/outreach/constants.py:112-114`；`django/hrp/outreach/services.py:68,646-655`；`django/hrp/outreach/lookup_services.py:103-117`；`django/hrp/outreach/lookup_public_web.py:157,332`
- **证据**：`PHONE_RE = r"^[0-9+\-\s()]{3,32}$"`；`record_phone_obtained` 只用 `PHONE_PATTERN.fullmatch(phone)`，本机实测 `'---'`（0 位数字）、`'+()'`（0 位数字）、`'123'`（3 位数字）全部通过；提示文案写「3–32 位数字/空格/+/-/括号」。而 `lookup_services.py:103-117` 额外要求 `PHONE_MIN_DIGITS=7`、`PHONE_MAX_DIGITS=20`（文案「7–20 位数字」）。
- **症状**：`POST /outreach/<pk>/phone/` 传 `phone=---` 会被接受，目标被置 `phone_obtained`、剩余轮次被跳过并写事件，号码保存为 `---`。
- **直接原因**：校验规则在两个模块各写一份，且 `record_phone_obtained` 漏掉数字位数约束。
- **机制**：同一实体字段有多个写入口（手工记录、自动查找采纳、网页抽取），但没有共享 validators 层。
- **过程原因**：测试按模块分别写，没有跨入口的同一参数化边界用例集。
- **建议**：抽出单一 `validators.normalize_phone()`（含位数上下限）供三处复用；补参数化边界测试（`---`、`+()`、`123`、超长数字串）。

#### F10 [Medium] 社交检索失败返回 HTTP 200，与其他 POST 错误契约不一致

- **位置**：`django/hrp/workbench/views.py:343-379`（`except social_search.SocialSearchError` 在 `:356`，HTMX 分支 `:365` 与整页分支均 `render(...)` 默认 200）；对照 `views.py:310-311,328-329` 与 `outreach_views.py:270-273` 均按 `exc.status` 渲染。
- **证据**：`SocialSearchError`（`firstcall/social_search.py:36`）没有 `status` 字段，视图捕获后只把 `exc.message` 放进上下文。
- **症状**：未装 Maigret、超时、退出码非 0 时页面显示错误，但 HTTP 状态码仍为 200，监控/脚本无法区分失败。
- **机制**：每个新功能自带一套异常类与捕获分支，未继承统一 `DomainError(message, status)`，也没有统一错误渲染出口。
- **过程原因**：视图测试只断言了页面文案，没有断言失败状态码；契约没有写成可执行测试。
- **建议**：统一领域错误基类与渲染 helper；为每个 POST 端点补失败状态码测试；HTMX 若需 200 片段协议，应在契约里显式声明并单独测试。

### 2.4 架构与模块边界

#### F11 [Medium] 视图层单体化与跨 app 反向依赖

- **位置**：`django/hrp/workbench/views.py`（680 行，混装 cases/firstcall/leads，`:61-79` HomeView 直查 `OutreachTarget.objects.for_user`；`:438-470` `_lead_detail_context` 调 `extract_features`/`build_search_queries`）；`django/hrp/integrations/llm.py:18-20`（基础设施层 import `hrp.firstcall.constants`）；`django/hrp/outreach/lookup_public_web.py:13-17`（import `leads.importers/link_import/search_providers`）；`django/hrp/outreach/lookup_social.py:11-14`（import `firstcall.social_search`）；`django/hrp/workbench/outreach_lookup_views.py:13-15`（import `outreach_views` 私有 helper）；`django/hrp/workbench/outreach_views.py:18`（import `leads.search_providers`）。
- **症状**：改 outreach 查找能力需要同时理解 leads/firstcall 内部实现；首页统计绕过 `outreach.services.target_stats` 复制查询规则；`workbench/views.py` 任一域改动回归面覆盖全部域。
- **机制**：功能按「页面/阶段」堆叠而非按领域边界稳定接口；复用方式是直接 import 另一个 app 的内部模块。
- **过程原因**：设计文档只口头约定复用，没有包边界检查（import-linter 等）或共享模块的归属定义。
- **建议**：按域拆 `workbench` 视图模块；把公网抓取/搜索 Provider/电话邮箱校验下沉到共享 `integrations` 或 `common` 模块并定义稳定接口；公共 helper 不以 `_` 私有名跨模块 import。

### 2.5 测试与工程化

#### F12 [Medium] 质量门与观测未闭环：无 CI、mypy/coverage 只在配置里、模板覆盖 0%、零 logging

- **位置**：仓库根无 `.github`（`ls -la` 确认）；`django/pyproject.toml:35-55,158-182` 配置了 mypy/coverage/django_coverage_plugin；`django/.pre-commit-config.yaml` 存在；`django/hrp/**` 内 `logging.*` 使用 0 处（grep 计数 0）。
- **证据**：
  - 全量 `uv run pytest -q`：**410 passed**（8.12s 复跑，96 warnings 均来自 `staticfiles/` 缺失）。
  - `uv run coverage run --source=hrp -m pytest -q` + `coverage report --omit='*/templates/*,*/migrations/*'`：Python **93%**（6464 stmts / 464 missed）。但全量运行时 36 个模板全部 `0%`；单跑 `tests/test_outreach_lookup_views.py`（15 passed，该测试渲染 `outreach_detail.html`）后 `outreach_detail.html` 仍为 `395 stmts / 395 miss / 0%`。
  - `ruff check --no-fix .`、`ruff format --check .`（152 files already formatted）、`python manage.py check`（no issues）、`python manage.py makemigrations --check --dry-run`（No changes detected）均通过（本轮全部复跑）。
  - 测试集中：`django/tests/` 27 个 `test_*.py` + `django/hrp/accounts/tests/` 3 个 `test_*.py`，共 353 个 test 函数；`LOCAL_APPS` 共 14 个 app（`config/settings/base.py:100-115`），除 `accounts` 外其余 13 个 app 无 app 内测试目录，靠集中测试覆盖。
- **机制**：门禁以「本地手动跑命令」存在，没有 CI 强制执行；覆盖率配置的插件输出未被校验真实性，模板 0% 这一异常数字没有被发现；mypy 配置存在但未进入常规门禁；应用代码无日志，错误可观测性只剩 DB 行与页面。
- **过程原因**：项目从 cookiecutter 继承了质量工具配置，但交付验收定义只包含 pytest/ruff/check/隔离脚本；无「门禁本身是否生效」的元检查。
- **建议**：加 CI workflow（pytest + ruff + check + makemigrations --check + `check --deploy`）；把 mypy 纳入门禁或以配置移除；为 coverage 增加「已知被渲染模板覆盖率 > 0」的元检查，若插件确不可用则将模板从统计中排除并在文档声明；接入结构化日志。

### 2.6 产品承诺与实现

#### F13 [High] 入口文档与根命令仍指向旧 FastAPI 栈；Django 文档停在骨架期

- **位置**：`README.md:26-53`（技术栈表仍写 FastAPI 0.138 + Vue 3.5，目录树无 `django/`）、`README.md:96-109`（开发命令仍是 `make dev` / `backend` / `frontend`）；`Makefile:13-14,66-68`（`BACKEND_DIR := backend`、`FRONTEND_DIR := frontend/web`、`test` 只跑两者）；`scripts/dev_stack.sh:37-38,43`（起旧栈，端口 8001/9527）；`django/README.md:3,31-41`（自称「本阶段只到工具链就绪」「`/cases/<id>/first-call/` 骨架（占位）」，路由表缺 `/leads/`、`/outreach/`）；`docs/README.md:4`（当前阶段仍写 `toolchain`）。对照现实：`django/hrp/workbench/urls.py:52-166` 已有 firstcall/leads/outreach/lookup 40+ 路由，`django/README.md:84-88` 之外的根 README 只在 `.env` 表格里补了 `django/.env` 两行。
- **症状**：新人按根 README 或 `make test` 上手会启动/测试旧栈，误判新功能不存在；仓库同时存在两套都像「正式入口」的说明，容易改错侧；`django/README.md` 让使用者以为首轮沟通还是占位。
- **直接原因**：每轮开发新增 `docs/plans/` 设计文档和 `django/` 代码，但根入口文件、Makefile、dev 脚本、子项目 README 未同步更新。
- **机制**：主栈切换没有「入口文档/命令迁移」完成条件，旧栈也未标 legacy。
- **过程原因**：验收门禁只看 `django/` 内 pytest/ruff/check 与隔离脚本，没有检查入口文档/命令的一致性；无 CI 拦截漂移。
- **建议**：根 README 顶部声明 active stack 为 Django，旧栈标 legacy；`Makefile` 的 `test`/`dev` 默认指向 Django（或加 `test-django` 并改默认）；更新 `django/README.md` 路由表与 `docs/README.md` 阶段；用一条脚本/检查断言根入口包含 active 栈命令。

#### F14（承诺项）[Low] 设计承诺 `lookup_summary(run)` 未落地

- **位置**：`docs/plans/2026-12-28-outreach-lookup-design.md:71`（「`pending_candidates(target)` / `latest_lookup_run(target)` / `lookup_summary(run)` 供视图」）
- **证据**：`grep -rn "lookup_summary" django` 0 命中（只在设计文档中出现）。
- **症状/机制/过程原因**：设计文档承诺的接口在实现中消失（视图改用 `latest_lookup_run` + context 内拼装 `lookup_run_errors`，见 `workbench/outreach_views.py:77-90`）；文档与代码无一致性检查。
- **建议**：实现 `lookup_summary` 或在设计文档标注「已由 X 取代」，避免后续按文档对接失败。

> 另：`firstcall/services.py:77-84`、`leads/errors.py:7-14`、`outreach/errors.py:7-23` 三份同形 `message/status` 异常类重复；`outreach/services.py:75-112` 与 `lookup_services.py:52-123` 的 `_text/_actor`/URL/email/phone 校验重复。属可合并的技术债，不单列发现。

## 3. 五层收敛汇总（核心发现）

| 层 | F13 入口文档漂移 | F1/F2 生产安全默认 | F3 请求线程长任务 | F9/F10 校验与错误契约分叉 | F12 质量门未闭环 |
|---|---|---|---|---|---|
| 症状 | README/Makefile 起旧栈；Django 文档说功能是占位 | 公网可自助注册；SMTP 不校验证书 | 单请求可占用 worker 60s+；无限流 | 手工电话接受 `---`；社交失败返回 200 | 无 CI；模板覆盖恒 0%；mypy 未跑；无日志 |
| 直接原因 | 根入口文件未随主栈更新 | 继承模板/标准库默认值；`starttls()` 无 context | 视图内同步子进程/HTTP | 异常类与校验规则各写一份 | 工具只有配置文件，无强制执行与有效性检查 |
| 机制 | 主栈切换无「入口迁移」完成条件 | 安全边界靠部署者记忆而非代码默认拒绝 | 只有单步超时，无总预算/配额/并发闸 | 新功能各自定义异常与校验，缺共享层与统一出口 | 门禁停在「配置存在」未验证效果 |
| 过程原因 | 门禁只跑 django/ 测试与隔离脚本，无文档/命令一致性检查 | 无 `check --deploy` 与部署清单测试 | 验收用 Fake/短超时，无慢依赖压力用例 | 视图测试只断言文案不断言状态码；无跨入口参数化用例 | 验收定义不含 CI/coverage 元校验/type check |
| 可迁移规则 | 主栈切换时把入口文档/命令迁移列为完成条件并加检查 | 生产安全开关显式 fail-closed + `check --deploy` 门禁 | 外部调用移出请求线程 + 总时长预算 + 限流并发闸 | 统一 DomainError 与 fail 出口 + 单一 validators | 每个质量门必须有真实执行与结果校验 |

## 4. 已验证通过项（正面证据）

- **权限与行级数据范围**：`LoginRequiredMixin` + `_CaseAccessMixin`/`_LeadAccessMixin`/`_OutreachAccessMixin` → `assert_can_access`（`workbench/views.py:99-105,424+`、`workbench/outreach_views.py:55-63`），越权 403 且写审计；`audit/middleware.py` 处理 `ATOMIC_REQUESTS` 回滚导致的审计行丢失；`audit/signals.py:20-35` 登录失败只记 username 不记密码。
- **CSRF 与模板安全**：全仓无 `csrf_exempt`（grep 无命中）；无 `|safe`/`mark_safe`/`eval`/`exec`/`.raw(`/`.extra(`（grep 仅 `subprocess` 命中且为参数列表、`# noqa: S603`，用户名正则禁止 `-` 开头，无命令注入）；错误消息经 Django 模板自动转义。
- **密钥与隔离**：`django/.env` 被 Git 忽略且权限 600；`.env.example` 只有占位符；`config/settings/test.py` 不加载 `.env`；5 个 Django 验收脚本均设 `HRP_DISABLE_LOCAL_ENV=1`（本轮 5 个脚本全部 PASS：skeleton 20 / firstcall 19 / lead_mining 14 / outreach 18 / outreach_lookup 14 checks）。
- **合规的静态防护**：`leads/link_import.py` 对 URL 导入限制 20 条（`:25`）、响应 2MB（`:26,136-139`）、超时 10s、重定向逐跳协议与公网 IP 校验（`:107-115`）；`leads/crawler.py:228,273` 有响应大小上限；Maigret 子进程使用参数列表并设超时。
- **Django 工程门**：`pytest -q` 410 passed；`ruff check --no-fix .` 通过；`ruff format --check .` 152 files already formatted；`manage.py check` no issues；`makemigrations --check --dry-run` No changes detected；`PublicWebCandidate.provider` 为 dataclass，无需迁移，落库字段 `OutreachLookupCandidate.provider` 已存在于 `hrp/outreach/migrations/0002_*.py`。
- **覆盖率**：Python 代码行覆盖 93%（6464 stmts / 464 missed）。

## 5. 不可达与存疑项

- **SSRF DNS rebinding 时间窗（F5）**：只做静态代码分析（`link_import.py:88-103` 解析校验后 `:123-125,143-159` 按域名重新解析），未做真实在线利用复现；同样 `lookup_public_web.py` 复用抓取时也受此影响。
- **外部响应读取无上限（F6）**：`integrations/llm.py:432`、`leads/search_providers.py:106,208`、`outreach/lookup_providers.py:170,269` 均为 `response.read()`；未实测超大响应造成的内存影响。
- **SMTP 实连（F2）**：未连真实 SMTP 服务器；结论基于本机 Python 3.14 `smtplib` 源码与 `ssl._create_stdlib_context()` 实测。
- **模板覆盖率 0% 的根因（F12）**：现象已复现（全量与单测渲染后均为 0%），根因未定位（coverage 7.18.0 / django_coverage_plugin 3.2.2 / Python 3.14 组合）。
- **生产栈未运行（F7）**：未在 production settings + Postgres + Redis + gunicorn 下启动；F7/F8 为静态与配置读取结论，其中 subagent 运行 `check --deploy` 报 W009（测试密钥弱），但生产真实环境未验证。
- **旧栈验收脚本**：`verify_skeleton_flow.sh`、`verify_firstcall_flow.sh`、`verify_full_pipeline.sh`、`verify_session_invalidation.sh` 依赖旧 `backend/`+`frontend/` 栈，未运行。
- **覆盖率数据注意**：93% 来自全量 pytest 运行；后续若单文件跑 coverage 会覆盖 `.coverage`，勿把单次运行当全量结果。

## 6. 结论（定性）

本项目处于「Django 主栈功能已成型、旧栈与入口文档未退场」的阶段：**核心业务代码（cases/firstcall/leads/outreach/rubric）测试覆盖与隔离验收较扎实，行级权限、CSRF、密钥隔离、URL 导入防护做得认真；主要风险来自默认安全边界（注册/SMTP/请求线程长任务）、局部校验与错误契约分叉、入口文档与命令的双事实来源，以及质量门未在 CI 中真正闭环。** 建议整改顺序：F1/F13 → F2/F3 → F9/F10 → F12 → F7/F8/F11/F4/F5/F6。

## 7. 可迁移教训（写回 vc-ymode 的 7 条）

> 版本/平台适用性：全部基于 hr-p@`a87993c` + 9 个未提交改动（Django 5.2.20 / Python 3.14 / macOS 27.3，2026-12-29 工作树）；license=proprietary（仅结构判断，不复制代码）。写回结果见 §9。

1. **入口文档与命令一致性**
   - observation：主栈已迁至 `django/`，但 `README.md:26-53` 仍写 FastAPI+Vue、`Makefile:13-14,66-68` 仍只跑 `backend`/`frontend`、`scripts/dev_stack.sh:37-38,43` 起旧栈 8001；`django/README.md:3,31-41` 仍停在骨架期、`docs/README.md:4` 阶段停在 toolchain。原因是每轮只新增 `docs/plans/` 与 `django/` 测试，没有「入口文档/命令随主栈迁移」的完成定义，也无 CI/脚本校验。
   - transferable：切换主栈时把「根入口声明 + 命令目标 + 旧栈 legacy 标记」列为合并完成条件：根 README 顶部声明 active stack，Makefile 的 test/run/verify 指向 active stack，旧栈标 legacy；加一条可执行检查（脚本或测试）断言根入口包含 active 栈命令。适用条件：多栈并存的仓库；不适用：一次性实验分支。反例：多产品 monorepo 多栈并行都是 active 时，不应强行合并单入口，而应每个子项目独立入口、根目录只做索引。

2. **生产安全默认值与认证边界**
   - observation：`config/settings/base.py:296` `ACCOUNT_ALLOW_REGISTRATION` 默认 `True` 且 `production.py` 未覆盖，`config/urls.py:14` 挂载 `accounts/`，`hrp/accounts/adapters.py:16-19` 直接采用该值；`hrp/outreach/sender.py:88` `client.starttls()` 未传 SSLContext，本机 Python 3.14 实测 `smtplib` 默认 `ssl._create_stdlib_context()`（`verify_mode=0`、`check_hostname=False`）。两处都是继承框架/标准库默认值而未显式决策。
   - transferable：部署前把安全默认值写成显式配置并纳入门禁：production settings 里显式关闭公开注册（除非有邀请/配额设计），SMTP/HTTPS 客户端显式传 `ssl.create_default_context()`，把 `manage.py check --deploy` 列为上线前必跑。适用条件：面向公网/多租户部署；不适用：完全离线单机工具。反例：SaaS 有意开放注册时不应简单关闭，而应显式配置注册策略并配邮箱验证、限流与配额——关键是显式决策而不是继承默认值。

3. **请求线程与外部资源边界**
   - observation：`hrp/firstcall/social_search.py:208-239`（Maigret 子进程默认超时 60s、top-sites 500）被 `hrp/workbench/views.py:343-379` 同步触发；`outreach/lookup_services.py:289-342` + `outreach/lookup_social.py:22,136` 最多 3 个用户名依次执行；`leads/link_import.py:25-27,262-277` 最多 20 URL × 10s；无 per-user 限流与并发上限。叠加开放注册后任意登录用户可长期占用 WSGI worker。
   - transferable：把子进程/外部抓取/长 HTTP 调用移出请求线程（后台任务/队列），为任务设「总时长预算」而不是只设单步超时，并加每用户频率与全局并发上限；加静态检查或评审项：views 内不得出现 subprocess/urlopen。适用条件：多用户 Web 服务；不适用：单用户 CLI/一次性脚本（仍需总超时与可中断）。反例：本地离线批处理工具用同步循环更简单，硬上队列只会增加运维成本。

4. **错误契约与外部异常脱敏**
   - observation：领域错误有 `message/status` 并按 `exc.status` 渲染（`firstcall/services.py:77-84`、`leads/errors.py:7-14`、`outreach/errors.py:7-23`），但 `SocialSearchError` 无 status，`workbench/views.py:343-379` 捕获后默认返回 HTTP 200；同时宽 except 把原始异常写入 `run.errors` 并渲染（`outreach/lookup_services.py:334-339` → `templates/workbench/outreach_detail.html:148`；`outreach/lookup_public_web.py:629`；`outreach/lookup_social.py:142-143`），且 `hrp/` 内 `logging.*` 为 0 处。原因是新功能各自造异常/捕获路径，缺统一 `DomainError` 与「异常→安全文案+状态码」出口及状态码契约测试。
   - transferable：统一一个 `DomainError(message, status)` 与唯一 fail 出口：视图捕获后只由统一 helper 渲染安全文案与状态码；未知异常返回固定文案并写结构化日志，原始异常不进入 DB/页面；每个 POST 端点配失败路径状态码测试（400/403/404/502）与「未知异常不泄露」测试。适用条件：服务端 HTML/JSON 通用；不适用：HTMX 片段若协议明确用 200 内联重渲染，应在契约中显式声明并用测试固定，不能两套混用。反例：为统一 4xx 把流式/片段响应改成非 200 会破坏前端局部替换协议。

5. **输入校验单一来源**
   - observation：`outreach/constants.py:112-114` 的 `PHONE_RE` 允许 3–32 位数字/空格/+/-/括号，`outreach/services.py:68,646-655` 的 `record_phone_obtained` 只做 fullmatch，实测 `'---'`、`'+()'`、`'123'` 均通过并会置 `phone_obtained`、跳过剩余轮次；而 `outreach/lookup_services.py:103-117` 要求 7–20 位数字。重复规则来自两模块各自维护 regex、无共享 validators 层与参数化边界用例。
   - transferable：把 email/phone/url 等字段校验收敛到单一 validators 模块，手工录入、导入、自动查找采纳全部调用同一函数；用参数化边界用例（`---`、`+()`、`123`、超长数字串）同时约束所有入口，并禁止业务模块内定义第二份同类 regex。适用条件：多入口写同一实体的场景；不适用：历史脏数据批量清洗需要宽松归一化时——应拆成 normalize 与 validate 两层，而不是复制两套 regex。反例：外部导入源格式多样时，入口层先 normalize 再统一 validate。

6. **质量门是否真实生效**
   - observation：`django/pyproject.toml:35-55,158-182` 与 `django/.pre-commit-config.yaml` 声明了 mypy/coverage/pre-commit，但仓库无 `.github`（无 CI），常规门禁只跑 pytest/ruff/check；全量实测 Python 行覆盖 93%（6464 stmts / 464 missed，410 passed），但 36 个模板全部 0%——单跑 `tests/test_outreach_lookup_views.py`（15 passed，渲染 `outreach_detail.html`）后该模板仍 `395 stmts / 395 miss / 0%`；`hrp/` 内 logging 调用 0 处。说明门禁与观测停在「声明存在」未验证效果。
   - transferable：任何质量门（coverage/type check/lint/migration check/验收脚本）都要有 CI 或 pre-push 命令真实执行并校验输出；对 coverage 这类插件加「已知被渲染模板覆盖率 > 0」的元检查，否则把模板排除出统计并在文档声明，避免虚假数字。适用条件：有 CI 或多人的仓库；不适用：一次性本地小脚本。反例：模板覆盖率不是目标时，直接把它从 include/报告剔除比修插件更诚实。

7. **错误契约与外部异常脱敏·反例**
   - observation：`workbench/views.py:343-379` 的 HTMX 分支（`:365` 渲染 `_social_search_results.html`）与整页分支共用 200 渲染路径，说明该功能可能有意采用片段内联错误协议；若只按「统一状态码」一刀切，会与片段渲染协议冲突。
   - transferable：不要为了统一状态码把 HTMX/流式片段既有 200 内联协议一刀切改成 4xx/5xx；先显式区分「整页错误响应」与「片段错误协议」两种出口并在契约/测试中固定，再决定各端点状态码。适用条件：同时存在整页 POST 与 HTMX 局部响应；不适用：纯 JSON API（应统一 HTTP 状态码）。

## 8. 证据命令与输出摘要

```bash
cd hr-p/django
uv run pytest -q                    # 410 passed, 96 warnings (staticfiles missing), 8.06s
uv run ruff check --no-fix .        # pass
uv run ruff format --check .        # 152 files already formatted
uv run python manage.py check       # System check identified no issues
uv run python manage.py makemigrations --check --dry-run   # No changes detected
uv run coverage run --source=hrp -m pytest -q
uv run coverage report --omit='*/templates/*,*/migrations/*'   # TOTAL 6464 stmts / 464 missed / 93%
uv run coverage report | grep outreach_detail.html              # 395 / 395 / 0%（单测渲染后仍 0%）
```

隔离验收（仓库根目录，5 个脚本全部 PASS，均使用临时 SQLite + 随机端口 + `HRP_DISABLE_LOCAL_ENV=1`）：

```bash
for f in scripts/verify_django_skeleton_flow.sh scripts/verify_firstcall_chain_flow.sh \
         scripts/verify_lead_mining_flow.sh scripts/verify_outreach_flow.sh \
         scripts/verify_outreach_lookup_flow.sh; do bash "$f"; done
# skeleton 20 checks / firstcall 19 / lead_mining 14 / outreach 18 / outreach_lookup 14
```

关键静态复核命令：

```bash
grep -n "ACCOUNT_ALLOW_REGISTRATION" django/config/settings/base.py   # :296 默认 True
grep -rn "lookup_summary" django                                       # 0 命中（仅 docs/plans/2026-12-28-outreach-lookup-design.md:71）
grep -rn "logging\." django/hrp --include='*.py' | wc -l               # 0
ls -la .github                                                         # 不存在（无 CI）
uv run python -c 'from hrp.outreach.constants import PHONE_RE; import re; print(bool(re.fullmatch(PHONE_RE, "---")))'  # True
# smtplib.starttls 默认 context：verify_mode=0, check_hostname=False（Python 3.14 本机实测）
```

## 9. 写回记录

- 写回时间：2026-12-29（本机 `localhost:3000/api/workflows`，`kind: "dissect"`）。
- 响应：**HTTP 201**；`project.id = 105`（hr-p（HRP 猎头 AI 辅导工作台），kind=参考，status=active）。
- 生成 7 条 lesson（id 311–317），全部字段校验通过：`level = L2`、`kind = 模式`、`origin = 拆解`；第 317 条维度名为 `错误契约与外部异常脱敏·反例`（检索标签带 `·反例`）。
- 持久化复核：再次 `GET /api/lessons` 可查到 id 311–317，字段保持 `L2 / 模式 / 拆解`。
- 证据锚点：`sourceUrl` = `hr-p 本地仓库 @ a87993c + 9 uncommitted files; report: docs/reviews/2026-12-29-vc-audit-hrp.md`；每条 observation 自带 `文件:行号` 与版本/平台适用性；license 记为 proprietary（仅结构判断，不复制代码）。
