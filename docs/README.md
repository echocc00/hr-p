# hr-p · 项目地图

> 定位：HRP 猎头 AI 辅导工作台（顾问侧工作台 + 管理后台）
> 当前阶段：toolchain（工具链就绪：全蓝图模型 + 页面骨架） · 2026-12-26
> 代码仓库：`django/`（新工程，方案 A1）@ `main`；旧 `backend/`、`frontend/` 保留对照

## 阅读顺序

1. 方案对比与选型（为什么做、为什么选 Django）→ [research/2026-12-26-refactor-from-scratch-recompare.md](research/2026-12-26-refactor-from-scratch-recompare.md)
2. 本轮复用调研与拆分方案 → [research/2026-12-26-django-rebuild-reuse.md](research/2026-12-26-django-rebuild-reuse.md)
3. 顶层设计（模块卡 + 场景 + Acceptance Plan + UI-SPEC）→ [plans/2026-12-26-django-rebuild-design.md](plans/2026-12-26-django-rebuild-design.md)
4. 实施计划（Task 1–6）→ [plans/2026-12-26-django-rebuild.md](plans/2026-12-26-django-rebuild.md)
5. 新工程运行说明（冷启动 / 演示账号 / 测试）→ [../django/README.md](../django/README.md)

## 文档索引

| 文档 | 类型 | 状态 | 一句话 |
|---|---|---|---|
| [decisions.md](decisions.md) | 决策 | 现行 | 项目定版决策（append-only） |
| [research/2026-12-26-refactor-from-scratch-recompare.md](research/2026-12-26-refactor-from-scratch-recompare.md) | 调研 | 现行 | 从零重构再对比：方案 A1（Django）胜出与 §7.2 蓝图 |
| [research/2026-12-26-refactor-stack-constraint-django-vs-sqladmin.md](research/2026-12-26-refactor-stack-constraint-django-vs-sqladmin.md) | 调研 | 现行 | 技术栈约束对比：Django vs SQLAdmin |
| [research/2026-12-26-django-rebuild-reuse.md](research/2026-12-26-django-rebuild-reuse.md) | 复用调研 | 现行 | cookiecutter-django + Unfold 整轮子选型与模块拆分 |
| [plans/2026-12-26-django-rebuild-design.md](plans/2026-12-26-django-rebuild-design.md) | 设计 | 现行 | 11 域模型 / 权限 / 审计 / 工作台骨架顶层设计 |
| [plans/2026-12-26-django-rebuild.md](plans/2026-12-26-django-rebuild.md) | 计划 | 现行 | Task 1–6 实施与验收计划 |
| [reviews/2026-12-26-django-rebuild-ui-source.md](reviews/2026-12-26-django-rebuild-ui-source.md) | 验收 | 现行 | ui-source-audit 源码扫描报告（0 high / 0 medium） |
| [reviews/2026-12-26-django-rebuild-ui-review.md](reviews/2026-12-26-django-rebuild-ui-review.md) | 验收 | 现行 | 6 视口截图视觉评审（Gate 3 六轴） |
| [reviews/2026-12-26-django-rebuild-final.md](reviews/2026-12-26-django-rebuild-final.md) | 验收 | 现行 | 分层验证与最终结论 |
| [retros/2026-12-26-django-rebuild.md](retros/2026-12-26-django-rebuild.md) | 复盘 | 现行 | 本 phase 目标/实际/差距与教训 |
| [../django/DESIGN.md](../django/DESIGN.md) | 设计契约 | 现行 | 视觉方向、tokens、6 步进度轨 signature |

## 决策与交接

- 决策记录：[decisions.md](decisions.md)
- 当前交接：`.code-flow/handoff.md`（下一步动作只看那份；不要在本文件复述）
