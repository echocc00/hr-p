"""沟通前准备的业务层 —— 对外唯一入口。

这条流水线的一步：**从最新诊断报告 + 岗位 JD + 上一轮沟通 + 未处理漏洞，
装配出本次沟通的提纲**（本次目标 / 必问清单 / 建议话术 / 风险预警 / 收尾确认项）。

**输入口径（三条都是定版，写在这里以免后人对不上）**：

- **最新诊断报告**：该案件**最新**的一份诊断报告（``coach_diagnosis_report``）。
  没有它 → 4xx（提纲是「照着诊断结论去聊」，没有诊断就没有依据）；
- **上一轮材料**：**本次要沟通的那一轮之前**的那一轮（口径见
  ``case/round_service.py::select_previous_round_material``）→ 它的**轮次小结（复盘）**
  与**该轮沟通记录**一起进提示词。⚠️ 这里**不是**「``round_id`` 最大的那轮」
  —— 那是聊天诊断的「最新一轮」口径，用在这里会让第 2 轮的提纲拿**第 2 轮自己**
  当上一轮（自指）；
- **未处理的漏洞**：``CoachDiagnosisFindingModel.adopt_state == 0``（**未审**）——
  还没被处理、仍是本轮该谈的漏洞；``2``（不采纳）已结案，**不进**提纲。

**方法论口径**：提纲挂在**诊断报告所用的那一版方法论**上
（``rubric_version`` = 报告的 ``rubric_version``）—— 提纲的依据与诊断的依据同源，
事后能解释「当时按哪一版内容判的、据此问了什么」。方法论文件缺失 / 漂移 → 5xx
（服务端资产问题，客户端无法修正）。

**AI 不得自创维度**：必问项的 ``dimension_key`` 必须落在该版方法论的维度里，
否则 502（上游产出不符合约定）—— 与 ``diagnosis`` 的 ``_align_to_rubric`` 同一条纪律。

**数据权限（G8）**：提纲是**案件的下游数据**，可见性随案件走 ——
写操作前先过 ``case/scope.py::ensure_case_visible`` 这道闸门，
查询一律经 ``scoped_crud()``（案件维度条件）。

**事件纪律**：生成成功后写一条 ``callprep.generated`` 事件，载荷**只有**
``round_id`` 与 ``rubric_version`` —— **提纲正文绝不进事件**。

**幂等口径（本 Task 定版）**：**不幂等**。提纲是「本次沟通」的快照，而上轮沟通记录与
未处理漏洞都会随时间变化，重生成是合法动作 → 每次调用都产出新的一份提纲；
``round_id`` 为空时每次都新开一轮（轮次序号案件内递增）。
（与「诊断按 (简历, 方法论版本) 幂等」不是同一回事：诊断的输入只由版本号决定。）
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..case.communication_service import CommunicationService
from ..case.event_service import EVENT_CALLPREP_GENERATED, CaseEventService
from ..case.round_model import CoachCaseRoundModel
from ..case.round_service import CaseRoundService, select_previous_round_material
from ..case.scope import ensure_case_visible
from ..case.service import CaseService
from ..diagnosis.crud import CoachDiagnosisFindingCRUD, CoachDiagnosisReportCRUD
from ..diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from ..diagnosis.schema import ADOPT_STATE_UNREVIEWED
from ..diagnosis.scope import build_case_scoped_condition
from ..llm.client import LLMClient
from ..rubric.schema import RubricSnapshot
from ..rubric.service import RubricService
from .crud import CoachCallPrepCRUD
from .model import CoachCallPrepModel
from .prompt import build_call_prep_prompt
from .schema import CallPrepCreateSchema, CallPrepMustAskItem, CallPrepOut


class CallPrepService:
    """沟通提纲服务层 —— 对外唯一入口。"""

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

    async def scoped_crud(self) -> CoachCallPrepCRUD:
        """构造带可见性条件的提纲 CRUD（案件维度）。

        返回:
        - CoachCallPrepCRUD: 已带可见性条件的提纲 CRUD。
        """
        condition = await build_case_scoped_condition(CoachCallPrepModel, self.auth, self.db)
        return CoachCallPrepCRUD(self.auth, self.db, scope_condition=condition)

    # ============================================================
    # 生成
    # ============================================================

    async def generate(self, case_id: int, round_id: int | None = None) -> CoachCallPrepModel:
        """生成一次沟通的提纲。

        **写前两道闸门**：
        ① 案件可见（不许往别人的案子里塞东西）；
        ② 给了 ``round_id`` 时，轮次必须存在、可见**且**属于该案件
        （轮次与案件不匹配 = 数据串味，直接拒）。

        **顺序**：闸门 → 取输入 → 调模型 → 建轮次 → 落提纲 → 写事件。
        事件写在最后：事件语义是「提纲已生成」，必须晚于那一行存在。

        参数:
        - case_id (int): 案件 ID。
        - round_id (int | None): 本次提纲归属的轮次；None 时自动开一轮。

        返回:
        - CoachCallPrepModel: 新建的提纲行。

        异常:
        - CustomException: 案件不存在或无权查看、轮次不存在或与案件不匹配、
          案件尚无诊断报告（4xx）；方法论不可用（5xx）；
          模型自创方法论之外的维度（502）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法生成沟通提纲",
        )
        target_round: CoachCaseRoundModel | None = None
        if round_id is not None:
            target_round = await self._ensure_round_in_case(round_id=round_id, case_id=case_id)

        case_row = await (await CaseService(self.auth, self.db).scoped_crud()).get(id=case_id)
        report = await self._latest_report(case_id)
        if report is None:
            raise CustomException(msg="该案件尚无诊断报告，无法生成沟通提纲")
        rubric = await self._rubric_for_report(report)
        findings = await self._open_findings(report_id=report.id)
        communications = await CommunicationService(self.auth, self.db).list_by_case(case_id=case_id)
        rounds = await CaseRoundService(self.auth, self.db).list_by_case(case_id=case_id)
        # 「上一轮」= **本次要沟通的那一轮之前**的那一轮（不是「round_id 最大的那轮」——
        # 那是聊天诊断的「最新一轮」口径，用在这里会让第 2 轮的提纲拿第 2 轮自己当上一轮）。
        previous = select_previous_round_material(
            rounds,
            communications,
            target_round_no=target_round.round_no if target_round else None,
        )

        prompt = build_call_prep_prompt(
            jd_text=case_row.jd_text if case_row else None,
            rubric_dimensions=rubric.dimensions,
            findings=findings,
            previous_communications=previous.communications,
            previous_round_summary=previous.summary,
            previous_round_no=previous.round_no,
        )
        result = await LLMClient().chat_json(
            system="你是资深求职辅导顾问，只输出 JSON。",
            user=prompt,
            schema=CallPrepOut,
            model_tier="default",
        )
        must_ask = self._align_to_rubric(result, rubric)

        # 轮次：给了就落那一轮，没给就新开一轮（轮次目标 = 本次目标的第一条）
        if round_id is None:
            goal = result.goals[0].strip() if result.goals and result.goals[0].strip() else None
            round_row = await CaseRoundService(self.auth, self.db).create(case_id=case_id, goal=goal)
            round_id = int(round_row.id)

        obj = await CoachCallPrepCRUD(self.auth, self.db).create(
            data=CallPrepCreateSchema(
                case_id=case_id,
                round_id=round_id,
                rubric_version=rubric.version,
                goals=self._render_lines(result.goals),
                must_ask=self._render_must_ask(must_ask),
                talking_points=self._render_lines(result.talking_points),
                risks=self._render_lines(result.risks),
                closings=self._render_lines(result.closings),
            )
        )

        # 留痕：时间轴上多一条 callprep.generated
        # （载荷只有 round_id 与 rubric_version —— 提纲正文绝不进事件）
        await CaseEventService(self.auth, self.db).record(
            case_id=case_id,
            event_type=EVENT_CALLPREP_GENERATED,
            payload={"round_id": round_id, "rubric_version": rubric.version},
        )
        return obj

    # ============================================================
    # 输入装配
    # ============================================================

    async def _latest_report(self, case_id: int) -> CoachDiagnosisReportModel | None:
        """取该案件**最新**的诊断报告。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - CoachDiagnosisReportModel | None: 最新报告；一份都没有时返回 None。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisReportModel, self.auth, self.db)
        reports = await CoachDiagnosisReportCRUD(self.auth, self.db, scope_condition=condition).get_list(
            search={"case_id": case_id},
            order_by=[{"id": "desc"}],
        )
        return reports[0] if reports else None

    async def _open_findings(self, report_id: int) -> list[CoachDiagnosisFindingModel]:
        """取该报告下**未处理**（未审）的漏洞。

        「未处理」= ``adopt_state == 0``：还没被处理、仍是本轮该谈的漏洞。
        已采纳 / 已改写（1 / 3）已处理，「不采纳」（2）已结案 —— 三者都不进提纲。

        参数:
        - report_id (int): 诊断报告 ID。

        返回:
        - list[CoachDiagnosisFindingModel]: 未处理漏洞（按 id 升序）。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisFindingModel, self.auth, self.db)
        findings = await CoachDiagnosisFindingCRUD(self.auth, self.db, scope_condition=condition).get_list(
            search={"report_id": report_id, "adopt_state": ADOPT_STATE_UNREVIEWED},
            order_by=[{"id": "asc"}],
        )
        return list(findings)

    async def _rubric_for_report(self, report: CoachDiagnosisReportModel) -> RubricSnapshot:
        """取诊断报告所用的那一版方法论快照。

        **依据必须与诊断依据同源 —— 同场景 + 同版本**：
        报告按 v1 判的，提纲就不能按 v2 问（否则猎头会拿到一套与诊断结论对不上的话术）。

        **同场景不是可选项**：两个场景的方法论版本号会重号（resume v1 与 call v1
        **都存在**是常态）→ 只按版本号加载方法论，call 场景的报告会被配上
        resume 场景的维度表 → 模型按 call 维度产出的必问项被判成「自创维度」→ 502，
        或者更糟：模型改口按 resume 维度问，猎头拿到一套与聊天诊断对不上的话术。

        参数:
        - report (CoachDiagnosisReportModel): 诊断报告。

        返回:
        - RubricSnapshot: 该报告所属场景的那一版方法论快照。

        异常:
        - CustomException: 方法论版本不可用（未发布 / 文件缺失 / 内容漂移）时抛出（5xx）。
        """
        try:
            return await RubricService(self.auth, self.db).load_published(
                scene=report.scene,
                version=report.rubric_version,
            )
        except CustomException as exc:
            raise CustomException(
                msg=f"诊断所用的方法论版本 v{report.rubric_version}（{report.scene} 场景）不可用：{exc.msg}",
                code=RET.SERVERERR.code,
            ) from exc

    # ============================================================
    # 产出校验与渲染
    # ============================================================

    @staticmethod
    def _align_to_rubric(result: CallPrepOut, rubric: RubricSnapshot) -> list[CallPrepMustAskItem]:
        """把模型产出的必问项**对齐到方法论维度**。

        - ``dimension_key`` 必须落在该版方法论的维度里：模型不得自创维度
          （自创维度意味着「AI 按自己的标准问」，直接违背产品前提）；
        - 服务层**再校验一次**，不只靠提示词里的声明（声明是软的，校验是硬的）。

        参数:
        - result (CallPrepOut): 模型返回的提纲。
        - rubric (RubricSnapshot): 装配本次提纲所用方法论快照。

        返回:
        - list[CallPrepMustAskItem]: 对齐后的必问清单。

        异常:
        - CustomException: 出现方法论之外的维度时抛出（502，上游产出不符合约定）。
        """
        valid_keys = {dim.key for dim in rubric.dimensions}
        for item in result.must_ask:
            if item.dimension_key not in valid_keys:
                raise CustomException(
                    msg="模型返回了不在当前生效方法论维度中的必问项，请检查方法论版本后重试",
                    code=RET.BAD_GATEWAY.code,
                )
        return list(result.must_ask)

    @staticmethod
    def _render_lines(items: list[str]) -> str:
        """把一段文本列表渲染成「一行一条」的正文。

        参数:
        - items (list[str]): 文本列表。

        返回:
        - str: 渲染后的正文（空列表返回空串）。
        """
        return "\n".join(item.strip() for item in items if item and item.strip())

    @staticmethod
    def _render_must_ask(items: list[CallPrepMustAskItem]) -> str:
        """把必问清单渲染成「一行一条」的正文（问题 + 依据）。

        参数:
        - items (list[CallPrepMustAskItem]): 必问清单。

        返回:
        - str: 渲染后的正文（空清单返回空串）。
        """
        return "\n".join(f"{index}. {item.question}（依据：{item.basis}）" for index, item in enumerate(items, start=1))

    # ============================================================
    # 闸门
    # ============================================================

    async def _ensure_round_in_case(self, round_id: int, case_id: int) -> CoachCaseRoundModel:
        """校验轮次存在、可见，且属于该案件。

        参数:
        - round_id (int): 轮次 ID。
        - case_id (int): 案件 ID。

        返回:
        - CoachCaseRoundModel: 通过校验的那一轮（调用方要用它的 ``round_no``
          定位「上一轮」）。

        异常:
        - CustomException: 轮次不存在 / 无权查看，或轮次与案件不匹配时抛出（4xx）。
        """
        round_row = await (await CaseRoundService(self.auth, self.db).scoped_crud()).get(id=round_id)
        if not round_row:
            raise CustomException(msg="该沟通轮次不存在或无权操作")
        if round_row.case_id != case_id:
            raise CustomException(msg="沟通轮次与案件不匹配")
        return round_row
