# 2027-01-01 第四轮审计整改记录

> 针对第四轮外部复核的 3 项 Medium（§4.1 `HEALTHCHECK`、§4.3 PDL 提前截断、§4.4 `migrate_safe` 锁等待与解锁）与 §4.2/§4.5 全部 Low 项。外部报告原文不纳入公开仓库；本记录只写本项目整改事实、验证命令/结果与未验证边界。相关决策见 [../decisions.md](../decisions.md) D48。

## 1. 结论摘要

- **§4.1 [Medium] `HEALTHCHECK` 判据与端口写死已修**：新增 `django/hrp/healthcheck.py`（`python -m hrp.healthcheck`）：按 `GUNICORN_BIND` 解析 `host:port` / `[::]:port` / `unix:/path`（缺省 `0.0.0.0:8000`），`Host` 取 `DJANGO_ALLOWED_HOSTS` 首项（去前导点；`*`/缺省回退 `example.com`）；仅 `200 <= status < 400` 判活（400 DisallowedHost、403、404、5xx、连接失败均非零）。`Dockerfile` 改用该模块并同步注释；`docker-smoke` 实际启动容器等待 `healthy`，断言允许 Host 返回 301、错误 Host 返回 400；第二容器验证 `HRP_SKIP_MIGRATE=" TRUE "` + `GUNICORN_BIND=0.0.0.0:18000` 时无迁移日志、健康检查成功。
- **§4.2 [Low] `.dockerignore` 补排除 `django/hrp/accounts/tests`**；`docker-smoke` 静态断言 `/app/hrp/accounts/tests` 不存在、`/app/hrp/healthcheck.py` 存在。
- **§4.3 [Medium] PDL 全量解析后截断已修**：`lookup_providers.py` 新增统一 `_add_bounded_candidate` 与 `MAX_PROVIDER_VALUE_CHARS = LOOKUP_VALUE_MAX + 1`（501，保留「超长候选被拒绝」语义）；HttpJson 与 PDL 均在收集时提前去重、达到 100 候选即停止（PDL 达上限后不再迭代后续 `emails`/`phone_numbers`/`profiles` 字段）；候选 `value` 最多保留 501 字符（保留后续「超长候选被拒绝」语义），`label`/`source_url`/`evidence`/`provider` 按各自常量截断；80 字符截断仅用于 `_short_value` 清洗的错误/类型回显文本。
- **§4.4 [Medium] `migrate_safe` 锁等待无上限与解锁掩盖原始异常已修**：改用 `pg_try_advisory_lock` 每 0.5s 轮询，默认最多等待 60s（`HRP_MIGRATE_LOCK_TIMEOUT` 可覆盖，`0` 只尝试一次）；等待时输出「等待其他实例完成数据库迁移…」；超时抛 `CommandError` 且不执行迁移；解锁 best-effort（`pg_advisory_unlock` 异常或返回 `false` 仅记 warning），不覆盖原始迁移异常；`--no-input` 与 `--noinput` 等价。CI 在真实 PostgreSQL 17 service 上执行 `migrate_safe --noinput` 与 `--no-input` 冒烟。
- **§4.5 [Low] 全部处理**：
  - 代理 IPv4-mapped 网段：`_normalize_network` 将 `::ffff:a.b.c.d/n` 归一为 IPv4 网段，`is_trusted_proxy` 同时匹配原始与归一化地址；`client_ip` 无 XFF/不可信路径也返回规范化后的对端地址，保证限速/审计键一致。
  - `_short_value`（`outreach/lookup_providers.py`、`leads/search_providers.py`）改为先截断 80 字符再清洗 C0+DEL+C1+Unicode 行分隔符（U+2028/U+2029/U+0085）+bidi 控制符。
  - `Dockerfile` CMD 先用 `tr -d '[:space:]'` 去除空白再转小写判断 `HRP_SKIP_MIGRATE`。
  - CI 运行时路径：`test-postgres` 增加真实 PG `migrate_safe` 冒烟；`production-check-and-proxy` 增加 `run_case trusted_cidr 8773 '127.0.0.0/8' 200`；`docker-smoke` 实际启动容器等 `healthy`、校验 301/400 与迁移/跳过迁移路径。
  - 全重复批次不保存/不覆盖 `raw_text`：按既有「仅首条新导入保存」语义保留、未改存储行为，用测试固化（单条 `description` 仍完整）；是否符合预期待产品确认。
- 验证基线：Django 全量 **615 passed**（原 564 + 本轮新增 51 条）；`ruff check` / `ruff format --check`（174 files）/ `mypy hrp config`（166 sources）/ `manage.py check`（0 issues）/ `makemigrations --check`（No changes）全绿。
- 真实 PostgreSQL 17 冒烟通过：`migrate_safe --noinput` 建表并应用 59 条迁移，`--no-input` 幂等输出 `No migrations to apply.`；持锁场景下 `HRP_MIGRATE_LOCK_TIMEOUT=1` 约 1 秒内失败退出（`CommandError: 等待数据库迁移锁超时（1 秒）…`）并输出等待提示。
- 本地 Docker 镜像构建与容器冒烟通过（`hrp:round4-ci`）：镜像健康状态 `healthy`、默认 CMD 日志含 `Apply all migrations`、`Host: hrp.example.com` → 301、`Host: 127.0.0.1:8000` → 400；跳过迁移容器（`HRP_SKIP_MIGRATE=" TRUE "` + `GUNICORN_BIND=0.0.0.0:18000`）监听 18000、无迁移日志、`python -m hrp.healthcheck` 成功且返回 301；临时容器均已清理。
- 本地 gunicorn CIDR 白名单冒烟通过：不可信网段伪造 `X-Forwarded-Proto` → 301；`127.0.0.1,::1` → 200；`127.0.0.0/8` → 200。
- 未改动：git 历史、`LICENSE`、README 历史截图、§4.6 已声明保留项（crawler fetcher、admin URL validator、行锁缺口、SMTP 事务内发送、F11/F12/F3、历史文档旧值等）。

## 2. 逐项状态

| 项 | 状态 | 落点与要点 | 验证 |
|---|---|---|---|
| §4.1 [Medium] `HEALTHCHECK` 判据与端口写死 | 已修 | 新增 `django/hrp/healthcheck.py`：解析 `GUNICORN_BIND`（`host:port`、`[::]:port`、`unix:/path`，缺省 `0.0.0.0:8000`）；`Host` 取 `DJANGO_ALLOWED_HOSTS` 首项（去前导点；`*`/缺省回退 `example.com`）；仅 `200 <= status < 400` 成功。`Dockerfile` 改用 `CMD ["python", "-m", "hrp.healthcheck"]` 并同步注释。`docker-smoke` 实际运行容器等 `healthy`、默认 CMD 日志含迁移、允许 Host 301/错误 Host 400；第二容器验证跳过迁移与自定义端口健康检查 | `tests/test_healthcheck.py`（200/301/302/399 通过，400/403/404/500 拒绝；Host 头；首项/缺省；Unix socket）；本地 `docker build` + 容器 `healthy`/301/400/healthcheck 实测 |
| §4.2 [Low] `.dockerignore` 未排除 `hrp/accounts/tests` | 已修 | `.dockerignore` 增加 `django/hrp/accounts/tests`；`docker-smoke` 断言 `/app/hrp/accounts/tests` 不存在、`/app/hrp/healthcheck.py` 存在 | 本地镜像静态检查通过；Dockerfile/CI 同步 |
| §4.3 [Medium] PDL 未提前截断候选上限 | 已修 | `lookup_providers.py` 新增 `MAX_PROVIDER_VALUE_CHARS = LOOKUP_VALUE_MAX + 1` 与 `_add_bounded_candidate`；HttpJson/PDL 统一提前去重、100 候选上限提前停止（PDL 达上限后不再遍历后续字段）；候选 `value` 上限 501 保留「超长候选被拒绝」语义，`label`/`source_url`/`evidence`/`provider` 按各自常量截断 | `tests/test_outreach_lookup_providers.py` 扩展控制字符清洗、截断前缀、PDL 提前停止、HttpJson+PDL 超长候选值参数化测试 |
| §4.4 [Medium] `migrate_safe` 锁等待无上限与解锁掩盖异常 | 已修 | `migrate_safe.py` 改用 `pg_try_advisory_lock` 每 0.5s 轮询；`HRP_MIGRATE_LOCK_TIMEOUT` 默认 60s（`0` 只尝试一次）；等待时输出提示；超时抛 `CommandError`；解锁 best-effort（异常/false 仅 warning，不覆盖原始异常）；`--no-input` 别名 | `tests/test_smoke.py`（锁轮询/等待日志/超时不迁移且不解锁/迁移异常仍解锁/解锁异常不掩盖原异常/解锁 false 告警/`--no-input`）；CI 真实 PostgreSQL 17 `migrate_safe` 冒烟（本地同命令实测通过） |
| §4.5 [Low] IPv4-mapped 网段与无 XFF 规范化 | 已修 | `login_throttle.py` 新增 `_normalize_network`（`::ffff:a.b.c.d/n` → IPv4 网段，`prefixlen >= 96`），`is_trusted_proxy` 同时匹配原始与归一化地址；`client_ip` 统一返回规范化后的对端地址 | `tests/test_login_throttle.py`（mapped IPv6 CIDR、`::/0`、无 XFF remote 规范化） |
| §4.5 [Low] `_short_value` 清洗范围与顺序 | 已修 | `outreach/lookup_providers.py`、`leads/search_providers.py` 的 `_short_value` 先截断 80 字符再正则清洗 C0+DEL+C1+Unicode 行分隔符+bidi 控制符 | `tests/test_leads_adapters.py`、`tests/test_outreach_lookup_providers.py` 扩展清洗/截断测试 |
| §4.5 [Low] Docker CMD 未 trim `HRP_SKIP_MIGRATE` | 已修 | `Dockerfile` CMD 先 `tr -d '[:space:]'` 再转小写匹配 `1|true|yes|on` | 本地容器 `HRP_SKIP_MIGRATE=" TRUE "` 实测无迁移日志；CI 第二容器同一断言 |
| §4.5 [Low] CI 未覆盖运行时路径 | 已修 | `test-postgres` 增加真实 PG `migrate_safe --noinput`/`--no-input`；`production-check-and-proxy` 增加 `trusted_cidr`（`127.0.0.0/8` → 200）；`docker-smoke` 增加实际容器运行与健康/状态码/跳过迁移/健康检查验证 | 本地等价命令全部通过（真实 PG 冒烟、gunicorn CIDR、容器运行）；CI 实跑见 §4.2 |
| §4.5 [Low] 全重复批次不保存 `raw_text` | 按既有语义保留（待产品确认） | 未改存储行为，按既有「仅首条新导入保存 `raw_text`」语义用测试固化；单条 `description` 仍完整；是否符合预期待产品确认 | `tests/test_leads_import.py` 新增全重复批次不新增/不覆盖 `raw_text` 语义测试 |
| 文档基线与索引同步 | 已修 | README 阶段表新增第四轮行、基线 564→615、目录注释 615；`django/README.md` 基线、CI 描述、健康检查与 `migrate_safe` 策略说明、整改记录清单；`.env.production.example` 标注 `DJANGO_ALLOWED_HOSTS` 首项用于探活 Host 与 `HRP_MIGRATE_LOCK_TIMEOUT`；`scripts/setup-local.sh` 基线 615；`docs/README.md` 索引与版本说明；`docs/decisions.md` 新增 D48；round3 记录中 `HEALTHCHECK` 口径加注说明已在第四轮修正 | `grep` 核对基线（仅历史文档保留旧值）；文档审阅 |

## 3. 变更文件

- **代码与部署**：`django/hrp/healthcheck.py`（新）、`Dockerfile`、`.dockerignore`、`django/hrp/workbench/management/commands/migrate_safe.py`、`django/hrp/accounts/login_throttle.py`、`django/hrp/outreach/lookup_providers.py`、`django/hrp/leads/search_providers.py`、`django/hrp/integrations/llm.py`（verifier 观察项补记：FakeLLM 触达正文句末标点去重）。
- **测试**：`django/tests/test_healthcheck.py`（新）、`django/tests/test_smoke.py`、`django/tests/test_outreach_lookup_providers.py`、`django/tests/test_login_throttle.py`、`django/tests/test_leads_adapters.py`、`django/tests/test_leads_import.py`、`django/tests/test_outreach_services.py`。
- **CI**：`.github/workflows/ci.yml`。
- **文档**：`README.md`、`django/README.md`、`django/.env.production.example`、`docs/README.md`、`docs/decisions.md`、`docs/reviews/2027-01-01-remediation-round3.md`、`docs/reviews/2027-01-01-remediation-round4.md`（本文件）、`scripts/setup-local.sh`。

## 4. 验证命令与结果

### 4.1 本地检查

```bash
cd django && HRP_DISABLE_LOCAL_ENV=1 uv run --frozen pytest -q
# → 615 passed

cd django && uv run --frozen ruff check --no-fix . && uv run --frozen ruff format --check . && uv run --frozen mypy hrp config
# → All checks passed! / 174 files already formatted / Success: no issues found in 166 source files

cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run --frozen python manage.py check
cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run --frozen python manage.py makemigrations --check --dry-run
# → System check identified no issues (0 silenced). / No changes detected
```

- **真实 PostgreSQL 17（本地 `postgres:17-alpine` 临时容器，tmpfs，无卷，端口 `127.0.0.1:55432`）**：
  - `migrate_safe --noinput` → `Apply all migrations: …` 全部 `OK`，`django_migrations` 59 行；
  - `migrate_safe --no-input` → `No migrations to apply.`；
  - 另开会话持有 `pg_advisory_lock(20261231)` 后运行 `HRP_MIGRATE_LOCK_TIMEOUT=1 migrate_safe --noinput` → 输出「等待其他实例完成数据库迁移…」并以 `CommandError: 等待数据库迁移锁超时（1 秒），请检查是否有其他实例正在执行迁移` 退出（exit 1）。临时容器已清理。
- **gunicorn 生产代理冒烟（本地，临时 SQLite `/tmp/hrp-r4-prod.sqlite3`）**：
  - `check --deploy` → `System check identified no issues (0 silenced).`；
  - `FORWARDED_ALLOW_IPS`/`HRP_TRUSTED_PROXY_IPS` 为 `10.255.255.0/24` → 伪造 `X-Forwarded-Proto: https` 返回 **301**；
  - 为 `127.0.0.1,::1` → **200**；为 `127.0.0.0/8` → **200**。临时文件已清理。
- **本地 Docker 镜像与容器冒烟**：
  - `docker build -t hrp:round4-ci .` 成功（`Config.Healthcheck` 为 `["CMD", "python", "-m", "hrp.healthcheck"]`）；
  - 静态检查：`/app/tests` 与 `/app/hrp/accounts/tests` 不存在、`/app/hrp/healthcheck.py` 存在、`id -u`=10001；
  - 默认 CMD 容器（占位密钥、`DJANGO_ALLOWED_HOSTS=hrp.example.com`、临时 SQLite、`REDIS_URL=redis://127.0.0.1:6399/0`）：健康状态 `healthy`、日志含 `Apply all migrations`、`Host: hrp.example.com` → **301**、`Host: 127.0.0.1:8000` → **400**；
  - 跳过迁移容器（同上 + `GUNICORN_BIND=0.0.0.0:18000` + `HRP_SKIP_MIGRATE=" TRUE "`）：监听 `0.0.0.0:18000`、无迁移日志、`python -m hrp.healthcheck` 成功且返回 301。临时容器由 trap 清理，未触碰预存 `hrp-*` 容器/卷，未读取 `django/.env`。

### 4.2 GitHub Actions

- 首次推送 `f23d3e7` 触发 run `53159066977`：`Lint, checks & tests (SQLite)`、`Tests (PostgreSQL)`（含真实 PG `migrate_safe --noinput`/`--no-input` 冒烟）、`.env.example copy smoke test`、`Production check & trusted proxy smoke`（含 `trusted_cidr`）4 个 job 成功；`Docker build & run smoke` 在 `docker logs … | grep -q` 处因 `set -o pipefail` 下 `grep` 提前退出触发 SIGPIPE（exit 141）失败。
- 已改为先将 `docker logs` 写入临时日志文件再 `grep`（`/tmp/hrp-smoke.log`、`/tmp/hrp-skip.log`），并在本地用相同 `set -euo pipefail` 脚本对 `hrp:round4-ci` 镜像复跑通过（`healthy`、301/400、跳过迁移与 `hrp.healthcheck` 均通过）。
- 修复提交 `b02ab42` 触发 run `53159324357`：全部 5 个 job 成功（`Lint, checks & tests (SQLite)`、`Tests (PostgreSQL)`（日志含 `migrate_safe` 首次迁移与 `No migrations to apply.`、`614 passed in 18.99s`）、`.env.example copy smoke test`、`Production check & trusted proxy smoke`、`Docker build & run smoke`（容器 `healthy`、301/400 与跳过迁移/健康检查通过））。

## 5. 未验证边界与未处理项

- **GitHub Actions 实跑**：本地等价命令均已通过；首次推送 run `53159066977` 暴露并修复了 `docker-smoke` 的 `pipefail` + `grep -q` SIGPIPE 问题（见 §4.2），修复提交 `b02ab42` 的 run `53159324357` 全部 5 个 job 成功。
- **真实云主机/公网 TLS 与真实外部服务**：未部署真实云主机、公网域名与 CA 证书；未调用真实 LLM/Bocha/PDL/Maigret/SMTP（与 fail-closed 设计一致，上线前需各自 smoke）。
- **§4.6 已声明保留项**：git 历史体积、`LICENSE` 专有、README 长图、`docs/reviews/` 历史截图索引、历史决策旧值（append-only）、crawler fetcher/admin URL validator/行锁缺口/SMTP 事务内发送/F11/F12/F3、CI badge 等均未在本轮范围。

## 6. 对应决策

见 [../decisions.md](../decisions.md) D48（第四轮审计整改：HEALTHCHECK 语义、migrate_safe 锁等待与外部响应边界）。

## 7. verifier 低优先级观察项补记（2027-01-01）

> 来源：后台 verifier 的安全/架构审计与 OC-1 独立走查（触达、自动查找）。以下 4 项为低优先级观察项；除第 1 项已修外，其余仅记录，不改历史记录与验收文档原文。

| 项 | 处理/状态 | 说明与验证 |
|---|---|---|
| FakeLLM 触达正文可能出现「。。」双句号 | **已修** | `django/hrp/integrations/llm.py` 拼装正文时先对 `fact_content[:80].rstrip()` 去除末尾句末标点（`。！？!?；;，,…`）再拼接「。结合…」，不改 80 字符截断与无事实分支；新增 `django/tests/test_outreach_services.py::test_fake_llm_outreach_body_has_no_double_period` 覆盖默认句号结尾、80 字符截断恰好落在「。」、以「！」结尾 3 种情形 |
| 重复错误类型与校验模块 | **保留（归入 F11 记录）** | `outreach/errors.py::OutreachError` 与 `leads/errors.py::LeadError` 仍为两份同形 `message/status` 类（`firstcall` 也有同类），部分校验/helper 跨 app 重复；后续随 F11 跨 app 边界重构统一 |
| 触达验收文档 §5 步骤 10 表述精度 | **仅记录（不改原文）** | `docs/outreach/使用与验收.md` 仅写「第 1 轮含 `data-touch-email-send-form`」，实测邮件轮为第 1/3/4 轮（`data-touch-send-form` ×4、`data-touch-email-send-form` ×3）；不影响验收，后续可按需精确 |
| F12 旧记录状态说明与 `make verify` 未入 CI | **仅记录（append-only 补充）** | `docs/reviews/2026-12-31-remediation.md` 的 F12 行仍写「`check --deploy` 未纳入 CI」，但第三轮已在 `production-check-and-proxy` 纳入；旧文件保持 append-only 不改旧行；另「`make verify` 5 个隔离脚本仍不在 CI」属 F12 剩余范围，在此补记 |
