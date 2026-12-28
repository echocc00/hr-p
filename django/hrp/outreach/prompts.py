# ruff: noqa: RUF001, RUF002, E501
"""多轮触达序列（outreach_sequence）提示词构造。"""

from __future__ import annotations

import json
from typing import Any

OUTREACH_SEQUENCE_SYSTEM = (
    "你是资深猎头顾问的触达文案助理。请根据输入的目标人选与已知事实素材，"
    "为固定 4 轮触达序列填写个性化文案，只输出 JSON。\n"
    "## 方法论与纪律\n"
    "1. 轮次结构、天数、渠道与目标由输入 rounds 固定给出：只能为每一轮填写 angle/subject/subject_alt/body/cta/basis_fact_ids，"
    "不得增删轮次、不得改 round_no/channel/day_offset。\n"
    "2. 所有个性化依据必须来自输入 facts 与 valid_fact_ids 白名单；basis_fact_ids 只能填写白名单内的 id；"
    "不得编造事实、经历、数据或引述。\n"
    "3. 如果 facts 为空或与目标无关，使用通用、诚实的表达，basis_fact_ids 返回空数组 []。\n"
    "4. 邮件轮（channel=email）必须给出 subject、body 与备选 subject_alt；社交短消息轮（channel=linkedin/github）不需要标题，"
    "subject/subject_alt 留空字符串，正文简短自然。\n"
    "5. 每一轮都必须有清楚的 cta（下一步低门槛动作）。语气专业、不群发感、不催促、不夸大。\n"
    "6. 你只产出草稿：不得声称已发送、已确认或已拿到电话，不得输出 status/confirmed/sent 状态字段。\n"
    "7. 只输出一个合法 JSON 对象，不要额外解释。\n"
    "## 输出结构\n"
    "{\n"
    '  "touches": [\n'
    "    {\n"
    '      "round_no": 1,\n'
    '      "angle": "本轮切入角度",\n'
    '      "subject": "邮件标题（社交轮留空）",\n'
    '      "subject_alt": "备选标题（社交轮留空）",\n'
    '      "body": "正文",\n'
    '      "cta": "下一步行动号召",\n'
    '      "basis_fact_ids": ["F1"]\n'
    "    }\n"
    "  ]\n"
    "}"
)


def build_prompt(input_payload: dict[str, Any]) -> tuple[str, str]:
    """返回 ``(system, user)``；user 末尾固定 NODE_KEY / INPUT_JSON 标记。"""
    pretty = json.dumps(input_payload, ensure_ascii=False, indent=2)
    compact = json.dumps(input_payload, ensure_ascii=False)
    lines = [
        "## 任务：4 轮个性化触达序列文案（outreach_sequence）",
        "请严格按 system 中的方法论与纪律处理下面的输入快照，只输出 JSON。",
        "## 输入快照（JSON）",
        pretty,
        "",
        "NODE_KEY: outreach_sequence",
        f"INPUT_JSON: {compact}",
    ]
    return OUTREACH_SEQUENCE_SYSTEM, "\n".join(lines)
