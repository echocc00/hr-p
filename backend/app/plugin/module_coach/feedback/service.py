"""诊断反馈与「方法论修订候选」的业务层 —— 对外唯一入口。

闭环的最后一环：**猎头逐条审核 → 反馈归因到方法论维度 → 生成方法论修订候选**。

**G9 硬边界**：本层只**提候选**（``status`` 恒为 0 待审），绝不改方法论版本 ——
「AI 改了自己的评判依据」会让方法论资产不可信。候选的生效只走管理员
``RubricService.publish``（发布方法论版本），本层没有任何写方法论版本表的代码路径。

**数据权限（G8）**：反馈是**案件的下游数据**，可见性经案件维度推导
（``coach_feedback.case_id ∈ 可见案件``）；候选是**全局方法论资产**，不套 data_scope
（理由见 ``feedback/crud.py``）。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.crud import CoachDiagnosisFindingCRUD
from ..diagnosis.model import CoachDiagnosisFindingModel
from ..diagnosis.schema import DIAGNOSIS_SCENE
from ..diagnosis.scope import build_case_scoped_condition
from ..rubric.loader import ensure_supported_scene
from .crud import CoachFeedbackCRUD, CoachRubricCandidateCRUD
from .model import CoachFeedbackModel, CoachRubricCandidateModel
from .schema import (
    CANDIDATE_STATUS_PENDING,
    DECISION_REJECTED,
    FEEDBACK_TARGET_DIAGNOSIS,
    FeedbackCreateSchema,
    FeedbackOutSchema,
    RubricCandidateCreateSchema,
    RubricCandidateOutSchema,
)


class FeedbackService:
    """诊断反馈服务层。"""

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

    async def scoped_feedback_crud(self) -> CoachFeedbackCRUD:
        """构造带可见性条件的反馈 CRUD（案件维度）。

        返回:
        - CoachFeedbackCRUD: 已带可见性条件的反馈 CRUD。
        """
        condition = await build_case_scoped_condition(CoachFeedbackModel, self.auth, self.db)
        return CoachFeedbackCRUD(self.auth, self.db, scope_condition=condition)

    async def scoped_finding_crud(self) -> CoachDiagnosisFindingCRUD:
        """构造带可见性条件的漏洞 CRUD（用于校验反馈目标是否可见）。

        返回:
        - CoachDiagnosisFindingCRUD: 已带可见性条件的漏洞 CRUD。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisFindingModel, self.auth, self.db)
        return CoachDiagnosisFindingCRUD(self.auth, self.db, scope_condition=condition)

    def candidate_crud(self) -> CoachRubricCandidateCRUD:
        """构造候选 CRUD（**不套 data_scope**，理由见 ``feedback/crud.py``）。

        返回:
        - CoachRubricCandidateCRUD: 候选 CRUD。
        """
        return CoachRubricCandidateCRUD(self.auth, self.db)

    # ============================================================
    # 记录反馈
    # ============================================================

    async def record(
        self,
        target_type: int,
        target_id: int,
        decision: int,
        reason: str | None = None,
        rubric_dim: str | None = None,
    ) -> FeedbackOutSchema:
        """记录一条反馈，并把「不采纳」归因到方法论维度。

        「不采纳」的反馈会累计到**方法论修订候选**上（同维度累加到同一条），
        但**只生成候选，绝不自动修改 rubric**（G9）。

        参数:
        - target_type (int): 目标类型（1 诊断漏洞 / 2 沟通记录）。
        - target_id (int): 目标记录 ID。
        - decision (int): 决策（1 采纳 / 2 不采纳 / 3 改写）。
        - reason (str | None): 反馈理由（不采纳理由会作为候选的证据）。
        - rubric_dim (str | None): 归因的方法论维度 key；留空则取目标记录自身的维度。

        返回:
        - FeedbackOutSchema: 反馈记录。

        异常:
        - CustomException: 目标类型暂不支持、目标不存在或当前用户不可见、
          归因维度与目标记录不一致时抛出（4xx，客户端可修正）。
        """
        if target_type != FEEDBACK_TARGET_DIAGNOSIS:
            raise CustomException(msg=f"暂不支持的反馈目标类型：{target_type}（本版本仅支持对诊断漏洞提交反馈）")

        # 目标必须存在且当前用户可见 —— 否则可以用别人的 target_id 写反馈、
        # 污染对方的候选计数（裁决 K-4）
        finding = await (await self.scoped_finding_crud()).get(id=target_id)
        if not finding:
            raise CustomException(msg="反馈目标不存在或无权操作")

        # 归因维度以**目标记录**为准：调用方传了不一致的维度 → 拒绝（防止误归因）
        if rubric_dim and rubric_dim != finding.dimension_key:
            raise CustomException(msg="反馈维度与目标记录的方法论维度不一致")
        dimension_key = finding.dimension_key

        obj = await CoachFeedbackCRUD(self.auth, self.db).create(
            data=FeedbackCreateSchema(
                case_id=finding.case_id,
                target_type=target_type,
                target_id=target_id,
                decision=decision,
                reason=reason,
                rubric_dim=dimension_key,
            )
        )

        if decision == DECISION_REJECTED:
            await self._upsert_candidate(
                scene=DIAGNOSIS_SCENE,
                dimension_key=dimension_key,
                reason=reason,
                source_ref=finding.source_ref,
            )

        return FeedbackOutSchema.model_validate(obj)

    async def _upsert_candidate(self, scene: str, dimension_key: str, reason: str | None, source_ref: str | None) -> None:
        """把一次「不采纳」累加到同一条**待审**候选上。

        **计数递增必须原子**：底座 ``CRUDBase.get()`` 是
        ``select(...).where(...).scalars().first()`` —— **没有行锁**，
        两个并发反馈都会读到同一个旧值再写回 → **丢一次计数**，
        而证据计数正是这条候选的全部价值。
        这里用 ``SELECT ... FOR UPDATE`` 把同一维度的并发反馈串行化
        （PG 生效，SQLite 自动忽略该子句）。

        残余风险：「行还不存在时并发创建」锁不住不存在的行 —— 与 Task 3
        「同一场景首次发布并发」同类，已在任务报告的未完成项里登记。

        参数:
        - scene (str): 场景。
        - dimension_key (str): 方法论维度 key。
        - reason (str | None): 反馈理由（作为候选的建议文案）。
        - source_ref (str | None): 方法论出处。
        """
        rows = (
            await self.db.execute(
                select(CoachRubricCandidateModel)
                .where(
                    CoachRubricCandidateModel.scene == scene,
                    CoachRubricCandidateModel.dimension_key == dimension_key,
                    CoachRubricCandidateModel.status == CANDIDATE_STATUS_PENDING,
                    CoachRubricCandidateModel.is_deleted.is_(False),
                )
                .with_for_update()
            )
        ).scalars().all()

        if rows:
            candidate = rows[0]
            candidate.evidence_count = (candidate.evidence_count or 0) + 1
            if reason:
                candidate.suggestion = reason
            if source_ref:
                candidate.source_ref = source_ref
            candidate.updated_id = self.auth.user.id if self.auth.user else None
            await self.db.flush()
            return

        await CoachRubricCandidateCRUD(self.auth, self.db).create(
            data=RubricCandidateCreateSchema(
                scene=scene,
                dimension_key=dimension_key,
                source_ref=source_ref or "",
                suggestion=reason or "",
                evidence_count=1,
            )
        )

    # ============================================================
    # 候选清单
    # ============================================================

    async def rubric_candidates(self, scene: str) -> list[RubricCandidateOutSchema]:
        """列出方法论修订候选（**只提候选，等人审**）。

        参数:
        - scene (str): 场景（resume / call）。

        返回:
        - list[RubricCandidateOutSchema]: 候选清单（按 id 倒序，最新的在前）。
        """
        ensure_supported_scene(scene)
        rows = await self.candidate_crud().get_list(
            search={"scene": scene},
            order_by=[{"id": "desc"}],
        )
        return [RubricCandidateOutSchema.model_validate(row) for row in rows]
