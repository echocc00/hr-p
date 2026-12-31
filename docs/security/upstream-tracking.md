# 上游安全跟踪 · FastapiAdmin（P1）

> **历史文档（2026-12-31）**：本文针对旧 FastAPI 栈（FastapiAdmin 底座）。旧栈已从 `main` 移除并冻结于 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`；文中引用的 `backend/` 路径与 `scripts/check_upstream_security.py` 均不在现行 `main` 中。现行 Django 栈依赖与安全更新通过 `uv.lock` + `.github/workflows/ci.yml` 验证，恢复旧栈维护时再按本文巡检。

> 建立：2026-12-26 ｜ 关联：`docs/research/2026-12-26-framework-selection.md` §6、§7.2 P1-2
> 目的：底座 FastapiAdmin 不是「可信安全边界」；对其版本、公开公告和本地补丁建立可重复的跟踪动作。

## 1. 当前口径

| 项 | 值 |
|---|---|
| 上游仓库 | `fastapiadmin/FastapiAdmin`（MIT，非 PyPI 包；以代码快照进入本仓库 `backend/app`） |
| 本地版本 | `backend/pyproject.toml` `version = "3.2.0"` |
| 本地已回移的安全补丁 | `backend/app/core/base_crud.py`：`delete/clear/set` 应用 `Permission` data_scope（回移上游 commit `3fccc0f`，CVE-2026-160027 / GHSA-9cxh-jfxq-pc39，< 3.5.3） |
| 本地其他加固 | ① 生产环境 `SECRET_KEY` 非默认/非空启动强校验（`app/config/setting.py::_validate_prod_secret_key`）；② `/api/v1/ops`（SSH + DB 控制台）不再挂载、菜单种子已移除 |

## 2. 已登记的上游安全公告（2026-12-26 NVD keywordSearch=FastapiAdmin 共 11 条）

| 编号 | 影响版本 | 严重度（NVD） | 问题 | 本地状态 |
|---|---|---|---|---|
| CVE-2026-160027 / GHSA-9cxh-jfxq-pc39 | < 3.5.3 | High（CVSS 4.0 7.1） | `CRUDBase.delete/clear/set` 批量变更缺少 `data_scope` 条件，授权绕过 | **已回移修复**（`base_crud.py`），含回归测试 `backend/tests/test_base_crud_data_scope.py` |
| CVE-2026-111641 | through 3.0 | Critical（CVSS 4.0 9.3） | auto-login 端点鉴权绕过 | 本地 3.2.0 版本超出；且无 auto-login 路由；未逐条核对全量路由（保守记为「不适用待核」） |
| CVE-2026-111642 / GHSA-p7cm-h8w6-p4cm | through 3.0 | High（CVSS 4.0 8.7） | 硬编码 JWT 签名密钥 | 本地 3.2.0 版本超出；但默认值 fallback 风险模式已由 SECRET_KEY 生产强校验关闭 |
| CVE-2026-2975 | ≤ 2.2.0 | Medium（CVSS 4.0 5.5） | `init_app.reset_api_docs` 信息泄露 | 本地 3.2.0 超出影响范围（未逐条核对代码） |
| CVE-2026-2976 | ≤ 2.2.0 | Low（CVSS 4.0 2.1） | 文件下载 `file_path` 信息泄露 | 同上 |
| CVE-2026-2977 | ≤ 2.2.0 | Low（CVSS 4.0 2.1） | 文件上传不受限 | 同上 |
| CVE-2026-2978 | ≤ 2.2.0 | Low（CVSS 4.0 2.1） | params 上传不受限 | 同上 |
| CVE-2026-2979 | ≤ 2.2.0 | Low（CVSS 4.0 2.1） | 头像上传不受限文件上传 | 同上 |
| CVE-2026-36724 | v2.2.0 | Medium（CVSS 3.1 6.5） | 任务更新未捕获异常 DoS | 同上 |
| CVE-2026-36725 | v2.2.0 | Medium（CVSS 3.1 6.1） | notice markdown XSS | 同上 |
| CVE-2026-36728 | v2.2.0 | Medium（CVSS 3.1 5.4） | AI 助手聊天 markdown XSS | 同上 |

> 说明：NVD 关键字检索共 11 条；本地 3.2.0 需重点核对的是 `< 3.5.3` 的 CVE-2026-160027（已回移修复）；其余公告版本范围均早于 3.2.0，但「版本超出」不等于已逐条核对代码。

## 3. 例行检查动作

### 3.1 版本与公告巡检（历史命令；脚本已随旧栈移除）

```bash
backend/.venv/bin/python scripts/check_upstream_security.py
```

- 读取 `backend/pyproject.toml` 的本地版本；
- 拉取上游 tags / 最新 release；
- 用 NVD API 按关键字 `FastapiAdmin` 检索公告并打印；
- 退出码：`0` = 未落后且无公告；`1` = 需人工复核（落后或有 CVE）；`2` = 网络不可达（不能据此判定安全）。

**频率**：每次发版前跑一次；有升级底座计划时必跑；建议接入 CI 的定时 job（每周）。

### 3.2 上游公告订阅（人工一次性设置）

- GitHub：`fastapiadmin/FastapiAdmin` 页面 → Watch → Custom → 勾选 **Releases** 与 **Security alerts**；
- NVD：https://nvd.nist.gov/vuln/search/results?query=FastapiAdmin 或使用 NVD API 关键字订阅；
- GitHub Advisory Database：https://github.com/advisories?query=FastapiAdmin。

### 3.3 存量环境注意事项（P0 之后）

- **`SECRET_KEY`**：Docker Compose 已用 `${SECRET_KEY:?...}` 强制；裸进程/其他部署方式必须在 `backend/env/.env.<env>` 设置非默认且非空的 `SECRET_KEY`，否则 `ENVIRONMENT=prod` 时启动直接失败（`_validate_prod_secret_key`）。`backend/env/.env.dev.example`、`docker/.env.development.example`、`docker/fastapiadmin/.env.example` 均包含 `SECRET_KEY` 配置项。
- **`/ops` 下线**：新库初始化使用更新后的 `backend/sql/sys_menu.json`（11 个根节点、无 `module_ops:*`）；已初始化过的存量库仍残留 `/ops` 菜单/权限行，需要在菜单管理界面按子树删除或按 `parent_id` 递归清理（本次未提供数据迁移 SQL）；`frontend/web/src/views/module_ops` 与 `api/module_ops` 前端文件暂保留（菜单下线后不可达，后续重构一并清理）。
- **巡检脚本首次运行返回 1 属预期**：本地版本 3.2.0 落后上游 v3.5.6，且 NVD 检索到 11 条相关 CVE 待逐条人工复核（其中 `<3.5.3` 的 CVE-2026-160027 已回移修复）。

### 3.4 升级/回移时的必做项

1. 读上游 release / commit，确认是否包含安全修复（不要只看 tag；本次发现 release 最新为 v3.4.1 而 tags 已到 v3.5.6，发版不同步）；
2. 升/回移后跑：
   - `cd backend && .venv/bin/python -m pytest -q tests/test_base_crud_data_scope.py tests/test_secret_key_guard.py tests/test_ops_routes_disabled.py tests/test_coach_core_isolation.py`
   - 现有全量相关测试（至少 `tests/test_coach_*.py`、`tests/test_base_crud_*.py`、`tests/test_security_defaults.py`）；
3. 如依赖锁文件变化，跑依赖审计（如 `pip-audit` 已安装则使用；未安装时至少人工 diff `pyproject.toml` / `requirements/base.txt`，并跑 `tests/test_dependency_drift_guard.py`）。

## 4. 处置 SLA 与退出条件（与调研报告一致）

- **高危 CVE 披露后 > 7 天无补丁/无可行回移 → 触发「退出条件」评估**：启动替换底座（目标形态：FastAPI 官方生态 + 自建最小 RBAC + sqladmin 类 admin 视图库）。
- 上游停更 > 6 个月或维护者失联 → 启动退出评估。
- 底座升级引发的业务回归 > 1 周 → 启动退出评估。
- 业务需要多实例 / 细粒度对象级授权 / 多租户 / 强审计而底座不支持 → 启动退出评估。
