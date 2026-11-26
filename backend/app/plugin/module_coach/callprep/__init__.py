"""沟通前准备子模块 —— 从诊断与上轮沟通装配「本次沟通提纲」。

包内分层（与 coach 其它子模块一致）：
- ``schema.py``   Pydantic 模型（LLM 产出结构 / 请求 / 响应）
- ``model.py``    SQLAlchemy 模型（``coach_call_prep``）
- ``crud.py``     数据层（继承 ``case/scoped_crud.py`` 的 ``CaseDownstreamCRUD``）
- ``prompt.py``   提纲提示词构造（把方法论维度、JD、漏洞、上轮沟通喂给模型）
- ``service.py``   业务层（对外唯一入口）
- ``controller.py`` HTTP 路由（前缀 ``/case``，底座动态发现挂到 ``/coach/case/call-prep``）

**数据权限（G8）**：提纲是**案件的下游数据** → 可见性随案件走，
兜底条件与事件 / 轮次 / 沟通三张表同源（``case/scoped_crud.py`` 的案件维度口径）。

**事件纪律**：生成成功只写一条 ``callprep.generated`` 事件，载荷**只有**
``round_id`` 与 ``rubric_version`` —— **提纲正文绝不进事件**
（与「沟通原文不进事件」同一条纪律，由 ``case/event_service.py`` 的载荷键白名单强制）。
"""
