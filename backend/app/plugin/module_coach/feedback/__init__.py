"""诊断反馈子模块 —— 逐条审核的归因与「方法论修订候选」。

包内分层（与 coach 其它子模块一致）：
- ``schema.py``   Pydantic 模型（反馈 / 候选）
- ``model.py``    SQLAlchemy 模型（``coach_feedback`` / ``coach_rubric_candidate``）
- ``crud.py``     数据层
- ``service.py``   业务层（对外唯一入口）
- ``controller.py`` HTTP 路由（前缀 ``/feedback``，底座动态发现挂到 ``/coach/feedback``）

**G9 硬边界**：本模块只**提候选**（``status`` 恒为 0 待审），
绝不修改任何方法论版本 —— 生效只走管理员 ``RubricService.publish``。
"""
