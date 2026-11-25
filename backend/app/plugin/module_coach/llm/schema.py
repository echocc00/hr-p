"""LLM 传输层的通用模型。

这里只放**传输层通用**模型（如通用答案包装）——
业务领域模型放各自的领域 schema（简历结构 → ``resume/schema.py``），
避免出现「LLM 层依赖业务层」的反向依赖（裁决 F）。
"""

from pydantic import BaseModel, Field


class SimpleAnswer(BaseModel):
    """通用结构化答案（测试与通用场景用）。"""

    answer: str = Field(description="答案")
