"""采纳率（效果度量）的业务层 —— 对外唯一入口。

**只读聚合**：不写库、不新增表、不改任何方法论版本。

口径（三条硬规矩 + 两条落点）：

1. **一条漏洞一条结论（裁决 Q）**
   同一 ``target_id`` 的多条反馈**只计一份**；结论取**最新一条**
   （``created_time`` 大者；相同则取 ``id`` 大者）。
   否则「同一漏洞既采纳又不采纳」时统计结果取决于行序，不可复现。
   落成 SQL：``row_number() over (partition by target_id order by created_time desc, id desc) = 1``
   —— 「去重」与「取最新结论」是**同一个窗口**，不写成两个 join。

2. **版本归因走三段关联**
   ``coach_feedback`` **没有** ``rubric_version`` 列 →
   ``coach_feedback.target_id`` → ``coach_diagnosis_finding.id``
   → ``coach_diagnosis_report.id`` → ``coach_diagnosis_report.rubric_version``（int, NOT NULL）。
   沟通类反馈（``target_type=2``）没有方法论版本，**不进** ``by_version``。

3. **场景归因靠报告自带的 ``scene`` 列 + 版本行有效性（``EXISTS``，不 JOIN）**
   ``coach_diagnosis_report`` **自带** ``scene`` 列（提交 ``4325d0a`` 起；此前没有，
   场景只能靠「版本表里有没有这个号」去**猜** → 两个场景版本号重号时
   （resume v1 与 call v1 **都存在**，这是常态）**互相被算进去** → 采纳率串味（A11，已关）。
   同一场景内版本号唯一、**跨场景可重号** —— 若直接
   ``JOIN coach_rubric_version ON version = report.rubric_version``（不带场景条件），
   一个报告会 join 出两行：``count(distinct)`` 靠 distinct 救得回来，
   但 ``sum(case when decision=…)`` **求和翻倍** → 采纳率静默算错。
   故用 ``EXISTS``（不产生行膨胀）：
   ``report.scene = :scene AND EXISTS (SELECT 1 FROM coach_rubric_version v
   WHERE v.version = report.rubric_version AND v.scene = :scene AND v.is_deleted = false)``。
   ``scene=None`` 表示**不限场景** → 不需要场景归因，也就不查这张表
   （查了会把「版本号在库里查无此行」的历史报告静默丢掉 —— 那不是「不限」，是「漏」）。

4. **可见性**：直接用 ``diagnosis/scope.py::build_case_scoped_condition``，
   AND 进聚合查询的 WHERE；返回 ``None`` 表示不受限（超管 / data_scope=全部），此时不加过滤。
   **不另写一份可见案件口径，也不把可见案件 id 物化成 Python 集合。**

5. **被排除的行必须写明**：``excluded_null_case_rows`` + ``excluded_acceptance_rows`` + ``notes``。
   ``case_id`` 可空（沟通类反馈无案件）→ 这类行自然不匹配「可见案件」，
   **不静默丢掉**，把行数与口径写进返回值。

6. **口径默认只算业务数据**（``scope="business"``）：验收脚本造的案件
   （``coach_case.data_origin="acceptance"``）下的反馈**一律不算**，
   过滤条件用 ``EXISTS``（与第 3 条同一理由：不 JOIN，避免求和翻倍）。
   **为什么**：验收脚本按设计「逐条不采纳」（金路径第 ⑥ 步），
   混进来会把分母撑大、把分子写脏 —— 实测 229 行反馈里 225 行来自验收脚本，
   真实业务样本只剩 4 行，而接口当时仍返回 ``sample_sufficient=true``。
   **样本「充足」不等于样本有效。**
   ``scope="all"`` 保留给验收自检，但返回的 ``notes`` 会写明「不可作为业务指标引用」。

**样本量口径**：``sample_size`` = 本次聚合**实际计入**的去重漏洞总数
（各 ``by_version`` 分组的 ``total`` 之和），不含被排除的行、不含归不到版本的行。
样本 < ``SAMPLE_SUFFICIENT_MIN`` → ``sample_sufficient=False``（避免小样本误导）。
"""

from __future__ import annotations

from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..case.model import CoachCaseModel
from ..case.origin import DATA_ORIGIN_ACCEPTANCE, DATA_ORIGIN_BUSINESS
from ..diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from ..diagnosis.scope import build_case_scoped_condition
from ..feedback.model import CoachFeedbackModel
from ..feedback.schema import (
    DECISION_ADOPTED,
    DECISION_REJECTED,
    DECISION_REWRITTEN,
    FEEDBACK_TARGET_DIAGNOSIS,
)
from ..rubric.loader import ensure_supported_scene
from ..rubric.model import CoachRubricVersionModel
from .schema import AdoptionMetrics, DimensionRejectionMetrics, VersionAdoptionMetrics

# 样本量门槛：小于它就不许下结论（拿 3 条数据说「采纳率 67%」是误导）
SAMPLE_SUFFICIENT_MIN: int = 20

# 比率保留的小数位（比率口径本身是 adopted/total；这里只做展示层四舍五入）
RATE_PRECISION: int = 4

# 聚合口径：只统计业务数据（默认）还是把验收数据也算进来
SCOPE_BUSINESS: str = "business"
"""只统计 ``data_origin='business'`` 的案件下的反馈（**默认**，业务指标口径）。"""

SCOPE_ALL: str = "all"
"""业务 + 验收全算（用于验收脚本自检，不用于对外报数）。"""

SCOPES: frozenset[str] = frozenset({SCOPE_BUSINESS, SCOPE_ALL})
"""全部合法聚合口径。"""


class MetricsService:
    """效果度量服务层（只读聚合）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        """
        self.auth = auth
        self.db = db

    # ============================================================
    # 对外入口
    # ============================================================

    async def adoption(
        self,
        scene: str | None = None,
        since_version: int | None = None,
        scope: str = SCOPE_BUSINESS,
    ) -> AdoptionMetrics:
        """聚合采纳率指标（按方法论版本归因）。

        **口径默认只算业务数据**（``scope="business"``）：验收脚本造的案件
        （``data_origin="acceptance"``）下的反馈**一律不算**。
        理由见 ``case/origin.py`` —— 验收脚本按设计「逐条不采纳」，
        混进来会把分母撑大、把分子写脏（实测 229 行里 225 行来自验收脚本，
        而接口当时还返回 ``sample_sufficient=true``）。

        参数:
        - scene (str | None): 方法论场景（``resume`` / ``call``）；``None`` = 不限场景。
        - since_version (int | None): 只统计 ``rubric_version >=`` 该值的行；``None`` = 不筛。
        - scope (str): 聚合口径 —— ``business``（默认，只算业务数据）/ ``all``（业务+验收）。

        返回:
        - AdoptionMetrics: 采纳率指标（含样本量、样本是否足够、被排除的行数与口径说明）。

        异常:
        - CustomException: 场景取值不在支持列表、或 ``scope`` 非法时抛出（4xx）。
        """
        if scene is not None:
            ensure_supported_scene(scene)
        if scope not in SCOPES:
            raise CustomException(msg=f"scope 只能是 {'/'.join(sorted(SCOPES))}")

        # 可见性条件（案件维度）：None 表示不受限（超管 / data_scope=全部）
        scope_cond = await build_case_scoped_condition(CoachFeedbackModel, self.auth, self.db)

        if scope == SCOPE_BUSINESS:
            origin: str | None = DATA_ORIGIN_BUSINESS
        else:
            origin = None

        by_version = await self._by_version(scope_cond, scene=scene, since_version=since_version, origin=origin)
        by_dimension = await self._by_dimension(scope_cond, origin=origin)
        excluded_null_case_rows = await self._excluded_null_case_rows()
        excluded_acceptance_rows = 0
        if scope == SCOPE_BUSINESS:
            # 被剔除的验收数据量：用**同一套**聚合口径反向跑一次，
            # 不另写一份 COUNT SQL —— 免得两处口径漂移（这项目最贵的 bug 类别）。
            acceptance = await self._by_version(scope_cond, scene=scene, since_version=since_version, origin=DATA_ORIGIN_ACCEPTANCE)
            excluded_acceptance_rows = sum(item.total for item in acceptance)

        sample_size = sum(item.total for item in by_version)
        return AdoptionMetrics(
            by_version=by_version,
            by_dimension=by_dimension,
            sample_size=sample_size,
            sample_sufficient=sample_size >= SAMPLE_SUFFICIENT_MIN,
            scope=scope,
            excluded_null_case_rows=excluded_null_case_rows,
            excluded_acceptance_rows=excluded_acceptance_rows,
            notes=self._notes(
                excluded_null_case_rows=excluded_null_case_rows,
                excluded_acceptance_rows=excluded_acceptance_rows,
                sample_size=sample_size,
                scope=scope,
            ),
        )

    # ============================================================
    # 内部：去重窗口
    # ============================================================

    @staticmethod
    def _ranked_feedback() -> ColumnElement:
        """构造「按 target_id 排名」的反馈集合（窗口函数）。

        「去重」与「取最新结论」是**同一个窗口**：``row_number()`` 按
        ``target_id`` 分区、按 ``created_time desc, id desc`` 排序，外层取 ``rn = 1``。
        软删除的行不进窗口（它不再是一次结论）。

        返回:
        - ColumnElement: 带 ``rn`` 列的 CTE（可当作表用）。
        """
        return (
            select(
                CoachFeedbackModel.id.label("id"),
                CoachFeedbackModel.case_id.label("case_id"),
                CoachFeedbackModel.target_id.label("target_id"),
                CoachFeedbackModel.target_type.label("target_type"),
                CoachFeedbackModel.decision.label("decision"),
                CoachFeedbackModel.rubric_dim.label("rubric_dim"),
                func.row_number()
                .over(
                    partition_by=CoachFeedbackModel.target_id,
                    order_by=(CoachFeedbackModel.created_time.desc(), CoachFeedbackModel.id.desc()),
                )
                .label("rn"),
            )
            .where(CoachFeedbackModel.is_deleted.is_(False))
            .cte("coach_feedback_ranked")
        )

    @staticmethod
    def _origin_condition(origin: str | None) -> ColumnElement | None:
        """构造「这条反馈来自哪一类案件」的条件（``EXISTS``，不 JOIN）。

        **为什么用 EXISTS 而不是 JOIN**：JOIN 会让「一个反馈 join 出多行」
        （案件表虽然 id 唯一，但一旦将来放宽关联条件，求和就会翻倍）；
        ``EXISTS`` 只判真假 —— 与 ``_scene_attribution`` 同一写法与同一理由。

        **为什么按案件判而不是按反馈行判**：来源标记打在案件上
        （``coach_case.data_origin``），一次验收跑出的 finding / report / feedback
        一并归为验收数据，一处打标即可（见 ``case/origin.py``）。

        参数:
        - origin (str | None): 指定的来源；``None`` = 不按来源过滤（``scope=all``）。

        返回:
        - ColumnElement | None: 来源过滤条件；``None`` 表示不过滤。
        """
        if origin is None:
            return None
        return exists(
            select(CoachCaseModel.id).where(
                CoachCaseModel.id == CoachFeedbackModel.case_id,
                CoachCaseModel.data_origin == origin,
                CoachCaseModel.is_deleted.is_(False),
            )
        )

    @staticmethod
    def _scene_attribution(scene: str) -> ColumnElement:
        """构造「这份报告属于该场景」的条件（``EXISTS``，不 JOIN）。

        **两个条件缺一不可**：

        ① ``report.scene == scene`` —— 报告**记自己的场景**。原先没有这一列，
        场景只能靠「版本表里有没有这个号」去**猜** → 两个场景版本号重号时
        （resume v1 与 call v1 **都存在**，这是常态）**互相被算进去** → 采纳率串味（A11）。
        ② 版本行有效性（``EXISTS`` + 未软删）—— 撤回（软删）的方法论版本**照旧不参与统计**。

        ``EXISTS`` 不产生行膨胀 —— 跨场景重号时，JOIN 会让同一个报告 join 出两行，
        求和翻倍；``EXISTS`` 只判真假。

        参数:
        - scene (str): 方法论场景。

        返回:
        - ColumnElement: 归因条件。
        """
        return and_(
            CoachDiagnosisReportModel.scene == scene,
            exists(
                select(CoachRubricVersionModel.id).where(
                    CoachRubricVersionModel.version == CoachDiagnosisReportModel.rubric_version,
                    CoachRubricVersionModel.scene == scene,
                    CoachRubricVersionModel.is_deleted.is_(False),
                )
            ),
        )

    # ============================================================
    # 内部：分维度聚合
    # ============================================================

    async def _by_version(
        self,
        scope: ColumnElement | None,
        *,
        scene: str | None,
        since_version: int | None,
        origin: str | None = None,
    ) -> list[VersionAdoptionMetrics]:
        """按方法论版本分组的采纳情况。

        **分组键是「场景 + 版本」**（不是光版本号）：两个场景的方法论版本号**会重号**
        （resume v1 与 call v1 都存在是常态）→ 只按版本号分组会把两个场景的采纳率
        **合并成一行**，看不出是哪一版的功劳（A11）。报告自带 ``scene`` 列 →
        直接按它分组，跨场景再也不会串味。

        参数:
        - scope (ColumnElement | None): 可见性条件（None = 不受限）。
        - scene (str | None): 方法论场景（None = 不限场景）。
        - since_version (int | None): 只统计该版本号及之后的行。
        - origin (str | None): 只统计该来源的案件下的行；``None`` = 不按来源过滤。

        返回:
        - list[VersionAdoptionMetrics]: 按（场景, 版本号）**升序**的分组。
        """
        ranked = self._ranked_feedback()
        stmt = (
            select(
                CoachDiagnosisReportModel.scene.label("scene"),
                CoachDiagnosisReportModel.rubric_version.label("rubric_version"),
                func.count().label("total"),
                func.sum(case((CoachFeedbackModel.decision == DECISION_ADOPTED, 1), else_=0)).label("adopted"),
                func.sum(case((CoachFeedbackModel.decision == DECISION_REJECTED, 1), else_=0)).label("rejected"),
                func.sum(case((CoachFeedbackModel.decision == DECISION_REWRITTEN, 1), else_=0)).label("rewritten"),
            )
            .select_from(CoachFeedbackModel)
            .join(ranked, CoachFeedbackModel.id == ranked.c.id)
            .join(CoachDiagnosisFindingModel, CoachDiagnosisFindingModel.id == CoachFeedbackModel.target_id)
            .join(CoachDiagnosisReportModel, CoachDiagnosisReportModel.id == CoachDiagnosisFindingModel.report_id)
            .where(
                ranked.c.rn == 1,
                CoachFeedbackModel.is_deleted.is_(False),
                # 沟通类反馈（target_type=2）没有方法论版本，不进版本归因
                CoachFeedbackModel.target_type == FEEDBACK_TARGET_DIAGNOSIS,
                CoachDiagnosisFindingModel.is_deleted.is_(False),
                CoachDiagnosisReportModel.is_deleted.is_(False),
            )
            .group_by(CoachDiagnosisReportModel.scene, CoachDiagnosisReportModel.rubric_version)
            .order_by(CoachDiagnosisReportModel.scene, CoachDiagnosisReportModel.rubric_version)
        )
        if scope is not None:
            stmt = stmt.where(scope)
        if since_version is not None:
            stmt = stmt.where(CoachDiagnosisReportModel.rubric_version >= since_version)
        if scene is not None:
            stmt = stmt.where(self._scene_attribution(scene))
        origin_cond = self._origin_condition(origin)
        if origin_cond is not None:
            stmt = stmt.where(origin_cond)

        rows = (await self.db.execute(stmt)).all()
        return [
            VersionAdoptionMetrics(
                scene=str(row.scene),
                rubric_version=int(row.rubric_version),
                total=int(row.total or 0),
                adopted=int(row.adopted or 0),
                rejected=int(row.rejected or 0),
                rewritten=int(row.rewritten or 0),
                adoption_rate=self._rate(row.adopted, row.total),
            )
            for row in rows
        ]

    async def _by_dimension(
        self,
        scope: ColumnElement | None,
        *,
        origin: str | None = None,
    ) -> list[DimensionRejectionMetrics]:
        """按方法论维度分组的拒绝情况。

        ``rubric_dim`` 为空的行**不进**分组（不静默计入「未知维度」）。

        参数:
        - scope (ColumnElement | None): 可见性条件（None = 不受限）。
        - origin (str | None): 只统计该来源的案件下的行；``None`` = 不按来源过滤。

        返回:
        - list[DimensionRejectionMetrics]: 按维度 key 升序的分组。
        """
        ranked = self._ranked_feedback()
        stmt = (
            select(
                CoachFeedbackModel.rubric_dim.label("dimension_key"),
                func.count().label("total"),
                func.sum(case((CoachFeedbackModel.decision == DECISION_REJECTED, 1), else_=0)).label("rejected"),
            )
            .select_from(CoachFeedbackModel)
            .join(ranked, CoachFeedbackModel.id == ranked.c.id)
            .where(
                ranked.c.rn == 1,
                CoachFeedbackModel.is_deleted.is_(False),
                CoachFeedbackModel.rubric_dim.is_not(None),
                CoachFeedbackModel.rubric_dim != "",
            )
            .group_by(CoachFeedbackModel.rubric_dim)
            .order_by(CoachFeedbackModel.rubric_dim)
        )
        if scope is not None:
            stmt = stmt.where(scope)
        origin_cond = self._origin_condition(origin)
        if origin_cond is not None:
            stmt = stmt.where(origin_cond)

        rows = (await self.db.execute(stmt)).all()
        return [
            DimensionRejectionMetrics(
                dimension_key=str(row.dimension_key),
                total=int(row.total or 0),
                rejected=int(row.rejected or 0),
                rejection_rate=self._rate(row.rejected, row.total),
            )
            for row in rows
        ]

    async def _excluded_null_case_rows(self) -> int:
        """统计「无关联案件」而被排除的行数。

        ``coach_feedback.case_id`` 可空（沟通类反馈无案件）→ 这类行匹配不上
        「案件维度」的可见范围，被排除在聚合之外。**不静默丢掉**：行数写进返回值。

        口径：与聚合同一个「一条漏洞一条结论」集合（窗口去重后）里 ``case_id`` 为空的行数。

        返回:
        - int: 被排除的行数。
        """
        ranked = self._ranked_feedback()
        stmt = select(func.count()).select_from(ranked).where(ranked.c.rn == 1, ranked.c.case_id.is_(None))
        count = (await self.db.execute(stmt)).scalar_one()
        return int(count or 0)

    # ============================================================
    # 内部：口径说明
    # ============================================================

    @staticmethod
    def _notes(
        *,
        excluded_null_case_rows: int,
        excluded_acceptance_rows: int,
        sample_size: int,
        scope: str,
    ) -> list[str]:
        """生成口径说明（给人看的部分）。

        **被排除的行必须写出来**：口径里剔掉了什么、剔掉了多少，
        消费方才知道这批数字能信到什么程度 —— 静默剔除等于指标可以骗人。

        参数:
        - excluded_null_case_rows (int): 因案件为空被排除的行数。
        - excluded_acceptance_rows (int): 因属验收数据被排除的行数。
        - sample_size (int): 本次聚合实际计入的去重漏洞总数。
        - scope (str): 本次聚合口径。

        返回:
        - list[str]: 口径说明。
        """
        notes: list[str] = []
        if excluded_null_case_rows > 0:
            notes.append(f"{excluded_null_case_rows} 条反馈无关联案件（沟通类反馈），不计入案件维度聚合")
        if scope == SCOPE_BUSINESS:
            notes.append(f"已剔除 {excluded_acceptance_rows} 条验收脚本数据（data_origin=acceptance）；本口径只统计真实业务数据")
        else:
            notes.append("scope=all：包含验收脚本数据，仅供自检，不可作为业务指标引用")
        if sample_size < SAMPLE_SUFFICIENT_MIN:
            notes.append(f"样本量 {sample_size} < {SAMPLE_SUFFICIENT_MIN}，采纳率不足以支撑结论")
        return notes

    @staticmethod
    def _rate(numerator: int | None, denominator: int | None) -> float:
        """算比率（分母为 0 时返回 0.0）。

        参数:
        - numerator (int | None): 分子。
        - denominator (int | None): 分母。

        返回:
        - float: 比率（保留 ``RATE_PRECISION`` 位小数）。
        """
        total = int(denominator or 0)
        if total <= 0:
            return 0.0
        return round(int(numerator or 0) / total, RATE_PRECISION)
