"""诊断提示词构造。

关键约束：AI 的每条判断必须挂到 rubric 的 source_ref 上 ——
这是「AI 贴着方法论跑」的落地方式，也是猎头能审核的前提。

提示词里同时给出：维度 key、名称、权重、**方法论出处**与各档位标准 ——
模型只需要在**给定维度**里做「多严重」的判断，判断依据由方法论提供。

**必须显式声明 ``severity`` 的方向（裁决 R）**：rubric 的档位写作 ``level N``
（N 越大越**符合标准**），而漏洞的 ``severity`` 是**越大越严重** —— 两者方向相反。
而 ``LLMClient.chat_json`` 只发 ``response_format={"type":"json_object"}``，
**pydantic 的字段描述到不了模型** → 方向只能靠提示词字符串声明，
否则模型会把 level 的档位直觉套到 severity 上 → 严重度系统性反转 → 得分反向。
"""

from __future__ import annotations

from app.plugin.module_coach.resume.schema import ResumeStructure
from app.plugin.module_coach.rubric.schema import RubricSnapshot


def build_diagnosis_prompt(rubric: RubricSnapshot, resume: ResumeStructure, raw_text: str) -> str:
    """构造诊断提示词。

    参数:
    - rubric (RubricSnapshot): 当前生效的方法论快照。
    - resume (ResumeStructure): 结构化简历。
    - raw_text (str): 简历原文。

    返回:
    - str: 完整提示词。
    """
    dim_lines: list[str] = []
    for d in rubric.dimensions:
        criteria = "\n".join(f"      - level {c.level}: {c.desc}" for c in d.criteria)
        dim_lines.append(
            f"  - key: {d.key}\n    名称: {d.name}\n    权重: {d.weight}\n"
            f"    方法论出处: {d.source_ref}\n    评判标准:\n{criteria}"
        )
    dims = "\n".join(dim_lines)

    return (
        "你是资深求职辅导顾问，必须严格按照下面给定的评判维度（方法论）诊断简历。\n"
        "规则：\n"
        "1. 只能使用给定维度，不得自创维度；\n"
        "2. 每条结论必须给出简历中的证据原文（evidence）；\n"
        "3. 每条结论的 source_ref 必须原样取自该维度的『方法论出处』；\n"
        "4. severity 表示问题的严重程度，数值越大问题越严重（1 轻微 / 2 一般 / 3 严重）；\n"
        "   注意它与评判标准的 level 方向相反（level 越大表示越符合标准）；\n"
        "5. 只输出 JSON，不要解释。\n\n"
        f"评判维度（方法论版本 v{rubric.version}）：\n{dims}\n\n"
        f"结构化简历：\n{resume.model_dump_json(indent=2)}\n\n"
        f"简历原文：\n{raw_text}\n\n"
        '输出 JSON 结构：{"findings": [{"dimension_key": str, "severity": int, '
        '"evidence": str, "suggestion": str, "before_text": str, "after_text": str, '
        '"source_ref": str}]}'
    )
