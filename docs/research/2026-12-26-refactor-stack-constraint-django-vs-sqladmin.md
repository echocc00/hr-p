# 重构前技术栈硬约束复核与两方案详细对比（Django + Unfold vs FastAPI + sqladmin 自建）

> 日期：2026-12-26 ｜ 项目：hr-p ｜ 触发：用户决定从头重构，要求确认「技术栈硬约束是否还在」并详细对比两个候选方案
> 性质：选型调研 + 决策建议（本文件不改代码；P0/P1 修复另见 `docs/research/2026-12-26-framework-selection.md` §10）
> 证据截止：2026-12-26（来源见 §9）
> **前提提示**：本文推荐方案 B 的前提是「保留并复用现有 coach 业务 + Vue3 前端」；用户随后表示可完全从头、旧代码一行不保留，该前提下的再对比与结论翻转见 `docs/research/2026-12-26-refactor-from-scratch-recompare.md`。（另：本文 §3/§4 对 sqladmin「无 RBAC/审计」的描述已按 0.34.0 实测更正，见新文档 §2/§4。）

## 0. 结论先行

1. **硬约束没有消失，但范围要分清**：重构后仍然成立的硬约束是「**Python 业务生态（ASR/简历解析/LLM 编排）+ PostgreSQL + Linux 云主机部署 + 20–50 人内部系统的权限/审计隔离**」；「**FastapiAdmin 底座**」不是硬约束（就是要换掉的）；「FastAPI / SQLAlchemy / Alembic / Pydantic」是上一轮的选型结果，可以重选；「Vue3 + Element Plus」可换但**强烈建议保留**（已有 242 个 vue 文件 / 100,128 行前端代码、17 个 coach 文件 / 5,799 行、11 个 coach spec）。
2. **对比结论：当前仓库重构推荐方案 B（FastAPI 官方生态 + SQLAlchemy 2 + Alembic + sqladmin + 自建最小 RBAC/审计 + 保留 Vue3）**，粗估 4–6 周（含底座重写与回归）。
3. **方案 A（Django 6 + cookiecutter-django + Unfold）是「从零新项目 / 愿意放弃现有业务代码与 Vue3」时的好答案，不是本仓库的好答案**：现有 coach 101 个 py / 14,538 行 + 51 个路由 + 14 个表模型 + 42 个测试文件几乎全部要按 Django ORM/视图重写；保留 Vue3 也要重做 API/认证/权限对接，粗估 6–10 周；放弃 Vue3 改用 Unfold admin 则连交互式 AI 工作台（首轮 20 点 + 判定回填、诊断、rubric、录音）一起重做，粗估 3–5 个月。
4. **一句话**：重构要做的是「**换底座**」而不是「**换语言 / 换前端 / 换 ORM**」。方案 B 是最小充分重构；方案 A 是另一个项目的答案——除非你明确想放弃 Vue3 工作台、接受 Django 模板/Unfold admin 的交互形态并愿意重写业务层。

---

## 1. 问题、旧约束与当前仓库实况

### 1.1 用户的原始约束（旧文档原文）

| 约束 | 原文 / 位置 | 当时的定性 |
|---|---|---|
| 使用规模 | 20–50 人，多小组、多城市；需要小组级数据隔离 + 审计留痕；不做多租户 SaaS | `docs/wheel-first-方案-20261125.md:32` |
| 数据合规 | 可上云，但敏感字段需脱敏；留「模型网关 + 脱敏中间件」，不做全离线 | 同上 `:33` |
| 部署形态 | 形态 B（云托管），macOS 开发 → Linux 云主机；一切配置外置 | 同上 `:752`、§15.2 |
| 技术栈 | **用户未指定 → 文档选定**：Python 后端 + Vue3 前端 + PostgreSQL + 可插拔模型接入；理由：FunASR / 简历解析 / AI 编排都是 Python 生态，单一语言运行时降低运维复杂度 | 同上 `:49-51` |

> 关键事实：**技术栈是「文档选定」而非用户明令**（原文「用户未指定 → 本文档选定」），所以重构时它可以重选——但原有「使用规模、数据合规、部署形态」是用户口径的硬约束。

### 1.2 当前仓库实况（2026-12-26 实测）

| 项 | 数值 | 取证命令 |
|---|---|---|
| 后端源码 | `backend/app` 360 个 py / 50,640 行 | `find backend/app -name "*.py" \| xargs wc -l` |
| 前端源码 | `frontend/web/src` 242 个 vue；vue+ts 共 100,128 行 | `find … -name "*.vue" -o -name "*.ts"` |
| coach 业务 | 101 py / 14,538 行；**51 个路由装饰器**；**14 个表模型**；**42 个 coach 测试文件** | `grep -rhn "Router\.\(get\|post…\)(" …`、`__tablename__` 计数 |
| coach 前端 | 17 个文件 / 5,799 行（9 个 API ts + 8 个 vue）；11 个 coach spec（全前端 27 个 spec） | `find frontend/web/src -path "*module_coach*"` |
| 数据库迁移 | `backend/app/alembic/versions` 20 个迁移 | `ls … \| wc -l` |
| 底座解耦现状 | P1-1 后 coach 74 个文件 167 处 `from app.<底座>` 已收敛到 `common/core_adapter.py`；守卫测试 `test_coach_core_isolation.py` | 本轮改动 |

---

## 2. 重构后「技术栈硬约束」是否还存在？——逐项判定

| 约束 / 选型 | 性质 | 重构后是否仍存在 | 说明 |
|---|---|---|---|
| Python 后端（ASR + 简历解析 + LLM 编排） | **业务硬约束** | **是** | 本地 FunASR、pypdf/python-docx、LiteLLM 网关、现有 14.5k 行领域代码都在 Python 生态；换语言 = 全部重写 |
| PostgreSQL | **业务硬约束（建议保留）** | **是** | JSONB / 后续 pgvector / 事务一致性；Linux 官方镜像；旧方案明确 PG 优先 |
| Linux 云主机部署 + 配置外置 + 可迁移 | **业务硬约束** | **是** | 用户第 4 条约束；macOS 只做开发机 |
| 20–50 人内部系统 + 小组级数据隔离 + 审计留痕 | **业务硬约束** | **是** | 决定权限模型（用户/角色/部门/data_scope/操作日志）必须有 |
| 敏感字段脱敏 + 模型网关 | **业务硬约束** | **是** | 合规要求；架构上保留网关/脱敏中间件 |
| 已交付业务能力（案件/简历/诊断/callprep/firstcall/rubric/feedback/metrics 等 9 个模块） | **范围约束** | **是** | 重构可改内部实现，但能力清单不缩（firstcall 已过 pilot_kit 阶段门） |
| Vue3 + Element Plus 前端 | **强偏好（可换，代价高）** | **建议保留** | 242 vue / 100k 行 / 17 coach 文件 / 5,799 行 / 11 coach spec；换 React 需重写或长期双栈 |
| FastapiAdmin 底座 | **旧选型结果** | **否（要换掉的）** | 安全与成熟度问题见前一份调研；重构的直接动因 |
| FastAPI | **旧选型结果** | **可重选** | 换 Django 也满足 Python 硬约束 |
| SQLAlchemy 2 + Alembic | **旧选型结果** | **可重选** | 换 Django ORM 也可；保留则 coach 业务层可直接复用 |
| Pydantic v2 | **旧选型结果** | **可重选** | Django 可用 django-ninja 保留 Pydantic；DRF 则换 serializer |
| 代码生成器 / CRUD admin | **旧选型结果** | **否** | 自建/第三方 admin 视图（sqladmin/Unfold）替代 |

**明确回答**：重构**不会**让技术栈硬约束消失，但「硬约束」只到上述前 6 行（业务生态、数据、部署、权限审计、合规、业务范围）。**方案 A 的 Django 完全满足这些硬约束**；真正阻止方案 A 的不是硬约束，而是**现有 101 py/14,538 行 coach 业务 + 242 vue 前端资产的复用成本**。换句话说：如果决定「放弃 Vue3 工作台 + 重写全部 coach 业务代码」，方案 A 成立；否则方案 B 更理性。

---

## 3. 两方案的定义与技术栈组成

### 方案 A：Django 6.x + cookiecutter-django + Unfold

| 层 | 组成 | 一手事实 |
|---|---|---|
| 脚手架 | `cookiecutter/cookiecutter-django` | README：Django 6.0、Python 3.14；12-Factor 配置、自定义 user model、django-allauth 注册、默认安全（SSL）、Docker Compose + Traefik、pytest 覆盖；可选：REST API（None / DRF / Django Ninja）、`use_async`、Celery/Flower、Sentry、Whitenoise、CI（GitHub Actions）、pre-commit；PostgreSQL 14–18 |
| ORM / 迁移 | Django ORM + Django migrations | 内置 |
| 认证 | `django.contrib.auth` + 自定义 User（cookiecutter 生成） | 内置 User/Group/Permission（模型级 add/change/delete/view） |
| 授权 | Django 内置权限 + `ModelAdmin.has_*_permission()`；对象级可用 `django-guardian`（Unfold README 列出的第三方集成） | Django 6.1 文档 + Unfold README |
| Admin / 内部管理 | **Unfold**（`django-unfold`）：基于 `django.contrib.admin` 的现代主题 + dashboards、filters、actions、inlines、第三方集成 | Unfold README：Django native、保留 models/permissions/conventions、支持 guardian/simple-history/import-export 等 |
| API | Django Ninja（Pydantic 复用，推荐）或 DRF（cookiecutter 可选） | cookiecutter README 的 rest_api 选项 |
| 异步 | Django async views + ASGI；ORM 有 `aget/acreate` 等异步接口；**官方文档明确「Transactions do not yet work in async mode」**，同步部分用 `sync_to_async` | Django 6.1 async 文档 |
| 前端 | 二选一：① 保留 Vue3 SPA（另建/新仓，对接 Django API）；② 放弃 Vue3，用 Django 模板 + Unfold admin 作为工作台 | — |
| 任务队列 | Celery/Flower（cookiecutter 可选）+ Redis | cookiecutter README |
| 许可 | 各组件 MIT/BSD 系（Django BSD-3、cookiecutter-django BSD-3、Unfold MIT；均 2026-12-26 GitHub API 实测） | GitHub API |

### 方案 B：FastAPI 官方生态 + SQLAlchemy 2 + Alembic + sqladmin + 自建最小 RBAC

| 层 | 组成 | 一手事实 |
|---|---|---|
| 框架 | FastAPI + Uvicorn + Pydantic v2 | 官方生态；本仓库已用 |
| ORM / 迁移 | SQLAlchemy 2.0 async + Alembic（保留现有 20 个迁移） | 本仓库已用 |
| 认证 | 自建 JWT 登录（或可选 `fastapi-users` 6,271★ MIT，2026-11-18 更新）；沿用现有 `AuthSchema` 契约语义 | fastapi-users GitHub API |
| 授权（自建最小 RBAC） | 用户 / 角色 / 部门 / 用户角色 / 角色数据范围（`data_scope` 1 仅本人 / 2 本部门及以下 / 3 全部）/ 菜单 / 权限串 / 操作日志；以及业务层 `scoped_crud()` 的显式数据范围（沿用 coach 现有实现） | 旧底座已有形状，自建时保留同语义即可 |
| Admin / 内部管理 | **sqladmin**（`sqladmin[auth]`）：SQLAlchemy sync/async 引擎、FastAPI/Starlette 集成、WTForms、Tabler UI、可选 itsdangerous 会话认证；0.34.0 起另有 `AuthorizationBackend` / `contrib.rbac`（仅 admin 视图级组权限）与 `DBAuditBackend`（admin CRUD 的 best-effort 审计），但**不带 User/密码/登录，也不覆盖业务 API 权限/菜单/data_scope** | sqladmin README、0.34.0 文档与 wheel 实测、GitHub API：2,877★、BSD-3、2026-12-14 更新 |
| 业务 API / 前端 | 保留 FastAPI 路由 + Pydantic schema + 现有 Vue3 + Element Plus 前端（API 契约不变） | 本仓库现状 |
| 异步与 LLM | 原生 async（FastAPI + async SQLAlchemy + httpx/OpenAI 兼容客户端）；现有 `llm/client.py` 可复用 | 本仓库现状 |
| 任务队列 | 沿用现状/可选轻量后台任务；不引入 Django + Celery 全套 | — |
| 许可 | FastAPI MIT、SQLAlchemy MIT、Alembic MIT、sqladmin BSD-3 | GitHub API |

> **关键区别**：sqladmin 是「内部数据维护的 admin 视图库」——0.34.0 已带 admin 视图级组 RBAC 与可选审计后端，但不带 User/密码/登录、也无业务 API 层的角色/菜单/data_scope/业务审计（详见 `2026-12-26-refactor-from-scratch-recompare.md` §2/§4），所以方案 B 的「自建」仍主要落在**登录/用户 + 业务层 RBAC + 操作日志 + 菜单/权限接口**这几块（估计 2–4 周）；而 **Unfold 是 Django 的完整 admin 体系**（基于 django.contrib.admin 的模型权限 + ModelAdmin），开箱更全，但前提是业务用 Django。

---

## 4. 详细对比矩阵

| 维度 | 方案 A：Django + cookiecutter + Unfold | 方案 B：FastAPI + sqladmin + 自建 | 对本项目的含义 |
|---|---|---|---|
| **开发模型** | Django 全家桶（models/views/templates/admin/ORM），约定优先；大量后台 CRUD 免写 | FastAPI 显式路由 + Pydantic schema + service 层；CRUD/权限自建 | 方案 B 与现有 coach 代码风格一致（controller/service/schema/crud 分层），迁移直接 |
| **认证** | 内置 `django.contrib.auth` + django-allauth（cookiecutter 生成自定义 User） | 自建 JWT 或 fastapi-users | 方案 A 少写代码；方案 B 保留现有 JWT/前端登录逻辑 |
| **授权（模型级）** | 内置 add/change/delete/view 权限 + Group/Permission；**开箱最强** | 少量自建（角色-权限串映射） | 本项目不是纯后台 CRUD，还要对象级/数据范围 |
| **授权（数据范围/对象级）** | Django 默认无行级；`ModelAdmin.has_*_permission()` 可定制，或 `django-guardian` | 自建 `data_scope`（现有 coach `scope.py`/`scoped_crud()` 语义已实测）+ 适配层 | 两者都要自定义；方案 B 可原样复用 coach 已跑通的 1/2/3 数据范围实现 |
| **后台/管理界面** | Unfold：现代 Tailwind admin、dashboard、filters、actions、inlines、第三方集成；**最强开箱** | sqladmin：Tabler UI、ModelView、WTForms、可选会话认证；0.34 起有 admin 视图级 RBAC（`contrib.rbac`）与可选审计后端；**无 User/登录实现、无业务 API 权限/菜单/工作台** | 方案 A 的 admin 更漂亮；但本项目主界面是 Vue3 工作台（firstcall 20 点、诊断、rubric），Unfold 不能替代这些交互 |
| **API 层** | Django Ninja（Pydantic）或 DRF（可选）；需新写全部路由/schema/权限适配 | 现有 FastAPI 路由 + Pydantic schema 不动 | 方案 B 零重写；方案 A 重写 51 个 coach 路由 |
| **异步 / LLM 编排** | async views + ASGI；ORM 有 async 方法，但**async 模式下事务尚未支持**（官方文档），混合 sync 需 `sync_to_async`；长任务走 Celery | 原生 async：async SQLAlchemy + httpx/OpenAI 客户端；现有 LLM 客户端直接复用 | 项目核心是大量 LLM/ASR 调用 + 事务写库（firstcall/verdict 等）；方案 B 的异步模型更直接，方案 A 需处理 async/sync 桥接与事务限制 |
| **前端** | 保留 Vue3 → 需新建/调整 API、认证（Session/CSRF 或 JWT）、CORS；放弃 Vue3 → 用 Django 模板 + Unfold，重写 8 个 coach 页面 + 11 个 spec 及大量交互 | **原样保留** Vue3 + Element Plus、API 契约不变（登录/菜单接口按新底座换实现） | 这是最大分水岭：方案 B 前端 0 重写；方案 A 要么重写前端，要么双框架/双认证体系 |
| **现有 coach 业务复用** | 101 py / 14,538 行 / 14 模型 / 51 路由 / 42 测试文件几乎全部重写（ORM/视图/schema/权限/测试全换）；仅纯逻辑（prompt、rubric 解析、业务规则）可复制 | 复用 ~绝大多数（models/schemas/services/controllers/tests 保留；仅 `core_adapter.py` 换实现） | 实测：P1-1 已把 167 处底座导入收敛到单一适配层；方案 B 只需重写该适配层 |
| **测试迁移** | 42 个 coach 后端测试需重写（fixtures/ORM/Client 全变） | 42 个 coach 测试保留，改 `conftest`/数据库 fixture（SQLite/PG）与适配层即可 | 方案 B 省大量回归风险 |
| **安全默认** | Django 内置 CSRF、admin 权限、密码哈希；cookiecutter「Secure by default」、django-allauth；生态安全响应成熟（Django 6.x） | 自建 RBAC/认证的安全责任在自己；sqladmin 需正确配置认证与管理员权限；但组件更少、攻击面可控 | 方案 A 安全默认更好；方案 B 需把认证/授权/审计认真设计并测试（可参考现有 coach 权限实现） |
| **运维/部署** | cookiecutter 自带 Docker Compose + Traefik + Whitenoise/S3 + Sentry 等（可选）；Celery/Redis 需部署 | 现有 Docker Compose + Nginx 保留；无 Celery；组件更少 | 两者都能落 Linux 云主机；方案 A 需要再学/维护 Django 部署栈 |
| **许可** | Django BSD-3、cookiecutter-django BSD-3、Unfold MIT | FastAPI/SQLAlchemy/Alembic MIT、sqladmin BSD-3 | 均合规 |
| **生态/长期维护** | Django 生态最成熟；13,650★ cookiecutter-django（2026-12-26 有更新）；Unfold 3,802★、MIT、2026-12-25 更新 | FastAPI/SQLAlchemy 均为一线；sqladmin 2,877★、BSD-3、2026-12-14 更新；自建底座代码量小、可读可控 | 方案 A 社区更大；方案 B 自建面可控 |
| **学习曲线** | Django 约定 + Unfold 定制 + async/事务限制 | FastAPI/SQLAlchemy 团队已熟（已有代码） | 团队对 FastAPI/SQLAlchemy 已上手（1 个月 177 commits） |
| **迁移成本（粗估）** | 保留 Vue3：**6–10 周**；放弃 Vue3 用 Unfold：**3–5 个月** | **4–6 周**（底座 2–4 周 + 业务适配/回归 1–2 周） | 见 §5、§6 |

> 评分与工期为**主观判断/粗估**，不是实测排期；用于方向决策，落地前需按模块拆 WBS。

---

## 5. 迁移成本拆解（按现有资产推算）

### 方案 B 的 WBS（粗估 4–6 周）

| 阶段 | 内容 | 粗估 |
|---|---|---|
| B1 新底座骨架 | `app/main.py`（FastAPI）、配置、DB session、响应/异常/分页、日志、健康检查 | 2–3 天 |
| B2 自建最小 RBAC | 用户/角色/部门/用户角色/data_scope/菜单/权限串/登录 JWT/刷新/登录限流/操作日志；权限解析依赖 `AuthPermission` 语义保持；模型与迁移 | 7–12 天 |
| B3 适配层重写 | 重新实现 `module_coach/common/core_adapter.py` 提供的 30+ 个符号（`AuthSchema`/`CRUDBase`/`Permission`/`ResponseSchema`/`OperationLogRoute`/`db_getter`/`AuthPermission`/`BaseSchema`/`UserMixin`/`DateTimeStr` 等）对接新底座 | 3–5 天 |
| B4 迁移 coach 业务 | 复制 101 py 业务 + 14 模型 + 20 迁移（或新建 baseline + 数据迁移）；跑 42 个 coach 测试 + 11 个前端 spec | 3–5 天 |
| B5 sqladmin 管理视图 | 仅管理员可访问 `/admin`（会话认证 + 权限）；注册用户/角色/部门/字典等 ~10 个 ModelView | 2–3 天 |
| B6 前端与金路径回归 | 登录/菜单/权限接口按新底座对接；`verify_firstcall_flow.sh`、`verify_skeleton_flow.sh` 全绿 | 2–4 天 |
| **合计** | | **约 4–6 周（单人全职，含缓冲）** |

### 方案 A 的 WBS（粗估 6–10 周 / 放弃 Vue3 则 3–5 个月）

| 阶段 | 内容 | 粗估 |
|---|---|---|
| A1 cookiecutter 生成 + Unfold 接入 | `uvx cookiecutter https://github.com/cookiecutter/cookiecutter-django`（Django 6.0 / Python 3.14；PostgreSQL；rest_api=Django Ninja 或 DRF；use_async=y；Celery 可选）；装 django-unfold + ModelAdmin | 2–4 天 |
| A2 领域模型迁移 | 14 个 coach 表 + 用户/权限/审计等表 → Django ORM 模型 + Django migrations（现有 20 个 Alembic 迁移逻辑要重做/合并） | 7–10 天 |
| A3 业务逻辑与 API 重写 | 51 个 coach 路由 + services + schemas → Django Ninja/DRF；LLM/ASR 异步链路接 async 视图（注意 async 事务限制）或 Celery | 3–5 周（保留 Vue3 情况下） |
| A4 权限/数据范围 | Django Group/Permission 映射 + ModelAdmin.has_*_permission + 行级 data_scope 自实现（guardian 或自定义 manager） | 5–8 天 |
| A5 前端 | 保留 Vue3：改 API 基址/认证/CSRF；或放弃 Vue3：用 Django 模板/Unfold 重写 8 个 coach 页面 + 11 个 spec | 保留：1 周；放弃：6–10 周 |
| A6 测试重写与回归 | 42 个 coach 测试改写成 Django/pytest-django；金路径脚本重跑 | 1–2 周 |
| **合计** | 保留 Vue3：**约 6–10 周**；放弃 Vue3：**约 3–5 个月**（粗估，含缓冲） | |

> 方案 A 的「3–5 个月」与上一份调研的 3–6 个月口径一致；方案 B 的 4–6 周为「只换底座、复用业务与前端」的估算。

---

## 6. 什么时候选哪个（决策规则）

**选方案 B（推荐，当前仓库）**，如果：

- 想尽快摆脱 FastapiAdmin 的安全/成熟度问题，但不推翻已验证的业务与前端；
- 保留 Vue3 + Element Plus 的 AI 工作台（firstcall 20 点、诊断、rubric、录音、工作台等交互）；
- 复用 101 py / 14,538 行 coach 业务代码与 42 个测试、11 个 coach spec；
- 接受自建一个小而可控的 RBAC/审计（约 2–4 周）并自己承担其安全责任。

**选方案 A（Django + cookiecutter + Unfold）**，仅当：

- 你愿意**放弃现有 Vue3 工作台**，接受 Django 模板/Unfold admin 的交互形态（或另起一套前端重写）；
- 或你愿意接受重写 101 py / 14,538 行业务代码与 42 个测试（约 6–10 周起，放弃前端则 3–5 个月）；
- 并且团队更熟 Django、未来后台/表单型 CRUD 占主导、更看重开箱的模型权限与 admin；
- 注意：cookiecutter-django README 当前对标 Django 6.0 / Python 3.14，本机开发用 Python 3.12——落地前需核对版本兼容；Django async 官方文档明确事务尚不支持 async 模式，LLM/长任务链路需按 async/sync 桥接或 Celery 设计。

**不推荐**：方案 A 只换后端保留 Vue3 的「混合半成品」——会同时背上 Django 与 Vue3 两套认证/CSRF/CORS 复杂度，却拿不到 Unfold 的全量收益；若选 A 就明确「前端也换 admin/模板」或「重写前端」，别双轨。

---

## 7. 重构目标形态建议（方案 B 蓝图）

1. **新底座**（从零、小而可控，不复制 FastapiAdmin 的 11 个系统子模块与 ops/生成器）：
   - `core/`：配置、数据库 session、统一响应/异常/分页、日志、JWT 认证、`AuthPermission` 依赖、操作日志装饰器/中间件；
   - `auth/`：用户、角色、部门、用户角色、角色数据范围、菜单、权限串（保留 `module_coach:*` 权限串命名，前端改动最小）；
   - `admin`：sqladmin `Admin(app, engine)` 仅管理员访问，注册用户/角色/部门/字典等维护视图；使用 `sqladmin[auth]` 会话认证或自建管理端登录。
2. **业务层**：直接迁入 `module_coach` 全部代码（101 py / 14 模型 / 51 路由 / 42 测试），只重写 `common/core_adapter.py` 对接新底座（P1-1 已做的解耦在此兑现）；Alembic 迁移链保留（若新库从零建基线，则需做一次数据迁移方案）。
3. **前端**：原样保留 `frontend/web` Vue3；只对接新的登录/菜单/权限接口（返回结构保持兼容）。
4. **验收**：42 个 coach 测试 + 11 个 coach spec + `verify_firstcall_flow.sh`（10 步）+ `verify_skeleton_flow.sh`；P0 安全回归（data_scope 越权测试、SECRET_KEY 生产校验）迁入新底座。
5. **不要**：再引入类似 FastapiAdmin 的大而全底座；不引入低代码平台；不再让业务模块直接 `import app.core`（守卫测试保留）。

---

## 8. 风险与未验证项

- 工期、复用比例、成本均为**粗估/判断**（基于 2026-12-26 的代码计数与公开文档），未做真实新底座原型验证。
- 未核验方案 A 的 `cookiecutter-django` 在 Python 3.12 / Django 6.0 下的实际生成结果（README 写 Django 6.0 / Python 3.14）。
- Django 6.1 async 事务限制来自官方文档；实际业务（firstcall 生成/落库、verdict 保存）在 async 视图下的改造量需做小样验证（spike）。
- 未核对 django-guardian 与 Django 6.x 的兼容性细节（仅从 Unfold README 得知其集成支持）。
- 未评估已有生产数据迁移（当前仓库以开发/试点数据为主，需用户确认是否有存量数据要迁）。
- 评分与工期是方向判断，不是承诺排期。

---

## 9. 来源

**本地一手（2026-12-26 实测）**
- `docs/wheel-first-方案-20261125.md:32`、`:33`、`:49-51`、`:752`（使用规模/数据合规/技术栈选定/部署形态）
- 仓库统计命令：`find backend/app -name "*.py" | xargs wc -l`（50,640 行 / 360 文件）；`find frontend/web/src -type f \( -name "*.vue" -o -name "*.ts" \) | xargs wc -l`（100,128 行）；`module_coach` 101 py / 14,538 行、51 路由装饰器、14 `__tablename__`、42 test 文件；`frontend/web/src` coach 17 文件 / 5,799 行、11 coach spec（全前端 27 spec）；`alembic/versions` 20 个迁移（均在 2026-12-26 实测）
- `backend/app/plugin/module_coach/common/core_adapter.py`（本轮 P1-1 适配层，167 处导入）
- `backend/tests/test_coach_core_isolation.py`（解耦守卫）

**外部一手（2026-12-26 抓取）**
- cookiecutter-django README：https://raw.githubusercontent.com/cookiecutter/cookiecutter-django/master/README.md
- django-unfold README：https://raw.githubusercontent.com/unfoldadmin/django-unfold/main/README.md
- sqladmin README：https://raw.githubusercontent.com/smithyhq/sqladmin/main/README.md
- Django 6.1 async 文档：https://docs.djangoproject.com/en/6.1/topics/async/
- Django 6.1 auth/permissions 文档：https://docs.djangoproject.com/en/6.1/topics/auth/default/
- GitHub API：`https://api.github.com/repos/cookiecutter/cookiecutter-django`（13,650★、BSD-3、2026-12-26 更新）、`/unfoldadmin/django-unfold`（3,802★、MIT、2026-12-25 更新）、`/aminalaee/sqladmin`（重定向至 `smithyhq/sqladmin`，2,877★、BSD-3、2026-12-14 更新）、`/fastapi-users/fastapi-users`（6,271★、MIT、2026-11-18 更新）
