"""面试结果判定的业务层 —— 对外唯一入口。

两件事，**顺序不能颠倒**：

1. ``judge``：**AI 给建议**。读那一轮的沟通记录 + **call 场景**方法论 +
   该轮已诊断出但尚未处理的漏洞 → 让模型判「过没过」→
   **返回给顾问看，一条都不落库**（N2：AI 不能直接写事实数据；U1：判定要人确认）。
2. ``confirm``：**顾问确认**。确认之后才落库 —— 结论写进**那一轮的轮次小结**
   （那一轮的小结就是那一轮的结论）、时间轴留一条事件、
   判成「面试成功」时把案件推进到「已面试」。

**为什么结论落在轮次小结而不是新建一张判定表**：判定是**按轮**的，
轮次表本来就有「小结」这个字段（那一轮的结论该在那儿）；
另开一张表只会有一行数据，却要多一套模型、迁移、权限与可见性口径。

**数据权限（G8）**：判定是案件的下游动作 → 案件可见 + 轮次属于该案件，
两道闸门都在 Service 层（``resolve_round_communications`` 里那一份）。

**依据同源**：判定用的方法论是 **call 场景**当前生效的那一版 ——
与聊天诊断同一套标准（判「聊得怎么样」和判「过没过」不能两套尺子）。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..case.communication_service import resolve_round_communications
from ..case.event_service import EVENT_VERDICT_CONFIRMED, CaseEventService
from ..case.round_schema import ROUND_STATUS_REVIEWED
from ..case.round_service import CaseRoundService
from ..case.service import CaseService
from ..case.stage import STAGE_COACHING, STAGE_INTERVIEWED, STAGE_LABELS
from ..diagnosis.crud import CoachDiagnosisFindingCRUD, CoachDiagnosisReportCRUD
from ..diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from ..diagnosis.schema import ADOPT_STATE_UNREVIEWED, DIAGNOSIS_SCENE_CALL
from ..diagnosis.scope import build_case_scoped_condition
from ..llm.client import LLMClient
from ..rubric.schema import RubricSnapshot
from ..rubric.service import RubricService
from .prompt import build_verdict_prompt
from .schema import (
    VERDICTS,
    VERDICT_SUCCESS,
    VerdictConfirmOutSchema,
    VerdictLLMOut,
    VerdictOutSchema,
    verdict_label,
)


class VerdictService:
    """面试结果判定服务层。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话（事务边界在 HTTP 层）。
        """
        self.auth = auth
        self.db = db

    # ============================================================
    # AI 判定（不落库）
    # ============================================================

    async def judge(self, case_id: int, round_id: int | None = None) -> VerdictOutSchema:
        """让模型判定「这一轮过没过面试」，**结果不落库**。

        **不落库是硬要求**（N2 + U1）：AI 的判定只是**建议**，
        必须在顾问确认之后才成为事实 —— 否则「系统判定候选人面试成功」
        就成了**没有人负责**的结论。

        参数:
        - case_id (int): 案件 ID。
        - round_id (int | None): 被判定的沟通轮次 ID；None 时取最新一轮。

        返回:
        - VerdictOutSchema: 判定建议（给顾问看）。

        异常:
        - CustomException: 案件不存在或不可见、轮次不存在或与案件不匹配、
          该轮尚无沟通记录（4xx）；方法论不可用（5xx）；
          模型返回了取值域之外的判定（502，上游产出不符合约定）。
        """
        resolved_round_id, communications = await resolve_round_communications(
            case_id,
            round_id,
            auth=self.auth,
            db=self.db,
            action="无法判定面试结果",
        )
        if not communications:
            raise CustomException(msg="该轮尚无沟通记录，无法判定面试结果")

        rubric = await self._current_rubric()
        findings = await self._open_findings(case_id=case_id, round_id=resolved_round_id)
        prompt = build_verdict_prompt(rubric, communications, findings)
        result = await LLMClient().chat_json(
            system="你是资深求职辅导顾问，只输出 JSON。",
            user=prompt,
            schema=VerdictLLMOut,
            model_tier="default",
        )

        if result.verdict not in VERDICTS:
            raise CustomException(
                msg="模型返回了取值域之外的面试判定，请检查提示词后重试",
                code=RET.BAD_GATEWAY.code,
            )

        return VerdictOutSchema(
            case_id=case_id,
            round_id=resolved_round_id,
            verdict=result.verdict,
            verdict_label=verdict_label(result.verdict),
            reason=result.reason,
            evidence=result.evidence,
            scene=DIAGNOSIS_SCENE_CALL,
            rubric_version=rubric.version,
        )

    # ============================================================
    # 顾问确认（落库 + 流转）
    # ============================================================

    async def confirm(
        self,
        case_id: int,
        verdict: str,
        reason: str,
        round_id: int | None = None,
    ) -> VerdictConfirmOutSchema:
        """顾问确认面试结果 —— **落库并流转**。

        **落三处**：
        ① 那一轮的**轮次小结**（结论与理由；轮次状态转「已复盘」）；
        ② 时间轴一条 ``case.verdict_confirmed`` 事件（载荷只有 round_id / verdict）；
        ③ 判成「面试成功」时，案件阶段推进到「已面试(3)」
        （**要求当前阶段是「辅导中(2)」** —— 阶段机不许跳过中间阶段）。

        **判成「未成功 / 待定」不动阶段**：不是成功就不该推进案件 ——
        后面是继续辅导还是流失，由顾问自己决定。

        参数:
        - case_id (int): 案件 ID。
        - verdict (str): 顾问确认的判定（success / unsuccess / uncertain）。
        - reason (str): 顾问填的确认理由（必填）。
        - round_id (int | None): 被确认的沟通轮次 ID；None 时取最新一轮。

        返回:
        - VerdictConfirmOutSchema: 确认结果（轮次小结 + 案件阶段）。

        异常:
        - CustomException: 判定取值非法、案件不存在或不可见、轮次不存在或与案件不匹配、
          该轮尚无沟通记录（4xx）；确认「面试成功」但案件不在「辅导中」阶段（4xx）。
        """
        if verdict not in VERDICTS:
            raise CustomException(msg=f"面试判定的取值非法：{verdict}")

        resolved_round_id, communications = await resolve_round_communications(
            case_id,
            round_id,
            auth=self.auth,
            db=self.db,
            action="无法确认面试结果",
        )
        if not communications:
            raise CustomException(msg="该轮尚无沟通记录，无法确认面试结果")

        case_service = CaseService(self.auth, self.db)
        case_row = await (await case_service.scoped_crud()).get(id=case_id)
        if not case_row:
            raise CustomException(msg="该案件不存在或无权操作")
        current_stage = int(case_row.stage)

        if verdict == VERDICT_SUCCESS and current_stage != STAGE_COACHING:
            raise CustomException(
                msg=(
                    "确认面试成功前，请先把案件推进到「辅导中」"
                    f"（当前阶段：{STAGE_LABELS.get(current_stage, current_stage)}）"
                )
            )

        summary = f"面试结果：{verdict_label(verdict)}（顾问已确认）。理由：{reason}"
        round_row = await CaseRoundService(self.auth, self.db).update_status(
            round_id=int(resolved_round_id) if resolved_round_id is not None else 0,
            status=ROUND_STATUS_REVIEWED,
            summary=summary,
        )

        await CaseEventService(self.auth, self.db).record(
            case_id=case_id,
            event_type=EVENT_VERDICT_CONFIRMED,
            payload={"round_id": resolved_round_id, "verdict": verdict},
        )

        if verdict == VERDICT_SUCCESS:
            await case_service.update_stage(id=case_id, stage=STAGE_INTERVIEWED)
            current_stage = STAGE_INTERVIEWED

        return VerdictConfirmOutSchema(
            case_id=case_id,
            round_id=resolved_round_id,
            verdict=verdict,
            verdict_label=verdict_label(verdict),
            reason=reason,
            stage=current_stage,
            round_status=int(round_row.status),
            round_summary=summary,
        )

    # ============================================================
    # 输入装配
    # ============================================================

    async def _current_rubric(self) -> RubricSnapshot:
        """取 **call 场景**当前生效的方法论快照。

        **必须是 call 场景**：判的是「沟通过没过面试」，
        用简历场景的方法论（impact_quantification 那一套）判 → 标准错位。

        返回:
        - RubricSnapshot: 方法论快照。

        异常:
        - CustomException: 方法论不可用时抛出（5xx）。
        """
        try:
            return await RubricService(self.auth, self.db).current(scene=DIAGNOSIS_SCENE_CALL)
        except CustomException as exc:
            raise CustomException(msg=exc.msg, code=RET.SERVERERR.code) from exc

    async def _open_findings(self, case_id: int, round_id: int | None) -> list[CoachDiagnosisFindingModel]:
        """取该轮**已诊断出、尚未处理**的漏洞（判定时的补充依据）。

        「尚未处理」= ``adopt_state == 0``（未审）——
        已采纳 / 已改写（1 / 3）已处理，「不采纳」（2）已结案，三者都不进判定依据。

        **找不到报告不是错误**：还没做聊天诊断就问判定是允许的
        （判定至少有沟通记录可依据），此时依据里就是「暂无未处理漏洞」。

        参数:
        - case_id (int): 案件 ID。
        - round_id (int | None): 轮次 ID；None 表示取该案件最新一份 call 场景报告。

        返回:
        - list[CoachDiagnosisFindingModel]: 未处理漏洞（按 id 升序）。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisReportModel, self.auth, self.db)
        reports = await CoachDiagnosisReportCRUD(self.auth, self.db, scope_condition=condition).get_list(
            search={"case_id": case_id, "scene": DIAGNOSIS_SCENE_CALL},
            order_by=[{"id": "desc"}],
        )
        if not reports:
            return []
        if round_id is None:
            report = reports[0]
        else:
            report = next((item for item in reports if item.round_id == round_id), None)
        if report is None:
            return []

        finding_condition = await build_case_scoped_condition(CoachDiagnosisFindingModel, self.auth, self.db)
        findings = await CoachDiagnosisFindingCRUD(self.auth, self.db, scope_condition=finding_condition).get_list(
            search={"report_id": report.id, "adopt_state": ADOPT_STATE_UNREVIEWED},
            order_by=[{"id": "asc"}],
        )
        return list(findings)
