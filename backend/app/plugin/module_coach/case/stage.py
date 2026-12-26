"""辅导案件的阶段机 —— 「阶段能往哪儿走」的**唯一事实来源**。

现状（骨架轮）：``PATCH /coach/case/stage/{id}`` 直接把任意 int 写进
``coach_case.stage`` —— 猎头可以把「已成交」直接改成「待筛」，整条流程被绕过，
而系统里**没有任何东西**能证明这个案件经历过什么。

本模块把流转规则写成一张表 + 两个函数：

- ``STAGE_TRANSITIONS``：每个阶段**允许**去往的阶段集合；
- ``allowed_next_stages(current)``：当前阶段允许去往的阶段（升序）——
  **前端据此展示合法去向**（前端不再靠取模猜下一步，见 ``case/schema.py`` 的
  ``allowed_next_stages`` 响应字段）；
- ``assert_stage_transition(current, target)``：非法流转抛 ``CustomException``
  （4xx —— 客户端可修正的结果，不是服务端故障）。

**两条硬约束**（用例 ``tests/test_coach_case_stage.py`` 钉死）：

1. **不许跳过中间阶段** —— 待筛不能直接跳到已面试；
2. **不许从已成交回退** —— 已成交只能走向已流失，不能回到更早的阶段。

「已流失」(5) 是终态：从它出发没有任何合法去向（案件已死，不再流转）。
「已流失」是**任何**阶段都可达的终态（案件随时可能黄了），故它不算「跳过阶段」。

**自环（同阶段 → 同阶段）视为非法**：流转表里没有自环，且「无操作」不该写一条事件 ——
重复提交同一个 stage 会被 400 拦下（客户端要幂等重试，先 GET 当前阶段再判断）。

事件类型常量（``case.stage_changed``）与事件服务同处一个模块族：
写入由 ``case/event_service.py`` 负责，本模块只管「能不能走」。

**阶段取值常量住在本模块**（而不是 ``case/schema.py``）：本模块是阶段语义的唯一事实来源，
而 ``case/schema.py`` 要用 ``allowed_next_stages`` 填响应字段 —— 若常量留在 schema，
就会出现 schema ↔ stage 的循环 import。故依赖方向恒为 **schema → stage**。
"""

from app.plugin.module_coach.common.core_adapter import CustomException

# 阶段取值（与 coach_case.stage 的注释一致）
STAGE_TODO_SCREEN = 0  # 待筛
STAGE_TODO_CONTACT = 1  # 待沟通
STAGE_COACHING = 2  # 辅导中
STAGE_INTERVIEWED = 3  # 已面试
STAGE_DEALED = 4  # 已成交
STAGE_LOST = 5  # 已流失

# 阶段中文名（错误文案与前端摘要用；与 coach_case.stage 的注释一致）
STAGE_LABELS: dict[int, str] = {
    STAGE_TODO_SCREEN: "待筛",
    STAGE_TODO_CONTACT: "待沟通",
    STAGE_COACHING: "辅导中",
    STAGE_INTERVIEWED: "已面试",
    STAGE_DEALED: "已成交",
    STAGE_LOST: "已流失",
}

# 合法流转表：当前阶段 → 允许去往的阶段集合。
#   0 待筛  → 1 待沟通 / 5 已流失
#   1 待沟通 → 2 辅导中 / 5 已流失
#   2 辅导中 → 1 待沟通（回退到沟通）/ 3 已面试 / 5 已流失
#   3 已面试 → 4 已成交 / 5 已流失
#   4 已成交 → 5 已流失（**不得回退**到更早阶段）
#   5 已流失 → 终态，无任何去向
STAGE_TRANSITIONS: dict[int, set[int]] = {
    STAGE_TODO_SCREEN: {STAGE_TODO_CONTACT, STAGE_LOST},
    STAGE_TODO_CONTACT: {STAGE_COACHING, STAGE_LOST},
    STAGE_COACHING: {STAGE_TODO_CONTACT, STAGE_INTERVIEWED, STAGE_LOST},
    STAGE_INTERVIEWED: {STAGE_DEALED, STAGE_LOST},
    STAGE_DEALED: {STAGE_LOST},
    STAGE_LOST: set(),
}


def allowed_next_stages(current: int) -> list[int]:
    """当前阶段**允许**流转到的阶段（升序）。

    参数:
    - current (int): 当前阶段。

    返回:
    - list[int]: 允许的目标阶段；空列表表示该阶段是终态（无处可去）。
    """
    return sorted(STAGE_TRANSITIONS.get(current, set()))


def assert_stage_transition(current: int, target: int) -> None:
    """断言阶段流转合法；非法则抛 ``CustomException``（4xx）。

    **异常构造只传 ``msg=`` 与 ``code=``** —— 底座 ``CustomException`` 不接受
    ``status_code``，HTTP 状态由 ``code`` 经 ``resolve_http_status`` 推导
    （默认业务码 → 400，即「客户端可修正」）。

    **自环（同阶段 → 同阶段）视为非法**（流转表里没有自环，且「无操作」不写事件）。

    参数:
    - current (int): 当前阶段。
    - target (int): 目标阶段。

    异常:
    - CustomException: 目标阶段不在当前阶段的合法去向里时抛出（4xx）。
    """
    allowed = STAGE_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise CustomException(msg=(f"案件阶段不能从「{STAGE_LABELS.get(current, current)}」直接流转到「{STAGE_LABELS.get(target, target)}」"))
