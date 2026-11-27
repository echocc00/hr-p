"""简历结构化抽取。

职责单一：把简历**纯文本**变成结构化对象（``ResumeStructure``）。

不引入规则解析器（pyresparser 是 GPL 且已停更、OpenResume 是 AGPL）——
直接用 LLM 做结构化抽取，天然支持中文与版式变化。

分层（裁决 F）：领域模型 ``ResumeStructure`` 住在 ``resume/schema.py``，
本模块只放**抽取函数**；LLM 传输层模型在 ``llm/schema.py``。
"""

from __future__ import annotations

from typing import Any

from ..llm.client import LLMClient
from .schema import ResumeStructure


def build_extraction_prompt(raw_text: str) -> str:
    """构造结构化抽取提示词。

    参数:
    - raw_text (str): 简历纯文本。

    返回:
    - str: 提示词（含 JSON 结构说明与简历原文）。
    """
    return (
        "你是简历结构化助手。请从以下简历原文中抽取结构化信息，"
        "只输出 JSON，不要输出任何解释文字。\n"
        "JSON 结构：\n"
        '{"name": str|null, "phone": str|null, "email": str|null, "summary": str|null, '
        '"experiences": [{"company": str|null, "title": str|null, '
        '"period": str|null, "bullets": [str]}], '
        '"education": [str], "skills": [str], "projects": [str]}\n'
        "**experiences 按时间倒序排列（最近的一段经历排在最前面）**；"
        "原文里没有的信息一律填 null，不要编造。\n"
        f"\n简历原文：\n{raw_text}"
    )


def parse_structure_payload(payload: dict[str, Any]) -> ResumeStructure:
    """校验并返回结构化结果。

    参数:
    - payload (dict[str, Any]): 模型返回的 JSON 载荷。

    返回:
    - ResumeStructure: 校验通过的结构化简历。

    异常:
    - ValidationError: 载荷结构不合法。
    """
    return ResumeStructure.model_validate(payload)


async def extract_resume_structure(raw_text: str) -> ResumeStructure:
    """从简历原文抽取结构化信息。

    参数:
    - raw_text (str): 简历纯文本。

    返回:
    - ResumeStructure: 结构化简历。

    异常:
    - CustomException: 端点/模型名未配置、网关不可达、网关返回错误码，
      或模型未返回合法的结构化输出（不返回半成品结构、不静默降级）。
    """
    client = LLMClient()
    return await client.chat_json(
        system="你是简历结构化助手，只输出 JSON。",
        user=build_extraction_prompt(raw_text),
        schema=ResumeStructure,
        model_tier="fast",
    )
