# 决策记录（append-only）

> 只追加，不改旧行内容；被推翻时只把旧行「状态」改成 `被取代 → Dn`，再追加新行。
> 状态：`提议` / `已定` / `被取代 → Dn` / `废弃`

| # | 日期 | 决策 | 理由与依据 | 可逆性 | 状态 |
|---|---|---|---|---|---|
| D1 | 2026-12-26 | 新工程落在仓库内 `django/`；旧 `backend/`、`frontend/` 保留对照，不删不改、不 import | 用户拍板「仓库内新目录，旧代码暂留对照」；切换完成前删除属不可逆操作 | 可逆（删目录即回退） | 已定 |
| D2 | 2026-12-26 | 技术栈：Python 3.14 + Django 5.2.20 LTS + cookiecutter-django 2026.12.24（c05a986）+ django-unfold 0.113.0 + psycopg[binary] 3.3.11 | 方案 A1 选型（再对比报告 §7.2/§10.5 实跑）；`psycopg[c]` 无 pg_config 编译失败改 binary；模板默认 Django 6.0.11 显式降为 5.2.20 | 可逆（改 pyproject） | 已定 |
| D3 | 2026-12-26 | 本 phase `stageTarget=toolchain`：全蓝图 11 域模型 + 页面骨架 + 三把 UI 审计；不引入 Celery/Redis worker、前端构建链、Dockerfile（`use_docker=n`） | 用户拍板「全蓝图设计+页面骨架，业务闭环留后续 phase」；契约 #61 | 可逆 | 已定 |
| D4 | 2026-12-26 | 11 域 = 9 业务域（rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations）+ accounts + audit；行级 `data_scope` 直接作用 `cases.Case`，其余域经 `case` 外键继承可见性 | 避免在各域冗余 owner/team；范围仅 Case 有归属字段（设计 §3 域口径） | 可逆（后续可加字段） | 已定 |
| D5 | 2026-12-26 | 数据范围语义：`for_user` 1=仅本人、2=本组及子组∪本人、3=全部、superuser=全部、匿名=空；`team=None`+scope=2 退化为 scope=1；`bulk_update/delete_for_user` 只作用于可见行（过滤不可见 id 不抛错）；越权对象详情 403 并写 `permission_denied` 审计 | S-4 明确化；避免空指针 500 与对象不存在/无权混淆 | 可逆 | 已定 |
| D6 | 2026-12-26 | `AuditLog` 只追加：已有 pk 的 `save()`、`QuerySet.update/delete`、实例 `delete()` 均抛 `PermissionError`；`log_event` 对 `password/token/secret/api_key` 键脱敏；`user_login_failed` 只记 username 不记密码 | S-8；AC-3 负例 | 可逆 | 已定 |
| D7 | 2026-12-26 | 登录路由 `/login/`（`workbench:login`，Django `LoginView`）、`/logout/`（`workbench:logout`）；allauth `/accounts/` 保留不冲突；`LOGIN_URL="workbench:login"` | 解决设计 S-3 与计划路由冲突（评审指出）；统一 workbench 命名空间 | 可逆 | 已定 |
| D8 | 2026-12-26 | 工作台样式落 `django/hrp/static/workbench/css/{tokens,workbench}.css`；`hrp/workbench/templates/workbench/*.html`；视觉走 `ui-design`（enterprise-dense + workbench + 6 步进度轨 signature）；字体偏离 plex-family 用系统字体栈 | 离线环境不下载外网字体；UI-SPEC（AC-6..9）；评审指出静态路径冲突已统一 | 可逆 | 已定 |
| D9 | 2026-12-26 | DB 默认：`local`/`test` 未设 `DATABASE_URL` 时 SQLite（文件 / 内存）；`production` 保持 PostgreSQL 且缺 `DATABASE_URL`/`POSTGRES_DB` 启动即抛 `ImproperlyConfigured`；sites 0003 迁移序列更新仅 PostgreSQL 执行 | 测试/冷启动不依赖外部 PG（AC-1/OC-1）；SQLite 无序列 | 可逆 | 已定 |
| D10 | 2026-12-26 | `django/pyproject.toml` 的 ruff `lint.ignore` 追加 `COM812`（与 `ruff format` 冲突）；`django/tests/` 加 `__init__.py` 与 `ALLOWED_HOSTS` 测试默认 | ruff formatter 官方建议；管理命令渲染快照用 `SERVER_NAME=127.0.0.1` 避免 DisallowedHost | 可逆 | 已定 |
