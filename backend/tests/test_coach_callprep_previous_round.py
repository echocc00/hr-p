"""「上一轮复盘」作为下一轮沟通材料 —— 单元测试（不登录、不起 HTTP）。

这个文件守两件事：

1. **口径**：「上一轮」= **轮次序号小于本次要沟通的那一轮**里序号最大的那一轮
   （轮次是顺序开的 → 「上一轮」就是序号紧邻的前一轮）。
   ⚠️ 旧口径是「``round_id`` 最大的那轮」且**无视**调用方传入的本次轮次 →
   给第 2 轮生成提纲时可能拿**第 2 轮自己**当上一轮（自指）。
2. **复盘进材料**：上一轮的**轮次小结**（复盘）必须作为提纲的输入材料；
   没有小结时**显式写「暂无上轮复盘小结」**，不许编造
   （与提示词既有纪律同源：材料缺失必须显式说明，否则模型会自己发挥）。

**不登录、不起 HTTP** → 走门禁 A 快门禁（真实登录会触发 SQLite 上
``sys_operation_log`` 的写锁挂起，D8，单次约 30s）。
"""

from __future__ import annotations

from app.plugin.module_coach.callprep.prompt import build_call_prep_prompt
from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel


def _material(rounds, comms, target_round_no):
    """取「上一轮材料」。

    口径函数是本轮**新建**的 —— 红态时它还不存在 → 惰性导入让每条用例各自
    失败（而不是整个文件收集失败，那样只看到一条 ImportError）。

    参数:
    - rounds: 案件的全部轮次。
    - comms: 案件的全部沟通记录。
    - target_round_no: 本次要沟通的轮次序号；None = 正要新开一轮。

    返回:
    - PreviousRoundMaterial: 上一轮材料。
    """
    from app.plugin.module_coach.case.round_service import select_previous_round_material

    return select_previous_round_material(rounds, comms, target_round_no=target_round_no)


def _round(round_id: int, round_no: int, summary: str | None = None) -> CoachCaseRoundModel:
    """造一个轮次行（不落库）。"""
    row = CoachCaseRoundModel()
    row.id = round_id
    row.case_id = 1
    row.round_no = round_no
    row.status = 4
    row.summary = summary
    return row


def _comm(comm_id: int, round_id: int | None, outcome: str | None = None) -> CoachCommunicationModel:
    """造一条沟通记录（不落库）。"""
    row = CoachCommunicationModel()
    row.id = comm_id
    row.case_id = 1
    row.round_id = round_id
    row.kind = 0
    row.outcome = outcome
    return row


# ============================================================
# 口径：按「本次要沟通的轮次」取上一轮
# ============================================================


def test_previous_round_material_targets_the_round_before_the_target() -> None:
    """目标第 2 轮 → 上一轮是第 1 轮（**不是**第 2 轮自己）。

    旧口径按「``round_id`` 最大的那轮」取，且无视传入的目标轮次 →
    给第 2 轮生成提纲时可能拿第 2 轮自己当上一轮（自指）。
    """
    rounds = [_round(11, 1, "第 1 轮复盘小结"), _round(12, 2), _round(13, 3)]
    comms = [
        _comm(101, 11, outcome="第 1 轮结论"),
        _comm(102, 12, outcome="第 2 轮结论"),
        _comm(103, 13, outcome="第 3 轮结论"),
    ]

    material = _material(rounds, comms, 2)

    assert material.round_no == 1, "第 2 轮的上一轮是第 1 轮"
    assert material.round_id == 11
    assert material.summary == "第 1 轮复盘小结", "上一轮的复盘小结必须一起带出来"
    assert [c.id for c in material.communications] == [101], "只取第 1 轮的沟通，不能拿第 2 轮自己的"


def test_previous_round_material_is_empty_for_the_first_round() -> None:
    """目标第 1 轮 → 没有上一轮 → 材料为空（不许拿第 1 轮自己当上一轮）。"""
    rounds = [_round(11, 1)]
    comms = [_comm(101, 11, outcome="第 1 轮结论")]

    material = _material(rounds, comms, 1)

    assert material.round_id is None
    assert material.round_no is None
    assert material.summary is None
    assert material.communications == [], "第 1 轮没有上一轮，不许拿自己当上一轮"


def test_previous_round_material_falls_back_to_the_last_round_without_a_target() -> None:
    """没给本次轮次（正要新开一轮）→ 上一轮 = 案件里序号最大的那一轮。"""
    rounds = [_round(11, 1), _round(12, 2, "第 2 轮复盘小结")]
    comms = [_comm(101, 11), _comm(102, 12)]

    material = _material(rounds, comms, None)

    assert material.round_no == 2, "新轮的序号会是它 +1，所以上一轮就是当前最大那轮"
    assert material.summary == "第 2 轮复盘小结"
    assert [c.id for c in material.communications] == [102]


def test_previous_round_material_keeps_unassigned_communications_as_fallback() -> None:
    """没有上一轮时，**未归轮次**的沟通作为全部材料返回（不静默吞掉）。"""
    comms = [_comm(101, None, outcome="未归轮的结论")]

    material = _material([], comms, 1)

    assert [c.id for c in material.communications] == [101], "未归轮次的沟通不该被静默丢掉"


# ============================================================
# 复盘小结进提示词
# ============================================================


def _prompt(previous_summary: str | None, previous_round_no: int | None = 1) -> str:
    """构造一份提纲提示词（其余材料都是空的）。"""
    return build_call_prep_prompt(
        jd_text=None,
        rubric_dimensions=[],
        findings=[],
        previous_communications=[],
        previous_round_summary=previous_summary,
        previous_round_no=previous_round_no,
    )


def test_call_prep_prompt_carries_the_previous_round_summary() -> None:
    """上一轮的小结必须出现在提示词里（它就是这一轮沟通的材料）。"""
    text = _prompt("候选人只关心薪资带，团队信息不敏感")

    assert "候选人只关心薪资带，团队信息不敏感" in text, "上一轮复盘小结必须进提示词"


def test_call_prep_prompt_says_so_when_the_previous_round_has_no_summary() -> None:
    """没有小结 → 显式写「暂无上轮复盘小结」（材料缺失必须显式说明，不许编造）。"""
    text = _prompt(None)

    assert "暂无上轮复盘小结" in text, "缺小结必须显式说明，不能让模型自己编"
    assert "候选人只关心" not in text
