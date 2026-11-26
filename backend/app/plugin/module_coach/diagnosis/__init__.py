"""简历诊断子模块 —— 漏洞清单 + 逐条审核。

包内分层（与 coach 其它子模块一致）：
- ``schema.py``   Pydantic 模型（LLM 产出结构 / 请求 / 响应）
- ``model.py``    SQLAlchemy 模型（``coach_diagnosis_report`` / ``coach_diagnosis_finding``）
- ``scope.py``    数据可见范围（经**案件维度**推导，G8 / 裁决 K）
- ``crud.py``     数据层
- ``prompt.py``   诊断提示词构造（把方法论维度与出处喂给模型）
- ``select.py``   两段式第一段：让模型先挑本次该看的评判维度
- ``service.py``   业务层（对外唯一入口）
- ``controller.py`` HTTP 路由（前缀 ``/diagnosis``，底座动态发现挂到 ``/coach/diagnosis``）
"""
