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
可能比案件口径**更宽**，详见 ``CoachCaseEventCRUD`` 的类说明）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.scope import build_case_scoped_condition
from .crud import CoachCaseCRUD
from .event_model import CoachCaseEventModel
from .event_schema import CaseEventCreateSchema
from .model import CoachCaseModel
from .scope import build_case_scope_condition

# ── 事件类型字面量（唯一事实来源；调用方一律用常量，不写裸字符串）──
EVENT_CASE_STAGE_CHANGED = "case.stage_changed"
EVENT_DIAGNOSIS_COMPLETED = "diagnosis.completed"


class CoachCaseEventCRUD(CRUDBase[CoachCaseEventModel, CaseEventCreateSchema, dict[str, Any]]):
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
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回底座权限条件（fail closed）。
        """
        super().__init__(model=CoachCaseEventModel, auth=auth, db=db)
        self.scope_condition = scope_condition

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 数据权限（案件维度）+ 查询条件。

        参数:
        - include_deleted (bool): 是否包含已删除记录（事件表无软删除列，该参数无实际作用）。
        - **kwargs: 字段名=值 的查询条件（值支持 ``(操作符, 值)`` 元组）。

        返回:
        - list[ColumnElement]: WHERE 条件列表。
        """
        conditions: list[ColumnElement] = []

        if hasattr(self.model, "is_deleted") and not include_deleted:
            conditions.append(getattr(self.model, "is_deleted") == false())

        scope_condition = self.scope_condition
        if scope_condition is None:
            # 兜底：**与 Service 路径同一份条件**（案件维度）——
            # 不用「事件创建人维度」（D-4：对 data_scope=2 的用户它可能比案件口径更宽）。
            # 超管 / data_scope=全部 时该条件为 None（底座语义：不受限），与底座逐字一致。
            scope_condition = await build_case_scoped_condition(CoachCaseEventModel, self.auth, self.db)
        if scope_condition is not None:
            conditions.append(scope_condition)

        for key, value in kwargs.items():
            if value is None or value == "":
                continue
            attr = getattr(self.model, key)
            if isinstance(value, tuple):
                conditions.extend(self._resolve_condition(attr, value))
            else:
                conditions.append(attr == value)
        return conditions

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

        参数:
        - case_id (int): 案件 ID。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        condition = await build_case_scope_condition(CoachCaseModel, self.auth, self.db)
        case_row = await CoachCaseCRUD(self.auth, self.db, scope_condition=condition).get(id=case_id)
        if not case_row:
            raise CustomException(msg="案件不存在或无权查看")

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

        参数:
        - case_id (int): 案件 ID。
        - event_type (str): 事件类型（如 ``case.stage_changed``）。
        - payload (dict[str, Any] | None): 事件载荷（只装系统派生的事实）。
        - actor_id (int | None): 触发人 ID；None 时取当前登录人。

        返回:
        - CoachCaseEventModel: 写入的事件行。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await self._ensure_case_visible(case_id)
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
