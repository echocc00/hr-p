# 零代码保留前提下的再对比：Django + cookiecutter + Unfold vs FastAPI + sqladmin 自建

> 日期：2026-12-26 ｜ 项目：hr-p
> 触发：用户表示「完全接受从头开始，之前的代码可以一行不保留，以产品满足需求和稳定为目标，再对比下」
> 关系：前一份报告 `docs/research/2026-12-26-refactor-stack-constraint-django-vs-sqladmin.md` 的推荐（方案 B）建立在「复用现有 coach 业务 + Vue3 前端」的前提上；本文在该前提被拿掉后**重新计算**，并更正前文对 sqladmin 的一处过时描述。
> 性质：选型调研 + 决策建议；**本轮未改代码、未跑新框架原型**，所有工期为粗估（见 §8）
> 证据截止：2026-12-26（来源见 §9）

## 0. 结论先行

1. **前提一变，结论翻转：零代码保留 + 以产品满足需求和稳定为目标时，推荐方案 A —— Django（cookiecutter-django + Unfold）+ 服务端渲染工作台（Django 模板 + HTMX + Alpine）+ 后台任务 worker（Celery 或 Django Tasks 后端）+ PostgreSQL。**
   旧结论支持方案 B 的最大一项是「复用 101 py / 14,538 行 coach 业务 + 242 个 vue / 100,128 行前端 + 42 个 coach 测试 + 11 个前端 spec」；前提消失后，这项优势归零。从零重写时，Django 开箱提供**认证、用户/组/权限、会话/CSRF、admin、ORM/迁移、安全默认与正式安全发布流程**，直接服务「稳定」；剩下要自建的只有行级 `data_scope` 与业务审计——这两项在方案 B 里**同样要自建**，而 B 还要自建用户/密码/登录/会话/角色/菜单。
2. **方案 B（FastAPI + SQLAlchemy 2 + Alembic + sqladmin + 自建 RBAC + 新 SPA）不再是首选。** 从零起步时它要多写约 3–5 周的底座（认证/RBAC/菜单/审计/admin 对接），并且这批自写安全代码是长期风险面；sqladmin 只覆盖「管理员后台视图」，不能替代顾问工作台，也不覆盖业务 API 的权限与数据隔离。
3. **如果产品被验证为必须 SPA**：选 **A-SPA（Django + Django Ninja API + Unfold admin + 重写 SPA）**，仍然优于 B——Django 底座继续兜住认证/RBAC/admin/审计/迁移，Ninja 保留 Pydantic 类型体验。**不建议**因此倒回 B。
4. **方案 B 只在以下情况有条件成立**：团队强偏好 FastAPI/原生 async 并愿意自己承担认证与 RBAC 的安全责任；或产品确有高并发实时流需求（当前 20–50 人内部工作台不是这种负载）。
5. **一句话**：零保留后，问题从「哪套底座最省钱地接住旧代码」变成「从零造一个 20–50 人内部 AI 工作台，哪套默认更稳」——答案从 B 变成 A。**实测更新（见 §10.5）**：Python 3.14.10 + cookiecutter-django 2026.12.24 + Unfold 0.113.0 最小项目已跑通 check / migrate / collectstatic / admin 页面；模板默认锁定 Django 6.0.11，实测 6.1.4 与 5.2.20 LTS 也通过（5.2.20 另通过生成项目的 22 个测试）→ 稳定优先推荐 Django 5.2.20 LTS。仍需验证的是工作台用 HTMX 的交互（3 天 spike）与业务实现。

---

## 1. 前提变化：哪些论据失效，哪些约束仍在

### 1.1 被新前提拿掉的论据（不再用于选型）

| 旧论据 | 2026-12-26 实测规模 | 零保留后 |
|---|---|---|
| 现有 coach 后端可复用 | 101 py / 14,538 行；51 个路由装饰器；14 个 `__tablename__`；42 个测试文件 | 不作为复用资产；只作为需求清单与踩坑证据 |
| 现有 Vue3 前端可复用 | `frontend/web/src` 242 个 vue；vue+ts 共 100,128 行；coach 17 文件 / 5,799 行、11 个 spec（全前端 27 个 spec） | 同上；前端栈重新选 |
| 迁移链可保留 | Alembic 20 个迁移 | 新项目建新迁移链；旧库是否有存量数据要迁需确认 |
| P1-1 适配层可直接换实现 | `module_coach/common/core_adapter.py`，167 处底座导入收敛 | 代码不带过去，但**教训保留**：业务不得依赖底座内部实现，新项目同样要设隔离守卫 |

### 1.2 仍然成立的硬约束（新项目必须满足）

| 约束 | 依据 / 原文 | 对选型的含义 |
|---|---|---|
| 产品闭环：6 步顾问旅程 + 4 件交付物（诊断/提纲/沟通记录/判定）+ 全程页面不切系统 | `docs/双三角/一页纸-任务书04-猎头AI辅导工作台.md:32,41,43,84-87`；`docs/wheel-first-方案-20261127-简历档案与作业面.md:22` | 两个视图（管理员后台 + 顾问工作台）；Unfold/sqladmin 都**不能单独当工作台** |
| 人确认才落库：G9（AI 不得自动改 rubric，管理员审批发布）、N2（AI 不直接写事实数据） | `docs/双三角/一页纸-任务书04-猎头AI辅导工作台.md:127-130` | 工作流要有明确的人工确认步骤与事务边界；Django 同步事务模型天然更直接 |
| 20–50 人、多小组多城市、小组级数据隔离 + 审计留痕；不做多租户 SaaS、不做求职者端 | `docs/wheel-first-方案-20261125.md:32` | 需要用户/组织/角色/行级 `data_scope`/操作日志；**Django 也没有开箱行级隔离**，两者都要自建这一块 |
| 数据合规：敏感字段脱敏 + 模型网关，不做全离线 | `docs/wheel-first-方案-20261125.md:33` | 两边同样要写脱敏中间件/网关 |
| 部署：macOS 开发 → Linux 云主机；配置外置 | `docs/wheel-first-方案-20261125.md:752`、`docs/迁移到Linux云主机.md` | 两边都能落 Docker/PG；A 服务端渲染时少一个 SPA 构建/部署面 |
| Python 业务生态（FunASR / 简历解析 / LLM 编排） | `docs/wheel-first-方案-20261125.md:49-51`（当时文档选定，非用户明令） | Python 后端仍是硬约束；Django 是 Python |
| PostgreSQL | 同上 | 两边都支持 PG；Django 官方支持 PG 14–18（cookiecutter 约束） |

> 结论：**零保留不等于零需求**。旧代码可以全丢，但它暴露过的坑（启动迁移 D14、async 事务限制、CRUD 批量写 data_scope 越权、默认 SECRET_KEY、/ops 暴露）要变成新底座的默认规则与回归用例。

---

## 2. 零保留下两方案重新定义

### 方案 A：Django 5.2 LTS（或 6.1.x）+ cookiecutter-django + Unfold（推荐）

| 层 | 组成 | 一手事实（2026-12-26） |
|---|---|---|
| 脚手架 | `cookiecutter/cookiecutter-django`（main，13,650★、BSD-3、2026-12-26 有推送） | README：For Django 6.0 / Works with Python 3.14；12-Factor 配置、自定义 user model、django-allauth、PG 14–18、Docker Compose + Traefik、pytest；可选 REST API（None / DRF / Django Ninja）、`use_async`、Celery+Flower、Sentry、GitHub Actions；模板 `pyproject.toml` 写死 `requires-python = "==3.14.*"` |
| ORM / 迁移 | Django ORM + migrations | 内置 |
| 认证 | `django.contrib.auth` + cookiecutter 自定义 User | 内置密码哈希、会话、登录/登出、密码重置、权限、组（Django 6.1 auth 文档） |
| 授权 | 模型级 add/change/delete/view + Group/Permission；行级 `data_scope` 自建（自定义 Manager/QuerySet 或 `django-guardian` 3.5.4） | guardian 3.5.4（2026-12-22）分类器最高列到 Django 6.0（含 5.2/6.0）、Python 3.10–3.14；**未列 6.1**，落地前要验证或改用自建 |
| 管理员后台 | **Unfold 0.113.0**（2026-12-21、MIT、3,802★、3 个 open issues） | 基于 `django.contrib.admin`：保留 models/permissions/conventions；dashboard、filters、actions、inlines、tabs、条件字段；集成 django-guardian / simple-history / import-export / reversion / constance 等；**是 admin 主题与增强，不是工作台/低代码平台** |
| 工作台（推荐形态） | Django 模板 + HTMX + Alpine.js（Unfold README 的 Credits 列出 Alpine.js 与 HTMX，可与后台共用同一技术栈与 Tailwind 风格） | 单代码库、会话认证 + CSRF；录音用少量浏览器 JS（MediaRecorder）；长任务状态用 HTMX 轮询或 SSE |
| 后台任务 | Celery + Redis（cookiecutter 可直接生成），或 Django 6.0+ 内置 **Tasks 框架** + 第三方 backend/worker | Django 6.1 Tasks 文档：Tasks 负责定义/入队/结果，**不提供 worker**；内置 backend 仅开发/测试；生产需第三方 backend 与 worker；事务内入队用 `transaction.on_commit()` |
| 异步 / LLM | 默认同步视图 + 后台 worker；需要长连接时再上 ASGI/async 视图 | Django 6.1 async 文档：**「Transactions do not yet work in async mode」**；事务逻辑写成同步函数再 `sync_to_async`；20–50 人内部系统用同步视图 + worker 足够 |
| 可选 API | Django Ninja（cookiecutter `rest_api` 可选项，复用 Pydantic）或 DRF | 仅当选 A-SPA 时启用 |
| 许可 | Django BSD-3、cookiecutter-django BSD-3、Unfold MIT、guardian BSD-3、simple-history BSD-3 | 均合规（PyPI/GitHub API 实测） |

**A-SPA 变体**：Django（同上）+ Django Ninja API + 重写 SPA（Vue3 或 React 任选）+ Unfold 管后台。适合「HTMX 验证不通过、工作台必须重度客户端状态」的情况；仍保留 Django 底座的全部稳定性收益。

### 方案 B：FastAPI + SQLAlchemy 2 + Alembic + sqladmin + 自建 RBAC + 新 SPA

| 层 | 组成 | 一手事实（2026-12-26） |
|---|---|---|
| 框架 | FastAPI 0.168.5（2026-12-25、MIT、105,702★）+ Uvicorn + Pydantic v2 | PyPI/GitHub 实测 |
| ORM / 迁移 | SQLAlchemy 2 + Alembic | 需自己搭 session、模型基类、迁移规范 |
| 认证 | **自建**（或可选 fastapi-users）：用户模型、密码哈希、登录、会话/JWT、刷新、限流、锁定 | sqladmin 文档明确「SQLAdmin does not enforce any authentication」；仅提供 `AuthenticationBackend` 钩子（`authenticate/login/logout`），**不带 User 模型与密码处理** |
| 授权 | **业务层自建**：用户/组织/角色/`data_scope`/菜单/权限串/操作日志 + 测试；sqladmin 侧可用 `AuthorizationBackend` / `contrib.rbac` | sqladmin 0.34.0 wheel 实测含 `authorization.py`、`audit.py`、`contrib/rbac.py`；RBAC 的 grant 形状是 `(view_identity, list/details/create/edit/delete/export/import)`，**只覆盖 admin 视图**，用户/组表要自己建，认证 backend 也要自己接 |
| Admin / 后台 | **sqladmin 0.34.0**（2026-12-14、BSD-3、2,877★、61 open issues） | SQLAlchemy sync/async、FastAPI/Starlette、WTForms、Tabler UI；0.34 起有 admin 视图级 RBAC（组权限矩阵）与可选审计后端（`DBAuditBackend`，best-effort：写失败只记日志不抛出、独立事务）；无业务 API 权限、无菜单/工作台 |
| 审计 | 业务审计自建；sqladmin 的 `DBAuditBackend` 只记录 admin 的 create/update/delete | sqladmin audit 文档（0.34 已发布代码） |
| 工作台 | **必须新写 SPA**（Vue3/React）+ FastAPI 提供全部业务 API | 从零重写，前端 + API 两套代码、两套认证/CSRF/CORS 处理 |
| 后台任务 | Celery / arq / RQ 等自选（FastAPI `BackgroundTasks` 不持久化，不适合 ASR/LLM 长任务） | 需自己接、自己建任务状态表 |
| 异步 / LLM | 原生 async（FastAPI + async SQLAlchemy + httpx）；流式响应/SSE 最顺 | 方案 B 的主要优势；但事务仍要自己设计，长任务仍要 worker |
| 许可 | FastAPI MIT、SQLAlchemy MIT、Alembic MIT、sqladmin BSD-3 | 均合规 |

> **对前一份报告的事实更正**：前文 §3/§4 写 sqladmin「无 RBAC/菜单/审计/代码生成」已过时。0.34.0（2026-12-14 发布）确实带 admin 级授权、组 RBAC 与可选审计后端（已核 wheel 内模块）；但它是 **admin 视图级**能力，且不带 User/密码/登录，与「业务系统需要的小组级数据隔离 + 全链路审计」不是同一层东西。前文相应位置已同步更正。

---

## 3. 重算对比矩阵（零代码保留、从零重写）

| 维度 | 方案 A：Django + cookiecutter + Unfold（+模板/HTMX） | 方案 B：FastAPI + sqladmin + 自建（+SPA） | 零保留下的判定 |
|---|---|---|---|
| **从零启动** | cookiecutter 直接给 12-Factor 配置、自定义 User、allauth、PG、Docker/Traefik、测试脚手架；预检后当天可跑 | FastAPI 骨架很快，但认证/RBAC/组织/审计/菜单是空白 | **A 省 2–4 周底座**
| **身份认证** | 内置密码哈希、会话、登录/登出、密码重置、权限、组；安全默认成熟 | 自写用户/密码/登录/会话或 JWT/刷新/限流/重置；每个端点自己挡 | **A 明显更稳**
| **模型级授权** | 内置 add/change/delete/view 权限 + Group；ModelAdmin `has_*_permission` 可定制 | sqladmin `contrib.rbac` 仅覆盖 admin 视图；业务 API 自建 | **A**
| **行级数据隔离** | Django 默认无行级：自建 `data_scope` Manager/QuerySet 或 guardian（6.1 兼容待验） | 同样自建 `data_scope`；且要自己保证每个查询/批量写都带上 | **都要自建，平手**（但 A 可用统一 Manager 收口）
| **管理员后台** | Unfold：现代 Tailwind admin、dashboard、丰富 filter/action/inline、guardian/simple-history/import-export 集成；基于成熟 django.contrib.admin | sqladmin：Tabler UI + WTForms，0.34 有视图级 RBAC 与审计；更轻、更少开箱功能 | **A 明显更好**（仍是后台，不是工作台）
| **审计** | Django admin LogEntry 内置；模型历史可用 simple-history（分类器列 5.2/6.0、未列 6.1，待验）；业务审计自建 | admin 审计可用 sqladmin `DBAuditBackend`（best-effort）；业务审计自建 | **A 略好**；业务审计两边平手
| **顾问工作台** | 模板 + HTMX + Alpine：单代码库、无 API 层、会话/CSRF 一体；录音/流式用少量 JS；**待 3 天 spike 验证** | 必须新写 SPA + 全部 API；交互最自由但代码量与联调面最大 | **A 省一个 SPA**；若 HTMX 验证不过 → A-SPA，仍优于 B
| **异步 / LLM / ASR** | 同步视图 + Celery/Django Tasks worker；async 视图可选；**async 事务不支持**，事务写保持同步；长任务不占请求 | 原生 async、流式/SSE 最自然；长任务仍需 worker | **B 占优**（本项目负载下是「便利」而非「必需」）
| **安全默认** | CSRF、会话 Cookie、密码哈希、点击劫持、安全头、admin 权限、Django 安全团队与两个维护分支 + LTS；自写面小 | FastAPI 默认几乎不管认证/会话/CSRF/admin；安全责任集中在自己写的认证/RBAC/权限层；本仓库 P0 就是底座安全债的实证（虽是 FastapiAdmin 而非 FastAPI 本身） | **A 明显更稳**
| **升级与维护** | Django 发布节奏：5.2 LTS 到 2028-04；6.1 主流到 2027-04、扩展到 2027-12；6.2 LTS 2027-04 到 2030-04；Unfold 很活跃（3 open issues）；注意第三方集成对新版本滞后（guardian/simple-history 未列 6.1） | FastAPI/SQLAlchemy/Pydantic/Alembic/sqladmin 都活跃；但胶水层（认证/RBAC/admin 对接/任务）是自维护代码 | **A 略稳**；B 的维护面更大
| **部署 / 运维** | web（gunicorn）+ worker + PG + Redis（若 Celery）；模板/HTMX 无 SPA 构建；可沿用 Docker/Nginx 或 cookiecutter 的 Traefik 方案 | web（uvicorn）+ worker + PG + Redis + SPA 构建/静态部署 + CORS；容器更多一层 | **A 更少活动件**
| **测试** | pytest-django 开箱；Django test client 适合服务端渲染流程；cookiecutter 自称起始 100% 覆盖 | pytest + httpx/Playwright；SPA + API + 自写认证模块都要覆盖 | **A 稍省力**
| **团队上手** | 需要接受 Django 约定（ORM/模板/admin/HTMX）；对已经写了一个月 FastAPI/SQLAlchemy 的团队是转换成本 | 团队已熟悉当前仓库的 FastAPI + SQLAlchemy（177 commits / 1 个月） | **B 占优**（但不足以抵消安全/RBAC 自建成本）
| **粗估总工期（单人 + AI，含缓冲）** | **A：约 3–4.5 个月**（A-SPA：约 4–5.5 个月） | **B：约 4–6 个月** | **A 通常省 3–5 周**（B 的底座 + SPA 增量；区间有重叠，见 §5）

> 评分与工期是**主观粗估**，不是承诺排期；落地前按模块拆 WBS 并用 3 天 spike 校准。

---

## 4. 零保留后必须做的预检与事实更正

1. **运行版本**：cookiecutter-django 当前模板要求 Python 3.14（`requires-python = "==3.14.*"`，README 写 For Django 6.0 / Python 3.14）；Unfold 0.113.0 要求 Python `>=3.13`；本仓库开发机原为 Python 3.12.16。**选 A 需要先把开发与 Linux 部署运行时统一到 Python 3.14**（`uv` 可装；Linux 用 3.14 基础镜像）。**§10.5 已在 macOS 用 Python 3.14.10 实跑通过最小项目**；Linux 云主机镜像仍未实跑。若必须留在 3.12，只能退回旧版 Unfold（0.110.1 仍支持 `>=3.12`）与旧版模板，偏离当前测试路径，不推荐。
2. **Django 版本选择（§10.5 实测后更新）**：cookiecutter-django 2026.12.24（c05a986）实际生成的是 **Django 6.0.11**（README 写 For Django 6.0）。本次在同一项目实测 **6.0.11、6.1.4、5.2.20** 三个版本：check / migrate / collectstatic / admin 页面（Unfold 模板）全部通过；**5.2.20 额外通过生成项目 22 个 pytest 用例**。支持期：5.2 LTS 到 2028-04；6.0 主流支持 2026-08-04 已结束、扩展到 2027-04；6.1 主流到 2027-04、扩展到 2027-12；6.2 LTS 计划 2027-04（到 2030-04）。**稳定优先建议 Django 5.2.20 LTS**（需显式固定版本、覆盖模板默认 6.0.11 并在业务测试中回归）；若坚持贴模板 6.x 线，则用 6.1.4 并计划 2027-04 升 6.2 LTS。
3. **第三方兼容**：django-guardian 3.5.4 分类器支持到 Django 6.0（含 5.2/6.0，不含 6.1）；django-simple-history 3.13.0 分类器支持 5.2/6.0（不含 6.1）。若走 6.1，先验证这两个包，或第一版用自建 `data_scope` + 自建审计模型（不依赖它们）。
4. **sqladmin 0.34.0 能力更正**：已核 wheel 含 `authorization.py`、`audit.py`、`contrib/rbac.py`、`authentication.py`；但认证是钩子（无 User/密码），RBAC 仅 admin 视图级，审计仅 admin CRUD 且 best-effort。前一份报告的「无 RBAC/审计」说法已更正。
5. **Unfold 边界**：Unfold 是 Django admin 的现代主题 + dashboard/组件增强，基于 `django.contrib.admin`，保留 models/permissions/conventions；**不是工作台，也不是低代码**。顾问工作台（6 步、4 交付物、人确认）无论 A 还是 B 都要新写界面。
6. **异步限制**：Django 6.1 官方文档仍写「Transactions do not yet work in async mode」；任务框架（6.0+）不提供 worker，生产要第三方 backend/worker 并注意 `transaction.on_commit()`。选 A 的架构规则：**事务写保持同步，LLM/ASR 放后台 worker，工作台通过轮询/SSE 取状态**。
7. **HTMX 承载工作台未验证**：3 天 spike 必须覆盖最难的 4 个界面（首轮 20 点确认/回填、诊断逐条采纳改写、录音上传与转写进度、rubric 版本对比与审批）；不过就转 A-SPA，不要硬扛，也不要因此选 B。

---

## 5. 从零重写工期重估（两份 WBS）

> 假定：1 名熟悉 Python 的开发 + AI 辅助、单人全职、含缓冲；不含业务方法论内容生产（rubric 判据/样本）与真实 ASR 供应商接入采购。**粗估，不是排期承诺。**

### 方案 A1（Django + Unfold + 模板/HTMX + worker）：约 11–18 周（3–4.5 个月）

| 阶段 | 内容 | 粗估 |
|---|---|---|
| A0 预检 spike | Python 3.14 环境；cookiecutter 生成 + Unfold + HTMX 最难 4 屏原型；Django 5.2 LTS 与 6.1 二选一验证；guardian/simple-history 兼容性；worker 最小闭环 | 3–5 天 |
| A1 项目骨架 | cookiecutter 选项（PG、Celery、Django Ninja 可选/无、CI、Docker/Traefik 或现有 Nginx）、环境配置、日志、错误上报、基础测试 | 2–4 天 |
| A2 领域模型与迁移 | 组织/小组/用户扩展、角色与数据范围、案件/候选人/简历、rubric 版本与审批、诊断、提纲、沟通记录/转写、判定、反馈、firstcall、审计等模型与迁移 | 1.5–2.5 周 |
| A3 认证/授权/审计/后台 | 内置认证与组权限接入；行级 `data_scope` 统一 Manager/服务层；角色-权限-菜单；操作日志/模型历史；Unfold 后台（用户/组织/字典/审计只读） | 1.5–2.5 周 |
| A4 业务服务与 AI 链路 | 6 步业务 service、提示词与 JSON 校验、rubric 编译/checksum、LLM 网关与脱敏、ASR 适配、任务编排/重试/幂等 | 3–5 周 |
| A5 工作台界面 | 登录后工作台：案件列表/详情、上传与字段确认、诊断逐条审核、提纲、沟通录入、判定、rubric 管理/审批；HTMX/Alpine + 录音 JS + 进度轮询/SSE；响应式与验收样式 | 3–5 周 |
| A6 测试/回归/部署 | 单元/权限/越权/事务测试、端到端金路径（对齐旧 10 步 + 6 步旅程）、Docker/Linux 部署、备份、安全清单（SECRET_KEY、HTTPS、上传校验、脱敏） | 2–3 周 |
| **合计** | **约 11–18 周** | |

### 方案 B（FastAPI + sqladmin + 自建 RBAC + 新 SPA）：约 14–22 周（3.5–5.5 个月）

| 阶段 | 内容 | 粗估 |
|---|---|---|
| B0 预检 spike | 认证/会话方案（自写 JWT 或 fastapi-users）、sqladmin RBAC 接入、SPA 壳与构建链路 | 2–4 天 |
| B1 骨架 | FastAPI 应用、配置、async session、响应/异常/分页、日志、CI、部署 | 3–5 天 |
| B2 认证/授权/审计/菜单 | 用户/密码/登录/会话或 JWT/刷新/限流、组织/角色/`data_scope`、权限串/菜单、操作日志、admin 对接（sqladmin 认证 + 授权 backend + 审计） | 3–5 周 |
| B3 领域模型与迁移 | 同上范围（SQLAlchemy 2 + Alembic 从零建链） | 1.5–2.5 周 |
| B4 业务服务与 AI 链路 | 同上范围（async + 事务设计；worker） | 3–5 周 |
| B5 SPA + API | 重写全部工作台页面、路由/状态/权限、API schema/路由对接、文件/录音上传、流式/轮询 | 4–7 周 |
| B6 测试/回归/部署 | 认证/RBAC/越权测试、端到端、Linux 部署、安全清单 | 2–3 周 |
| **合计** | **约 14–22 周** | |

> 差额主要来自 B2（自建认证/RBAC/审计/菜单，3–5 周 vs A 的 1.5–2.5 周）与 B5（SPA+API vs A 的模板/HTMX，且 A 的 A5 仍要写同等业务界面）。

---

## 6. 产品需求逐项适配（产品满足度视角）

| 产品要求 | A1（Django + Unfold + HTMX） | A-SPA（Django + Ninja + SPA） | B（FastAPI + sqladmin + SPA） |
|---|---|---|---|
| 管理员后台（用户/组织/角色/字典/审计/rubric 审批） | Unfold 开箱强，权限/历史直接接内置 | 同 A1 | sqladmin 可做，权限/审计要自己接 |
| 顾问工作台 6 步闭环、4 件交付物、全程不切系统 | 自建模板 + HTMX；轮询/SSE 管长任务；录音小 JS | 自建 SPA；交互最自由 | 自建 SPA + 全部 API；工作量最大 |
| 人确认落库（G9/N2）与事务一致性 | 同步视图 + `transaction.atomic` 直接；确认前不落库 | 同 A1（API 层同步事务） | 需专门设计事务边界与幂等 |
| rubric 版本化/checksum/审批发布 | Django 模型 + admin actions + 自建校验 | 同 A1 | 全部自建 + admin 视图 |
| 小组级 `data_scope` 1/2/3 | 统一 Manager/QuerySet + 服务层强制；测试覆盖 | 同 A1 | 同自建，且每个端点自证 |
| 操作审计（业务动作） | 自建审计模型/信号/中间件 + simple-history（待验） | 同 A1 | 自建；sqladmin 审计只覆盖 admin |
| LLM/ASR 长任务、失败重试、进度可见 | Celery/Tasks worker + 状态模型 + 轮询/SSE | 同 A1 | 原生 async 更顺，但仍需 worker |
| 敏感数据脱敏 + 模型网关 | 自建中间件/网关（两边相同） | 同左 | 同左 |
| Linux 云主机、配置外置、备份 | Docker Compose（web+worker+PG+Redis）+ 反向代理 | 多一个 SPA 构建/静态层 | 多一个 SPA 构建/静态层 + CORS |
| 稳定与安全升级 | Django 安全团队 + LTS 路径 + 更少自写安全代码 | 同 A1 | 安全责任集中在自己代码 |

**判断**：A1 是唯一「开箱能力覆盖后台 + 工作台不外挂 SPA」的组合；A-SPA 是 HTMX 验证不过时的降级路线；B 在每一项上都要么更少开箱、要么更多自写。

---

## 7. 决策规则与建议蓝图

### 7.1 什么时候选哪个

- **选 A1（默认推荐）**：以内部顾问工作台 + 管理后台为主；交互以表单、向导、逐条审核、上传、状态轮询为主；优先「少活动件、少自写安全代码、可长期稳定维护」；愿意接受 Python 3.14 与 Django 约定。
- **选 A-SPA**：3 天 HTMX spike 证明工作台交互无法满足（例如大量离线草稿/协同编辑/复杂前端状态）；仍用 Django 做认证/RBAC/admin/审计，Ninja 出 API。
- **选 B 只在**：团队明确不愿转 Django 且对 FastAPI 生态有强积累；或产品目标变化为高并发实时流/多租户 SaaS（当前明确不做多租户）；并且团队接受自建并长期维护认证/RBAC 安全层。
- **不推荐**：只留 Unfold admin 当工作台（产品闭环会丢）；FastAPI + Jinja 手搓服务端表单（重新造 Django）；Django 与 FastAPI 双后端并存。

### 7.2 若选 A1：建议蓝图（供下一步设计用）

1. **工程结构**：cookiecutter-django 生成；`config/` 设置拆 dev/prod/test；应用按域拆分：`accounts`（User、Team、Role、DataScope）、`audit`、`rubric`、`cases`（案件/候选人/简历）、`diagnosis`、`callprep`、`recording`（转写/分析）、`verdict`、`firstcall`、`feedback`、`workbench`（模板/HTMX 视图）、`integrations`（LLM 网关、ASR、脱敏）。
2. **数据与权限**：自定义 User（cookiecutter 默认）；Team/小组为数据隔离边界；角色→权限串→页面/动作；行级 `data_scope` 统一在 Manager/QuerySet + 服务层做，任何写操作（含批量 delete/update）必须过范围校验；所有业务写走 service，不直接信前端 `team_id`。
3. **审计**：业务审计模型（actor、action、object_type/id、before/after、request_id、时间），只追加；管理后台只读；模型变更历史可用 simple-history（验证 6.1）或自建信号；登录失败/权限拒绝也记。
4. **后台任务**：Celery + Redis（cookiecutter `use_celery=y`）或 Django Tasks + 第三方 backend；LLM/ASR 任务幂等键 + 重试上限 + 状态表；`transaction.on_commit()` 入队；worker 与 web 分容器。
5. **工作台**：Tailwind（与 Unfold 同一设计语言）+ HTMX + Alpine；6 步向导用服务端状态机驱动；上传用表单 + 进度；录音用 MediaRecorder；AI 任务显示进度/失败原因；人工确认后才提交事务；不用前端路由也能做到「全程不切系统」。
6. **安全基线**（把旧坑写成默认）：`SECRET_KEY` 无默认值、生产缺失拒绝启动；`DEBUG=False`；HTTPS/安全 Cookie/CSRF；ALLOWED_HOSTS；登录限流；文件类型/大小/病毒扫描（如条件允许）；私有媒体不直出；LLM 入参脱敏；生产不暴露 SSH/DB 控制台；依赖锁定 + 漏洞巡检（沿用 `scripts/check_upstream_security.py` 思路，改查 Django/Unfold 等）。
7. **测试与验收**：pytest-django；单元（service/rubric/权限）、越权回归（data_scope 批量写）、端到端（登录→建档→诊断→提纲→沟通→判定→下一轮，对齐旧 10 步 firstcall 金路径）；部署后冒烟；`ruff` + 类型检查（可选）。
8. **上线与迁移**：Docker Compose（web/worker/PG/Redis/反向代理）落 Linux 云主机；配置全环境变量；备份/恢复演练；**旧库数据是否迁移需先确认**：若仅试点数据可重新建档，若需迁移写一次性 ETL 与校验脚本。

---

## 8. 风险与未验证项

- **新框架最小项目已实跑（§10.5）**：Python 3.14.10 + cookiecutter-django 2026.12.24 + Unfold 0.113.0 的 check / migrate / collectstatic / admin 页面通过；另用 `python:3.14-slim` 构建 Linux 容器镜像并跑通 migrate / collectstatic / gunicorn（Python 3.14.11 + PostgreSQL 16.16，§10.5）。**尚未做**：真实 Linux 云主机实跑、HTMX 工作台、业务模型、Nginx/HTTPS/Celery/对象存储。
- **HTMX 工作台适配未验证**：需 3 天 spike 打样最难 4 屏；未过则走 A-SPA。
- **Django 版本组合**：模板默认 6.0.11；5.2.20 LTS 与 6.1.4 仅做最小项目实测（5.2.20 含生成项目 22 个测试），不等于产品级全量回归；若选 5.2 LTS 需固定版本并在业务测试中回归。guardian/simple-history 分类器仍未列 6.1（对 5.2 有列）。
- **Unfold 0.113 需要 Python ≥3.13**；本机原 3.12.16 已用 uv 安装 3.14.10 完成验证；Linux 部署镜像仍需切到 3.14。
- **产品侧未决**：是否有存量数据要从旧库迁移；真实 ASR 供应商与合规口径；团队对 Django 的接受度。
- **未评估**：真实 HTMX 录音/流式体验、Linux 云主机 3.14 镜像可用性、监控/备份具体方案。
- 所有星数、版本、日期为 2026-12-26 抓取，之后会变；选型落地前按 §4 预检复核。

---

## 9. 来源

**本地一手（2026-12-26）**
- 需求与约束：`docs/wheel-first-方案-20261125.md:32,33,49-51,752`；`docs/双三角/一页纸-任务书04-猎头AI辅导工作台.md:32,41,43,84-87,127-130`；`docs/双三角/双三角规格书-猎头AI辅导闭环.md:37,51,55-56,62-67`；`docs/wheel-first-方案-20261127-简历档案与作业面.md:22`
- 旧代码规模（仅作为需求/踩坑证据）：`backend/app` 360 py / 50,640 行；`frontend/web/src` 242 vue、vue+ts 100,128 行；`module_coach` 101 py / 14,538 行、51 路由装饰器、14 个 `__tablename__`、42 个测试文件；coach 前端 17 文件 / 5,799 行、11 spec；`alembic/versions` 20 个迁移（2026-12-26 实测）
- 前一份对比与修复记录：`docs/research/2026-12-26-framework-selection.md` §10；`docs/research/2026-12-26-refactor-stack-constraint-django-vs-sqladmin.md`；`docs/security/upstream-tracking.md`

**外部一手（2026-12-26 抓取/实测）**
- cookiecutter-django README 与模板：`https://raw.githubusercontent.com/cookiecutter/cookiecutter-django/main/README.md`（For Django 6.0 / Python 3.14；12-Factor、allauth、PG 14–18、Docker/Traefik、可选 Celery/DRF/Django Ninja）；模板 `pyproject.toml`：`requires-python = "==3.14.*"`；CI workflow（单一路径，无 5.2 矩阵）；GitHub API：13,650★、BSD-3、pushed 2026-12-26
- django-unfold README 与 `pyproject.toml`：`https://raw.githubusercontent.com/unfoldadmin/django-unfold/main/README.md`（基于 django.contrib.admin、dashboard/filters/actions/inlines、guardian/simple-history/import-export 集成、HTMX/Alpine credits）；`https://raw.githubusercontent.com/unfoldadmin/django-unfold/main/pyproject.toml`（0.113.0、`requires-python = ">=3.13,<4.0"`、Django 5.2/6.0/6.1、MIT）；PyPI：0.113.0 上传 2026-12-21；GitHub API：3,802★、pushed 2026-12-26、3 open issues
- sqladmin README / authentication / authorization / audit 文档与 0.34.0 wheel：`https://raw.githubusercontent.com/smithyhq/sqladmin/main/README.md`；`https://raw.githubusercontent.com/smithyhq/sqladmin/refs/tags/0.34.0/docs/authorization.md`；`https://raw.githubusercontent.com/smithyhq/sqladmin/main/docs/authentication.md`；`https://raw.githubusercontent.com/smithyhq/sqladmin/main/docs/cookbook/audit_logging.md`；wheel 实测含 `sqladmin/authorization.py`、`sqladmin/audit.py`、`sqladmin/contrib/rbac.py`、`sqladmin/authentication.py`；PyPI：0.34.0（2026-12-14、requires-python >=3.10、BSD-3）；GitHub API：2,877★、pushed 2026-12-14、61 open issues
- Django 版本与支持：`https://www.djangoproject.com/download/`（最新 6.1.4；5.2 LTS 扩展到 2028-04；6.1 主流到 2027-04、扩展到 2027-12；6.2 LTS 计划 2027-04、扩展到 2030-04）；`https://endoflife.date/api/django.json`（6.1.4 2026-12-02 发布；6.0.11 / 5.2.20 同为 2026-12-02）
- Django 异步与任务：`https://docs.djangoproject.com/en/6.1/topics/async/`（async 视图/ORM；**Transactions do not yet work in async mode**）；`https://docs.djangoproject.com/en/6.1/topics/tasks/`（6.0 起 Tasks 框架；不提供 worker；生产需第三方 backend/worker；事务用 `transaction.on_commit()`）；`https://docs.djangoproject.com/en/6.1/topics/auth/default/`（内置 User/Group/Permission）
- Django 安全政策：`https://docs.djangoproject.com/en/6.1/internals/security/`（安全团队、两个维护分支 + LTS、披露流程）
- PyPI 兼容数据：`django-guardian` 3.5.4（2026-12-22；分类器 Django 3.2–6.0、Python 3.10–3.14）；`django-simple-history` 3.13.0（2026-07-22；分类器 Django 5.2/6.0、Python 3.10–3.14）；`fastapi` 0.168.5（2026-12-25、MIT）；GitHub API：django/django 90,304★、fastapi/fastapi 105,702★
- 容器镜像：Docker Hub tags API `https://hub.docker.com/v2/repositories/library/python/tags/3.14-slim`（实测返回 `last_updated: 2026-12-23T14:07:49.873772Z`，archs 含 `amd64`/`arm64`）；2026-12-26 本机 `docker image inspect` 实测：`python:3.14-slim` → digest `sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0`（arm64/linux）；`postgres:16-alpine` → digest `sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93`（arm64/linux）；自建 `hrp-spike:spike` → `sha256:73c3116731198664ff8db893a389b2eac02cd293c1fb0153eeab0d688f50cf4e`、398,100,823 bytes

---

## 10. 追加问答：方案 A 是否支持 SaaS、对部署模式的要求、云主机部署（2026-12-26）

> 本节回答用户追加问题：「方案 a 是否支持 saas，对部署模式是否有要求，后续会考虑要通过云主机部署」。
> 术语先对齐：**「重构方案 A」= Django + cookiecutter-django + Unfold（本文主角）**；不是旧部署文档里的「形态 A：内网自建」。下文把 SaaS 分成两种含义。

### 10.1 先说清「SaaS」指哪一种

| 含义 | 对应旧文档 | 方案 A 是否支持 | 说明 |
|---|---|---|---|
| 广义 SaaS = 云托管、按需使用 | 形态 B「云托管业务系统」 | **完全支持，且就是推荐部署形态** | 单租户/单公司实例跑在云主机或云容器上；20–50 人内部团队选这个 |
| 狭义 SaaS = 一套实例服务多个客户公司（多租户） | 形态 C「公网 SaaS（多租户）」 | **技术上支持，但不是开箱即用** | Django/cookiecutter/Unfold 不自动带多租户；需要租户模型 + 隔离方案 + 公网/计费/合规等配套；当前产品定义明确「不做多租户 SaaS」（`docs/wheel-first-方案-20261125.md:32`），要做需作为新的产品决策立项 |

### 10.2 方案 A 对多租户 SaaS 的支持方式

Django 内置的 `User / Group / Permission` 是**全局**的，不按租户隔离；Unfold admin 也需按租户收口。多租户要自己加，常见三种隔离：

| 方式 | 做法 | 优点 | 代价/风险 | 适用 |
|---|---|---|---|---|
| 行级隔离（推荐起步） | `Tenant`（客户公司）模型置于 `Team` 之上，所有业务表带 `tenant_id`；统一 Manager/中间件/服务层强制租户过滤；admin 按租户过滤；任务与文件路径带租户上下文 | 改动最小、运维最简单、与现有小组级 `data_scope` 同思路可叠加 | 漏一个查询就串租户；必须靠隔离单测/越权测试兜底 | 中小客户多、隔离要求常规 |
| Schema-per-tenant | `django-tenants` 4.1.3（MIT；要求 `django<6.2,>=5.2`；PyPI 描述：Tenant support for Django using PostgreSQL schemas；2026-12-02 发布；分类器含 Django 5.2/6.0/6.1、Python 3.10–3.13 列名） | 数据物理分 schema，隔离更强；共享/租户表可控 | 需要子域名/域名路由；迁移按 schema 执行；共享 app 与 tenant app 划分、后台与任务上下文都要改造 | 客户数中等且要求较强隔离 |
| Database-per-tenant | 每个租户独立库，按域名/租户路由 | 隔离最强、可按客户备份/迁移 | 运维/成本最高、跨租户统计难 | 大客户/合同硬要求 |

**若未来真的要做 SaaS，现在（重构设计期）就值得留的缝**（成本低，不影响当前单租户）：
- 数据模型预留 `Tenant` 层：`Tenant → Team → User`；当前单租户默认一条记录；避免把业务唯一约束写成全局（如邮箱、编号、名称唯一性要考虑租户维度）。
- 所有业务查询/写入走统一租户上下文（服务层 + Manager）；`data_scope` 与 `tenant_id` 同时校验；批量 delete/update 同样带范围（旧底座 P0 的教训）。
- 后台任务、缓存键、文件路径、审计日志都带 `tenant_id`；Unfold admin 的 `get_queryset` 按租户过滤；超级管理员跨租户操作留审计。
- 为租户隔离准备专门的越权测试（A 租户 token 访问 B 租户对象/列表/批量写/文件下载）。
- 公网 SaaS 额外项：WAF/限流/验证码、租户注册与邀请、计费/订阅（若收费）、每租户导出/删库/备份、数据处理协议与合规评审（旧文档 §9.3）。这些是**产品/运营工作**，不是 Django 或 FastAPI 谁能省掉的。

> 结论：**方案 A 不妨碍 SaaS，也不比方案 B 更差**；多租户在所有 Python 栈里都要自己设计。选行级还是 `django-tenants`（schema）应在开工前定，因为后期从行级迁 schema 不是零成本。若选 `django-tenants`，注意其 PyPI 分类器只列到 Python 3.13（未列 3.14），在 Python 3.14 下的兼容性需先验证。

### 10.3 方案 A 对部署模式的要求（云主机可行，无特定云厂商绑定）

| 项 | 要求 / 建议 | 依据 |
|---|---|---|
| 操作系统 / 架构 | Linux（Ubuntu 22.04/24.04、Debian 12 等）；x86_64 或 arm64；Docker Engine + Compose v2，或裸机 systemd | cookiecutter-django CI 有 Docker 与 bare metal 两类测试（Ubuntu + PostgreSQL + Redis）；`docs/迁移到Linux云主机.md` §1 要求 |
| Python 运行时 | **Python 3.14**（cookiecutter-django 模板 `requires-python == "==3.14.*"`；Unfold 0.113 需 `>=3.13`）；容器推荐 `python:3.14-slim`（Docker Hub 实测 2026-12-23 更新，含 amd64/arm64） | 模板 `pyproject.toml`、Unfold `pyproject.toml`、Docker Hub tags API |
| 数据库 | PostgreSQL 14–18（cookiecutter-django 约束）；建议托管 PG 16（与旧部署文档一致）；把 `manage.py migrate` 作为发布步骤/一次性任务 | cookiecutter-django README Constraints；旧文档 §9.2 |
| 队列 / 缓存 | 用 Celery 时必须 Redis（cookiecutter `use_celery=y`，可选 Flower）；多 web 实例时会话/缓存也建议用 Redis 或数据库共享存储（Django 默认数据库会话可用） | cookiecutter-django README；Django 会话/缓存机制 |
| Web 服务 / 反向代理 | gunicorn（WSGI）+ Nginx/Traefik/云负载均衡 + HTTPS；**不要用 Apache/mod_wsgi**（cookiecutter-django README 注明其环境变量配置方式不适用于 Apache/mod_wsgi）；需要 SSE/长连接时再考虑 ASGI/uvicorn | cookiecutter-django README Constraints；Django 6.1 async 文档 |
| 静态 / 媒体文件 | 静态：Whitenoise 或 Nginx；媒体（简历/录音）：对象存储或持久卷；cookiecutter README 列 S3/GCS/Azure/nginx；旧文档规划 OSS + 生命周期（录音 90 天归档/删除） | cookiecutter-django README；旧文档 §9.2 |
| 对象存储适配提醒 | `django-storages` 1.14.6（2025-04-02）分类器最高只到 Django 5.1 / Python 3.12，**在 Django 6.1 + Python 3.14 下用 OSS/COS/S3 前必须先验证**；不通过则先本地持久卷/NAS，或多 web 实例前完成对象存储适配 | PyPI `django-storages` 元数据 |
| 后台 worker | LLM/ASR 长任务必须独立进程/容器（web 与 worker 分开）；`transaction.on_commit()` 入队；任务幂等/重试/状态表；Django Tasks 框架本身不带 worker，生产仍需第三方 backend/worker | Django 6.1 Tasks 文档；本文 §4 |
| 网络 / 端口 | 云主机只暴露 80/443；PG/Redis 只绑内网/本机（旧迁移文档 §2）；公网域名需备案（国内云），内网用 VPN/白名单；构建期注意国内 pip/apt/Docker 镜像加速（旧迁移文档 §6） | `docs/迁移到Linux云主机.md` §2、§6 |
| 资源规格（20–50 人起步） | 1–2 台应用云主机 4C/8G（web + worker；起步可同机）；托管 PG 16 2C/8G 起；Redis 1G；OSS 按量；本地 FunASR 可选 16C/32G CPU，起步建议云 ASR API；LLM 走云端 API 网关，不需要 GPU | 旧文档 §9.2（沿用其规格估算） |
| 可观测 / 备份 | 结构化日志 + 错误上报（Sentry 可选，按网络可达性）；数据库每日备份 + 恢复演练；OSS 生命周期 | cookiecutter-django README 可选 Sentry；旧文档 §9.2 |
| 高可用 / 扩容 | 20–50 人单 web 足够；多实例前先把媒体放对象存储、会话放共享存储；负载均衡后按无状态 web + 独立 worker 横向扩 | 架构常识 + 旧文档 §9.2「可按小组扩」 |

**与现有 `docs/迁移到Linux云主机.md` 的关系**：拓扑方向（Docker Compose / Nginx / PG 16 / Redis 7 / 上传卷→OSS）仍适用，但**不能原样照抄**——旧文档的镜像是 `python:3.12-slim` 且含独立 Node 前端容器；方案 A1 需改为 **Python 3.14 镜像、去掉独立 SPA 容器（模板/静态由 Django + Nginx/Whitenoise 提供）、增加 `migrate` 发布步骤与 gunicorn 配置、worker 独立服务**。A-SPA 变体则保留独立前端构建/静态层。

### 10.4 给云主机部署的推荐起步形态

1. **当前（单租户，20–50 人）**：云主机 4C/8G × 1（Docker Compose：nginx + web(gunicorn) + worker(Celery) + 可选本机 PG/Redis；更推荐托管 PG 16 + 托管 Redis + OSS）→ 域名 + TLS → 备份/监控。方案 A1 没有 Node 运行时依赖，上线面比旧栈更小。
2. **做多租户 SaaS 时**：应用主机 × N 放负载均衡后；PG 用托管主从 + 行级隔离（或 `django-tenants` schema 隔离）；Redis 共享；OSS 按租户前缀；加 WAF/限流；补齐租户注册、计费、导出/删除与隔离测试。
3. **开工前预检**：① 本地与 `python:3.14-slim` Linux 容器已按 §10.5 跑通（migrate / collectstatic / gunicorn），仍需在真实云主机验证 Compose/反向代理/TLS 与持久化；② 若确定走对象存储（OSS/COS/S3），先验证 Django 6.1/5.2 + Python 3.14 下的存储后端，不通过就先持久卷并排在多实例之前解决。

### 10.5 最小项目实测：Python 3.14 + cookiecutter-django + Unfold（2026-12-26 实跑）

**结论**：在 macOS（arm64）用 `uv` 安装 Python 3.14.10，cookiecutter-django 2026.12.24 生成项目并接入 Unfold 0.113.0，连接真实 PostgreSQL 16.2（因本机无本地 PostgreSQL，使用 `pgserver` 0.1.4 嵌入式 PostgreSQL 二进制），成功跑通 **check + migrate + collectstatic + Unfold admin 页面**；同一项目实测 Django **6.0.11（模板默认）、6.1.4、5.2.20 LTS** 三个版本均通过，5.2.20 另外通过生成项目的 **22 个 pytest 用例**。进一步用 **`python:3.14-slim` 构建 Linux 容器镜像**，在容器内（Python 3.14.11 + PostgreSQL 16.16）跑通 **migrate、collectstatic 与 gunicorn 启动 + HTTP/静态资源访问**（见本节「Linux 容器实跑」）。

**环境与版本**

| 项 | 实测值 |
|---|---|
| 日期 / 主机 | 2026-12-26；macOS 27.3（darwin arm64） |
| 工具 | uv 0.13.10；cookiecutter 由 `uvx --python 3.14` 运行 |
| Python | **3.14.10**（uv 管理；`uv python install 3.14`） |
| cookiecutter-django | 2026.12.24（clone 自 main，commit `c05a986`，提交时间 2026-12-25） |
| 模板生成依赖 | **Django 6.0.11**、django-allauth 65.23.3、django-environ 0.14.0、gunicorn 27.0.1、whitenoise 6.12.0 等（模板 `pyproject.toml` 固定版本，`requires-python == "==3.14.*"`） |
| 追加/测试版本 | Django **6.1.4**、Django **5.2.20 LTS**（各自新建空库验证） |
| Unfold | **django-unfold 0.113.0**（`uv add django-unfold==0.113.0` 固定版本） |
| 数据库驱动 | psycopg **3.3.11**（模板默认 `psycopg[c]` 在本机编译失败，改为 `psycopg[binary]`，见下） |
| PostgreSQL | **16.2**（pgserver 0.1.4 嵌入式二进制；仅测试用，非生产方案） |
| 项目路径 | `/tmp/hrp-cookie-spike/hrp_spike`（临时目录，**未入库**；仅作验证） |

**生成选项与最小改动**

- cookiecutter 关键选项：`use_docker=n`、`postgresql_version=16`、`rest_api=None`、`use_async=n`、`use_celery=n`、`use_whitenoise=y`、`cloud_provider=None`、`use_sentry=n`、`ci_tool=None`、`username_type=username`、`timezone=Asia/Shanghai`。
- `pyproject.toml`：主依赖 `psycopg[c]==3.3.11` → `psycopg[binary]==3.3.11`（并去掉 dev 组重复项）；加 `django-unfold==0.113.0`。
- `config/settings/base.py`：`INSTALLED_APPS = ["unfold", *DJANGO_APPS, *THIRD_PARTY_APPS, *LOCAL_APPS]`（**`unfold` 必须在 `django.contrib.admin` 之前**；cookiecutter 默认把 admin 放在 `DJANGO_APPS` 里，直接追加到 `THIRD_PARTY_APPS` 会排在 admin 后面）；加 `UNFOLD = {"SITE_TITLE": "HRP Spike Admin", "SITE_HEADER": "HRP Spike Admin"}`。
- `hrp_spike/users/admin.py`：`from unfold.admin import ModelAdmin`；`class UserAdmin(auth_admin.UserAdmin, ModelAdmin)`（MRO 顺序实测可用）。
- 数据库：`pgserver` 起 PostgreSQL 16.2（Unix socket `/private/tmp/hrp-pgdata`），分别建 `hrp_spike`（6.0.11）、`hrp_spike_614`（6.1.4）、`hrp_spike_520`（5.2.20）三个库，通过 `DATABASE_URL` 连接。

**遇到的问题与处理（可复现的坑）**

1. **`psycopg[c]` 在 macOS 无 `pg_config` 时编译失败**：模板主依赖是 `psycopg[c]==3.3.11`，首次 `uv sync` 报 `couldn't run 'pg_config' --includedir: [Errno 2] No such file or directory`（psycopg-c 源码构建失败）。改为 `psycopg[binary]==3.3.11` 后安装通过。→ 云主机若坚持 `psycopg[c]`，需装 PostgreSQL 开发包（如 `libpq-dev`）才能构建；用 binary extra 或预构建镜像更省事。Docker 路径未实测。
2. **`uv add` 后缺少 dev 组依赖**：`config/settings/local.py` 会追加 `debug_toolbar`、`django_extensions`；本次 `uv add` 后首次 `manage.py` 报 `ModuleNotFoundError: No module named 'debug_toolbar'`，再执行 `uv sync` 安装 dev 组后通过。→ 依赖变更后执行 `uv sync`；生产用 `config.settings.production` 不需要这些开发包。
3. **Unfold 放在错误位置不会生效**：必须让它排在 `django.contrib.admin` 之前（见上）；接入后用 `get_template("admin/login.html").origin` 验证，来源为 `.venv/.../unfold/templates/admin/login.html`，而不是 `django/contrib/admin/templates/...`。
4. **`uv add django-unfold` 默认写入 `>=0.113.0`**：为可复现改为精确 `==0.113.0`。
5. **模板默认版本与预期不同**：README 写 "For Django 6.0"，实际生成 `django==6.0.11`（不是 6.1.4）。本次另行实测 6.1.4 与 5.2.20，见下表。

**实跑结果**

| 检查项 | Django 6.0.11（模板默认） | Django 6.1.4 | Django 5.2.20 LTS |
|---|---|---|---|
| `manage.py check` | 通过：`System check identified no issues (0 silenced)` | 通过（同上） | 通过（同上） |
| `manage.py migrate --noinput` | 退出码 0；**41** 条迁移全部应用 | 退出码 0；**41** 条 | 退出码 0；**41** 条 |
| `manage.py collectstatic --noinput` | 退出码 0；`200 static files copied, 3 skipped due to conflict` | 退出码 0；`127 copied, 73 unmodified, 3 skipped`（增量） | 退出码 0；`124 copied, 73 unmodified`（增量；另有 2 条同名 admin 静态文件冲突警告，被忽略） |
| `staticfiles/` 最终目录 | **205 个文件 / 4.0M**；其中 `staticfiles/unfold` **25 个**文件 | 同目录 | 同目录 |
| Unfold 模板接入 | `admin/login.html` 来源 = `unfold/templates/admin/login.html`；`GET /admin/login/` **200**（42,110 bytes，含 unfold）；创建测试超管后 `GET /admin/` **200**（87,960 bytes，含 "HRP Spike Admin"） | `admin/login.html` 来源 unfold；`/admin/login/` 200（42,109 bytes）；`/admin/` 200（87,959 bytes，含站点标题） | `admin/login.html` 来源 unfold；`/admin/login/` 200（42,123 bytes）；`/admin/` 200（87,973 bytes，含站点标题） |
| 生成项目 `pytest -q` | 未跑 | 未跑 | **22 passed in 0.53s** |
| 数据库 `django_migrations` 行数 | 41 | 41 | 41 |

> 说明：`collectstatic` 三次在同一 `staticfiles/` 目录上增量执行，所以后两次显示的是新增/未变更文件数；最终目录 205 个文件、大小 4.0M（含 unfold 25 个静态文件）。`/admin/` 测试是在临时库创建测试超管（`spikeadmin`，临时密码仅用于本地 spike，未记录）后用 Django test client 带 `HTTP_HOST=localhost` 访问。

**最小复现命令（关键步骤，临时环境无敏感配置）**

```bash
uv python install 3.14
uvx --python 3.14 cookiecutter /tmp/hrp-cookie-src --no-input -o /tmp/hrp-cookie-spike \
  project_name=hrp_spike project_slug=hrp_spike use_docker=n postgresql_version=16 \
  rest_api=None use_async=n use_celery=n use_whitenoise=y cloud_provider=None \
  open_source_license="Not open source" username_type=username timezone=Asia/Shanghai
cd /tmp/hrp-cookie-spike/hrp_spike
# 将 pyproject 的 psycopg[c] 改为 psycopg[binary] 后：
uv add django-unfold==0.113.0 && uv sync
# 修改 config/settings/base.py（unfold 置于 INSTALLED_APPS 首位 + UNFOLD 配置）
# 修改 hrp_spike/users/admin.py（Unfold ModelAdmin）
# 用 pgserver 启动 PostgreSQL 16.2 并建库 hrp_spike 后：
export DATABASE_URL='postgresql://postgres:@/hrp_spike?host=/private/tmp/hrp-pgdata'
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/pytest -q
```

**Linux 容器实跑（`python:3.14-slim` + gunicorn，2026-12-26 追加）**

- **Docker 环境**：Docker Desktop 29.9.3（server 29.9.3，`linux/aarch64`）；基础镜像 `python:3.14-slim` digest `sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0`（**Debian GNU/Linux 13 (trixie)**，容器内 **Python 3.14.11**）；数据库容器 `postgres:16-alpine` → **PostgreSQL 16.16**（aarch64-musl）。
- **镜像构建**（临时项目 `/tmp/hrp-cookie-spike/hrp_spike`）：`uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.prod.txt` 导出 92 行生产依赖；`Dockerfile` 基于 `python:3.14-slim`，只做 `pip install -r requirements.prod.txt` + `COPY . /app`（`.dockerignore` 排除 `.venv`、`.envs`、`staticfiles` 等）；**未安装任何 apt 系统包**（使用 `psycopg[binary]`，不走 `psycopg[c]` 编译路径）。`docker build -t hrp-spike:spike .` 成功，镜像 `sha256:73c3116731198664ff8db893a389b2eac02cd293c1fb0153eeab0d688f50cf4e`，大小 **398,100,823 bytes（约 398 MB）**。
- **容器内版本**：Python **3.14.11**、Django **5.2.20**、django-unfold **0.113.0**、gunicorn **27.0.1**、psycopg **3.3.11**。
- **测试环境变量（仅 spike 用，不是生产配置）**：`DJANGO_SETTINGS_MODULE=config.settings.production`、临时 `DJANGO_SECRET_KEY`、`DJANGO_ALLOWED_HOSTS=*`、`DJANGO_ADMIN_URL=admin/`、`DJANGO_SECURE_SSL_REDIRECT=False`、`DATABASE_URL=postgresql://spike@hrp-spike-pg:5432/hrp_spike`（Postgres `trust` 认证）、`REDIS_URL=redis://127.0.0.1:6379/0`（**未启动 Redis**）。

| 容器实跑项 | 命令 | 结果 |
|---|---|---|
| `migrate` | `docker run --rm --network hrp-spike-net ... hrp-spike:spike python manage.py migrate --noinput` | 退出码 0；迁移从 `contenttypes.0001` 应用到 `socialaccount.0006`；数据库 `select count(*) from django_migrations` = **41** |
| `collectstatic` | 同环境 `python manage.py collectstatic --noinput`（production settings，`CompressedManifestStaticFilesStorage`） | 退出码 0；`160 static files copied to '/app/staticfiles', 468 post-processed`；容器内 `staticfiles` 共 **629** 个文件（含 hashed 副本），其中 `staticfiles/unfold` **90** 个；有 3 条同名 admin 静态文件冲突警告（`admin/js/actions.js`、`admin/js/popup_response.js`、`admin/js/admin/RelatedObjectLookups.js`），被忽略、不影响退出码 |
| `gunicorn` 启动 | 容器命令：`python manage.py collectstatic --noinput --verbosity 0 && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -` | 启动 3 秒内可访问；日志：`Starting gunicorn 27.0.1`、`Listening at: http://0.0.0.0:8000`、`Using worker: sync`、2 个 worker（PID 22/23）；`docker top` 显示 master + 2 workers |
| HTTP 首页 | `GET http://127.0.0.1:18080/` | **200**，3,253 bytes |
| Unfold 登录页 | `GET /admin/login/` | **200**，12,351 bytes；HTML 含 `HRP Spike Admin` 与 `/static/unfold/...` 资源 |
| 静态文件 | `GET /static/unfold/css/styles.1a690fe109e3.css`；`GET /static/unfold/fonts/inter/styles.db0319e91aca.css` | **200**，375,707 bytes `text/css`；668 bytes `text/css`（Whitenoise + manifest 存储，hashed 文件名生效） |

> 说明：容器跑的是 `config.settings.production`（不是 local/test），验证了 production 配置下的迁移、manifest 静态收集与 gunicorn 启动；但 `DJANGO_ALLOWED_HOSTS=*`、关闭 SSL 重定向、临时 SECRET_KEY、Postgres `trust` 认证均为 **spike 测试专用，不能照搬上线**；容器进程以 root 运行，未做非 root 用户/只读文件系统等生产加固；未启动 Redis、未测登录 POST 与会话、未测 Celery/ASR/LLM、未测 Nginx/TLS。

**本次未验证（不要把结论扩大）**

- 已在 Docker Desktop 的 **Linux 容器**中实跑 `python:3.14-slim` 构建 + migrate / collectstatic / gunicorn（见上）；**未在真实 Linux 云主机上跑**，未验证 Docker Compose/Traefik/Nginx/HTTPS/域名/负载均衡/持久卷/对象存储。
- production settings 已用于容器实跑（测试环境变量），但未接真实 Redis（容器未启 Redis）、对象存储（OSS/COS/S3）、Sentry、SMTP/邮件；Celery/ASR/LLM 未测（本次 `use_celery=n`）。
- 未验证 HTMX 工作台、任何业务模型/权限/数据隔离、多租户；验证范围仅脚手架 + Unfold admin + 空库迁移 + 静态收集 + 生成项目自带测试。
- `psycopg[c]` 在具备 `libpq-dev`/`pg_config` 的机器上可编译路径未测（Docker 构建走 `psycopg[binary]`）；6.0.11 / 6.1.4 未跑生成项目 pytest（只跑了 check/migrate/collectstatic/admin）。

### 10.6 澄清：「一个公司 20–50 人、每人独立账号、各自数据」是不是多租户？

**不是多租户，而是「单租户 + 多用户」；方案 A（以及任何 Django 栈）原生支持这种场景。**

| 概念 | 租户边界 | 你的场景 |
|---|---|---|
| 多租户（multi-tenant SaaS） | **客户公司/组织**；一套部署同时服务多个互不可见的公司 | 不是：你只有一个公司 |
| 单租户 + 多用户（multi-user） | 你的公司是唯一租户；公司内多人各自有账号 | **是**：20–50 个顾问各自账号，数据按 owner/小组/角色共享或隔离 |

具体到「每个人都是单独账号，每个账号下有自己的数据」：

1. **独立账号**：Django 内置 `User`（cookiecutter 已生成自定义 User model）+ 登录/会话/密码校验/权限组，直接支持 20–50 人甚至更多。普通顾问不需要 `is_staff`；`is_staff` 只给管理员后台人员。
2. **每人自己的数据**：在业务表上加 `owner_id`（或 `created_by`）与 `team_id`，用统一 `data_scope` 控制可见范围：
   - `data_scope = 1（仅本人）`：只能看到/操作自己创建或负责的案件、简历、诊断、提纲、沟通记录、判定；
   - `data_scope = 2（本小组/部门及以下）`：小组长/主管能看到组内成员的数据；
   - `data_scope = 3（全部）`：老板/系统管理员看全公司；
   - 这样「默认每人只看到自己的数据」和「组长看本组」「管理员看全公司」可以按角色同时满足；业务上若某些候选人需要小组共享，可按对象授权（如 `django-guardian`）或调整 scope。
3. **必须收口的地方**：列表查询、详情访问、文件下载、批量 `delete/update/clear`、导出和后台任务都要带同一套范围校验（旧底座 P0 就是批量写漏了 `data_scope`）；单对象访问要校验对象归属，不能只靠前端隐藏按钮。
4. **管理员权限**：`superuser` 在 Django 设计中可看全部数据（用于运维/审计）；若要求「任何人都不能看他人数据」，则把普通角色限定为 scope=1，并对管理员操作留审计。工作台与 Django admin 是两套界面：顾问用工作台，admin 只给少数管理员。
5. **与 SaaS 的关系**：如果以后要卖给同行猎头公司（多租户 SaaS），就在 `Team` 之上再加 `Tenant` 层（`Tenant → Team → User`）；现在是单租户，不需要引入租户路由/schema 切换的复杂度，但按 §10.2 预留 `tenant_id` 缝即可。

一句话：**20–50 人、每人独立账号、各自数据 = 单租户多用户 + 行级数据范围**，是方案 A 最标准、最成熟的用法，不是多租户，也不需要为它引入 `django-tenants`。
