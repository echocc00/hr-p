# 整体框架选型系统复核 · 2026-12-26

> 日期：2026-12-26 ｜ 项目：hr-p ｜ 触发：用户质疑「整体框架基本还是之前的框架」，要求不预设 FastapiAdmin 是最佳实践、重新系统调研
> 性质：调研报告（撰写时只读；P0/P1 修复与提交见 §10 状态更新）｜ 证据截止：2026-12-26（来源抓取时间见文末）

## 0. 结论摘要（先回答两个问题）

**问 1：是直接复用了之前的资产，还是调研结果显示 FastapiAdmin 是最佳实践？**

**是直接复用之前资产 + 约束下的 boring 选择，不是调研意义上的最佳实践。** 一手证据就在旧文档里：

- `docs/wheel-first-方案-20261125.md:757`（原话）：「诚实回答：不是"最佳实践"意义上的最优解，而是『在已核实约束下的 boring 选择』」；
- 同文档 §2 判定「无合格整轮子」，只对 FastapiAdmin 做了 ✓/⚠️ 粗评（§3 模块表），**没有候选横向比较、没有安全评估、没有迁移成本评估**。

**问 2：重新系统调研后，FastapiAdmin 是最佳实践吗？**

**不是。** 结论分两层：

1. **从零选型**：FastapiAdmin 在 7 个候选中排第 5（加权 3.6/5），安全单项 2/5 为并列最差一档。更优路线是「FastAPI 官方生态 + 自建/精简 RBAC + sqladmin 类 admin 视图库」（4.0）或官方 full-stack 模板（3.7，若接受 React）。FastapiAdmin 的真实定位是**开箱能力最强（RBAC/菜单/数据范围/代码生成/插件化）、安全与成熟度最弱**的权衡品。
2. **从现状（已投入 1 个月 / 177 commits / 14,538 行 coach 业务 / firstcall 已过 pilot_kit 阶段门）**：**不建议立刻换框架**；建议「保留 FastapiAdmin 作为可替换的 admin 外壳 + 立即修补已核实的底座安全缺陷 + 收敛业务对底座的耦合 + 设定退出条件」。换框架的迁移代价（粗估 6–12 周）远大于先加固的代价（1–3 天）。

**最关键的一手发现（本地实测，此前未报告）：**

- 本地 `backend/app/core/base_crud.py` 的 `delete()/clear()/set()` **未应用 data_scope 条件**，与上游 2026-12-25 修复的高危 CVE-2026-160027（`< 3.5.3`，CVSS 4.0 7.1）漏洞形态一致；本地版本 `3.2.0 < 3.5.3`。
- 本地 `backend/app/config/setting.py:68` 的 `SECRET_KEY` 有公开字面默认值，且全文件没有针对它的启动校验（只有 `ALLOWED_HOSTS` 合并 validator）；生产若漏配环境变量，攻击者可用公开默认值伪造任意 JWT。
- 底座 `/api/v1/ops`（SSH + DB 控制台）与 `/system/ticket` 等模块默认挂载，业务未使用但扩大了攻击面。

---

## 1. 调研问题、约束与方法

### 1.1 问题

1. 当时选 FastapiAdmin 是「复用既有资产」还是「调研后的最佳实践」？
2. 在 hr-p 的约束下，候选方案有哪些？FastapiAdmin 处于什么位置？
3. 从现状出发，换框架 vs 加固 vs 重做底座的代价与建议是什么？

### 1.2 约束与既有事实

| 约束 | 内容 | 来源 |
|---|---|---|
| 业务形态 | 20–50 人猎头团队内部工作台；小组级数据隔离 + 审计留痕；不做多租户 SaaS、不做候选人自助端 | `docs/wheel-first-方案-20261125.md` §1 P0 校准 |
| 技术栈硬约束 | Python 后端（FunASR、简历解析、AI 编排同生态）+ Vue3 前端 + PostgreSQL；可迁移 macOS → Linux 云主机 | 同上 §1、§15.2 |
| 已建资产（2026-12-26 实测） | 177 commits（2026-11-25 起）；`backend/app` 360 个 py；`frontend/web/src` 242 个 vue；`module_coach` 101 py / 14,538 行；coach 前端 17 文件 / 5,799 行；41 个 coach 后端测试文件、27 个前端 spec | `git rev-list --count`、文件计数 |
| 业务对底座的耦合 | coach 的 101 个 py 中 71 个直接 `import app.core`（共 133 处）：`base_schema` 46、`exceptions` 24、`router_class` 12、`dependencies` 12、`base_model` 12、`logger` 10、`permission` 6、`base_crud` 6、`validator` 5；涉及 `AuthSchema` 38 文件、`Permission` 19、`UserMixin` 13、`CRUDBase` 7 | `grep` 实测 |
| 底座改动面 | `backend/app/core` 仅 2 个提交触及；前端 router/store 4 个提交触及；coach 相关 57 个提交 | `git log --oneline -- <path>` |
| 阶段状态 | contract #58 active，阶段 `pilot_kit`，gate #16 pass，`release:check --project 103` exit 0 | 前序会话记录 |

### 1.3 评分维度与权重（「从零选型」视角）

| 维度 | 权重 | 含义 |
|---|---|---|
| 安全与治理记录 | 20% | 已知 CVE、默认安全配置、安全响应速度、权限模型完备度 |
| 维护活跃与社区健康 | 15% | 维护者数量/集中度、更新频率、社区规模、发版规范 |
| 技术栈匹配 | 15% | Python async + SQLAlchemy/Alembic + PostgreSQL + Vue3，不引第二套 ORM/语言 |
| 开箱能力 | 15% | RBAC / 部门数据范围 / 菜单 / 审计 / 代码生成，直接省掉的工期 |
| 可扩展 / 可替换性 | 15% | 业务能否与底座解耦、未来换底座的迁移面 |
| 许可与依赖健康 | 10% | SPDX 许可清晰度、依赖数量与攻击面 |
| 交付速度 | 10% | 从零到可交付中后台的时间 |

> 说明：评分为**主观判断**，用于横向排序与暴露短板，不是客观度量；另设**硬约束一票否决**（见 §4.2），加权分不能单独作为决策依据。

### 1.4 证据等级

- **S（一手实测/官方公告）**：本地代码与命令输出、NVD/GHSA 公告、上游修复 commit patch、GitHub API 实时返回。
- **A（官方仓库/文档）**：候选仓库 README、Django 6.1 官方文档。
- 本报告**未采用**二手评测/营销页面。

---

## 2. 候选池（分层）

| 层 | 候选 | 纳入/排除理由 |
|---|---|---|
| 当前底座 | `fastapiadmin/FastapiAdmin` | 在役，必须评估 |
| 全栈脚手架 | `fastapi/full-stack-fastapi-template` | FastAPI 官方模板，46.5k star |
| 全栈脚手架 | `mizhexiaoxiao/vue-fastapi-admin` | Vue3 + FastAPI 同类竞品 |
| 全栈脚手架 | `fastapi-admin/fastapi-admin` | Tortoise ORM + Tabler，同类竞品 |
| Admin 库 + 自建 | `smithyhq/sqladmin`（原 `aminalaee/sqladmin`）+ 自建 RBAC | SQLAlchemy Admin for FastAPI |
| 认证库 + 自建 | `fastapi-users/fastapi-users` + 自建 | 只做认证/用户管理 |
| 纯自建 | FastAPI + SQLAlchemy 2 + Alembic + Pydantic + Vue3 Element Plus + 自研 RBAC/审计 | 完全可控 |
| 换语言/框架 | Django 6.1 + `cookiecutter-django` + `unfoldadmin/django-unfold` | 成熟但需换业务栈 |
| 低代码/平台 | `nocobase/nocobase`、`directus/directus`、`supabase/supabase` | 无法承载 Python AI 业务层（硬约束排除） |

---

## 3. 候选一手事实卡（2026-12-26 抓取）

### 3.1 FastapiAdmin（当前底座）

| 项 | 事实 | 来源 |
|---|---|---|
| 仓库 | `fastapiadmin/FastapiAdmin`，MIT | GitHub API |
| 规模/活跃 | 1,393 stars、370 forks、4 open issues；创建 2025-01-28；pushed 2026-12-25 | 同上 |
| 版本 | 本地 `backend/pyproject.toml` version `3.2.0`；上游最新 release v3.4.1（2026-11-28）；tags 已到 v3.5.6（含 v3.5.3 / v3.5.4 / v3.5.5） | `pyproject.toml`、GitHub API |
| 贡献者集中度 | `fastapiadmin` 452 commits、`zxkx0909` 33、`sanyuan0v0` 17，其余个位数 | contributors API |
| 开箱能力 | RBAC（用户/角色/部门/岗位/菜单/字典/参数/通知/工单/版本/日志 11 子模块）、data_scope 三级（1 仅本人 / 2 本部门及以下 / 3 全部）、代码生成器、插件化 `module_*` + `plugin.toml`、审计日志 | 本地代码 + 原选型文档 §15.1 |
| 安全记录（2026 年 NVD 公开 11 条 CVE） | **CVE-2026-111641**：auto-login 鉴权绕过，through 3.0，CVSS 4.0 **9.3 Critical**；**CVE-2026-111642 / GHSA-p7cm-h8w6-p4cm**：硬编码 JWT 签名密钥，through 3.0，CVSS 4.0 **8.7 High**（GHSA 8.8/8.7）；**CVE-2026-160027 / GHSA-9cxh-jfxq-pc39**：`CRUDBase.delete` 批量删除缺少 role data_scope 条件，<3.5.3，CVSS 4.0 7.1 High，2026-12-25 披露；另有 8 条 ≤2.2.0 的早期公告（CVE-2026-2975/2976/2977/2978/2979、CVE-2026-36724/36725/36728，CVSS 2.1–6.5） | NVD（keywordSearch=FastapiAdmin，2026-12-26 检索 11 条）/ GHSA / VulnCheck |
| 上游修复 commit | `3fccc0fec50ac26abf0617e58c2a87410fa2e51f`（2026-12-25，refs #584）：把 `_data_scope_condition()` 应用到 `delete`/`clear`/`set`，并新增 `tests/system/ticket/test_ticket_data_scope.py`（4 个回归用例） | commit patch |
| 架构质量（诚实列出） | 读路径 `_build_conditions` 有 Permission 条件，写路径没有（即本次 CVE 的根因）；默认挂载 `/ops`(SSH+DB 控制台)、`/generator`、`/task/storage`、`/ai` 等非业务模块；实时功能为单实例（原选型文档 §3 风险表） | 本地代码 + 原选型文档 |
| 本地已核实的缺陷形态 | ① `base_crud.py:269-301` 的 `delete/clear/set` 无 data_scope（见 §6.1）；② `setting.py:68` `SECRET_KEY` 公开默认值且无启动校验（见 §6.2） | 本地代码实测 |

### 3.2 fastapi/full-stack-fastapi-template（官方模板）

- 46,552 stars、9,279 forks、MIT、`is_template=true`；创建 2019-02-23；pushed 2026-12-24；open issues 14。
- 栈：FastAPI + **SQLModel** + PostgreSQL + **React/TS/Vite/Tailwind/shadcn/TanStack** + JWT + 邮箱找回密码 + Docker Compose/Traefik + GitHub Actions + Pytest + Playwright（README）。
- 短板：**无 RBAC / 菜单 / 审计 / 代码生成器**；前端为 React，不是 Vue3；业务前端需另建或重写。

### 3.3 mizhexiaoxiao/vue-fastapi-admin

- 2,299 stars、419 forks、MIT；创建 2023-08-11；**pushed 2025-07-04（约 18 个月未更新）**；Tortoise ORM + Vue3 + Naive UI。
- 判定：停更 + ORM 不符（Tortoise 非 SQLAlchemy）+ 非 Element Plus，不满足持续维护与迁移要求。

### 3.4 fastapi-admin/fastapi-admin

- 3,828 stars、462 forks、license **Other/NOASSERTION**、80 open issues；创建 2020-04-06；pushed 2026-12-20；Tortoise ORM + Tabler UI（非 Vue3）。
- 判定：许可不清晰、ORM 不符、UI 非 Vue3，排除。

### 3.5 smithyhq/sqladmin（+ 自建 RBAC）

- 2,877 stars、324 forks、**BSD-3-Clause**；创建 2021-12-22；pushed 2026-12-14；SQLAlchemy Admin for FastAPI/Starlette（61 open issues）。
- 定位：成熟的 SQLAlchemy 后台视图库，**不是全栈**（无 RBAC/菜单/审计/代码生成），需自建认证授权与业务层。
- 判定：安全维护与许可最好的「零件轮子」，最符合「最佳实践 = 官方生态 + 自选零件」路线。

### 3.6 fastapi-users/fastapi-users

- 6,271 stars、MIT；pushed 2026-11-18；仅认证/用户管理（注册、登录、JWT、邮箱验证、重置）。
- 定位：若走自建路线，可作为认证零件，但 RBAC/数据范围仍要自己写。

### 3.7 Django 生态（cookiecutter-django + django-unfold）

- `cookiecutter/cookiecutter-django`：13,650 stars、BSD-3-Clause、pushed 2026-12-26；`unfoldadmin/django-unfold`：3,802 stars、MIT、pushed 2026-12-25。
- Django 6.1 官方文档：内置 `User/Group/Permission` 模型级权限（add/change/delete/view），`ModelAdmin` 提供 `has_*_permission()` 可做对象级定制，生态成熟。
- 判定：从零新项目且接受 Django + 模板 UI 的话是「最佳实践」级选择；但对 hr-p 是**硬约束冲突**（coach 101 py / 14,538 行 async SQLAlchemy 2.0 代码 + Vue3 前端 + firstcall 已交付），排除于当前选项。

### 3.8 低代码/平台类（排除项）

| 候选 | 事实 | 排除理由 |
|---|---|---|
| `nocobase/nocobase` | 25,394 stars、license Other/NOASSERTION、pushed 2026-12-26 | TS 低代码平台，承载不了 Python AI 业务（rubric/诊断/首轮沟通 LLM 链路）；许可不清晰 |
| `directus/directus` | 39,458 stars、license Other/NOASSERTION、pushed 2026-12-22 | 同上 |
| `supabase/supabase` | 116,389 stars、Apache-2.0、pushed 2026-12-26 | BaaS（TS + Postgres）；只可作 DB/存储/认证备选，不替代 FastAPI 业务框架 |

---

## 4. 从零选型评分矩阵

### 4.1 评分表（1–5，主观判断；2026-12-26）

| 候选 | 安全 20% | 维护 15% | 栈匹配 15% | 开箱 15% | 可扩展 15% | 许可 10% | 速度 10% | **加权** |
|---|---|---|---|---|---|---|---|---|
| **sqladmin + 自建** | 4 | 4.5 | 4.5 | 2.5 | 4.5 | 5 | 3 | **4.00** |
| Django + cookiecutter + Unfold | 4.5 | 5 | 1.5 | 4.5 | 4.5 | 5 | 2 | 3.93 |
| 纯自建（FastAPI + SQLAlchemy + Vue3 + 自研 RBAC） | 4 | 4 | 5 | 1.5 | 5 | 5 | 1.5 | 3.78 |
| FastAPI 官方 full-stack 模板 | 4.5 | 5 | 3 | 1.5 | 4.5 | 5 | 2 | 3.70 |
| **FastapiAdmin（当前）** | **2** | **2.5** | **5** | **5** | **3** | **4** | **5** | **3.63** |
| vue-fastapi-admin | 2.5 | 1 | 3 | 4 | 3 | 4 | 4 | 2.95 |
| fastapi-admin | 2.5 | 3.5 | 2 | 4 | 2.5 | 2 | 3 | 2.80 |

### 4.2 硬约束门禁（加权分之上的否决项）

1. **技术栈硬约束**：必须 Python async + SQLAlchemy/Alembic + PostgreSQL + Vue3。→ Django 3.93 因栈不匹配（async SQLAlchemy 业务层与 Vue3 前端需重写/重接）**一票否决**；vue-fastapi-admin、fastapi-admin 因 Tortoise ORM 与维护/许可问题否决；低代码因无法承载 Python AI 业务层否决。
2. **留存的合格候选排序**：sqladmin + 自建（4.00）> 纯自建（3.78）> 官方模板（3.70，React 需接受）> FastapiAdmin（3.63）> 其余。

### 4.3 敏感性（权重变动是否改变结论）

- 安全权重 20%→25%、栈匹配 15%→10%：sqladmin 4.03，官方模板 3.75，FastapiAdmin 3.58 → 排名不变。
- 七维等权（各 14.3%）：sqladmin 4.00、Django 3.93、FastapiAdmin 3.79、纯自建 3.71、官方模板 3.74 → **FastapiAdmin 仍不是最高，且安全单项持续垫底**。
- 结论稳健：**「FastapiAdmin 不是最佳实践」不依赖权重选择**。

---

## 5. 现项目迁移 / 退出成本（第二视角）

> 以下工时为**粗略判断**（基于代码计数、耦合面与既有交付事实），不是实测排期。

| 方案 | 要做的事 | 粗估代价 | 主要风险 | 判定 |
|---|---|---|---|---|
| **A. 保留外壳 + 加固 + 解耦** | 自补 `delete/clear/set` data_scope 补丁 + 回归测试；SECRET_KEY 生产强校验；评估摘除 `/ops` 等未用模块；把 coach 对 `app.core` 的 133 处导入收敛到适配层 | 加固 **1–3 天**；解耦 **1–2 周**（可分步） | 低-中：修补不彻底则底座越权面仍在；解耦需回归 | **推荐（当前最优）** |
| B. 换官方 full-stack 模板 | 重写底座适配层（Auth/CRUD/Permission/响应/分页/异常/菜单）；保留 FastAPI 路由与 SQLAlchemy 模型可部分复用；前端 React 化则 242 vue + 27 spec 重写或保留 Vue 另接新后端 | **6–12 周**（后端 2–4 周 + 前端 4–8 周） | 高：打断已过 `pilot_kit` 的交付；双栈运维 | 暂不推荐 |
| C. 换 Django + Unfold | coach 101 py / 14,538 行 async SQLAlchemy 业务层重写 + Vue3 前端重接 + 迁移重做 | **3–6 个月** | 极高 | 不推荐 |
| D. 换低代码 | coach AI 链路无法承载 | — | 不可行 | 排除 |
| E. 换 vue-fastapi-admin / fastapi-admin | 停更 / 许可不清 / Tortoise ORM | — | 换完更差 | 排除 |

**为什么不是立刻换框架**：已建成 177 commits、14.5k 行 coach 业务、firstcall 已过 pilot_kit 阶段门；coach 对底座耦合 71/101 文件（133 处 import），迁移不是「换个壳」而是重做底座适配层 + 前端。相反，当前已核实的两个本地安全缺陷可以在 1–3 天内修补。**「框架不是最佳实践」这个判断成立，但「因此现在立刻换框架」不是成本最优。**

---

## 6. 当前底座关键安全核对（一手）

### 6.1 CVE-2026-160027 / GHSA-9cxh-jfxq-pc39（批量变更绕过 data_scope；修复前状态，见 §10）

- **公告**：FastapiAdmin < 3.5.3，`CRUDBase.delete` 批量删除缺少 role `data_scope` 条件，授权绕过；ticket / ssh / dbconsole 删除端点可删他人记录；CVSS 4.0 **7.1 High**；2026-12-25 披露；修复 commit `3fccc0fec50ac26abf0617e58c2a87410fa2e51f`（tag v3.5.3）。来源：NVD CVE-2026-160027、GHSA-9cxh-jfxq-pc39、VulnCheck。
- **上游修复内容**（patch 原文要点）：新增 `_data_scope_condition()`（委托 `Permission(...)._permission_condition()`）；`delete`、`clear`、`set` 在构造 SQL 时追加该条件；`_build_conditions` 改为复用该方法；新增 `test_ticket_data_scope.py` 4 个用例（self 范围删/改/清空不得越过本人数据；超管可跨边界）。
- **本地适用性（静态核对）**：
  - `backend/pyproject.toml` version `3.2.0 < 3.5.3`；
  - `backend/app/core/base_crud.py:269-301` 的 `delete()/clear()/set()` 与上游修复前代码一致，**均未应用** data_scope；读路径 `_build_conditions`（335–337 行）有 `Permission(...)._permission_condition()`，与 CVE 描述的「读路径有、写路径无」完全一致；
  - `git log -- backend/app/core/base_crud.py` 只有落地提交 `395ae9c`，本地未做过该文件改动（不存在「已自行修复」的可能）；
  - 暴露面：`app/modules/system/ticket` 等 20+ 处 `delete(ids=...)` 走 `CRUDBase.delete`，且 `TicketService.delete` 直接调 `TicketCRUD.delete(ids=ids)`，无 service 层前置归属校验；`/api/v1/ops`（`SshRouter`、`DbConsoleRouter`）与 `/system/ticket` 默认挂载在 `backend/app/api/v1/routers.py` 的 `DOMAIN_CONTROLLERS`。
- **对 coach 业务的影响（缓解，但不免疫）**：
  - `module_coach` 只有 2 处删除调用：`case/service.py:306` 与 `firstcall/service.py:415`；两者都先经 `scoped_crud()` / `crud.get()`（作用域过滤后的查询）判定对象可见后才删；且 `module_coach` 内**没有 `.set(` / `.clear(` 调用**（grep 实测）。
  - 因此 coach 自身接口在该 CVE 上风险低；但底座 `/system/ticket`、`/ops` 等模块处于未修复状态，且一旦业务层未来出现漏校验的删除/批量更新，就会退化为越权。
- **结论**：本地处于该 CVE 的未修复形态（静态证据充分），未做真实越权 PoC（本机无 Docker/PostgreSQL）。

### 6.2 默认 SECRET_KEY 风险（修复前状态，见 §10）

- `backend/app/config/setting.py:68`：`SECRET_KEY: str = "fastapiadmin-dev-secret-key-do-not-use-in-production"`，注释称「必须通过环境变量 SECRET_KEY 设置，无默认值」，但**实际存在默认值**；
- 全文件仅 1 个 `model_validator`（252 行，仅合并 `ALLOWED_HOSTS`），**没有**对 `SECRET_KEY` 是否仍为默认值的启动校验；`ENVIRONMENT=PROD` 也没有对应强校验；
- 容器部署侧有兜底：`docker/fastapiadmin/docker-compose.yaml:123` 与 `docker/docker-compose.dev.yaml:117` 使用 `${SECRET_KEY:?...}` 强制要求；但裸进程/非 compose 部署可能漏配；
- 影响：若生产漏配环境变量，JWT 用公开默认值签名，攻击者可伪造任意用户/超级管理员 token。这与 CVE-2026-111642（≤3.0 硬编码 JWT 密钥，CVSS 8.8/8.7）属**同一风险模式**；本地说法是「3.2.0 且可用 env 覆盖」，**不能直接说 CVE-2026-111642 适用**。

### 6.3 其他 CVE 的适用性判断（保守表述）

| CVE | 影响版本 | 本地判断 |
|---|---|---|
| CVE-2026-111641（auto-login 鉴权绕过，9.3 Critical） | ≤3.0 | 本地 3.2.0；`grep` 未发现 `auto-login`/`auto_login` 路由；**倾向不适用但未做全量路由核对** |
| CVE-2026-111642 / GHSA-p7cm-h8w6-p4cm（硬编码 JWT 密钥，8.8/8.7 High） | ≤3.0 | 本地 3.2.0 且默认值可被 env 覆盖；**但默认值 fallback 风险仍在（见 §6.2）** |
| CVE-2026-2975 / 2976 / 2977 / 2978 / 2979（信息泄露、上传不受限等） | ≤2.2.0 | 本地 3.2.0 超出范围；未逐一核对代码（NVD 评分 2.1–5.5） |
| CVE-2026-36724 / 36725 / 36728（DoS、markdown XSS） | v2.2.0 | 本地 3.2.0 超出范围；未逐一核对代码（NVD 评分 5.4–6.5） |

### 6.4 治理与维护风险

- 2025-01 创建的年轻项目，贡献者高度集中（头号贡献者 452 commits，第二 33）；
- 安全修复由外部披露驱动（#584 于 2026-12-25 才修），NVD 关键字检索共 11 条 CVE（8 条 ≤2.2.0 的早期公告 + 3 条 2026-10 之后的高危/严重公告）；
- releases 与 tags 不一致（最新 release v3.4.1，tags 到 v3.5.6）—— 发版流程粗糙；
- 底座默认挂载大量业务未用模块（`/ops` SSH+DB 控制台、`/generator`、`/task/storage`、`/ai`），增加攻击面与审计负担；
- 既有底座债（`docs/遗留债清单.md`）：D8 SQLite 写锁、D11 lint 会改文件、D15 镜像偏斜。

---

## 7. 结论与建议

### 7.1 结论（直接回答用户）

1. **当初是复用旧资产，不是调研后的最佳实践**：旧文档自己就写明「不是最佳实践意义上的最优解」；当时没有候选横向比较，也没有安全评估。
2. **系统调研确认 FastapiAdmin 不是最佳实践**：从零选型它在 7 个候选中排第 5，安全单项垫底；其 2026 年 NVD 公开记录（11 条 CVE，含 2026-10 之后的 Critical 9.3 与 High 8.7/7.1）与年轻单点维护的成熟度不支持「最佳实践」定位。
3. **但当前不建议立刻换框架**：已建资产（177 commits、14.5k 行 coach、firstcall 已过 pilot_kit）与 71/101 文件的底座耦合使迁移代价达 6–12 周；而本地已核实的两个安全缺陷可在 1–3 天内修补。
4. **正确定位调整**：把 FastapiAdmin 当作**可替换的 admin 外壳**而不是「可信安全底座」——授权与数据隔离以 `module_coach` 业务层自己掌握为准，底座只做菜单/CRUD/审计的加速器。

### 7.2 建议（按优先级）

**P0 · 立即（1–3 天，建议在下一轮开始前完成）**

1. **修补 CVE-2026-160027 同款漏洞**：照上游 `3fccc0f` 把 `_data_scope_condition()` 应用到 `base_crud.py` 的 `delete/clear/set`（或评估整体升级到 v3.5.3+ 的 `base_crud.py`），并补 `test_ticket_data_scope.py` 同款回归用例。
2. **SECRET_KEY 生产强校验**：`ENVIRONMENT=PROD` 且 `SECRET_KEY` 仍为默认值时启动失败（删除默认值或显式校验）；同时确认部署文档要求独立生成 `DATA_ENCRYPTION_KEY`。
3. **收紧攻击面**：评估从 `backend/app/api/v1/routers.py` 的 `DOMAIN_CONTROLLERS` 摘除业务未使用的 `/ops`（SSH、DB 控制台）等模块（并清理对应菜单/权限种子）；coach 走自己的 `module_coach` 插件路由，不受影响。

**P1 · 中期（2–4 周）**

4. **收敛耦合**：把 coach 的 71 个文件 / 133 处 `from app.core...` 收敛到 `module_coach/common` 适配层（如 AuthSchema → 自有类型别名、CRUD/权限统一出口），为未来换底座保留可控迁移面。
5. **建立安全跟踪**：订阅 FastapiAdmin 的 GHSA/NVD 公告；每次升级锁文件做 `pip-audit`；把「上游版本落后 ≥ 1 个 minor 且含安全修复」列为运维事件。

**P2 · 结构升级（可选，按触发条件启动）**

6. **若要从「最佳实践」视角重做底座**：目标形态 = FastAPI 官方生态 + SQLAlchemy 2.0 + Alembic + Vue3 Element Plus + 自建最小 RBAC + sqladmin 作为内部数据维护视图（或接受 React 则用官方 full-stack 模板）。迁移次序：先完成 P1 解耦 → 在独立分支验证新底座 → 双跑对比 → 切换。**不在 pilot 阶段启动**。

**退出条件（满足任一条即启动换底座评估）**

- 底座再出现未及时修复的高危 CVE（披露后 > 7 天无补丁），或出现疑似数据泄露的越权事件；
- 需要多实例 / 细粒度对象级权限 / 多租户 / 更强审计合规，而底座架构无法满足；
- 上游停更 > 6 个月或维护者失联；
- 底座升级引发的业务回归 > 1 周，维护成本超过自建。

---

## 8. 未验证项与诚实边界

- **未做真实越权 PoC**：本机无 Docker/PostgreSQL，无法运行 PG 集成；CVE-2026-160027 的本地适用性是「版本号 + 代码形态 + 服务层调用链」的静态核对结论，**未在运行态复现**。
- **未逐条核对 ≤3.0 的 CVE 全量适用性**：仅 grep 未发现 auto-login 路由；不能断言所有旧 CVE 均不适用。
- **未读取 `backend/env/.env*` / `docker/.env*` 的真实值**（避免打印凭据），因此无法确认生产配置实际是否设置了 `SECRET_KEY`。
- **评分为主观判断、工时为粗估**；未实测替代框架的搭建时间。
- **未逐一核对上游 v3.4.1→v3.5.6 每个 tag 的 diff**（只核对了 v3.5.3 修复 commit `3fccc0f` 的完整 patch 与 tags 列表）。

---

## 9. 来源清单（均为 2026-12-26 抓取/实测）

**本地一手（S）**
- `backend/pyproject.toml`（version 3.2.0）
- `backend/app/core/base_crud.py:269-301`（delete/clear/set 无 data_scope）、`:330-338`（_build_conditions 有 Permission 条件）
- `backend/app/core/permission.py:26-90`（Permission 数据范围实现）
- `backend/app/config/setting.py:68`（SECRET_KEY 默认值）、`:252-270`（唯一 model_validator 仅合并 ALLOWED_HOSTS）
- `backend/app/api/v1/routers.py`（DOMAIN_CONTROLLERS 含 `/ops`、`/system`）、`backend/app/modules/ops/{ssh,dbconsole}`、`backend/app/modules/system/ticket`
- `backend/app/plugin/module_coach/{case/service.py:306, firstcall/service.py:415}`（删除前有 scoped 校验）
- `backend/app/core/discover.py`（插件路由自动发现 `module_*`）
- `docker/fastapiadmin/docker-compose.yaml:123`、`docker/docker-compose.dev.yaml:117`（`${SECRET_KEY:?...}`）
- `docs/wheel-first-方案-20261125.md:757`（「不是最佳实践意义上的最优解」）、§2（无合格整轮子）、§15.1
- `git log` / `find` / `grep` 统计（177 commits、360 py、242 vue、101 py/14,538 行 coach、71/101 文件 import app.core、133 处）

**外部一手（S/A）**
- https://api.github.com/repos/fastapiadmin/FastapiAdmin
- https://api.github.com/repos/fastapiadmin/FastapiAdmin/releases/latest
- https://api.github.com/repos/fastapiadmin/FastapiAdmin/contributors?per_page=10
- https://api.github.com/repos/fastapiadmin/FastapiAdmin/tags?per_page=50
- https://github.com/fastapiadmin/FastapiAdmin/commit/3fccc0fec50ac26abf0617e58c2a87410fa2e51f.patch
- https://nvd.nist.gov/vuln/detail/CVE-2026-160027
- https://nvd.nist.gov/vuln/detail/CVE-2026-111641
- https://nvd.nist.gov/vuln/detail/CVE-2026-111642
- https://nvd.nist.gov/vuln/detail/CVE-2026-2979
- https://github.com/advisories/GHSA-9cxh-jfxq-pc39
- https://github.com/advisories/GHSA-p7cm-h8w6-p4cm
- https://www.vulncheck.com/advisories/fastapiadmin-before-3.5.3-authorization-bypass-via-ids-in-crudbase-delete
- https://api.github.com/repos/fastapi/full-stack-fastapi-template
- https://raw.githubusercontent.com/fastapi/full-stack-fastapi-template/master/README.md
- https://api.github.com/repos/mizhexiaoxiao/vue-fastapi-admin
- https://api.github.com/repos/fastapi-admin/fastapi-admin
- https://api.github.com/repos/aminalaee/sqladmin
- https://api.github.com/repos/fastapi-users/fastapi-users
- https://api.github.com/repos/unfoldadmin/django-unfold
- https://api.github.com/repos/cookiecutter/cookiecutter-django
- https://api.github.com/repos/supabase/supabase
- https://api.github.com/repos/nocobase/nocobase
- https://api.github.com/repos/directus/directus
- https://docs.djangoproject.com/en/6.1/topics/auth/default/

---

## 10. 修复状态更新（2026-12-26 后续，P0/P1 已落地）

> 本节记录报告写完后按用户指令完成的 P0/P1 修复；上文第 6 节描述的是**修复前**的本地状态。

| 项 | 落地内容 | 证据 |
|---|---|---|
| P0-1 CVE-2026-160027 回移 | `backend/app/core/base_crud.py`：新增 `_data_scope_condition()`，`delete/clear/set` 统一应用 Permission data_scope（与上游 `3fccc0f` 一致）；`_build_conditions` 复用；新增 SQLite 实测回归 `backend/tests/test_base_crud_data_scope.py`（3 项越权场景先红后绿） | 该文件 + 测试 |
| P0-2 SECRET_KEY 强校验 | `backend/app/config/setting.py`：`DEFAULT_SECRET_KEY` 常量 + `_validate_prod_secret_key`（PROD 下空/默认值启动抛错）；新增 `backend/tests/test_secret_key_guard.py` | 该文件 + 测试 |
| P0-3 摘除 /ops | `backend/app/api/v1/routers.py` 移除 `/ops`（SSH + DB 控制台）；`backend/sql/sys_menu.json` 移除运维管理节点（11 个根节点）；删除失效的 ops 集成测试；新增 `backend/tests/test_ops_routes_disabled.py` | 路由表 + 种子 + 测试 |
| P1-1 底座解耦适配层 | 新增 `backend/app/plugin/module_coach/common/core_adapter.py`；coach 74 个文件 167 处 `from app.<底座>` 导入统一改走适配层；新增 `backend/tests/test_coach_core_isolation.py` 守卫（除适配层外禁止直接依赖底座） | 适配层 + 测试 |
| P1-2 上游安全跟踪 | 新增 `docs/security/upstream-tracking.md`（11 条 NVD CVE 登记 + SLA + 退出条件）与 `scripts/check_upstream_security.py`（版本/tags/release/NVD 巡检，退出码 0/1/2）；首次运行返回 1（本地 3.2.0 落后 v3.5.6 + NVD 11 条待人工复核） | 文档 + 脚本运行输出 |
