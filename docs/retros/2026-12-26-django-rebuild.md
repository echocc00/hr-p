---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
---

# 复盘：Django 5.2 + Unfold 骨架重建（phase `2026-12-26-django-rebuild`）

> 阶段：`toolchain`（工具链就绪）；契约 #61；证据：`docs/reviews/2026-12-26-django-rebuild-final.md`、vc-ymode 证据 #43/#44/#45、阶段门 #17、`record_review` 教训 #297/#298/#299。

## 目标

按用户选定方案 A1（Django 5.2 LTS + cookiecutter-django + Unfold + 模板/HTMX），在仓库内新目录 `django/` 落地「全蓝图设计 + 页面骨架」，只到 toolchain 阶段门；业务闭环、Celery/Redis、生产部署与旧代码删除留后续 phase。

## 实际

- 6 个提交（`2e7e1b8` → `e57fe9d`）落地新工程：Python 3.14 + Django 5.2.20 + django-unfold 0.113.0 + psycopg[binary] 3.3.11；旧 `backend/`、`frontend/` 未改未删未 import。
- 11 域模型与迁移（accounts/audit + 9 业务域），`makemigrations --check` 无变更；46 个测试全绿，ruff check/format 通过。
- 行级 `data_scope`（1/2/3/superuser/匿名、`team=None` 退化、批量写保护）+ 只追加 `AuditLog`（脱敏、登录失败信号）+ 越权 403 写 `permission_denied` 审计。
- Unfold 后台（AuditLog 只读）+ 工作台 6 页骨架（登录/首页/案件列表/案件详情 6 步进度轨/首轮沟通占位/rubric）+ HTMX 片段 + tokens CSS + DESIGN.md。
- 验收：金路径脚本 17 checks PASS；三把 UI 审计（source 0 high/0 medium/2 low；design 0 Blocker/High/Medium、2 low、24 张 6 视口截图；mobile 全 0）；视觉评审 23/30（Ship with fixes，遗留均为 low）；fresh verifier `docs_only` 独立走查 PASS（10 步内、约 2–3 分钟）。
- 破坏验证：`scoping.py` 的 `>=` 改 `>` 后 `test_scope_all_sees_everything` 转红（1 failed, 9 passed），恢复后 10 passed。

## 差距

- 非阻断遗留：source/design 各 low（`a11y.no-dark-mode`、`slop.hover-everything`、`type.scale-unstepped`），已在 UI 评审报告记录理由，未用 waiver。
- 走查摩擦 4 条（README 未给 `sqlite:///` 隔离写法与 `--noreload`、无 curl CSRF 登录示例、Debug Toolbar 提示）转后续文档打磨，未回改已验证文档以保持证据对应。
- 按 nonGoal 留后续 phase：生产 PostgreSQL 真库联调、`collectstatic` 生产构建、Celery/Redis worker、LLM/ASR 与诊断/提纲/判定业务闭环、旧库数据迁移、旧代码删除。

## 教训（已写入 vc-ymode 候选池 L2）

1. **模板生成器的默认框架版本偏离 LTS 目标时要显式钉回并锁死**（#297，模式）：cookiecutter-django 默认 Django 6.x，须改 pyproject 钉回 5.2.20 并改 `psycopg[binary]`；以 `check + makemigrations --check + pytest` 作为锁版验证。
2. **UI 审计快照必须用 test settings 渲染，避免 debug_toolbar 混入产物**（#298，事件）：`render_ui_snapshots` 与审计脚本统一 `DJANGO_SETTINGS_MODULE=config.settings.test` + `runserver --insecure`；管理命令用 `Client(SERVER_NAME="127.0.0.1")` 避开 DisallowedHost。
3. **独立走查只给交付文档，走查摩擦当成文档待打磨清单而非失败**（#299，结构）：fresh verifier 仅读 README + DESIGN、隔离 SQLite 与端口执行 OC-1 步骤，返回 walkthrough 全字段；friction 逐条登记 final 报告。

## 交接

- 当前阶段 `toolchain`；`release:check -- --project 103` OK。
- 下一步（另立 phase 契约）：先按 handoff/计划填业务闭环（先做首个业务域的 service + 页面交互），再考虑 PostgreSQL 真库与生产构建。
