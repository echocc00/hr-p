"""案件事件流的服务层 —— 事件**只追加**。

三件事：

1. **写**（``CaseEventService.record``）：只 insert，不提供任何改 / 删入口；
2. **读**（``CaseEventService.timeline``）：按案件可见性过滤（G8）；
3. **守**（``CoachCaseEventCRUD``）：把「只追加」做成**结构性约束**而不是一句约定 ——
   ``update`` / ``delete`` / ``clear`` / ``set`` 全部覆写成抛错。

**可见性口径（G8）**：事件的可见性随**案件**走（``case_id ∈ 可见案件``），
与诊断报告 / 漏洞 / 反馈同一口径。口径本身**不在本模块重写**，直接复用
``diagnosis.scope.build_case_scoped_condition``（一份实现、一处正确）：

- 底座判定「不受限」（超管 / data_scope=全部）→ 不过滤（fail-open，与底座逐字一致）；
- 否则 → ``case_id ∈ 可见案件``（可见案件 = 底座条件 OR 归属人是本人）。

**为什么事件模型必须带 ``created_id``**：底座 ``_filter_by_data_scope`` 见到没有
``created_id`` 的模型会直接返回 ``None``（「不受限」）—— 那样案件可见性条件整条失效，
顾问 A 就能读到顾问 B 的案件时间轴。故事件模型继承 ``UserMixin``（见 ``event_model.py``）。

**「绕过 Service 也不会更宽」是真命题**（修复轮 1 · D-4）：CRUD 层未注入可见性条件时的兜底
也走**同一份案件维度条件**（而不是「事件创建人维度」—— 那个维度对 ``data_scope=2`` 的用户
可能比案件口径**更宽**，详见 ``CoachCaseEventCRUD`` 的类说明）。该兜底由
``case/scoped_crud.py`` 的 ``CaseDownstreamCRUD`` 提供 —— 事件 / 轮次 / 沟通三张表共用同一份实现。

**载荷键白名单（Task 1 遗留 D-9，本轮落地）**：``record`` 的「payload 只装系统派生事实」
此前**只是口头约定，没有代码强制**。沟通记录里全是用户自由文本 —— 约定一旦失效，
原文就会顺着事件流被抄走。故按**事件类型**声明允许的键（``EVENT_PAYLOAD_ALLOWED_KEYS``），
``record`` 拒绝未登记的键：沟通原文**不可能**被塞进事件 payload（G10 的兜底）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.scope import build_case_scoped_condition
from .event_model import CoachCaseEventModel
from .event_schema import CaseEventCreateSchema
from .scope import ensure_case_visible
from .scoped_crud import CaseDownstreamCRUD

# ── 事件类型字面量（唯一事实来源；调用方一律用常量，不写裸字符串）──
EVENT_CASE_STAGE_CHANGED = "case.stage_changed"
EVENT_DIAGNOSIS_COMPLETED = "diagnosis.completed"
EVENT_COMMUNICATION_CREATED = "communication.created"
EVENT_CALLPREP_GENERATED = "callprep.generated"
EVENT_FIRSTCALL_GENERATED = "firstcall.generated"
EVENT_FIRSTCALL_CONFIRMED = "firstcall.confirmed"
EVENT_VERDICT_CONFIRMED = "case.verdict_confirmed"

# ── 事件载荷的键白名单（按事件类型声明）──────────────────────
# 未登记的事件类型**不允许携带任何载荷** —— 「登记」是载荷入场的唯一门票。
EVENT_PAYLOAD_ALLOWED_KEYS: dict[str, frozenset[str]] = {
    EVENT_CASE_STAGE_CHANGED: frozenset({"from", "to"}),
    # scene / round_id 是**系统派生事实**（这次诊断判的是哪个场景、哪一轮）——
    # 载荷要让时间轴能还原「哪一轮出了什么诊断结论」，但仍**不含任何原文**。
    EVENT_DIAGNOSIS_COMPLETED: frozenset({"report_id", "rubric_version", "scene", "round_id"}),
    EVENT_COMMUNICATION_CREATED: frozenset({"round_id"}),
    # 提纲正文**绝不进事件** —— 与「沟通原文不进事件」同一条纪律。
    EVENT_CALLPREP_GENERATED: frozenset({"round_id", "rubric_version"}),
    # 首轮要点正文 / 候选人原话**绝不进事件** —— 事件只留「哪一版快照」。
    EVENT_FIRSTCALL_GENERATED: frozenset({"brief_id", "version"}),
    EVENT_FIRSTCALL_CONFIRMED: frozenset({"brief_id", "version"}),
    # 判定结论**只进轮次小结**，事件里只留「哪一轮、判成了什么」——
    # 顾问的理由与沟通原话都不进事件（理由进小结，原话进沟通记录）。
    EVENT_VERDICT_CONFIRMED: frozenset({"round_id", "verdict"}),
}


class CoachCaseEventCRUD(CaseDownstreamCRUD[CoachCaseEventModel, CaseEventCreateSchema, dict[str, Any]]):
    """案件事件数据层 —— **只追加**。

    **可见性条件由 Service 层显式注入**（G8，见 ``CaseEventService.scoped_crud``），
    注入的是「``case_id ∈ 可见案件``」（规则见 ``diagnosis/scope.py``）。

    **未注入时的兜底走的是同一份条件（案件维度）**，不是「事件创建人维度」。
    理由（修复轮 1 · D-4）：事件自身的 ``created_id`` 维度与**案件**维度**不同构** ——
    对 ``data_scope=2``（本部门及以下）的用户，兜底条件是「事件创建人在本部门」，
    而案件口径是「案件创建人在本部门 OR 案件归属人是我」→ **前者不是后者的子集**
    （反例：案件由 Z 创建、归属 U；U 写过事件；案件转交给 W → U 按案件口径看不见，
    按事件创建人维度却看得见）。故兜底一律复用 ``build_case_scoped_condition``，
    让「绕过 Service 也不会更宽」成为**真命题**（而不是只对 ``data_scope=1`` 成立）。

    **兜底口径由基类 ``CaseDownstreamCRUD`` 提供**（``case/scoped_crud.py``）——
    事件 / 轮次 / 沟通三张案件下游表共用同一份实现：改一处即可，不会漏改。

    **只追加是真守护**：``update`` / ``delete`` / ``clear`` / ``set`` 一律覆写成抛错。
    底座 ``CRUDBase`` 本就提供这四个方法，只是不给调用方用就不生效 ——
    这里把它们变成**结构性不可能**，而不是「大家记得别调」的约定。
    """

    # 事件模型不继承 ModelMixin（只追加语义），故不满足 CRUDBase 的 ModelMixin 绑定 ——
    # 运行期无影响（TypeVar 绑定只在静态检查期生效），且 CRUDBase 只用到模型上的
    # 列与关系，不依赖 ModelMixin 的任何具体成员。
    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化事件数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回**案件维度**条件。
        """
        super().__init__(
            model=CoachCaseEventModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )

    # ── 只追加：以下四个方法一律抛错 ────────────────────────────────

    async def update(self, id: int, data: Any) -> CoachCaseEventModel:
        """事件不可修改 —— 抛错。

        参数:
        - id (int): 事件 ID。
        - data (Any): 待写入的数据（**不会生效**）。

        异常:
        - CustomException: 恒定抛出（事件表只追加）。
        """
        raise CustomException(msg="案件事件只追加，不允许修改")

    async def delete(self, ids: list[int]) -> None:
        """事件不可删除 —— 抛错。

        参数:
        - ids (list[int]): 事件 ID 列表（**不会生效**）。

        异常:
        - CustomException: 恒定抛出（事件表只追加）。
        """
        raise CustomException(msg="案件事件只追加，不允许删除")

    async def clear(self) -> None:
        """事件不可清空 —— 抛错。

        异常:
        - CustomException: 恒定抛出（事件表只追加）。
        """
        raise CustomException(msg="案件事件只追加，不允许清空")

    async def set(self, ids: list[int], include_deleted: bool = False, **kwargs) -> None:
        """事件不可批量修改 —— 抛错（批量 update 与单条 update 是同一种篡改）。

        参数:
        - ids (list[int]): 事件 ID 列表（**不会生效**）。
        - include_deleted (bool): 保留参数以匹配底座签名（无实际作用）。
        - **kwargs: 待写入的字段（**不会生效**）。

        异常:
        - CustomException: 恒定抛出（事件表只追加）。
        """
        raise CustomException(msg="案件事件只追加，不允许批量修改")


class CaseEventService:
    """案件事件服务层 —— 对外唯一入口。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话（事务边界在 HTTP 层，CRUD 只 flush 不 commit）。
        """
        self.auth = auth
        self.db = db

    # ============================================================
    # 可见性入口（G8）
    # ============================================================

    async def scoped_crud(self) -> CoachCaseEventCRUD:
        """构造带可见性条件的事件 CRUD（案件维度）。

        返回:
        - CoachCaseEventCRUD: 已带可见性条件的事件 CRUD。
        """
        condition = await build_case_scoped_condition(CoachCaseEventModel, self.auth, self.db)
        return CoachCaseEventCRUD(self.auth, self.db, scope_condition=condition)

    async def _ensure_case_visible(self, case_id: int) -> None:
        """校验案件存在且在当前用户可见范围内。

        口径统一在 ``case/scope.py::ensure_case_visible``（轮次 / 沟通服务复用同一份）。

        参数:
        - case_id (int): 案件 ID。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(case_id=case_id, auth=self.auth, db=self.db)

    # ============================================================
    # 写（只追加）
    # ============================================================

    async def record(
        self,
        case_id: int,
        event_type: str,
        payload: dict[str, Any] | None = None,
        actor_id: int | None = None,
    ) -> CoachCaseEventModel:
        """记录一条案件事件（**只 insert**）。

        **只追加**：本方法没有 update / delete 的对应物 ——
        事件一旦写入就不可改、不可删（改写历史会让时间轴失去证据价值）。

        **写入前校验案件可见**：可见性由 Service 层负责（G8），
        不允许给「看不见的案件」写事件（那等于往别人的时间轴里塞东西）。

        **载荷键白名单**：``payload`` 的键必须在 ``EVENT_PAYLOAD_ALLOWED_KEYS``
        里**事先登记**过，否则直接抛错 —— 「payload 只装系统派生事实」从此是
        **代码强制**的约定，而不是口头约定。未登记的事件类型**不允许携带任何载荷**。
        这条约束让沟通原文**不可能**顺着事件流被抄走（G10 的兜底）。

        参数:
        - case_id (int): 案件 ID。
        - event_type (str): 事件类型（如 ``case.stage_changed``）。
        - payload (dict[str, Any] | None): 事件载荷（只装系统派生的事实）。
        - actor_id (int | None): 触发人 ID；None 时取当前登录人。

        返回:
        - CoachCaseEventModel: 写入的事件行。

        异常:
        - CustomException: 案件不存在或无权查看（4xx）；载荷含未登记的键（4xx）时抛出。
        """
        await self._ensure_case_visible(case_id)
        self._assert_payload_allowed(event_type, payload)
        actor = actor_id if actor_id is not None else (self.auth.user.id if self.auth.user else None)
        obj = await CoachCaseEventCRUD(self.auth, self.db).create(
            data=CaseEventCreateSchema(
                case_id=case_id,
                event_type=event_type,
                payload=payload,
                actor_id=actor,
            )
        )
        return obj

    @staticmethod
    def _assert_payload_allowed(event_type: str, payload: dict[str, Any] | None) -> None:
        """校验事件载荷的键**事先登记**过（Task 1 遗留 D-9 的落地）。

        参数:
        - event_type (str): 事件类型。
        - payload (dict[str, Any] | None): 事件载荷。

        异常:
        - CustomException: 事件类型未登记、或载荷含未登记的键时抛出（4xx，中文可读）。
        """
        keys = set(payload or {})
        allowed = EVENT_PAYLOAD_ALLOWED_KEYS.get(event_type)
        if allowed is None:
            if keys:
                raise CustomException(
                    msg=f"事件类型「{event_type}」未登记载荷键，不允许携带载荷：{'、'.join(sorted(keys))}",
                )
            return
        unknown = sorted(keys - allowed)
        if unknown:
            raise CustomException(
                msg=f"事件类型「{event_type}」的载荷含未登记的键：{'、'.join(unknown)}（允许的键：{'、'.join(sorted(allowed))}）",
            )

    # ============================================================
    # 读
    # ============================================================

    async def timeline(self, case_id: int) -> list[CoachCaseEventModel]:
        """取某个案件的完整事件时间轴（按发生时间升序）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - list[CoachCaseEventModel]: 事件列表（``occurred_at ASC, id ASC``）。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await self._ensure_case_visible(case_id)
        objs = await (await self.scoped_crud()).get_list(
            search={"case_id": case_id},
            order_by=[{"occurred_at": "asc"}, {"id": "asc"}],
        )
        return list(objs)
