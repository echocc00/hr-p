"""效果度量子模块 —— 采纳率（成功标准的量化侧）。

回答一个问题：「AI 提的漏洞，人采纳了多少」，并按**方法论版本**归因 ——
方法论改版之后，效果可以分版本比较。

包内分层（与 coach 其它子模块一致）：
- ``schema.py``   Pydantic 模型（响应结构）
- ``service.py``   业务层（对外唯一入口；只读聚合，不写库）
- ``controller.py`` HTTP 路由（前缀 ``/metrics``，底座动态发现挂到 ``/coach/metrics``）

**口径的三条硬规矩**（详见 ``service.py`` 的模块注释）：

1. **一条漏洞一条结论**：同一 ``target_id`` 的多条反馈只计一份，取**最新一条**的 ``decision``；
2. **版本归因走三段关联**：``coach_feedback.target_id`` → ``coach_diagnosis_finding.id``
   → ``coach_diagnosis_report.rubric_version``；
3. **场景归因经方法论版本表**：``coach_diagnosis_report`` 没有 ``scene`` 列，
   场景只能经 ``coach_rubric_version`` 归因 —— 且必须用 ``EXISTS``（不 JOIN），
   否则跨场景重号会让求和翻倍。

本模块**只读**：不新增表、不写迁移、不改任何方法论版本。
"""
