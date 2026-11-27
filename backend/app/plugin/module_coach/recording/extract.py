"""从聊天材料（转写全文）里抽沟通记录草稿。

职责单一：把**一段对话文字**变成 ``CommunicationDraft``（沟通记录草稿）。

与 ``resume/structure.py`` 同款做法：直接用 LLM 做结构化抽取 ——
对话口语化、格式千差万别，规则解析器扛不住。

**只输出草稿，不落沟通记录**：AI 抽错会污染沟通事实（沟通事实是后续诊断、
推进、复盘的依据）—— 草稿先给顾问看，确认后才落库（见 ``recording/service.py``）。
"""

from __future__ import annotations

from ..llm.client import LLMClient
from .schema import CommunicationDraft


def build_draft_prompt(text: str) -> str:
    """构造沟通草稿抽取提示词。

    参数:
    - text (str): 转写全文（文字材料就是它本身）。

    返回:
    - str: 提示词（含 JSON 结构说明与对话原文）。
    """
    return (
        "你是猎头沟通纪要助手。请从以下与候选人的对话内容中抽取沟通要点，"
        "只输出 JSON，不要输出任何解释文字。\n"
        "JSON 结构：\n"
        '{"goal": str|null, "discussed": str|null, "concerns": str|null, '
        '"outcome": str|null, "next_action": str|null}\n'
        "字段含义：\n"
        "- goal：本次沟通的目标（原文没提就填 null）；\n"
        "- discussed：沟通的**要点**（不是逐字复述，控制在 300 字内）；\n"
        "- concerns：候选人的顾虑 / 关注点（没有就填 null）；\n"
        "- outcome：沟通结论（没有就填 null）；\n"
        "- next_action：约定的下一步动作（没有就填 null）。\n"
        "**原文里没有的信息一律填 null，不要编造。**\n"
        f"\n对话内容：\n{text}"
    )


async def extract_communication_draft(text: str) -> CommunicationDraft:
    """从对话内容抽取沟通记录草稿。

    参数:
    - text (str): 转写全文。

    返回:
    - CommunicationDraft: 沟通记录草稿。

    异常:
    - CustomException: 端点/模型名未配置、网关不可达、网关返回错误码，
      或模型未返回合法的结构化输出（不返回半成品、不静默降级）。
    """
    client = LLMClient()
    return await client.chat_json(
        system="你是猎头沟通纪要助手，只输出 JSON。",
        user=build_draft_prompt(text),
        schema=CommunicationDraft,
        model_tier="fast",
    )
