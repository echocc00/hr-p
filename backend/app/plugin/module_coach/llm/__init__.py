"""辅导工作台（coach）模块的 LLM 网关客户端。

分层约定（裁决 F）：
- ``llm/schema.py`` 只放**传输层通用模型**（如 ``SimpleAnswer``）；
- 业务领域模型放各自的领域 schema（简历 → ``resume/schema.py``）——
  领域模型放在 ``llm/`` 下会造成「LLM 层依赖业务层」的反向依赖。
"""
