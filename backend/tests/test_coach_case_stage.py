"""coach 案件阶段机 —— **纯函数**守护（不碰数据库）。

**为什么独立成文件、且刻意不加集成门控**（修复轮 1 · D-5）：
阶段机是纯函数（一张表 + 一个断言函数），它是本 Task **最快**的守护 ——
若跟着事件流用例一起挂在模块级 ``pytestmark = skipif(RUN_INTEGRATION != "1")`` 下，
它就只在跑 PG 集成门禁时才执行 → 门禁 A（``pytest -q``）对阶段表**零保护**，
「阶段表被人改坏」只有一半概率被拦住。故本文件**不设**模块级门控：
常跑门禁就会真跑它。

本文件覆盖：

1. 流转表本身：不许跳过中间阶段、不许从已成交回退；
2. ``allowed_next_stages`` 与流转表**一致**（前端只展示后端给的合法去向）；
3. 自环（同阶段 → 同阶段）视为非法；
4. 越界阶段**fail closed**（无处可去 → 任何流转都被拒）。
"""

from __future__ import annotations

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_coach.case.stage import (
    STAGE_DEALED,
    STAGE_LOST,
    STAGE_TODO_SCREEN,
    STAGE_TRANSITIONS,
    allowed_next_stages,
    assert_stage_transition,
)


def test_stage_transition_table_forbids_skipping_and_rollback() -> None:
    """阶段机表本身：不允许跳阶段、不允许从已成交回退。

    这条把「阶段流转表」钉死 —— 任何人往表里加一条 ``4→0``（已成交退回待筛）
    或 ``0→3``（待筛直接跳到已面试）都会立刻红。
    """
    assert STAGE_TRANSITIONS[4] == {5}, "已成交只能流向已流失，不得回退到更早阶段"
    assert 0 not in STAGE_TRANSITIONS[4] and 1 not in STAGE_TRANSITIONS[4] and 3 not in STAGE_TRANSITIONS[4]
    for current, targets in STAGE_TRANSITIONS.items():
        for target in targets:
            if target == STAGE_LOST:
                # 已流失是**任何**阶段都可达的终态（案件随时可能黄了）—— 不算「跳过阶段」
                continue
            assert abs(target - current) <= 2, f"阶段 {current} → {target} 跨度过大，等于跳过了中间阶段"
            assert target != 0 or current == 0, "待筛只能作为起点"

    # 非法流转必须抛 CustomException（4xx 语义：客户端可修正）
    with pytest.raises(CustomException):
        assert_stage_transition(current=4, target=0)
    with pytest.raises(CustomException):
        assert_stage_transition(current=0, target=3)

    # 合法流转不抛错
    assert_stage_transition(current=0, target=1)
    assert_stage_transition(current=4, target=5)


def test_allowed_next_stages_agrees_with_the_transition_table() -> None:
    """``allowed_next_stages`` 必须与流转表**一致** —— 前端只展示它，不再自己猜。

    前端早先的 ``(stage + 1) % 6`` 会在「已流失」这种终态上发出必然被拒的请求；
    改成「后端给合法去向」后，这个函数就是**唯一**事实来源 → 它与表不一致就是 bug。
    """
    for current, targets in STAGE_TRANSITIONS.items():
        assert allowed_next_stages(current) == sorted(targets), f"阶段 {current} 的合法去向与流转表不一致"

    # 终态：没有任何合法去向 → 前端据此**不渲染**流转控件
    assert allowed_next_stages(STAGE_LOST) == [], "已流失是终态，不该有任何合法去向"
    # 已成交只能去已流失，不得回退
    assert allowed_next_stages(STAGE_DEALED) == [STAGE_LOST]
    # 待筛的去向是「待沟通」与「已流失」
    assert allowed_next_stages(STAGE_TODO_SCREEN) == [1, STAGE_LOST]


def test_self_transition_is_rejected() -> None:
    """自环（同阶段 → 同阶段）视为非法。

    取舍：流转表里没有自环，且「无操作」不该写一条 ``case.stage_changed`` 事件 ——
    重复提交同一个 stage 会被 400 拦下（客户端要幂等重试，先 GET 当前阶段再判断）。
    """
    with pytest.raises(CustomException):
        assert_stage_transition(current=STAGE_TODO_SCREEN, target=STAGE_TODO_SCREEN)
    with pytest.raises(CustomException):
        assert_stage_transition(current=STAGE_DEALED, target=STAGE_DEALED)


def test_unknown_stage_is_fail_closed() -> None:
    """越界阶段（存量脏值 / 越界入参）→ 任何流转都被拒，不得「放行到某个默认阶段」。"""
    assert allowed_next_stages(99) == []
    with pytest.raises(CustomException):
        assert_stage_transition(current=99, target=0)
