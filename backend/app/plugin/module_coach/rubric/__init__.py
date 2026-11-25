"""方法论引擎（rubric）子模块 —— 方法论版本与快照的对外契约。

包内分层（与 coach 其它子模块一致）：
- ``schema.py``   Pydantic 模型（快照 / 版本记录 / diff）
- ``model.py``    SQLAlchemy 模型（``coach_rubric_version`` 表）
- ``crud.py``     数据层
- ``loader.py``   方法论 YAML 加载与校验（只读文件系统，不碰数据库）
- ``service.py``  业务层（对外唯一入口）
- ``controller.py`` HTTP 路由（前缀 ``/rubric``，底座动态发现挂到 ``/coach/rubric``）
"""
