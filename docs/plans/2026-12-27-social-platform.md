---
status: current
date: 2026-12-27
phase: 2026-12-27-social-platform
---

# 计划：网搜来源新增「社交平台」+ Maigret 人工触发检索助手

## Route Card（code-flow）

- 级别：**L2 小功能**（沿用既有 firstcall 服务/视图/模板结构与标准卡 `web-crud`/`ui-web`，无架构决策、不新增 Django 依赖）
- 链条：wheel-first 快查（已完成 P0–P4：`docs/research/2026-12-27-social-platform-reuse.md`，选定 Maigret 0.6.7 / MIT）→ mini-plan → TDD（红→绿）→ verification → 终审
- UI 档位：**touch**（节点 2 新增小表单 + HTMX 结果区；复用既有 `.form/.field/.btn/.chain-materials/.badge` 组件与 tokens；不新增页面）
- 跳过：vc-design 全量（沿既有模块卡与 `ui-web` 标准卡）、writing-plans 全量任务卡（≤1 天，本文件即 mini-plan）
- 停止条件：不引入 Django 第三方依赖；不改旧 `backend/`、`frontend/`、旧 Docker；不自动写入节点 2 事实/不自动入库；不做邮箱账号枚举；不查泄露库；Maigret 未安装时只提示不可用、不阻断手工录入

## 对齐（谁 / 结果 / 边界）

- **谁在什么时刻用**：顾问在案件详情 `/cases/<pk>/` 或 `/cases/<pk>/first-call/` 的节点 2「网搜事实」录入材料时，① 可把社交平台公开主页作为一条材料（来源类型=社交平台）；② 可输入候选人公开用户名或邮箱前缀，触发外部 Maigret 检索公开主页线索，逐条人工确认后写入材料。
- **结果型成功标准**（AC）：
  - **AC-1 来源类型**：`FirstCallMaterial.SourceType` 新增 `social_platform`「社交平台」；模型 choices、`SOURCE_TYPES`/`SOURCE_TYPE_LABELS`、迁移、视图下拉、材料列表徽标、节点 2 输出快照 `source_type`/`source_type_label` 全链路一致；存量五类不受影响。
  - **AC-2 检索服务**（`hrp/firstcall/social_search.py`）：输入合法用户名或邮箱（按邮箱前缀推导候选用户名，并明确告知不是按邮箱直查）→ 以子进程调用 `HRP_MAIGRET_BIN`（默认 `maigret`），固定安全参数（`--json simple`、`--no-autoupdate`、`--no-recursion`、`--no-color`、`--no-progressbar`、`--exclude-tags porn,dating`、`--timeout`、`--top-sites`），禁用 `--ai`/`--cloudflare-bypass`/`--use-disabled-sites`/`--all-sites`；超时/未安装/非零退出/坏 JSON 映射为可读中文错误；只解析 `http(s)` 主页 URL；**不写数据库**。（实现期复核：Maigret 0.6.7 无 `--confidence` 参数、simple JSON 无置信度字段，已移除该参数与假置信度，改按站点 rank 排序并标注「待人工核实」。）
  - **AC-3 页面交互**：节点 2 增加「社交平台检索助手（Maigret）」表单 + 结果区（HTMX POST partial；非 HTMX 回退整页）；每条候选用独立表单提交到既有材料添加接口（`source_type=social_platform`、可信度=中），点击「确认并添加为材料」才落库；空输入/未安装/超时/空结果均有可读提示；未登录 302、跨数据范围 403 并记审计。
  - **AC-4 验证与文档**：新增单测/视图测试/真实子进程假 Maigret E2E；更新两个既有枚举断言；金路径脚本增加社交平台检索 + 确认添加断言；更新 `docs/firstcall-chain/使用与验收.md`、`docs/decisions.md`；`pytest`/`ruff`/`manage.py check`/`makemigrations --check`/两个金路径脚本/UI source audit + 1280 守卫 + 390 检查通过。
- **非目标**：不自动把检索结果写入 `FirstCallNode` 或材料；不做跨平台关键词内容搜索；不做邮箱枚举（Holehe/socialscan 方式）；不查泄露库（HudsonRock/HIBP）；不启用 Maigret AI 画像；不新增 Django/前端依赖；不改旧栈。

## Files / Interfaces

| 文件 | 改动 |
|---|---|
| `django/hrp/firstcall/constants.py` | `SOURCE_TYPES` 增加 `social_platform`（before `other`）；`SOURCE_TYPE_LABELS["social_platform"] = "社交平台"` |
| `django/hrp/firstcall/models.py` | `FirstCallMaterial.SourceType.SOCIAL_PLATFORM = "social_platform", "社交平台"` |
| `django/hrp/firstcall/migrations/0003_*.py` | `AlterField` choices（仅选项变更，无数据迁移） |
| `django/hrp/firstcall/social_search.py`（新） | `SocialSearchError` / `SocialCandidate` / `SocialSearchResult` / `normalize_query(raw)` / `search_accounts(raw)`；env：`HRP_MAIGRET_BIN`、`HRP_MAIGRET_TIMEOUT`（默认 60s）、`HRP_MAIGRET_SITE_TIMEOUT`（默认 6s）、`HRP_MAIGRET_TOP_SITES`（默认 500）；候选按 Maigret `rank` 升序，只保留 `status=Claimed` 且 `http(s)` 主页 URL |
| `django/hrp/workbench/views.py` | 新增 `FirstCallSocialSearchView`（POST，`_CaseAccessMixin` + `action="update"`；HTMX 返回 partial，否则整页）；`_chain_context` 增加 `social_search*` 默认值 |
| `django/hrp/workbench/urls.py` | `cases/<int:pk>/first-call/social-search/` → `firstcall_social_search` |
| `django/hrp/workbench/templates/workbench/_firstcall_chain.html` | 节点 2 录入表单后加入检索助手块（含 `label for="social-search-query"`、HTMX 表单、结果容器） |
| `django/hrp/workbench/templates/workbench/_social_search_results.html`（新） | 结果/错误/空态 partial；候选行「确认并添加为材料」表单（hidden `source_type=social_platform`） |
| `django/hrp/static/workbench/css/workbench.css` | `.chain-helper`（仅 tokens：`--space-*`/`--border-width`/`--color-border`） |
| `django/tests/test_firstcall_social_search.py`（新） | 服务校验/参数/解析/错误 + 视图权限/HTMX/整页/确认落库 |
| `django/tests/test_firstcall_chain_align.py`、`test_domain_models.py` | 更新 `SOURCE_TYPES`/choices 元组断言 |
| `scripts/verify_firstcall_chain_flow.sh` | 增加假 Maigret 可执行 + 社交检索 + 确认添加社交平台材料断言 |
| `docs/firstcall-chain/使用与验收.md`、`docs/decisions.md` | 六类来源、Maigret 助手配置/边界、验收步骤与决策记录 |

## TDD 五步（每任务）

1. 写失败测试（服务校验/参数/解析/错误、视图权限/HTMX/落库、枚举元组断言）→ 跑 `uv run pytest -q` 确认红。
2. 最小实现常量/模型/服务/视图/模板/CSS/迁移。
3. 复跑 `uv run pytest -q` 至绿。
4. 更新金路径脚本与文档。
5. 全量验证 + UI 审计/1280 守卫 + 真实 Maigret spike（隔离 venv 安装 0.6.7，`--site GitHub` 验证 JSON 字段与耗时）。

## 验收命令

```bash
cd /Users/mac/soft/AI/minimax/project/hr-p/django
uv run pytest -q
uv run ruff check --no-fix . && uv run ruff format --check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run

cd /Users/mac/soft/AI/minimax/project/hr-p
bash scripts/verify_django_skeleton_flow.sh
bash scripts/verify_firstcall_chain_flow.sh
UI_AUDIT_PREFIX=2026-12-27-social-platform UI_AUDIT_PAGES="case_detail first_call" \
  UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh 1280
```
