"""诊断反馈与「方法论修订候选」的业务层 —— 对外唯一入口。

闭环的最后一环：**猎头逐条审核 → 反馈归因到方法论维度 → 生成方法论修订候选**。

**G9 硬边界**：本层**从不写方法论版本表** ——
「AI 改了自己的评判依据」会让方法论资产不可信。本层只做两件事：
① **提候选**（``status`` 恒为 0 待审）；
② **审批候选**（管理员专属）：采纳时在当前方法论快照上产出**草案 YAML**
（落 ``coach_rubric_candidate.draft_yaml``），**草案不是发布** ——
方法论的生效版本只走管理员显式调 ``RubricService.publish``。

**数据权限（G8）**：反馈是**案件的下游数据**，可见性经案件维度推导
（``coach_feedback.case_id ∈ 可见案件``）；候选是**全局方法论资产**，不套 data_scope
（理由见 ``feedback/crud.py``）。

**候选表不得承载用户自由文本（裁决 P）**：``coach_rubric_candidate.suggestion``
只装**系统派生**的说明（维度标识 + 维度名 + 被否次数），**零用户输入** ——
候选不套 data_scope，猎头自己写的审核备注放进去就等于跨用户泄露。
猎头的原话只留在 ``coach_feedback.reason``（案件维度、受 scope），
并由 ``GET /coach/feedback/list`` 让猎头看回自己写下的理由。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger

from ..case.service import CaseService
from ..diagnosis.crud import CoachDiagnosisFindingCRUD, CoachDiagnosisReportCRUD
from ..diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from ..diagnosis.schema import DIAGNOSIS_SCENE
from ..diagnosis.scope import build_case_scoped_condition
from ..rubric.loader import ensure_supported_scene
from ..rubric.schema import RubricCriterion, RubricSnapshot
from ..rubric.service import RubricService, serialize_rubric_yaml
from .crud import CoachFeedbackCRUD, CoachRubricCandidateCRUD
from .model import CoachFeedbackModel, CoachRubricCandidateModel
from .schema import (
    APPROVAL_ACTION_ACCEPT,
    APPROVAL_ACTION_REJECT,
    CANDIDATE_FILTER_ADOPTED,
    CANDIDATE_FILTER_OPEN,
    CANDIDATE_FILTER_PENDING,
    CANDIDATE_FILTER_REJECTED,
    CANDIDATE_STATUS_ADOPTED,
    CANDIDATE_STATUS_PENDING,
    CANDIDATE_STATUS_REJECTED,
    DECISION_REJECTED,
    FEEDBACK_TARGET_DIAGNOSIS,
    ApprovalResult,
    CandidateEvidenceOutSchema,
    FeedbackCreateSchema,
    FeedbackOutSchema,
    RubricCandidateCreateSchema,
    RubricCandidateOutSchema,
)

# 反馈列表的单次返回上限（骨架阶段不做分页，但必须有上限保护，避免无界拉取）
FEEDBACK_LIST_MAX_ROWS: int = 200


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

        **猎头的原话（``reason``）只留在 ``coach_feedback``**（案件维度、受 scope），
        **绝不**写进全局可见的候选表（裁决 P）：候选的 ``suggestion`` 是**系统派生**文案。

        参数:
        - target_type (int): 目标类型（1 诊断漏洞 / 2 沟通记录）。
        - target_id (int): 目标记录 ID。
        - decision (int): 决策（1 采纳 / 2 不采纳 / 3 改写）。
        - reason (str | None): 反馈理由（不采纳理由；只留在反馈表，不进候选表）。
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
            # 候选归到**该漏洞所属报告的场景**下：call 场景的漏洞「不采纳」，
            # 提的是「call 方法论这一版该改」—— 落到 resume 场景去就成了
            # 「拿简历方法论去改沟通方法论」（两个场景的维度 key 各不相干，串了就是错归因）
            scene = await self._scene_for_finding(finding)
            await self._upsert_candidate(
                scene=scene,
                dimension_key=dimension_key,
                dimension_name=await self._dimension_name(dimension_key, scene=scene),
                source_ref=finding.source_ref,
            )

        return FeedbackOutSchema.model_validate(obj)

    async def _scene_for_finding(self, finding: CoachDiagnosisFindingModel) -> str:
        """取该漏洞所属报告的诊断场景（resume / call）。

        **取不到就回落到 resume** —— 报告行不该丢（漏洞已可见 → 它的报告也该可见），
        真取不到时回落是**安全的一侧**：候选错归到 resume 场景，只是等人审时看得见，
        而不是反馈直接丢失。

        参数:
        - finding (CoachDiagnosisFindingModel): 漏洞记录行。

        返回:
        - str: 诊断场景（resume / call）。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisReportModel, self.auth, self.db)
        report = await CoachDiagnosisReportCRUD(self.auth, self.db, scope_condition=condition).get(
            id=finding.report_id
        )
        if report is None:
            return DIAGNOSIS_SCENE
        return report.scene

    async def _dimension_name(self, dimension_key: str, scene: str = DIAGNOSIS_SCENE) -> str:
        """取方法论里的维度名（候选文案用）。

        **按场景取**：维度名要跟候选所在的场景**同源** —— call 场景的维度
        （coverage / concern_discovery / intent_signal）在 resume 方法论里根本不存在。

        取不到时**退回** ``dimension_key`` 本身：维度名只影响候选文案的**可读性**，
        拿不到它绝不能连累反馈写入（反馈不丢失优先于文案好看）。
        """
        try:
            snapshot = await RubricService(self.auth, self.db).current(scene=scene)
        except CustomException as exc:
            logger.warning(f"取方法论维度名失败（{dimension_key}），候选文案退回用维度 key：{exc.msg}")
            return dimension_key
        for dimension in snapshot.dimensions:
            if dimension.key == dimension_key:
                return dimension.name
        return dimension_key

    async def _count_rejected_targets(self, dimension_key: str) -> int:
        """统计该维度被否过的**不同漏洞**数（按 ``target_id`` 去重）。

        **计数是全局的**：候选描述的是「方法论本身被否了几次」→ 计数**故意不受案件 scope 约束**，
        与裁决 K-3 同源（候选是全局方法论资产）。**不要**按「其它查询都要套 scope」的习惯加过滤。

        语义（裁决 Q）：「该维度被否过的**不同漏洞**数」——
        同一条漏洞的多次不采纳（含 PATCH 与 POST 双通道）**只计 1**。
        重算而非「读旧值 +1」→ 并发下天然幂等，不会丢也不会多。

        参数:
        - dimension_key (str): 方法论维度 key。

        返回:
        - int: 证据计数。
        """
        count = (
            await self.db.execute(
                select(func.count(distinct(CoachFeedbackModel.target_id))).where(
                    CoachFeedbackModel.target_type == FEEDBACK_TARGET_DIAGNOSIS,
                    CoachFeedbackModel.decision == DECISION_REJECTED,
                    CoachFeedbackModel.rubric_dim == dimension_key,
                    CoachFeedbackModel.is_deleted.is_(False),
                )
            )
        ).scalar_one()
        return int(count or 0)

    @staticmethod
    def _build_candidate_suggestion(dimension_key: str, dimension_name: str, evidence_count: int) -> str:
        """生成候选的**系统派生**文案（**零用户输入**）。

        只允许包含三类信息：方法论维度标识（``dimension_key``）、维度名、被否次数。
        **不得**出现任何用户输入的任何字符片段（不裁剪、不截断、不脱敏原话）——
        候选表不套 data_scope，用户原话放进来就是跨用户泄露（裁决 P）。

        参数:
        - dimension_key (str): 方法论维度 key。
        - dimension_name (str): 方法论里的维度名（取不到时与 key 相同）。
        - evidence_count (int): 该维度被否过的不同漏洞数。

        返回:
        - str: 候选文案（恒非空，且随计数变化）。
        """
        if dimension_name and dimension_name != dimension_key:
            label = f"「{dimension_name}」（{dimension_key}）"
        else:
            label = f"「{dimension_key}」"
        return f"方法论维度{label}的判断被否 {evidence_count} 次，需复核该维度的判定标准"

    async def _upsert_candidate(self, scene: str, dimension_key: str, dimension_name: str, source_ref: str | None) -> None:
        """把一次「不采纳」归因到同一条**待审**候选上。

        **计数是重算的，不是累加的**（裁决 Q）：``evidence_count`` =
        「该维度被否过的**不同漏洞**数」（按 ``target_id`` 去重）→
        同一条漏洞的多次不采纳、或 PATCH + POST 双通道的同一业务动作，**只计 1**。
        重算同时让并发下的计数**天然幂等**（不再依赖行锁保护读-改-写）。

        **仍然保留** ``SELECT ... FOR UPDATE``：它保护的是「找到哪一条待审候选行」
        与「行存在时的并发更新落点」，**不是**用来保护计数的。
        并发下若没有这把锁，后到的事务可能读到**前一个事务尚未提交**的旧快照 → 丢一次计数；
        有了它，后到的事务会等前一个提交完（READ COMMITTED 下再看到新行）→ 计数不丢。

        ``order_by(CoachRubricCandidateModel.id)``：同维度存在多条待审候选时（H-3 残余风险），
        落点必须**确定**（审查 M-4）。

        残余风险：「行还不存在时并发创建」锁不住不存在的行 —— 与 Task 3
        「同一场景首次发布并发」同类，已在任务报告的未完成项里登记。

        参数:
        - scene (str): 场景。
        - dimension_key (str): 方法论维度 key。
        - dimension_name (str): 方法论里的维度名（候选文案用）。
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
                .order_by(CoachRubricCandidateModel.id)
                .with_for_update()
            )
        ).scalars().all()

        # 先 flush：让**本次刚插入**的反馈行对本次统计可见（否则计数会少 1）
        await self.db.flush()
        count = await self._count_rejected_targets(dimension_key)
        suggestion = self._build_candidate_suggestion(dimension_key, dimension_name, count)

        if rows:
            candidate = rows[0]
            candidate.evidence_count = count
            candidate.suggestion = suggestion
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
                suggestion=suggestion,
                evidence_count=count,
            )
        )

    # ============================================================
    # 候选清单
    # ============================================================

    async def rubric_candidates(
        self,
        scene: str,
        status_filter: str = CANDIDATE_FILTER_OPEN,
    ) -> list[RubricCandidateOutSchema]:
        """列出方法论修订候选（**只提候选，等人审**）。

        **默认不含已驳回**（A1）：已驳回的候选不再占清单 —— 否则同一维度被否得越多，
        待审的候选就被处理过的旧行淹没，**清单永远不消解**。

        但「不占清单」**不是「查不到」**：``status_filter`` 可显式切换
        （``pending`` / ``adopted`` / ``rejected`` / ``all``）→ 已驳回的候选查得到，
        只是不占默认清单。**已采纳默认仍可见** —— 它是方法论治理的凭据，要可追溯。

        参数:
        - scene (str): 场景（resume / call）。
        - status_filter (str): 状态过滤（默认 ``open`` = 待审 + 已采纳）。

        返回:
        - list[RubricCandidateOutSchema]: 候选清单（按 id 倒序，最新的在前）。
        """
        ensure_supported_scene(scene)
        search: dict[str, Any] = {"scene": scene}
        if status_filter == CANDIDATE_FILTER_PENDING:
            search["status"] = CANDIDATE_STATUS_PENDING
        elif status_filter == CANDIDATE_FILTER_ADOPTED:
            search["status"] = CANDIDATE_STATUS_ADOPTED
        elif status_filter == CANDIDATE_FILTER_REJECTED:
            search["status"] = CANDIDATE_STATUS_REJECTED
        elif status_filter == CANDIDATE_FILTER_OPEN:
            search["status"] = ("in", [CANDIDATE_STATUS_PENDING, CANDIDATE_STATUS_ADOPTED])
        # all → 不加状态条件（三种状态全列）
        rows = await self.candidate_crud().get_list(
            search=search,
            order_by=[{"id": "desc"}],
        )
        # 候选挂的是**当前生效**方法论的维度（它是「对现行标准的修订提议」）
        # → 取当前生效版的维度名；解析不到就回落成 key。
        names = await RubricService(self.auth, self.db).dimension_names(scene=scene)
        return [
            RubricCandidateOutSchema.model_validate(row).model_copy(
                update={"dimension_name": names.get(row.dimension_key, row.dimension_key)}
            )
            for row in rows
        ]

    # ============================================================
    # 候选审批（管理员专属，G9）
    # ============================================================

    async def approve_candidate(self, candidate_id: int, action: str, note: str | None = None) -> ApprovalResult:
        """审批一条方法论修订候选（**管理员专属**）。

        两种动作：
        - ``accept``（采纳）：在**当前生效**的方法论快照上产出一份**草案 YAML**，
          落 ``coach_rubric_candidate.draft_yaml``，候选状态置 1（已采纳）；
        - ``reject``（驳回）：**必须**填理由，理由逐字落
          ``coach_rubric_candidate.reject_note``（治理记录），
          候选状态置 2（已驳回），**不产出草案**。

        **审批不是发布（G9）**：本方法**不写方法论版本表**、不动生效版本 ——
        草案只是「人写方法论」的一个起点，管理员定稿后仍需显式
        ``POST /coach/rubric/publish`` 才会生效。

        **管理员判据一律复用** ``RubricService.ensure_admin()``
        （``is_superuser`` 或**启用中**的 ADMIN/SUPER_ADMIN 角色）——
        不在 feedback 侧另写一份角色判据：前后端口径漂移是本项目最贵的 bug。

        参数:
        - candidate_id (int): 候选 ID。
        - action (str): 审批动作（``accept`` / ``reject``）。
        - note (str | None): 审批备注；``reject`` 时**必填**，且**逐字落库**
          （``reject_note`` 列 —— 理由是治理记录，不落库就只剩形式）。
          ``accept`` 时可选且**不落库**：那是「草案」的路子，与「驳回理由」无关。

        返回:
        - ApprovalResult: 草案文本 + 下一个版本号 + 候选状态。

        异常:
        - CustomException: 非管理员（403）、动作不合法、候选不存在、候选已处理、
          驳回未填理由、候选维度已不在当前方法论里、或该场景尚无生效方法论版本（4xx）。
        """
        rubric_service = RubricService(self.auth, self.db)
        # 管理员判据**复用**发布闸门（不另写一份角色判据）
        await rubric_service.ensure_admin()

        if action not in (APPROVAL_ACTION_ACCEPT, APPROVAL_ACTION_REJECT):
            raise CustomException(msg=f"不支持的审批动作：{action}（支持 accept / reject）")

        candidate = await self.candidate_crud().get(id=candidate_id)
        if not candidate:
            raise CustomException(msg="候选不存在或已被删除")
        if candidate.status != CANDIDATE_STATUS_PENDING:
            raise CustomException(msg=f"候选已处理（当前状态 {candidate.status}），不能重复审批")

        if action == APPROVAL_ACTION_REJECT:
            if not (note or "").strip():
                raise CustomException(msg="驳回候选必须填写理由")
            # 理由必须**落库**：填了就没了 =「驳回必须填理由」只剩形式，
            # 方法论团队也学不到「这条建议为什么被否」（逐字存，不做裁剪）
            candidate.reject_note = note
            candidate.status = CANDIDATE_STATUS_REJECTED
            candidate.updated_id = self.auth.user.id if self.auth.user else None
            await self.db.flush()
            return ApprovalResult(
                draft_yaml="",
                next_version=await rubric_service.next_version(candidate.scene),
                candidate_status=CANDIDATE_STATUS_REJECTED,
            )

        # 采纳：草案基于**当前生效**的方法论快照 —— 没有生效版本就没有可修订的底稿
        snapshot = await rubric_service.current(scene=candidate.scene)
        next_version = await rubric_service.next_version(candidate.scene)
        draft_yaml = self._build_candidate_draft(snapshot=snapshot, candidate=candidate, next_version=next_version)

        # 草案必须**落库**：只在内存里生成会让「审批结果」与「事后取草案」漂移
        candidate.draft_yaml = draft_yaml
        candidate.status = CANDIDATE_STATUS_ADOPTED
        candidate.updated_id = self.auth.user.id if self.auth.user else None
        await self.db.flush()

        return ApprovalResult(
            draft_yaml=draft_yaml,
            next_version=next_version,
            candidate_status=CANDIDATE_STATUS_ADOPTED,
        )

    @staticmethod
    def _build_candidate_draft(
        snapshot: RubricSnapshot,
        candidate: CoachRubricCandidateModel,
        next_version: int,
    ) -> str:
        """在当前方法论快照上生成候选的**修订草案**（YAML 文本）。

        草案 = 当前生效方法论 + 被修订维度的一条「修订候选」标记（档位 ``level=0``）。
        用 ``level=0``（低于最低档）而不是新增一个高档位：
        ① 语义上是「**待定档**」，不是「比最高档还好」；
        ② 不改变该维度的最高档描述（技能包的一句话摘要取最高档）——
        草案不该顺带改掉方法论的其它语义。

        标记文案只引用**系统派生**的候选信息（候选 id + 候选文案 + 证据计数），
        **不含任何用户输入**（候选表本身就不承载用户自由文本，裁决 P）。

        草案文本头部带注释说明「来自哪条候选、尚未发布」——
        人读的第一眼就该知道它是草案而不是生效资产。

        参数:
        - snapshot (RubricSnapshot): 当前生效的方法论快照。
        - candidate (CoachRubricCandidateModel): 待审批的候选。
        - next_version (int): 草案对应的版本号。

        返回:
        - str: 草案 YAML 文本（可被 ``parse_rubric_yaml`` 重新解析）。

        异常:
        - CustomException: 候选的维度已不在当前方法论里（4xx）——
          凭空造一份草案等于凭空改方法论。
        """
        target = next((dim for dim in snapshot.dimensions if dim.key == candidate.dimension_key), None)
        if target is None:
            raise CustomException(msg=f"候选维度在当前方法论中不存在：{candidate.dimension_key}（场景 {candidate.scene}）")

        marker = RubricCriterion(
            level=0,
            desc=f"【修订候选 #{candidate.id}·待复核】{candidate.suggestion}",
            evidence_hint=None,
        )
        dimensions = [
            dim.model_copy(update={"criteria": [*dim.criteria, marker]}) if dim.key == candidate.dimension_key else dim
            for dim in snapshot.dimensions
        ]
        draft_snapshot = snapshot.model_copy(update={"version": next_version, "dimensions": dimensions})
        header = (
            f"# 方法论修订草案 —— 来自候选 #{candidate.id}"
            f"（场景 {candidate.scene}，维度 {candidate.dimension_key}，证据计数 {candidate.evidence_count}）\n"
            f"# 方法论出处：{candidate.source_ref or '（无）'}\n"
            f"# ⚠️ 本文件是**草案**：生效版本不变；管理员定稿后写入 "
            f"rubric/{candidate.scene}/v{next_version}.yaml 并显式发布。\n"
        )
        return serialize_rubric_yaml(draft_snapshot, header=header)

    async def candidate_evidence(
        self,
        candidate_id: int,
        case_id: int | None = None,
    ) -> list[CandidateEvidenceOutSchema]:
        """读出产生这条候选的**猎头原话**（管理员只读，A2）。

        **这是裁决 P 的另一半**：候选表不套 data_scope → 候选表里**绝不**载用户自由文本；
        但原话只留在 ``coach_feedback.reason``（案件维度）→ 管理员判断
        「这条候选该不该进方法论」时缺证据。故另开一个**按需、只读**的口子：
        端点级挂管理员权限串，服务层再过 ``ensure_admin()``（与审批同一把闸门，
        **不另抄一份角色判据**）。

        **口径与 ``evidence_count`` 完全一致**（否则管理员看到的条数会和候选上的
        计数对不上）：只认「不采纳」（``decision=2``）、只认该候选自己的维度、
        按 ``target_id`` 去重（裁决 Q：同一漏洞的多次不采纳只算一份证据）。

        参数:
        - candidate_id (int): 候选 ID。
        - case_id (int | None): 只看某个案件的证据（可空）。

        返回:
        - list[CandidateEvidenceOutSchema]: 证据列表（按反馈 id 倒序）。

        异常:
        - CustomException: 非管理员（403）、候选不存在（404）。
        """
        await RubricService(self.auth, self.db).ensure_admin()

        candidate = await self.candidate_crud().get(id=candidate_id)
        if not candidate:
            # 与 approve_candidate / candidate_draft **同一个错** → 同一个默认 code（400）
            raise CustomException(msg="候选不存在或已被删除")

        search: dict[str, Any] = {
            "rubric_dim": candidate.dimension_key,
            "decision": DECISION_REJECTED,
            "target_type": FEEDBACK_TARGET_DIAGNOSIS,
        }
        if case_id is not None:
            search["case_id"] = case_id
        # 走**案件维度 scope** 的反馈 CRUD（超管不受限；其他角色只能看自己可见案件）
        page = await (await self.scoped_feedback_crud()).page(
            offset=0,
            limit=FEEDBACK_LIST_MAX_ROWS,
            order_by=[{"id": "desc"}],
            search=search,
            out_schema=FeedbackOutSchema,
        )
        # 按 target_id 去重（裁决 Q）：同一漏洞的多次不采纳只算一份证据 → 与 evidence_count 对得上
        seen: set[int] = set()
        rows: list[FeedbackOutSchema] = []
        for item in page.items:
            if item.target_id in seen:
                continue
            seen.add(item.target_id)
            rows.append(item)
        return [
            CandidateEvidenceOutSchema(
                id=item.id,
                case_id=item.case_id,
                target_id=item.target_id,
                reason=item.reason,
                created_time=item.created_time,
            )
            for item in rows
        ]

    async def candidate_draft(self, candidate_id: int) -> dict[str, Any]:
        """读取候选**审批当时**产出的草案（逐字返回落库的那一份）。

        **逐字一致**：返回的就是 ``approve_candidate`` 写进 ``draft_yaml`` 的那段文本，
        不重新序列化 —— 重新序列化会让「审批时看到的」与「事后读到的」出现细微差异。

        草案是**未发布**的方法论资产（可能含尚未定稿的判定标准），
        故与审批同一把闸门（``ensure_admin``），只对管理员可见。

        参数:
        - candidate_id (int): 候选 ID。

        返回:
        - dict[str, Any]: 草案信息（含 ``draft_yaml`` 原文）。

        异常:
        - CustomException: 非管理员（403）、候选不存在（4xx）、
          或候选尚未审批通过（没有草案，4xx）。
        """
        await RubricService(self.auth, self.db).ensure_admin()

        candidate = await self.candidate_crud().get(id=candidate_id)
        if not candidate:
            raise CustomException(msg="候选不存在或已被删除")
        if not candidate.draft_yaml:
            raise CustomException(msg=f"候选 {candidate_id} 尚未审批通过（或已被驳回），没有可读取的草案")
        return {
            "candidate_id": int(candidate.id),
            "scene": candidate.scene,
            "dimension_key": candidate.dimension_key,
            "candidate_status": int(candidate.status),
            "draft_yaml": candidate.draft_yaml,
        }

    # ============================================================
    # 案件维度的反馈列表
    # ============================================================

    async def list_feedbacks(self, case_id: int | None = None) -> list[FeedbackOutSchema]:
        """列出**当前用户可见案件**下的审核反馈（含猎头原话 ``reason``）。

        这是候选表**不承载用户自由文本**（裁决 P）之后的**另一半**：
        猎头原话只留在 ``coach_feedback.reason``（案件维度、受 scope），
        必须有一个**受 scope 约束**的读出口，否则原话虽然不再跨用户泄露，
        却也被彻底埋掉（反馈不丢失的另一半）。

        参数:
        - case_id (int | None): 案件 ID；None 表示返回全部可见案件下的反馈。

        返回:
        - list[FeedbackOutSchema]: 反馈列表（按 id 倒序，最多 ``FEEDBACK_LIST_MAX_ROWS`` 条）。

        异常:
        - CustomException: 给了 ``case_id`` 但该案件不存在或不在可见范围内（4xx）。
        """
        if case_id is not None:
            await self._ensure_case_visible(case_id)
        search = {"case_id": case_id} if case_id is not None else None
        # 用 page(offset=0, limit=上限) 取**有界**的一批（骨架阶段不做分页，但必须有上限保护）
        page = await (await self.scoped_feedback_crud()).page(
            offset=0,
            limit=FEEDBACK_LIST_MAX_ROWS,
            order_by=[{"id": "desc"}],
            search=search,
            out_schema=FeedbackOutSchema,
        )
        return list(page.items)

    async def _ensure_case_visible(self, case_id: int) -> None:
        """校验案件存在且在当前用户可见范围内。

        参数:
        - case_id (int): 案件 ID。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        case_row = await (await CaseService(self.auth, self.db).scoped_crud()).get(id=case_id)
        if not case_row:
            raise CustomException(msg="案件不存在或无权查看")
