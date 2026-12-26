from __future__ import annotations

STEPS: list[tuple[str, str]] = [
    ("profile", "建档"),
    ("diagnosis", "诊断"),
    ("callprep", "提纲"),
    ("communication", "沟通"),
    ("verdict", "判定"),
    ("feedback", "反馈"),
]

STEP_KEYS: list[str] = [key for key, _label in STEPS]
STEP_LABELS: dict[str, str] = dict(STEPS)

STEP_HINTS: dict[str, str] = {
    "profile": "候选人、简历与岗位 JD 的建档信息将在此汇总。",
    "diagnosis": "基于简历与 JD 的诊断发现、依据与建议将在此展示。",
    "callprep": "通话提纲的分板块内容将在此展示。",
    "communication": "通话录音上传与转写文本将在此展示。",
    "verdict": "每轮沟通后的推进/暂缓/淘汰判定将在此确认。",
    "feedback": "顾问与候选人的反馈记录将在此沉淀。",
}


def steps_with_state(current: str) -> list[dict[str, object]]:
    """Return the six step nodes annotated with done/current/todo state."""
    index = STEP_KEYS.index(current) if current in STEP_KEYS else 0
    result: list[dict[str, object]] = []
    for position, (key, label) in enumerate(STEPS):
        if position < index:
            state = "done"
        elif position == index:
            state = "current"
        else:
            state = "todo"
        result.append(
            {
                "key": key,
                "label": label,
                "state": state,
                "index": position + 1,
            },
        )
    return result
