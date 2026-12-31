# 2027-01-01 第三轮审计整改记录

> 针对第三轮外部复核（对象 `echocc00/hr-p@1699301d`）的 §4.1 High、§4.4 Medium 与 §4.2/§4.5/§4.6 低项。外部报告原文不纳入公开仓库；本记录只写本项目整改事实、验证命令/结果与未验证边界。相关决策见 [../decisions.md](../decisions.md) D47。

## 1. 结论摘要

- **§4.1 High（fail-closed 下两条主链路 500）已修**：`match_lead` 捕获搜索/LLM 工厂的 `SearchError`/`LLMError` 并映射为 `LeadError(msg, 502)`；`generate_sequence` 映射为 `OutreachError(msg, 502)`；公开搜索 `_collect_search_hits` 把搜索工厂调用纳入 `SearchError`/通用异常捕获并写入可读错误。补了 `ALLOW_FAKE_PROVIDERS=False` 下的两个 POST 视图、两条服务链路与 `public_web` 查找测试（5 条），并在生产设置容器内实测返回可读 502 文案。
- **§4.4 Medium（批量导入写放大）已修**：`import_posts` 仅在该批次首条新导入线索保存 `raw_text`（单行上限 20000 字符，超出带截断标记），后续行为空；`raw_payload` 单字符串值上限 4000 字符（副本截断）。新增「200 行 × 大原文」测试：原输入约 1.9MB 时总 `raw_text` 存储 ≤ 上限+截断标记、仅 1 行非空、`raw_payload` 总量受控，结构化 `description` 仍完整保留。
- **§4.2 / §4.5 / §4.6 低项已修**：README TTL 360s / Fake 本地与生产区分 / 配置措辞；`django/README.md` 部署代码块重复 `cd django`、实测标题与可信代理白名单警告；历史迁移手册历史 banner + 1 处断链修复；三份验收文档顶部加 2026-12-28 历史快照说明；D46 边角（链接抓取 JSON 严格来源校验）；可信代理 IPv4-mapped IPv6、错误文案控制字符清洗、第三方候选上限提前截断、URL 导入逐链接提前条数检查、`fake_providers_allowed` 缺省收紧；Dockerfile 非 root/HEALTHCHECK/基础镜像与 uv 镜像 digest pin/`migrate_safe` advisory lock/truthy `HRP_SKIP_MIGRATE`/排除 tests；CI 权限、超时、action pin 升级、生产 `check --deploy` + gunicorn 代理冒烟与 Docker 构建/运行冒烟。
- 验证基线：Django 全量 **564 passed**（原 546 + 本轮新增 18 条）；`ruff check` / `ruff format --check`（172 files）/ `mypy hrp config`（165 sources）/ `manage.py check`（0 issues）/ `makemigrations --check`（No changes）/ 5 个隔离金路径脚本（20/19/14/18/14 checks）全绿；Markdown 相对链接扫描 0 处断链。
- 本地 Docker 镜像构建 + 隔离 PostgreSQL 17 / Redis 容器冒烟通过：`migrate_safe` 自动迁移、`collectstatic`、非 root 运行、健康检查 healthy、默认白名单伪造 XFP 返回 301、可信代理 XFP 返回 200（含 CSP/HSTS）、生产默认 fail-closed 可读报错（两条主链路 502）、`HRP_SKIP_MIGRATE=TRUE` 跳过迁移、`docker stop` 优雅退出（exit 0）；本轮自建容器/网络/镜像已清理，未触碰预存 `hrp-*` 容器与卷，未读取 `django/.env`。
- 未改动：git 历史（完整 clone 约 276MB）、`LICENSE`（专有）、README 嵌入长截图、§4.3 上轮保留项（crawler fetcher、admin URL validator、部分行锁、SMTP 事务内发送、F11/F12/F3 等）。

## 2. 逐项状态

| 项 | 状态 | 落点与要点 | 验证 |
|---|---|---|---|
| §4.1 [High] fail-closed 异常链返回可读错误（非 500） | 已修 | `leads/services.py::match_lead` 将 `get_search_provider()`/`get_llm_client()` 纳入 `try` 并捕获 `SearchError`/`LLMError` → `LeadError(message, 502)`；`outreach/services.py::generate_sequence` 捕获 `LLMError` → `OutreachError(message, 502)`；`outreach/lookup_public_web.py::_collect_search_hits` 把搜索工厂调用移入 `try`，捕获 `SearchError` 写可读 `公开搜索失败：…`；兼容 `LLMError` 无 `.message` 属性（统一 `getattr(exc, "message", None) or str(exc)`） | `tests/test_leads_views.py::test_match_post_fail_closed_returns_readable_502`（502 + 可读文案 + 零 run）、`tests/test_leads_matching.py::test_match_lead_maps_missing_llm_to_readable_502`、`tests/test_outreach_views.py::test_generate_fail_closed_returns_readable_502`、`tests/test_outreach_lookup_services.py::test_run_lookup_public_web_fail_closed_records_readable_config_error`、`tests/test_outreach_lookup_views.py::test_run_lookup_public_web_fail_closed_returns_readable_error`；容器内生产设置实测 MATCH/GENERATE 均 502 可读 |
| §4.4 [Medium] 批量导入原文写放大 | 已修 | `leads/services.py` 新增 `MAX_RAW_TEXT_CHARS = 20_000`、`MAX_RAW_PAYLOAD_VALUE_CHARS = 4_000`；`raw_text` 仅批次首条新导入行保存（超出截断加标记），后续行空；`raw_payload` 用副本截断超长字符串值（不修改解析结果）；文档同步原文存储边界 | `tests/test_leads_import.py::test_import_posts_stores_raw_text_once_per_batch`、`::test_import_posts_bounds_raw_storage_for_large_batch`（200 行 × 大原文：总 `raw_text` 受控、仅 1 行非空、payload 有界、description 完整） |
| §4.2 [Low] README 与部署文档残留 | 已修 | README 长任务表 TTL 300→360s；LLM/搜索行区分「本地/测试默认 Fake」与「生产 fail-closed」；安全默认值措辞修正（local/test 开发默认 `SECRET_KEY`、`seed_demo` 演示口令；`DATABASE_URL` 或 `POSTGRES_DB` 兜底）；`django/README.md` 部署代码块只 `cd django` 一次、命令改用 `migrate_safe`、标题改为已做 PG17/Redis 容器冒烟且说明真实反代/完整编排未演练；历史迁移手册顶部加历史 banner 并移除断链（改为说明本地 `.superpowers/` 不在仓库内） | 断链扫描 0；`grep` 核对 TTL/Fake/措辞/部署块；README 锚点与标题 slug 核对一致 |
| §4.6 [Low] 历史快照与措辞 | 已修 | `docs/outreach/使用与验收.md`、`docs/outreach/自动查找使用与验收.md`、`docs/leads/使用与验收.md` 顶部加 2026-12-28 历史快照说明（测试数/「不接真实 LLM/搜索」为当时口径，当前基线以 README 为准）；`docs/leads/使用与验收.md` 来源字段与原文边界同步 | 文档审阅 + 链接扫描 |
| §4.5 [Low] 边界细节 | 已修 | `login_throttle.py` 新增 `_normalize_ip`（`ipv4_mapped` 归一）用于 `is_trusted_proxy` 与 `_canonical_ip`；`lookup_providers.py`/`search_providers.py` 的 `_short_value` 用正则清洗控制字符后再截断；`HttpJsonContactProvider` 去重达到 100 候选即停止解析（超限畸形项不再让整源失败）；`link_import.fetch_url_posts` 逐链接检查 `MAX_IMPORT_ITEMS`；`runtime.fake_providers_allowed` 缺省改为 `False`；`django/README.md`、`.env.production.example`、`gunicorn.conf.py` 强调可信代理白名单只列真实反代、勿填整个容器网段 | `tests/test_login_throttle.py`（mapped 对端/转发跳 2 条）、`tests/test_outreach_lookup_providers.py`（控制字符清洗、上限后畸形项忽略 2 条）、`tests/test_leads_adapters.py`（Bocha 业务码控制字符清洗）、`tests/test_leads_url_import.py`（逐链接提前停止 1 条）、`tests/test_integrations_runtime.py`（缺省拒绝） |
| §4.6 [Low] D46 链接抓取 JSON 严格来源 | 已修 | `importers.parse_posts` 增加 `allow_plain_source_label: bool = True` 参数（手动导入默认保持方案 B）；`link_import._parse_page` 对抓取 JSON 传 `False`，纯文本来源严格 400，缺失来源仍回填页面 URL；文档与 D47 同步 | `tests/test_leads_url_import.py::test_fetch_url_posts_json_plain_source_label_rejected_strictly`、`::test_fetch_url_posts_json_missing_source_backfills_page_url` |
| §4.6 [Low] Dockerfile 维护项 | 已修 | 基础镜像 `python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0` 按 OCI image index digest 固定（2027-01-01 核验：Docker Hub tags API、registry manifest 原始字节 SHA-256 与 `Docker-Content-Digest` 一致）；uv 镜像 `ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f`（ghcr manifest list 核验）；`useradd --uid 10001 appuser` + `COPY --chown` + `USER appuser`；`HEALTHCHECK` 探测 `127.0.0.1:8000/login/`（2xx/3xx 视为存活）；CMD 使用 `migrate_safe --noinput`（PostgreSQL `pg_advisory_lock`/`unlock` 串行化多副本迁移），`HRP_SKIP_MIGRATE` 支持 `1/true/yes/on`（大小写不敏感）；`.dockerignore` 增加 `django/tests` | `tests/test_smoke.py`（SQLite 执行与 PostgreSQL 锁顺序/解锁 2 条）；本地 `docker build` + 容器内 `id -u`=10001、无 `/app/tests`、无 `.env`、`manage.py check` 0 issues、镜像 Healthcheck 配置存在；PG17 容器实测自动迁移与 `HRP_SKIP_MIGRATE=TRUE` 跳过 |
| §4.6 [Low] CI 维护项 | 已修 | `.github/workflows/ci.yml` 顶部 `permissions: contents: read`；各 job 增加 `timeout-minutes`（15/20/10/15/25）；action 升级到 Node 24 版本并按 commit SHA 固定（`actions/checkout` v5 `fbc6f399…`、`astral-sh/setup-uv` v7 `d0cc045d…`）；新增 `production-check-and-proxy`（生产 `check --deploy` + 生产设置 SQLite 迁移/静态收集 + gunicorn 双白名单代理冒烟）与 `docker-smoke`（构建 + 非 root/tests 排除/健康检查校验 + 容器内 `manage.py check`） | YAML 解析校验（5 job、permissions、timeouts）；本地等价命令全部通过：`check --deploy` 0 issues；gunicorn 不可信 peer 伪造 XFP=301、可信=200；`docker build` 与容器 check 通过 |
| 文档基线与索引同步 | 已修 | README 当前基线 546→564、阶段表新增第三轮行、整改记录链接；`django/README.md` 基线 564 与整改记录清单；`scripts/setup-local.sh` 基线 564；`docs/README.md` 索引与版本说明；`docs/decisions.md` 新增 D47 | `grep` 核对基线；断链扫描 0 |

## 3. 变更文件

- **服务与边界**：`django/hrp/leads/services.py`、`django/hrp/leads/importers.py`、`django/hrp/leads/link_import.py`、`django/hrp/leads/search_providers.py`、`django/hrp/outreach/services.py`、`django/hrp/outreach/lookup_public_web.py`、`django/hrp/outreach/lookup_providers.py`、`django/hrp/accounts/login_throttle.py`、`django/hrp/integrations/runtime.py`、`django/hrp/workbench/management/commands/migrate_safe.py`（新）。
- **部署与 CI**：`Dockerfile`、`.dockerignore`、`.github/workflows/ci.yml`、`django/gunicorn.conf.py`、`django/.env.production.example`。
- **测试**：`django/tests/test_leads_views.py`、`test_leads_matching.py`、`test_leads_import.py`、`test_leads_url_import.py`、`test_leads_adapters.py`、`test_outreach_views.py`、`test_outreach_lookup_services.py`、`test_outreach_lookup_views.py`、`test_outreach_lookup_providers.py`、`test_login_throttle.py`、`test_integrations_runtime.py`、`test_smoke.py`。
- **文档**：`README.md`、`django/README.md`、`docs/README.md`、`docs/decisions.md`、`docs/reviews/2027-01-01-remediation-round3.md`（本文件）、`docs/leads/使用与验收.md`、`docs/outreach/使用与验收.md`、`docs/outreach/自动查找使用与验收.md`、`docs/迁移到Linux云主机.md`、`scripts/setup-local.sh`。

## 4. 验证命令与结果

### 4.1 本地检查与隔离金路径

```bash
cd django && HRP_DISABLE_LOCAL_ENV=1 uv run pytest -q
# → 564 passed in 15.96s

cd django && uv run ruff check --no-fix . && uv run ruff format --check . && uv run mypy hrp config
# → All checks passed! / 172 files already formatted / Success: no issues found in 165 source files

cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check
cd django && DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py makemigrations --check --dry-run
# → System check identified no issues (0 silenced). / No changes detected

make verify
# → skeleton 20 / firstcall 19 / lead_mining 14 / outreach 18 / outreach_lookup 14 —— 全 PASS
```

- 生产设置 `check --deploy`（假 env + SQLite URL + 长测试密钥）：`System check identified no issues (0 silenced).`
- gunicorn 生产代理集成（本地）：`FORWARDED_ALLOW_IPS` 与 `HRP_TRUSTED_PROXY_IPS` 同为不可信网段时伪造 `X-Forwarded-Proto: https` 返回 **301**；同为 `127.0.0.1,::1` 时返回 **200**。
- Markdown 相对链接扫描：0 处断链（含修复历史迁移手册 1 处）。

### 4.2 本地 Docker 镜像与真实 PostgreSQL 17 + Redis 容器冒烟

- **构建**：`docker build -t hrp-round3-smoke:local .` 成功；镜像内 `id -u`=10001（`appuser`）、无 `/app/tests`、无 `/app/.env`、`manage.py check` 0 issues、`Config.Healthcheck` 已配置。
- **隔离依赖**：专用网络 `hrp-r3-net`（`172.30.0.0/16`），`postgres:17-alpine`（tmpfs、无卷）与 `redis:7-alpine`（不持久化）；未触碰本机已有 `hrp-*` 容器与卷；应用容器映射 `127.0.0.1::8000`。
- **启动迁移与健康**：默认 CMD 输出 `Apply all migrations: …` 与逐条 `Applying … OK`（`migrate_safe` 在 PostgreSQL 上持 advisory lock）、`169 static files copied to '/app/staticfiles', 489 post-processed.`、gunicorn 2 workers；容器健康检查状态 `healthy`。
- **默认代理白名单**：宿主机经 Docker 网桥对端（不在默认 `127.0.0.1,::1`）访问 `/login/`：无 XFP **301**、伪造 `X-Forwarded-Proto: https` 仍 **301**。
- **可信代理（两处白名单均设为 `172.30.0.0/16`）**：带 XFP **200** 且返回 CSP 与 HSTS 头；无 XFP **301**。
- **生产默认 fail-closed**：容器内 `DEBUG False ALLOW_FAKE False TRUSTED ['127.0.0.1', '::1']`；`search_provider_status()` 返回可读提示（含 `HRP_ALLOW_FAKE=1`）；`get_llm_client()` 抛可读 `LLMError`；在容器内创建线索/触达目标后调用服务：`match_lead` → `LeadError` 502「未配置真实公开搜索服务…」、`generate_sequence` → `OutreachError` 502「未配置真实 LLM 网关…」。
- **跳过迁移 truthy**：`HRP_SKIP_MIGRATE=TRUE` 且数据库不可达的临时容器启动成功、日志无任何迁移记录、正常 `collectstatic` 并启动 2 workers。
- **优雅停止**：`docker stop -t 35` 对应用容器耗时 1 秒、`ExitCode=0`、`OOMKilled=false`。
- **基础镜像 digest 核验（2027-01-01 补充，通过本机 Docker 内部代理访问 Docker Hub 完成）**：
  - Docker Hub tags API（`hub.docker.com` 与 `registry.hub.docker.com` 两个入口）返回同一顶层 `digest`：`sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0`，`media_type` 为 `application/vnd.oci.image.index.v1+json`，含 16 个平台 manifest（`last_updated: 2026-12-23T14:07:49.873772Z`）。
  - 在容器内经 Docker Hub registry API 拉取 `library/python:3.14-slim` 的原始 manifest list（10,373 bytes），其响应体 SHA-256 与 `Docker-Content-Digest` 响应头均为 `sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0`，与 tags API 一致。
  - 本地 `docker pull python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0` 成功且 `Digest` 一致；`Dockerfile` 已改为 `FROM python:3.14-slim@sha256:6d1ef73b…`（保留 tag 便于阅读），本机镜像构建通过；`docker-smoke` CI job 会在每次推送时复核该 digest 可拉取与构建。
- **清理**：已删除本轮 `hrp-r3-*` 容器、`hrp-r3-net` 网络与 `hrp-round3-smoke:local` 镜像；未读取或修改真实 `django/.env`，冒烟使用临时假密钥与临时口令。

## 5. 未验证边界与未处理项

- **真实反向代理与真实外部服务**：未部署真实 nginx/Caddy 终止 TLS；容器冒烟以 `X-Forwarded-Proto` 请求头 + 两处白名单模拟反代；未调用真实 LLM/搜索/第三方服务，仅验证 fail-closed 可读错误与本地假网关/单测。
- **GitHub Actions 实跑**：推送提交 `78d50a6` 后触发 run `53015273378` 全部 5 个 job 成功（`Lint, checks & tests (SQLite)`、`Tests (PostgreSQL)`（日志 `564 passed in 11.37s`）、`Production check & trusted proxy smoke`、`Docker build & run smoke`、`.env.example copy smoke test`）；基础镜像 digest pin 提交 `b2fd2ef` 触发 run `53016971643` 全部 5 个 job 成功（`Docker build & run smoke` 32s，按 pinned digest 构建通过；`Tests (PostgreSQL)` 日志 `564 passed in 13.12s`）。
- **保留未改项**：git 历史约 276MB、`LICENSE` 专有、README 长截图（1440×6303）；§4.3 上轮保留项（crawler 抓取未复用 pinned/redirect-safe fetcher、admin ModelAdmin URL validator、`edit_touch`/`delete_fact`/`run_lookup` 行锁、SMTP 事务内发送、F11 架构重构、F12 模板覆盖率、F3 队列化）以及 `docs/reviews/` 约 245 处历史截图索引（docs/README 已声明）均未在本轮范围。

## 6. 对应决策

见 [../decisions.md](../decisions.md) D47（第三轮审计整改：fail-closed 异常映射、原文写放大边界、边界细节、Docker/CI 加固与文档同步）。
