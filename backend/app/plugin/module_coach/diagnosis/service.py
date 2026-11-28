"""诊断闭环的业务层 —— 对外唯一入口。

三层职责：
- ``extract_resume_structure``（Task 4）：简历原文 → 结构化简历；
- ``RubricService.current``（Task 3）：取**当前生效**的方法论快照；
- 本层：把两者接起来 —— 生成漏洞清单、落库、供猎头逐条审核。

**为什么必须存方法论版本 + 指纹（裁决 D / H-2）**：方法论会改，
只存版本号解释不了「当时按哪一版**内容**判的」——
同一版本号的 YAML 内容可以被改（Task 3 的「同版本号重发布原地覆盖」就是这种情况）。
报告落 ``rubric_version`` + ``rubric_checksum``，事后可复现当时的评判依据。

**数据权限（G8）**：诊断与漏洞记录是**案件的下游数据**，可见性经案件维度推导 ——
所有读取都走 ``scoped_*_crud()``，不直接信任调用方传入的 ``case_id``。

**G9**：本层**不写方法论版本表**。「不采纳」的反馈只会生成「方法论修订候选」
（``status`` 恒为 0 待审），候选的生效只走管理员 ``RubricService.publish``。

**按需装载（Task 5）**：评判标准可以**只装载被挑中维度**的分片（两段式），
但两段式**默认关闭**（多一次模型调用 = 成本翻倍），由配置
``LLM_TWO_STAGE_ENABLED`` 控制；装载量超预算时**抛错**，绝不静默截断。
"""

from __future__ import annotations

import json

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger

from ..case.communication_service import CommunicationService, select_latest_round_communications
from ..case.event_service import EVENT_DIAGNOSIS_COMPLETED, CaseEventService
from ..case.round_service import CoachCaseRoundCRUD
from ..case.scope import ensure_case_visible
from ..feedback.schema import FEEDBACK_TARGET_DIAGNOSIS
from ..feedback.service import FeedbackService
from ..llm.client import LLMClient
from ..resume.schema import ResumeStructure
from ..resume.service import ResumeService
from ..resume.structure import extract_resume_structure
from ..rubric.manifest import build_manifest, load_dimension_payload
from ..rubric.schema import RubricSnapshot
from ..rubric.service import RubricService
from ..setting import coach_settings
from .crud import CoachDiagnosisFindingCRUD, CoachDiagnosisReportCRUD
from .model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from .prompt import build_call_diagnosis_prompt, build_diagnosis_prompt, render_communications
from .schema import (
    ADOPT_STATE_UNREVIEWED,
    DIAGNOSIS_SCENE,
    DIAGNOSIS_SCENE_CALL,
    DiagnosisOutSchema,
    DiagnosisReportCreateSchema,
    DiagnosisReportOutSchema,
    Finding,
    FindingCreateSchema,
    FindingList,
    FindingOutSchema,
)
from .scope import build_case_scoped_condition
from .select import select_dimensions


class DiagnosisService:
    """诊断服务层。"""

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

    async def scoped_report_crud(self) -> CoachDiagnosisReportCRUD:
        """构造带可见性条件的报告 CRUD（案件维度）。

        返回:
        - CoachDiagnosisReportCRUD: 已带可见性条件的报告 CRUD。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisReportModel, self.auth, self.db)
        return CoachDiagnosisReportCRUD(self.auth, self.db, scope_condition=condition)

    async def scoped_finding_crud(self) -> CoachDiagnosisFindingCRUD:
        """构造带可见性条件的漏洞 CRUD（案件维度）。

        返回:
        - CoachDiagnosisFindingCRUD: 已带可见性条件的漏洞 CRUD。
        """
        condition = await build_case_scoped_condition(CoachDiagnosisFindingModel, self.auth, self.db)
        return CoachDiagnosisFindingCRUD(self.auth, self.db, scope_condition=condition)

    # ============================================================
    # 诊断
    # ============================================================

    async def diagnose(self, case_id: int, resume_id: int) -> DiagnosisOutSchema:
        """生成简历诊断报告。

        **幂等**：同一**份简历**（``case_id`` + ``resume_id``）+ 同一 ``rubric_version``
        已有报告时直接返回，不重复调用模型（版本变了就该重判）。
        幂等键**必须含 ``resume_id``**（裁决 O）：猎头的常态是「一个案件（岗位）多个候选人简历」，
        幂等键若只到案件级 → 诊断候选人 B 会**静默**拿到候选人 A 的报告（连 LLM 都不再调）。
        幂等查询也必须走 scoped CRUD —— 否则会命中别人的报告，
        既泄露数据，又让「同一份简历同一版本不新建」这条语义跨用户串味。

        参数:
        - case_id (int): 案件 ID。
        - resume_id (int): 简历 ID。

        返回:
        - DiagnosisOutSchema: 诊断报告（含逐条漏洞）。

        异常:
        - CustomException: 简历不存在或不可见、简历与案件不匹配、简历尚未解析出文本
          （4xx，客户端可修正）；方法论未发布或已漂移（5xx，服务端资产问题）；
          模型返回了方法论之外的维度（502，上游产出不符合约定）。
        """
        resume = await (await ResumeService(self.auth, self.db).scoped_crud()).get(id=resume_id)
        if not resume:
            raise CustomException(msg="诊断失败，简历不存在或无权查看")
        if resume.case_id != case_id:
            raise CustomException(msg="诊断失败，简历与案件不匹配")
        if not resume.raw_text:
            raise CustomException(msg="诊断失败，简历尚未解析出文本")

        rubric = await self._current_rubric(DIAGNOSIS_SCENE)

        existing = await (await self.scoped_report_crud()).get(
            case_id=case_id,
            scene=DIAGNOSIS_SCENE,
            resume_id=resume_id,
            rubric_version=rubric.version,
        )
        if existing:
            return await self.report_detail(existing.id)

        structure = await self._resume_structure(resume)
        criteria_text = await self._criteria_text(rubric, resume.raw_text)
        prompt = build_diagnosis_prompt(rubric, structure, resume.raw_text, criteria_text=criteria_text)
        result = await LLMClient().chat_json(
            system="你是资深求职辅导顾问，只输出 JSON。",
            user=prompt,
            schema=FindingList,
            model_tier="default",
        )
        findings = self._align_to_rubric(result, rubric)

        report = await self._persist_report(
            case_id=case_id,
            scene=DIAGNOSIS_SCENE,
            resume_id=resume_id,
            round_id=None,
            rubric=rubric,
            findings=findings,
        )
        return await self.report_detail(report.id)

    async def diagnose_chat(self, case_id: int, round_id: int | None = None) -> DiagnosisOutSchema:
        """生成**聊天记录**诊断报告（call 场景）。

        **被诊断的对象是沟通记录，不是简历** → 走 **call 场景**的方法论，
        报告的 ``scene='call'``、``resume_id`` 为空、``round_id`` 指向被诊断的那一轮。

        **材料选择口径与沟通提纲同源**：给了 ``round_id`` → 那一轮；
        不给 → 该案件**最新一轮**（与提纲的「上一轮」同一口径，
        否则猎头会拿到「提纲讲的是这一轮、诊断判的是另一轮」的对不上的结论）。

        **幂等键是「案件 + 场景 + 轮次 + 方法论版本」**：同一轮沟通按同一版方法论
        只判一次（版本变了就该重判）。
        **轮次不明时（沟通记录没有归轮）不做幂等** —— 那时没有稳定的身份，
        宁可多出一份报告，也不返回一份**可能已经过期**的旧报告。

        参数:
        - case_id (int): 案件 ID。
        - round_id (int | None): 被诊断的沟通轮次 ID；None 时取最新一轮。

        返回:
        - DiagnosisOutSchema: 诊断报告（含逐条漏洞）。

        异常:
        - CustomException: 案件不存在或不可见、轮次不存在或与案件不匹配、
          该轮尚无沟通记录（4xx）；方法论未发布或已漂移（5xx）；
          模型返回了 call 方法论之外的维度（502）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法诊断沟通记录",
        )

        communications = await CommunicationService(self.auth, self.db).list_by_case(case_id=case_id)
        if round_id is not None:
            await self._ensure_round_in_case(round_id=round_id, case_id=case_id)
            target = [item for item in communications if item.round_id == round_id]
        else:
            round_id, target = select_latest_round_communications(communications)
        if not target:
            raise CustomException(msg="该轮尚无沟通记录，无法诊断")

        rubric = await self._current_rubric(DIAGNOSIS_SCENE_CALL)

        if round_id is not None:
            existing = await (await self.scoped_report_crud()).get(
                case_id=case_id,
                scene=DIAGNOSIS_SCENE_CALL,
                round_id=round_id,
                rubric_version=rubric.version,
            )
            if existing:
                return await self.report_detail(existing.id)

        criteria_text = await self._criteria_text(rubric, render_communications(target, ""))
        prompt = build_call_diagnosis_prompt(rubric, target, criteria_text=criteria_text)
        result = await LLMClient().chat_json(
            system="你是资深求职辅导顾问，只输出 JSON。",
            user=prompt,
            schema=FindingList,
            model_tier="default",
        )
        findings = self._align_to_rubric(result, rubric)

        report = await self._persist_report(
            case_id=case_id,
            scene=DIAGNOSIS_SCENE_CALL,
            resume_id=None,
            round_id=round_id,
            rubric=rubric,
            findings=findings,
        )
        return await self.report_detail(report.id)

    async def _ensure_round_in_case(self, round_id: int, case_id: int) -> None:
        """校验轮次存在、可见，且属于该案件。

        参数:
        - round_id (int): 轮次 ID。
        - case_id (int): 案件 ID。

        异常:
        - CustomException: 轮次不存在 / 无权查看，或轮次与案件不匹配时抛出（4xx）。
        """
        round_row = await CoachCaseRoundCRUD(self.auth, self.db).get(id=round_id)
        if not round_row:
            raise CustomException(msg="该沟通轮次不存在或无权操作")
        if round_row.case_id != case_id:
            raise CustomException(msg="沟通轮次与案件不匹配")

    async def _persist_report(
        self,
        *,
        case_id: int,
        scene: str,
        resume_id: int | None,
        round_id: int | None,
        rubric: RubricSnapshot,
        findings: list[Finding],
    ) -> CoachDiagnosisReportModel:
        """落一份诊断报告 + 逐条漏洞，并写一条 ``diagnosis.completed`` 事件。

        **两个场景共用这一段落库逻辑**（简历诊断 / 聊天诊断）——
        报告的归属信息（场景 / 简历 / 轮次）与事件载荷必须**同源**，
        两处各写一份必然出现「报告说是 A 轮、事件说是 B 轮」。

        参数:
        - case_id (int): 案件 ID。
        - scene (str): 诊断场景（resume / call）。
        - resume_id (int | None): 被诊断的简历 ID（call 场景为 None）。
        - round_id (int | None): 被诊断的沟通轮次 ID（resume 场景为 None）。
        - rubric (RubricSnapshot): 诊断时生效的方法论快照。
        - findings (list[Finding]): 已对齐到方法论的漏洞清单。

        返回:
        - CoachDiagnosisReportModel: 新建的报告行。
        """
        report = await CoachDiagnosisReportCRUD(self.auth, self.db).create(
            data=DiagnosisReportCreateSchema(
                case_id=case_id,
                scene=scene,
                resume_id=resume_id,
                round_id=round_id,
                rubric_version=rubric.version,
                rubric_checksum=rubric.checksum,
                # 与 chat_json 实际发出的模型必然一致（同一个取值函数，不另写兜底链）
                model_name=LLMClient.model_for("default"),
                findings_json=json.dumps([f.model_dump() for f in findings], ensure_ascii=False),
                overall_score=self._overall_score(findings, rubric),
            )
        )
        for finding in findings:
            await CoachDiagnosisFindingCRUD(self.auth, self.db).create(
                data=FindingCreateSchema(
                    case_id=case_id,
                    report_id=report.id,
                    dimension_key=finding.dimension_key,
                    severity=finding.severity,
                    evidence=finding.evidence,
                    suggestion=finding.suggestion,
                    before_text=finding.before_text,
                    after_text=finding.after_text,
                    source_ref=finding.source_ref,
                )
            )

        # 诊断闭环落库成功后写一条事件（裁决 M1）：
        # 「客户停在某个阶段，却没有任何记录说明发生过什么」—— 事件流让流水可见、可校验。
        # 幂等路径（命中已有报告并直接返回）**不写事件**：重复诊断不是新事实。
        # 载荷只装**系统派生事实**（报告 id / 方法论版本 / 场景 / 轮次）——
        # 简历原文与聊天原文**绝不进事件**（事件载荷键白名单强制）。
        await CaseEventService(self.auth, self.db).record(
            case_id=case_id,
            event_type=EVENT_DIAGNOSIS_COMPLETED,
            payload={
                "report_id": report.id,
                "rubric_version": rubric.version,
                "scene": scene,
                "round_id": round_id,
            },
        )
        return report

    async def _resume_structure(self, resume) -> ResumeStructure:
        """取简历的结构化信息 —— **优先复用上传时已经抽好的那份**。

        **为什么要复用**：简历上传时已经抽过一次（用户决策②「上传即抽取」，
        结果存在 ``coach_resume.structure_json``）。诊断若再抽一次，
        同一份简历就要付两次 LLM 成本，且两次结果可能不一致
        （模型非确定性）→ 诊断结论会飘。故：

        - 已有结构化结果 → 直接复用（零调用、零成本、可复现）；
        - 没有（旧简历 / 当时抽取失败）→ 现场抽一次。

        **本方法只读，不写回**：诊断路径不直接改简历行
        （「可见性由 scoped CRUD 承担」是本仓的硬约束）——
        需要把抽取结果落库，走简历侧的 ``extract_structure``（重抽端点）。

        参数:
        - resume (CoachResumeModel): 简历行。

        返回:
        - ResumeStructure: 结构化简历。

        异常:
        - CustomException: 简历没有可抽取的文本时抛出。
        """
        if resume.structure_status == 1 and resume.structure_json:
            try:
                return ResumeStructure.model_validate_json(resume.structure_json)
            except ValidationError:
                # 存档里的 JSON 坏了 → 当作没有，现场重抽
                logger.warning(f"简历结构化结果损坏，重新抽取（resume_id={resume.id}）")

        if not resume.raw_text:
            raise CustomException(msg="诊断失败，简历尚未解析出文本")

        return await extract_resume_structure(resume.raw_text)

    async def _criteria_text(self, rubric: RubricSnapshot, raw_text: str) -> str | None:
        """按需装载评判标准（两段式）。

        **默认是单段**（返回 None → 走既有全量渲染，逐字不变）：
        两段式要多发一次模型请求，默认开着会让成本翻倍，故由配置
        ``LLM_TWO_STAGE_ENABLED`` 控制，**默认关闭**。

        开启后的流程：
        ① 维度数**超过** ``LLM_TWO_STAGE_MIN_DIMENSIONS`` 才进两段式
        （维度本来就少时，多一次调用不划算）；
        ② 先让模型挑维度（``fast`` 档），再只装载被挑中维度的分片；
        ③ 装载量超预算 → **抛错**（N1：绝不静默截断）。

        参数:
        - rubric (RubricSnapshot): 当前生效的方法论快照。
        - raw_text (str): 简历原文（供模型挑维度）。

        返回:
        - str | None: 装载好的评判标准文本；None 表示走单段全量渲染。

        异常:
        - CustomException: 装载量超出上下文预算（超预算不截断，直接失败）。
        """
        if not coach_settings.LLM_TWO_STAGE_ENABLED:
            return None
        if len(rubric.dimensions) <= coach_settings.LLM_TWO_STAGE_MIN_DIMENSIONS:
            return None

        keys = await select_dimensions(LLMClient(), rubric, raw_text)
        if not keys:
            # 模型没挑出有效维度 → 退回单段全量渲染（宁可多给标准，也不给模型一套残缺标准）
            logger.warning("两段式未选出有效评判维度，本次退回单段全量渲染")
            return None

        manifest = build_manifest(rubric)
        return load_dimension_payload(manifest, keys, coach_settings.LLM_CONTEXT_BUDGET)

    async def _current_rubric(self, scene: str) -> RubricSnapshot:
        """取指定场景**当前生效**的方法论快照。

        **按场景取，不是一份通吃**：两个场景的方法论是**两套**（resume v1 与 call v1），
        版本号还会重号 → 聊天诊断必须取 **call** 场景的那一套，
        拿 resume 的维度去判聊天记录 = 「按另一套标准判」。

        「方法论未发布 / 文件漂移」是**服务端资产问题**（客户端无法修正）→ 5xx。

        参数:
        - scene (str): 方法论场景（resume / call）。

        返回:
        - RubricSnapshot: 方法论快照。

        异常:
        - CustomException: 方法论不可用时抛出（5xx）。
        """
        try:
            return await RubricService(self.auth, self.db).current(scene=scene)
        except CustomException as exc:
            raise CustomException(msg=exc.msg, code=RET.SERVERERR.code) from exc

    def _align_to_rubric(self, result: FindingList, rubric: RubricSnapshot) -> list[Finding]:
        """把模型产出**对齐到方法论维度**。

        - ``dimension_key`` 必须落在当前生效方法论的维度里：模型不得自创维度
          （自创维度意味着「AI 按自己的标准判」，直接违背产品前提）；
        - ``source_ref`` 一律取方法论里的出处：**出处是方法论的单一事实来源**，
          不采信模型回写的字符串。

        参数:
        - result (FindingList): 模型返回的漏洞清单。
        - rubric (RubricSnapshot): 当前生效的方法论快照。

        返回:
        - list[Finding]: 对齐后的漏洞清单。

        异常:
        - CustomException: 出现方法论之外的维度时抛出（502，上游产出不符合约定）。
        """
        dimension_map = {d.key: d for d in rubric.dimensions}
        aligned: list[Finding] = []
        for finding in result.findings:
            dimension = dimension_map.get(finding.dimension_key)
            if dimension is None:
                raise CustomException(
                    msg="模型返回了不在当前生效方法论维度中的判断，请检查方法论版本后重试",
                    code=RET.BAD_GATEWAY.code,
                )
            aligned.append(finding.model_copy(update={"source_ref": dimension.source_ref}))
        return aligned

    def _overall_score(self, findings: list[Finding], rubric: RubricSnapshot) -> float:
        """按**方法论权重**推导整体得分（0-100）。

        公式：``100 * (1 - Σ_维度 相对权重_维度 * 该维度最严重漏洞的严重度 / 3)``。
        权重与维度**全部来自方法论** —— 得分口径不是 AI 自己定的；
        某维度没有漏洞 → 该维度不扣分。

        **权重和 ≠ 1.0 时按权重和归一化**（M-5 的处置：归一化，**不抛错**）：
        - 归一化让「权重和 ≠ 1.0」从「被 ``max(0.0, ...)`` 钳位**静默掩盖**」
          变成「显式的**相对权重**语义」；
        - 真实方法论的权重和是 1.0 → 归一化在正常路径下**不改变结果**；
        - 归一化后扣分比例天然落在 ``[0, 1]`` → 得分恒在 ``[0, 100]``，
          末尾的钳位只是**防御性**兜底（不再掩盖任何异常）。

        参数:
        - findings (list[Finding]): 漏洞清单。
        - rubric (RubricSnapshot): 方法论快照。

        返回:
        - float: 整体得分（保留两位小数）。
        """
        worst: dict[str, int] = {}
        for finding in findings:
            worst[finding.dimension_key] = max(worst.get(finding.dimension_key, 0), finding.severity)
        weight_sum = sum(d.weight for d in rubric.dimensions)
        # 【下面这个兜底分支当前**不可达**】``RubricDimension.weight`` 有 ``gt=0`` 约束，
        # 且 ``RubricSnapshot.dimensions`` 至少一条 → 权重和恒 > 0 → 该分支永远走不到
        # → 写不出能杀死它的行为用例（写了也只会是假通过）。
        # 处置：**保留**它作为防御性兜底（万一将来放开权重下限，这里会除零），
        # 并由 ``tests/test_coach_diagnosis_service.py`` 的权重约束用例守住「不可达」这个前提。
        if weight_sum <= 0:
            # 权重全为 0 的方法论无法定义得分 —— 退回满分（不抛错：得分不是接口正确性的关键路径）
            return 100.0
        penalty = sum((d.weight / weight_sum) * (worst.get(d.key, 0) / 3) for d in rubric.dimensions)
        return round(max(0.0, min(100.0, 100.0 * (1.0 - penalty))), 2)

    # ============================================================
    # 读取与审核
    # ============================================================

    async def report_detail(self, id: int) -> DiagnosisOutSchema:
        """获取诊断报告详情（含逐条漏洞）。

        参数:
        - id (int): 报告 ID。

        返回:
        - DiagnosisOutSchema: 诊断报告。

        异常:
        - CustomException: 报告不存在或当前用户无权查看时抛出（4xx）。
        """
        obj = await (await self.scoped_report_crud()).get(id=id)
        if not obj:
            raise CustomException(msg="该诊断报告不存在或无权查看")
        findings = await (await self.scoped_finding_crud()).get_list(
            search={"report_id": obj.id},
            order_by=[{"id": "asc"}],
        )
        base = DiagnosisReportOutSchema.model_validate(obj)
        names = await self._dimension_names_for_report(report_id=obj.id)
        return DiagnosisOutSchema(
            **base.model_dump(),
            findings=[
                FindingOutSchema.model_validate(finding).model_copy(
                    update={"dimension_name": names.get(finding.dimension_key, finding.dimension_key)}
                )
                for finding in findings
            ],
        )

    async def _dimension_names_for_report(self, report_id: int) -> dict[str, str]:
        """取该报告所用**那一版**方法论的维度名映射。

        **为什么按报告的版本取，而不是当前生效版**：报告是按 v1 判的，
        拿 v2 的维度名回填它就是**篡改历史**（维度 key 在 v2 里可能根本不存在）。

        **为什么还要按报告的「场景」取**：两个场景的方法论版本号会重号
        （resume v1 与 call v1 **都存在**是常态）→ 只按版本号取维度名，
        call 场景的报告会回填成 resume 的维度名（或干脆解析不到 → 回落成 key）。

        参数:
        - report_id (int): 报告 ID。

        返回:
        - dict[str, str]: 维度 key → 维度名；取不到时为空字典（调用方回落到 key）。
        """
        report = await (await self.scoped_report_crud()).get(id=report_id)
        if not report:
            return {}
        return await RubricService(self.auth, self.db).dimension_names(
            scene=report.scene,
            version=report.rubric_version,
        )

    async def set_finding_state(
        self,
        finding_id: int,
        adopt_state: int,
        adopt_note: str | None = None,
    ) -> FindingOutSchema:
        """逐条审核：写入审核状态，「不采纳」归因到方法论维度并生成修订候选。

        **审核即反馈**：审核状态**与审核备注均未变化**时才不重复落反馈行；
        **仅修改备注会再落一条反馈**（事件留痕），但候选的证据计数按 ``target_id`` 去重 ——
        同一漏洞**只计一份证据**（裁决 Q）。
        不采纳的反馈归因到「方法论修订候选」上 —— 只提候选，绝不自动改 rubric（G9）。

        参数:
        - finding_id (int): 漏洞记录 ID。
        - adopt_state (int): 审核状态（0 未审 / 1 采纳 / 2 不采纳 / 3 改写）。
        - adopt_note (str | None): 审核备注（不采纳理由）。

        返回:
        - FindingOutSchema: 更新后的漏洞记录。

        异常:
        - CustomException: 漏洞记录不存在或当前用户无权操作时抛出（4xx）。
        """
        crud = await self.scoped_finding_crud()
        finding = await crud.get(id=finding_id)
        if not finding:
            raise CustomException(msg="该漏洞记录不存在或无权操作")

        changed = finding.adopt_state != adopt_state or (finding.adopt_note or "") != (adopt_note or "")
        if changed:
            finding.adopt_state = adopt_state
            finding.adopt_note = adopt_note
            finding.updated_id = self.auth.user.id if self.auth.user else None
            await self.db.flush()

            # 「未审」不是一种反馈 —— 只有给出了判断（采纳/不采纳/改写）才落反馈
            if adopt_state != ADOPT_STATE_UNREVIEWED:
                await FeedbackService(self.auth, self.db).record(
                    target_type=FEEDBACK_TARGET_DIAGNOSIS,
                    target_id=finding.id,
                    decision=adopt_state,
                    reason=adopt_note,
                    rubric_dim=finding.dimension_key,
                )

        return FindingOutSchema.model_validate(finding).model_copy(
            update={
                "dimension_name": (
                    await self._dimension_names_for_report(report_id=finding.report_id)
                ).get(finding.dimension_key, finding.dimension_key)
            }
        )
