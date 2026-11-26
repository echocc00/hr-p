"""两段式的**第一段**：让模型先挑「这次该看哪几个维度」。

两段式的动机：方法论维度多时，全量注入评判标准既费 token 又稀释注意力 ——
先花一次**便宜**的调用（``fast`` 档）问模型「这份简历该看哪几个维度」，
再只装载那几个维度的标准。

**只送维度索引**（key / 名称 / 权重 / 一句摘要），**不送完整档位标准** ——
送了就没省下 token（那正是这一段存在的意义）。

模型给的维度 key 会与当前方法论**求交集**：模型自创的维度一律丢掉
（AI 不得自创评判维度，这是方法论引擎的底线）。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..llm.client import LLMClient
from ..rubric.schema import RubricSnapshot
from ..rubric.skill import dimension_summary

# 选维度用的系统提示词：只要 JSON，且只回维度 key。
SELECT_SYSTEM_PROMPT: str = (
    "你是资深求职辅导顾问的助手，负责挑选本次诊断需要关注的评判维度，只输出 JSON。"
)


class DimensionSelection(BaseModel):
    """维度选择结果（两段式第一段的产出）。

    只允许一个字段 ``dimension_keys`` —— 模型**只回维度 key**，
    不回理由、不回档位、不回分数（回多了就是白花 token）。
    """

    dimension_keys: list[str] = Field(default_factory=list, description="选中的评判维度 key 列表")


def _dimension_index(snapshot: RubricSnapshot) -> str:
    """渲染维度索引（选维度时送模型的全部内容）。

    摘要口径与技能包索引表**同源**（``dimension_summary``）——
    两处各算一次，早晚会对不上，模型挑维度时看到的摘要就会与实际装载的不一致。

    参数:
    - snapshot (RubricSnapshot): 方法论快照。

    返回:
    - str: 维度索引文本。
    """
    lines: list[str] = []
    for dim in snapshot.dimensions:
        lines.append(f"- key: {dim.key}｜名称: {dim.name}｜权重: {dim.weight}｜摘要: {dimension_summary(dim)}")
    return "\n".join(lines)


async def select_dimensions(llm: LLMClient, snapshot: RubricSnapshot, resume_text: str) -> list[str]:
    """让模型先挑出与这份简历相关的评判维度。

    参数:
    - llm (LLMClient): LLM 客户端（走 ``fast`` 档 —— 这一段只是挑维度）。
    - snapshot (RubricSnapshot): 当前生效的方法论快照。
    - resume_text (str): 简历原文。

    返回:
    - list[str]: 选中的维度 key（**只保留方法论里有的**，顺序按模型给的、去重）；
      模型没给出有效维度时返回空列表（调用方据此退回单段全量渲染）。

    异常:
    - CustomException: 模型调用失败（由 ``LLMClient.chat_json`` 抛业务异常）。
    """
    user_prompt = (
        "下面是本次诊断可用的评判维度索引（只有摘要，没有完整标准）：\n"
        f"{_dimension_index(snapshot)}\n\n"
        f"简历原文：\n{resume_text}\n\n"
        "请挑出与这份简历**最相关**的评判维度（最多 3 个，可少于全部），"
        "只输出形如 {\"dimension_keys\": [\"维度key\"]} 的 JSON，不要解释。"
    )
    result = await llm.chat_json(
        system=SELECT_SYSTEM_PROMPT,
        user=user_prompt,
        schema=DimensionSelection,
        model_tier="fast",
    )

    valid_keys = {dim.key for dim in snapshot.dimensions}
    selected: list[str] = []
    for key in result.dimension_keys:
        if key in valid_keys and key not in selected:
            selected.append(key)
    return selected
