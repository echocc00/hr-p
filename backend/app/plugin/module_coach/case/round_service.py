"""沟通轮次的服务层 —— 一轮沟通的容器。

**职责**：给「简历诊断 → 沟通 → 多轮迭代」这条流水线提供**轮次**：

- ``create``：在案件下开新一轮（``round_no`` 按**案件内**递增）；
- ``list_by_case``：列出案件的各轮（按 ``round_no`` 升序）；
- ``update_status``：流转轮次状态（准备中 → 沟通中 → 已复盘 / 已放弃）。

**数据权限（G8）**：轮次是**案件的下游数据**，可见性随案件走 ——
每一条查询都经 ``scoped_crud()`` 拿到带**案件维度**条件的 CRUD，
写操作前先过 ``ensure_case_visible`` 这道闸门。

**并发下的轮次序号**：``round_no`` 由「该案件已有最大序号 + 1」得出，
两个并发建轮请求可能算出同一个值 → 先对**案件行**加
``SELECT ... FOR UPDATE`` 锁（案件行必然存在 → 锁得到），把取号与写入串行化；
``(case_id, round_no)`` 唯一约束是最后一道防线。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.scope import build_case_scoped_condition
from .model import CoachCaseModel
from .round_model import CoachCaseRoundModel
from .round_schema import (
    ROUND_STATUS_ABANDONED,
    ROUND_STATUS_IN_PROGRESS,
    ROUND_STATUS_REVIEWED,
    CaseRoundInsertSchema,
    CaseRoundStatusUpdateSchema,
)
from .scope import ensure_case_visible
from .scoped_crud import CaseDownstreamCRUD


class CoachCaseRoundCRUD(CaseDownstreamCRUD[CoachCaseRoundModel, CaseRoundInsertSchema, CaseRoundStatusUpdateSchema]):
    """沟通轮次数据层 —— 可见性随案件走（兜底口径见 ``case/scoped_crud.py``）。"""

    def __init__(
        self,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化轮次数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回案件维度条件。
        """
        super().__init__(
            model=CoachCaseRoundModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )


class CaseRoundService:
    """沟通轮次服务层 —— 对外唯一入口。"""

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

    async def scoped_crud(self) -> CoachCaseRoundCRUD:
        """构造带可见性条件的轮次 CRUD（案件维度）。

        返回:
        - CoachCaseRoundCRUD: 已带可见性条件的轮次 CRUD。
        """
        condition = await build_case_scoped_condition(CoachCaseRoundModel, self.auth, self.db)
        return CoachCaseRoundCRUD(self.auth, self.db, scope_condition=condition)

    # ============================================================
    # 写
    # ============================================================

    async def create(self, case_id: int, goal: str | None = None) -> CoachCaseRoundModel:
        """在案件下开一轮沟通（``round_no`` 案件内递增）。

        参数:
        - case_id (int): 所属案件 ID。
        - goal (str | None): 本轮目标。

        返回:
        - CoachCaseRoundModel: 新建的轮次。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法在该案件下创建沟通轮次",
        )
        round_no = await self._next_round_no(case_id=case_id)
        obj = await CoachCaseRoundCRUD(self.auth, self.db).create(data=CaseRoundInsertSchema(case_id=case_id, round_no=round_no, goal=goal))
        return obj

    async def update_status(
        self,
        round_id: int,
        status: int,
        summary: str | None = None,
    ) -> CoachCaseRoundModel:
        """流转轮次状态。

        **时间戳随状态走**：进入「沟通中」补 ``started_at``（没记过才记），
        进入「已复盘 / 已放弃」补 ``ended_at`` —— 轮次的起止时间由状态机如实记下，
        不由调用方填。

        ``summary`` 只在**给了值**时更新（不给 = 不动它）。

        参数:
        - round_id (int): 轮次 ID。
        - status (int): 目标状态（0 准备中 / 1 沟通中 / 2 已复盘 / 3 已放弃）。
        - summary (str | None): 本轮小结。

        返回:
        - CoachCaseRoundModel: 更新后的轮次。

        异常:
        - CustomException: 轮次不存在或无权操作时抛出（4xx）。
        """
        crud = await self.scoped_crud()
        obj = await crud.get(id=round_id)
        if not obj:
            raise CustomException(msg="该沟通轮次不存在或无权操作")

        data: dict[str, object] = {"status": status}
        if summary is not None:
            data["summary"] = summary

        now = datetime.now(UTC)
        if status == ROUND_STATUS_IN_PROGRESS and obj.started_at is None:
            data["started_at"] = now
        if status in (ROUND_STATUS_REVIEWED, ROUND_STATUS_ABANDONED) and obj.ended_at is None:
            data["ended_at"] = now

        return await crud.update(id=round_id, data=data)

    async def _next_round_no(self, case_id: int) -> int:
        """取该案件的下一个轮次序号（案件内递增，从 1 开始）。

        **并发安全**：先对**案件行**加 ``SELECT ... FOR UPDATE`` 锁 ——
        案件行必然存在（建轮次前已校验过可见性）→ 锁得到；
        锁住后再取「该案件已有最大序号 + 1」，两个并发请求被案件行锁串行化，
        不会算出同一个 ``round_no``。

        参数:
        - case_id (int): 所属案件 ID。

        返回:
        - int: 下一个轮次序号。
        """
        await self.db.execute(select(CoachCaseModel).where(CoachCaseModel.id == case_id).with_for_update())
        max_no = (await self.db.execute(select(func.max(CoachCaseRoundModel.round_no)).where(CoachCaseRoundModel.case_id == case_id))).scalar()
        return int(max_no or 0) + 1

    # ============================================================
    # 读
    # ============================================================

    async def list_by_case(self, case_id: int) -> list[CoachCaseRoundModel]:
        """列出某个案件的各轮沟通（按 ``round_no`` 升序）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - list[CoachCaseRoundModel]: 轮次列表。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法查看该案件的沟通轮次",
        )
        objs = await (await self.scoped_crud()).get_list(
            search={"case_id": case_id},
            order_by=[{"round_no": "asc"}, {"id": "asc"}],
        )
        return list(objs)
