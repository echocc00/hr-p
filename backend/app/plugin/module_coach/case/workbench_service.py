"""员工岗位工作台（workbench）的聚合服务层 —— 对外唯一入口。

**这个服务回答一个问题**：「我（顾问）现在手头有什么活要干」。

四类待办 + 阶段分布 + 最近事件流 + 我的案件，全部按**案件可见性**过滤（G8）。

**可见性的口径与顺序（F7 · 最关键的一条）**：

1. **先**算出可见案件 id 集合（``build_case_scope_condition`` —— 与 Task 1/2
   确立的案件维度口径逐字一致：底座条件 OR 归属人是本人）；
2. **再**用这个集合去过滤事件 / 轮次 / 诊断报告 / 漏洞。

**为什么不能「先聚合再过滤」**：先聚合会把**别人的**数据算进总数，
再过滤数字也回不来了（例如「待审核 12 条」里混着别人的 8 条，
过滤后只剩 4 条，但顾问根本不该知道另外 8 条存在过）。
顺序反了，越权信息就已经泄进响应里了。

**四类待办的语义（都按「案件」计数，不是按条目计数）**：

- ``diagnose`` 待诊断：可见案件里**尚无诊断报告**且**未流失**（stage != 5）的案件；
- ``review`` 待审核：可见案件里存在**未审**漏洞（``adopt_state == 0``）的案件；
- ``prep`` 待准备：可见案件里存在**准备中**轮次（``status == 0``）的案件；
- ``followup`` 待跟进：可见案件里存在**沟通中**轮次（``status == 1``）的案件。

按案件计数（而不是按条目）是为了让四张卡**可比**：一个案件有 3 条未审漏洞
仍然只是「1 个待审核案件」—— 顾问要的是「我要处理几件事」，
不是「表里有几行」。

**阶段分布**恒定给出 0~5 六个阶段（缺失的阶段给 0）——
前端拿它画饼图时不必自己补齐缺失阶段（补齐逻辑两处写就会漂）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from .communication_service import CommunicationService
from .event_model import CoachCaseEventModel
from .event_service import CaseEventService
from .model import CoachCaseModel
from .round_model import CoachCaseRoundModel
from .round_schema import ROUND_STATUS_IN_PROGRESS, ROUND_STATUS_PREPARING
from .round_service import CaseRoundService
from .scope import build_case_scope_condition, ensure_case_visible

# 案件阶段（与 coach_case.stage 注释一致）：0 待筛 1 待沟通 2 辅导中 3 已面试 4 已成交 5 已流失
CASE_STAGE_LOST = 5
CASE_STAGE_COUNT = 6

# 诊断漏洞的审核状态：0 未审（= 待审核）
FINDING_ADOPT_UNREVIEWED = 0

# 最近事件流最多回看多少条
RECENT_EVENT_LIMIT = 10

# 案件列表最多列多少条（工作台是「入口」，不是全量清单 —— 全量清单归案件列表页）
WORKBENCH_CASE_LIMIT = 20


# ============================================================
# 输出模型
# ============================================================


class WorkbenchTodo(BaseModel):
    """四类待办计数（按**案件**计数）。"""

    diagnose: int = 0
    review: int = 0
    prep: int = 0
    followup: int = 0
    """
    每类待办对应的**案件 id 列表**（供前端点待办卡直达这些档案）。

    **为什么要带 id**：计数只说「有 3 件待诊断」，顾问得点进去才知道是哪 3 件。
    id 列表由**后端**给出 —— 「哪些案件算待诊断」是后端口径，
    前端自己推断就会与后端分叉（两处各算一套，迟早给两个答案）。
    """

    case_ids: dict[str, list[int]] = Field(default_factory=dict)


class WorkbenchCaseBrief(BaseModel):
    """案件摘要（工作台的「我的案件」列表用）。"""

    id: int
    name: str = ""
    stage: int = 0
    job_title: str | None = None
    job_company: str | None = None
    owner_id: int | None = None
    round_count: int = Field(default=0, description="已沟通轮次数(0=还没聊过)")


class WorkbenchEventBrief(BaseModel):
    """事件摘要（最近事件流用）。"""

    id: int
    case_id: int
    case_name: str = ""
    event_type: str
    occurred_at: datetime | None = None
    actor_id: int | None = None


class WorkbenchRoundBrief(BaseModel):
    """沟通轮次摘要（工作台案件详情用）。"""

    id: int
    case_id: int
    round_no: int
    status: int = 0
    goal: str | None = None
    summary: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None


class WorkbenchCommunicationBrief(BaseModel):
    """沟通记录摘要（工作台案件详情用）。

    字段是**用户自由文本**：只入库、只经接口读出（G10）。
    """

    id: int
    case_id: int
    round_id: int | None = None
    kind: int = 0
    goal: str | None = None
    discussed: str | None = None
    concerns: str | None = None
    outcome: str | None = None
    next_action: str | None = None


class WorkbenchSummary(BaseModel):
    """工作台聚合结果。"""

    todo: WorkbenchTodo = Field(default_factory=WorkbenchTodo)
    by_stage: dict[str, int] = Field(default_factory=dict)
    recent_events: list[WorkbenchEventBrief] = Field(default_factory=list)
    cases: list[WorkbenchCaseBrief] = Field(default_factory=list)
    total_cases: int = 0


class WorkbenchCaseDetail(BaseModel):
    """工作台的案件详情（案件 + 事件 + 轮次 + 沟通记录）。"""

    case: WorkbenchCaseBrief
    events: list[WorkbenchEventBrief] = Field(default_factory=list)
    rounds: list[WorkbenchRoundBrief] = Field(default_factory=list)
    communications: list[WorkbenchCommunicationBrief] = Field(default_factory=list)


# ============================================================
# 服务层
# ============================================================


class WorkbenchService:
    """员工岗位工作台的服务层 —— 对外唯一入口。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话（事务边界在 HTTP 层，CRUD 只 flush 不 commit）。
        """
        self.auth = auth
        self.db = db
        # 本次聚合的**可见案件集合**（实例状态，聚合期间只有一份）。
        # None = 尚未算出 → 下游统计一律拒绝执行（fail loud，绝不退化成「不过滤」）。
        self._visible_ids: list[int] | None = None

    def _scope_ids(self) -> list[int]:
        """取本次聚合的可见案件集合。

        返回:
        - list[int]: 可见案件 id 集合。

        异常:
        - RuntimeError: 集合尚未就位（内部调用顺序错误 —— 不允许「先聚合再过滤」）。
        """
        if self._visible_ids is None:
            raise RuntimeError("工作台聚合的可见案件集合尚未就位（内部调用顺序错误）")
        return self._visible_ids

    # ============================================================
    # 可见性（G8 的第一步）
    # ============================================================

    async def _visible_case_ids(self) -> list[int]:
        """算出当前用户**可见**的案件 id 集合。

        口径与 Task 1/2 确立的案件维度逐字一致（``case/scope.py``）：
        底座条件 OR 归属人是本人；超管 / data_scope=全部 → 不受限（全部案件）。

        返回:
        - list[int]: 可见案件 id 列表（已排除软删案件）。
        """
        condition = await build_case_scope_condition(CoachCaseModel, self.auth, self.db)
        stmt = select(CoachCaseModel.id).where(CoachCaseModel.is_deleted == false())
        if condition is not None:
            stmt = stmt.where(condition)
        rows = (await self.db.execute(stmt)).scalars().all()
        return [int(row) for row in rows]

    async def _visible_cases(self) -> list[WorkbenchCaseBrief]:
        """取可见案件的摘要行。

        **按「最近更新」倒序**（``updated_time`` DESC，``id`` DESC 兜底同刻）：
        工作台只列 ``WORKBENCH_CASE_LIMIT`` 条，没有排序时数据库按插入序返回
        → 顾问看到的永远是**最早的 20 个案件**，刚聊完 / 刚判定面试成功的案件
        根本不在工作台表格里（阶段分布饼图却统计了全部可见案件），
        「谁现在什么状态、聊了几轮」这件事在工作台上就断了。

        返回:
        - list[WorkbenchCaseBrief]: 案件摘要列表（**最近更新的在前**）。
        """
        rows = (
            await self.db.execute(
                select(
                    CoachCaseModel.id,
                    CoachCaseModel.name,
                    CoachCaseModel.stage,
                    CoachCaseModel.job_title,
                    CoachCaseModel.job_company,
                    CoachCaseModel.owner_id,
                )
                .where(CoachCaseModel.id.in_(self._scope_ids()))
                .order_by(CoachCaseModel.updated_time.desc(), CoachCaseModel.id.desc())
            )
        ).all()
        # 回填「已沟通轮次数」：顾问在工作台上要一眼看出谁聊了几轮
        # （**一次分组查询**取全部可见案件的计数，不是每行查一次）。
        counts = await self._round_counts([int(row.id) for row in rows])
        return [
            WorkbenchCaseBrief(
                id=int(row.id),
                name=str(row.name or ""),
                stage=int(row.stage or 0),
                job_title=row.job_title,
                job_company=row.job_company,
                owner_id=row.owner_id,
                round_count=counts.get(int(row.id), 0),
            )
            for row in rows
        ]

    async def _round_counts(self, case_ids: list[int]) -> dict[int, int]:
        """批量取这些案件的**已沟通轮次数**。

        参数:
        - case_ids (list[int]): 案件 ID 列表。

        返回:
        - dict[int, int]: 案件 ID → 轮次数（没有轮次的案件不在结果里）。
        """
        if not case_ids:
            return {}
        rows = (
            await self.db.execute(
                select(CoachCaseRoundModel.case_id, func.count())
                .where(
                    CoachCaseRoundModel.case_id.in_(case_ids),
                    CoachCaseRoundModel.is_deleted.is_(False),
                )
                .group_by(CoachCaseRoundModel.case_id)
            )
        ).all()
        return {int(row[0]): int(row[1]) for row in rows}

    async def _case_ids_with(
        self,
        model: type,
        **conditions: Any,
    ) -> set[int]:
        """取「可见案件里满足条件」的案件 id 集合。

        **所有下游统计都走这里** —— 条件里恒带 ``case_id ∈ 可见案件``，
        所以「先算可见集合、再过滤」的顺序是**结构性**成立的，
        不是靠调用方自觉。

        **可见案件集合从实例状态取**（``self._visible_ids``），**不接受入参** ——
        入参版只靠 4 处调用点「记得传对」，一次重构就可能悄悄传漏/传错，
        于是「先聚合再过滤」重新长出来（这正是审查轮 I-1 记录的变异）。
        集合在 ``summary()`` 里**先算一次**再置位；没置位就调用 = 内部顺序错误，
        直接抛错（fail loud），不会退化成「不过滤」。

        参数:
        - model (type): 下游模型（需含 ``case_id`` 与 ``is_deleted`` 列）。
        - **conditions: 额外列条件（如 ``status == 0``）。

        返回:
        - set[int]: 命中的案件 id 集合。

        异常:
        - RuntimeError: 可见案件集合尚未就位（内部调用顺序错误）。
        """
        rows = (
            await self.db.execute(
                select(model.case_id).where(
                    model.case_id.in_(self._scope_ids()),
                    model.is_deleted == false(),
                    *[getattr(model, key) == value for key, value in conditions.items()],
                )
            )
        ).scalars().all()
        return {int(row) for row in rows}

    # ============================================================
    # 聚合
    # ============================================================

    async def summary(self) -> WorkbenchSummary:
        """工作台聚合：四类待办 + 阶段分布 + 最近事件流 + 我的案件。

        返回:
        - WorkbenchSummary: 聚合结果。
        """
        # ① 先算可见案件集合（**整轮聚合只此一份**）→ 置为实例状态
        self._visible_ids = await self._visible_case_ids()
        if not self._visible_ids:
            return WorkbenchSummary(by_stage=_empty_by_stage())

        cases = await self._visible_cases()
        by_stage = _empty_by_stage()
        for case in cases:
            key = str(case.stage)
            by_stage[key] = by_stage.get(key, 0) + 1

        todo = await self._todo(cases)
        name_by_case_id = {case.id: case.name for case in cases}
        recent_events = await self._recent_events(name_by_case_id)

        return WorkbenchSummary(
            todo=todo,
            by_stage=by_stage,
            recent_events=recent_events,
            cases=cases[:WORKBENCH_CASE_LIMIT],
            total_cases=len(cases),
        )

    async def _todo(self, cases: list[WorkbenchCaseBrief]) -> WorkbenchTodo:
        """算四类待办（全部按**案件**计数），并给出各自的**案件 id 列表**。

        参数:
        - cases (list[WorkbenchCaseBrief]): 可见案件摘要。

        返回:
        - WorkbenchTodo: 四类待办计数 + id 列表。
        """
        # 待诊断：还没诊断过、且流程仍在进行中（已流失的案件不该再出现在待办里）
        reported = await self._case_ids_with(CoachDiagnosisReportModel)
        diagnose_ids = [case.id for case in cases if case.stage != CASE_STAGE_LOST and case.id not in reported]

        # 待审核：有「未审」的诊断漏洞 → 猎头得逐条裁决 AI 的判断
        review_ids = sorted(await self._case_ids_with(CoachDiagnosisFindingModel, adopt_state=FINDING_ADOPT_UNREVIEWED))

        # 待准备 / 待跟进：沟通轮次的两个进行中状态
        prep_ids = sorted(await self._case_ids_with(CoachCaseRoundModel, status=ROUND_STATUS_PREPARING))
        followup_ids = sorted(await self._case_ids_with(CoachCaseRoundModel, status=ROUND_STATUS_IN_PROGRESS))

        return WorkbenchTodo(
            diagnose=len(diagnose_ids),
            review=len(review_ids),
            prep=len(prep_ids),
            followup=len(followup_ids),
            case_ids={
                "diagnose": diagnose_ids,
                "review": review_ids,
                "prep": prep_ids,
                "followup": followup_ids,
            },
        )

    async def _recent_events(
        self,
        name_by_case_id: dict[int, str],
    ) -> list[WorkbenchEventBrief]:
        """取最近事件流（只含可见案件的事件）。

        参数:
        - name_by_case_id (dict[int, str]): 案件 id → 候选人姓名。

        返回:
        - list[WorkbenchEventBrief]: 最近事件（新的在前）。
        """
        rows = (
            await self.db.execute(
                select(CoachCaseEventModel)
                .where(CoachCaseEventModel.case_id.in_(self._scope_ids()))
                .order_by(CoachCaseEventModel.occurred_at.desc(), CoachCaseEventModel.id.desc())
                .limit(RECENT_EVENT_LIMIT)
            )
        ).scalars().all()
        return [
            WorkbenchEventBrief(
                id=int(row.id),
                case_id=int(row.case_id),
                case_name=name_by_case_id.get(int(row.case_id), ""),
                event_type=str(row.event_type),
                occurred_at=row.occurred_at,
                actor_id=row.actor_id,
            )
            for row in rows
        ]

    # ============================================================
    # 案件详情
    # ============================================================

    async def case_detail(self, case_id: int) -> WorkbenchCaseDetail:
        """取某个案件在工作台里的详情（案件 + 事件 + 轮次 + 沟通记录）。

        **可见性闸门**：案件维度（与轮次 / 沟通 / 事件同一份口径）——
        读别人的案件直接 4xx，不给「无权限」的模糊提示。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - WorkbenchCaseDetail: 案件详情。

        异常:
        - CustomException: 案件不存在或无权查看（4xx）。
        """
        case_row = (
            await self.db.execute(select(CoachCaseModel).where(CoachCaseModel.id == case_id))
        ).scalar_one_or_none()
        if case_row is None:
            raise CustomException(msg="案件不存在或无权查看")
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法查看工作台案件详情",
        )

        events = await CaseEventService(self.auth, self.db).timeline(case_id)
        rounds = await CaseRoundService(self.auth, self.db).list_by_case(case_id)
        communications = await CommunicationService(self.auth, self.db).list_by_case(case_id)

        return WorkbenchCaseDetail(
            case=WorkbenchCaseBrief(
                id=int(case_row.id),
                name=str(case_row.name or ""),
                stage=int(case_row.stage or 0),
                job_title=case_row.job_title,
                job_company=case_row.job_company,
                owner_id=case_row.owner_id,
            ),
            events=[
                WorkbenchEventBrief(
                    id=int(row.id),
                    case_id=int(row.case_id),
                    case_name=str(case_row.name or ""),
                    event_type=str(row.event_type),
                    occurred_at=row.occurred_at,
                    actor_id=row.actor_id,
                )
                for row in events
            ],
            rounds=[
                WorkbenchRoundBrief(
                    id=int(row.id),
                    case_id=int(row.case_id),
                    round_no=int(row.round_no),
                    status=int(row.status),
                    goal=row.goal,
                    summary=row.summary,
                    started_at=row.started_at,
                    ended_at=row.ended_at,
                )
                for row in rounds
            ],
            communications=[
                WorkbenchCommunicationBrief(
                    id=int(row.id),
                    case_id=int(row.case_id),
                    round_id=row.round_id,
                    kind=int(row.kind or 0),
                    goal=row.goal,
                    discussed=row.discussed,
                    concerns=row.concerns,
                    outcome=row.outcome,
                    next_action=row.next_action,
                )
                for row in communications
            ],
        )


def _empty_by_stage() -> dict[str, int]:
    """空阶段分布（0~5 六个阶段恒在，缺失的给 0）。

    返回:
    - dict[str, int]: 阶段 → 计数。
    """
    return {str(stage): 0 for stage in range(CASE_STAGE_COUNT)}
