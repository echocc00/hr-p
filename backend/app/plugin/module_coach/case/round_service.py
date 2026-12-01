"""沟通轮次的服务层 —— 一轮沟通的容器。

**职责**：给「简历诊断 → 沟通 → 多轮迭代」这条流水线提供**轮次**：

- ``create``：在案件下开新一轮（``round_no`` 按**案件内**递增）；
- ``list_by_case``：列出案件的各轮（按 ``round_no`` 升序）；
- ``update_status``：流转轮次状态（准备中 → 沟通中 → 已复盘 / 已放弃 / 已结束）。

**轮次状态跟着事实走**（用户 2026-12-01 决策）：

- **开新一轮 → 上一轮自动「已结束」**：轮次是顺序开的，同一案件最多只有一轮开着；
  开下一轮就意味着上一轮已经过去了。没有这条规则时，上一轮会永远挂在
  「准备中 / 沟通中」上（实测：全库 198 轮次里 110 轮如此）。
  **不用「已复盘」代替** —— 是否复盘过是顾问的判断，系统不能替顾问说
  「你复盘过了」（N2）。
- **录了沟通记录 → 该轮自动「沟通中」**：顾问自己录了 = 这一轮已经聊了。

**数据权限（G8）**：轮次是**案件的下游数据**，可见性随案件走 ——
每一条查询都经 ``scoped_crud()`` 拿到带**案件维度**条件的 CRUD，
写操作前先过 ``ensure_case_visible`` 这道闸门。

**并发下的轮次序号**：``round_no`` 由「该案件已有最大序号 + 1」得出，
两个并发建轮请求可能算出同一个值 → 先对**案件行**加
``SELECT ... FOR UPDATE`` 锁（案件行必然存在 → 锁得到），把取号与写入串行化；
``(case_id, round_no)`` 唯一约束是最后一道防线。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.scope import build_case_scoped_condition
from .communication_model import CoachCommunicationModel
from .model import CoachCaseModel
from .round_model import CoachCaseRoundModel
from .round_schema import (
    ROUND_STATUS_ABANDONED,
    ROUND_STATUS_FINISHED,
    ROUND_STATUS_IN_PROGRESS,
    ROUND_STATUS_OPEN,
    ROUND_STATUS_PREPARING,
    ROUND_STATUS_REVIEWED,
    CaseRoundInsertSchema,
    CaseRoundStatusUpdateSchema,
)
from .scope import ensure_case_visible
from .scoped_crud import CaseDownstreamCRUD


@dataclass(frozen=True)
class ReconcileResult:
    """一次性订正的结果（只报数，不改内容）。"""

    changed: int = 0
    """被订正的行数（幂等：再跑一次应为 0）。"""

    finished: int = 0
    """订正成「已结束」的轮次数。"""

    started: int = 0
    """订正成「沟通中」的轮次数。"""


@dataclass(frozen=True)
class PreviousRoundMaterial:
    """「本次要沟通的那一轮」的**上一轮**材料（下一轮沟通的输入）。

    **为什么要把两样东西装在一起**：上一轮有**两样**内容要一起带进下一轮 ——
    ① **轮次小结**（复盘：顾问在这一轮得出的结论 / 下一步）；
    ② **该轮的沟通记录**（原话 + 顾虑 + 结论）。
    只拿其中一样，下一轮就会缺一半上下文（提纲只看得见原话、看不见复盘结论，
    或反之）。
    """

    round_id: int | None = None
    """上一轮的轮次 ID（没有上一轮时为 None）。"""

    round_no: int | None = None
    """上一轮的轮次序号（渲染成「第 N 轮」给人看）。"""

    summary: str | None = None
    """上一轮的轮次小结（复盘内容；顾问还没写时为 None）。"""

    communications: list[CoachCommunicationModel] = field(default_factory=list)
    """上一轮的沟通记录。"""


def select_previous_round_material(
    rounds: list[CoachCaseRoundModel],
    communications: list[CoachCommunicationModel],
    target_round_no: int | None,
) -> PreviousRoundMaterial:
    """取「本次要沟通的那一轮」的**上一轮**材料。

    **口径**：「上一轮」= **轮次序号小于本次那一轮**、且序号最大的那一轮
    （轮次是顺序开的 → 上一轮就是序号紧邻的前一轮）。

    - ``target_round_no`` 为 None（**正要新开一轮**）→ 上一轮 = 案件里序号最大的
      那轮（新轮的序号会是它 +1）；
    - 没有上一轮（本次就是第 1 轮 / 案件还没有轮次）→ 材料为空；此时
      **未归轮次**的沟通（``round_id`` 为空 = 还没归到任何一轮的历史材料）
      作为全部材料返回 —— **不静默吞掉**，否则提纲会凭空少一块材料，
      而模型遇到缺失材料只会自己编。

    ⚠️ **为什么不能沿用「``round_id`` 最大的那轮」**：那是「**最新一轮**」的口径
    （聊天诊断用）。提纲要的是「**本次这一轮之前**的那轮」—— 按旧口径，
    给第 2 轮生成提纲时会拿**第 2 轮自己**当上一轮（自指）。

    参数:
    - rounds (list[CoachCaseRoundModel]): 案件的**全部**轮次。
    - communications (list[CoachCommunicationModel]): 案件的**全部**沟通记录。
    - target_round_no (int | None): 本次要沟通的轮次序号；None = 正要新开一轮。

    返回:
    - PreviousRoundMaterial: 上一轮材料（没有上一轮时是空材料）。
    """
    candidates = [row for row in rounds if row.round_no is not None]
    if target_round_no is not None:
        candidates = [row for row in candidates if (row.round_no or 0) < target_round_no]
    if not candidates:
        return PreviousRoundMaterial(
            communications=[item for item in communications if item.round_id is None],
        )
    previous = max(candidates, key=lambda row: row.round_no or 0)
    return PreviousRoundMaterial(
        round_id=previous.id,
        round_no=previous.round_no,
        summary=previous.summary,
        communications=[item for item in communications if item.round_id == previous.id],
    )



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

        **顺带把上一轮收尾**：轮次是顺序开的 —— 开下一轮就意味着上一轮**已经过去了**
        → 上一轮若还挂着（准备中 / 沟通中）就自动推进到「已结束」（4）。
        **不动**「已复盘 / 已放弃 / 已结束」—— 那些是顾问（或判定确认）的判断，
        系统不覆盖（N2）。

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
        # 上一轮收尾放在**取号之后、建行之前**：取号那步已把案件行锁住
        # （同一事务内锁不释放）→ 并发建轮不会有两个请求各收尾一次。
        await self._close_previous_round(case_id=case_id)
        obj = await CoachCaseRoundCRUD(self.auth, self.db).create(data=CaseRoundInsertSchema(case_id=case_id, round_no=round_no, goal=goal))
        return obj

    async def _close_previous_round(self, case_id: int) -> None:
        """开新一轮时，把该案件**还没收尾**的轮次推进到「已结束」。

        **口径**：同一案件最多只有一轮开着（轮次是顺序开的）→ 开下一轮 =
        上一轮已经过去了。历史脏数据可能留下多轮没收尾 —— 那些轮次**同样**已被
        新一轮接替，一起收尾。

        **不动**「已复盘 / 已放弃 / 已结束」。

        参数:
        - case_id (int): 所属案件 ID。
        """
        rows = await (await self.scoped_crud()).get_list(
            search={"case_id": case_id},
            order_by=[{"round_no": "desc"}],
        )
        for row in rows:
            if row.status not in ROUND_STATUS_OPEN:
                continue
            await self.update_status(int(row.id), ROUND_STATUS_FINISHED)

    async def mark_started_if_preparing(self, round_id: int) -> CoachCaseRoundModel | None:
        """录入沟通记录后：该轮若还挂「准备中」→ 推进到「沟通中」。

        **只推进「准备中」**：已复盘 / 已放弃 / 已结束的轮次**不动** ——
        补录一条旧沟通不该把已复盘的轮次拽回「沟通中」。

        参数:
        - round_id (int): 轮次 ID。

        返回:
        - CoachCaseRoundModel | None: 更新后的轮次；轮次不可见/不存在 → None。
        """
        crud = await self.scoped_crud()
        row = await crud.get(id=round_id)
        if not row:
            return None
        if row.status != ROUND_STATUS_PREPARING:
            return row
        return await self.update_status(round_id, ROUND_STATUS_IN_PROGRESS)


    async def update_status(
        self,
        round_id: int,
        status: int,
        summary: str | None = None,
    ) -> CoachCaseRoundModel:
        """流转轮次状态。

        **时间戳随状态走**：进入「沟通中」补 ``started_at``（没记过才记），
        进入「已复盘 / 已放弃 / 已结束」补 ``ended_at`` —— 轮次的起止时间由状态机如实记下，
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
        if status in (ROUND_STATUS_REVIEWED, ROUND_STATUS_ABANDONED, ROUND_STATUS_FINISHED) and obj.ended_at is None:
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
    # 一次性订正（修复工具，**不是运行时机制**）
    # ============================================================

    async def reconcile_statuses(self, case_id: int | None = None) -> ReconcileResult:
        """**一次性订正**历史轮次状态（用户 2026-12-01 批准）。

        规则（**只按事实推导**，不碰任何内容）：

        1. **被下一轮接替**（存在 ``round_no`` 更大的轮次）且状态还是「准备中 / 沟通中」
           → 订正为「**已结束**」（4）；``ended_at`` 补成**下一轮的创建时间**
           （下一轮开起来的那一刻，这一轮就过去了 —— 这是事实，不是推测）。
        2. **自己是最后一轮**、状态还是「准备中」、且**已经录过沟通记录**
           → 订正为「**沟通中**」（1）；``started_at`` 补成**第一条沟通记录的创建时间**
           （顾问录第一条沟通 = 这一轮开始聊了）。

        **幂等**：只改「准备中 / 沟通中」的行 → 再跑一次不改任何行。
        **不碰**「已复盘 / 已放弃 / 已结束」—— 那是顾问（或判定确认）的判断。
        **不删数据、不改沟通内容**：只更新轮次行的状态与起止时间。

        ⚠️ 这是**手动跑一次的修复工具**（``scripts/backfill_round_status.py``），
        **不是运行时机制** —— 运行时靠 ``create`` / ``mark_started_if_preparing``
        那两条规则（新数据天然自洽）。

        参数:
        - case_id (int | None): 只订正某个案件；None → 全库。

        返回:
        - ReconcileResult: 订正结果（改了���少行）。
        """
        crud = await self.scoped_crud()
        search = {"case_id": case_id} if case_id is not None else {}
        rows = list(await crud.get_list(search=search, order_by=[{"case_id": "asc"}, {"round_no": "asc"}]))
        if not rows:
            return ReconcileResult()

        # 按案件分组（同一案件的轮次排在一起）
        by_case: dict[int, list[CoachCaseRoundModel]] = {}
        for row in rows:
            by_case.setdefault(int(row.case_id), []).append(row)

        # 这些轮次各自的第一条沟通记录时间（用于补 started_at）
        first_comm_at = await self._first_communication_times([int(r.id) for r in rows])

        changed = 0
        finished = 0
        started = 0
        for case_rows in by_case.values():
            case_rows.sort(key=lambda r: int(r.round_no or 0))
            for index, row in enumerate(case_rows):
                if row.status not in ROUND_STATUS_OPEN:
                    continue
                is_last = index == len(case_rows) - 1
                if not is_last:
                    # 被下一轮接替 → 已结束（ended_at = 下一轮的创建时间）
                    next_row = case_rows[index + 1]
                    if row.ended_at is None and next_row.created_time is not None:
                        row.ended_at = next_row.created_time
                    row.status = ROUND_STATUS_FINISHED
                    finished += 1
                    changed += 1
                    continue
                # 最后一轮：录过沟通 → 沟通中（started_at = 第一条沟通的创建时间）
                comm_at = first_comm_at.get(int(row.id))
                if comm_at is None:
                    continue
                if row.started_at is None:
                    row.started_at = comm_at
                    changed += 1
                if row.status == ROUND_STATUS_PREPARING:
                    row.status = ROUND_STATUS_IN_PROGRESS
                    started += 1
                    changed += 1

        if changed:
            await self.db.flush()
        return ReconcileResult(changed=changed, finished=finished, started=started)

    async def _first_communication_times(self, round_ids: list[int]) -> dict[int, datetime]:
        """取每个轮次**第一条沟通记录**的创建时间（用于订正 ``started_at``）。

        参数:
        - round_ids (list[int]): 轮次 ID 列表。

        返回:
        - dict[int, datetime]: 轮次 ID → 第一条沟通的创建时间（该轮没有沟通则不出现）。
        """
        if not round_ids:
            return {}
        rows = (
            await self.db.execute(
                select(CoachCommunicationModel.round_id, func.min(CoachCommunicationModel.created_time))
                .where(CoachCommunicationModel.round_id.in_(round_ids))
                .where(CoachCommunicationModel.is_deleted.is_(False))
                .group_by(CoachCommunicationModel.round_id)
            )
        ).all()
        return {int(row[0]): row[1] for row in rows if row[0] is not None and row[1] is not None}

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
