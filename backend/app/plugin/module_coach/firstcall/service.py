"""首轮深度沟通的业务层。

本文件分两块：

1. **产出对齐纯函数**（``align_brief`` / ``align_points`` / ``align_closing_checks``）——
   把模型产出对齐到**模板 v1** 与**输入来源白名单**：模板缺 / 多 / 重复 / 未知 key → 502；
   未知来源的 fact 丢弃；引用不到事实的要点标「待核实」；fact 的来源字段由服务端覆盖；
   所有点初始 ``verdict="待确认"``（AI 只预判，判定由顾问签字）；
2. **服务类**（Task 2 追加，见下）—— 材料 CRUD、生成要点、读取、回填判定/确认定稿，
   写操作前过案件可见性闸门，读/改/删走案件维度 scope 条件。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..case.event_service import (
    EVENT_FIRSTCALL_CONFIRMED,
    EVENT_FIRSTCALL_GENERATED,
    CaseEventService,
)
from ..case.scope import ensure_case_visible
from ..case.service import CaseService
from ..diagnosis.scope import build_case_scoped_condition
from ..llm.client import LLMClient
from ..resume.crud import CoachResumeCRUD
from ..resume.model import CoachResumeModel
from .constants import (
    BASIS_PENDING_TEXT,
    BASIS_VERIFIED_TEXT,
    BRIEF_STATUS_CONFIRMED,
    BRIEF_STATUS_DRAFT,
    CALL_GOALS,
    CAREER_PROBLEM_TYPES,
    CLOSING_CHECKS,
    CREDIBILITIES,
    DEFAULT_CREDIBILITY,
    DEFAULT_STRENGTH,
    DEFAULT_VERDICT,
    MATERIAL_CONTENT_MAX_CHARS,
    MOTIVATION_POINTS,
    POINT_KEYS,
    RESISTANCE_POINTS,
    SOURCE_TYPES,
    STRENGTHS,
    VERDICTS,
)
from .crud import CoachFirstCallBriefCRUD, CoachFirstCallMaterialCRUD
from .model import CoachFirstCallBriefModel, CoachFirstCallMaterialModel
from .prompt import (
    MaterialInput,
    SourceEntry,
    build_firstcall_prompt,
    build_source_index,
)
from .schema import (
    BriefCreateSchema,
    BriefOutSchema,
    BriefUpdateSchema,
    FirstCallBriefOut,
    FirstCallClosingOut,
    FirstCallPointOut,
    MaterialCreateSchema,
)

# 系统提示词（与提示词正文分工：系统角色声明 + 用户提示词给材料与结构）
FIRSTCALL_SYSTEM_PROMPT = "你是资深猎头顾问的首轮深度沟通准备助手，只输出 JSON。"


def _clean_basis(ids: Sequence[str], valid_fact_ids: set[str]) -> list[str]:
    """把依据事实 id 清洗为「只保留现存事实」（保序）。"""
    return [bid for bid in ids if bid in valid_fact_ids]


def align_points(
    items: Sequence[FirstCallPointOut],
    template: tuple[tuple[str, str], ...],
    label: str,
    valid_fact_ids: set[str],
) -> list[FirstCallPointOut]:
    """把动力/阻力点对齐到模板（恰好 10 点、key 与名称逐字取模板）。

    参数:
    - items (Sequence[FirstCallPointOut]): 模型返回的点列表。
    - template (tuple[tuple[str, str], ...]): 模板常量（key, name 有序）。
    - label (str): 错误文案里的段名（「动力点」/「阻力点」）。
    - valid_fact_ids (set[str]): 现存事实 id 集合（basis 清洗白名单）。

    返回:
    - list[FirstCallPointOut]: 对齐后的点（模板顺序、名称覆盖、依据清洗、
      ``basis_status`` 标有依据/待核实、判定重置为初始态）。

    异常:
    - CustomException: 点数不符 / key 重复 / 缺漏或未知时抛出（502）。
    """
    expected = [key for key, _ in template]
    if len(items) != len(template):
        raise CustomException(
            msg=(
                f"模型返回的要点不符合首轮沟通模板（{label}需恰好 {len(template)} 点："
                f"{expected[0]}–{expected[-1]}）"
            ),
            code=RET.BAD_GATEWAY.code,
        )
    keys = [item.key for item in items]
    if len(set(keys)) != len(keys) or set(keys) != set(expected):
        raise CustomException(
            msg=(
                f"模型返回的要点不符合首轮沟通模板（{label}的 key 必须是 "
                f"{expected[0]}–{expected[-1]}，不得重复、缺漏或自创）"
            ),
            code=RET.BAD_GATEWAY.code,
        )

    by_key = {item.key: item for item in items}
    aligned: list[FirstCallPointOut] = []
    for key, name in template:
        point = by_key[key]
        cleaned = _clean_basis(point.basis_fact_ids, valid_fact_ids)
        aligned.append(
            point.model_copy(
                update={
                    "key": key,
                    "name": name,
                    "basis_fact_ids": cleaned,
                    "basis_status": BASIS_VERIFIED_TEXT if cleaned else BASIS_PENDING_TEXT,
                    "verdict": DEFAULT_VERDICT,
                    "strength": DEFAULT_STRENGTH,
                    "evidence": "",
                }
            )
        )
    return aligned


def align_closing_checks(
    items: Sequence[FirstCallClosingOut],
    template: tuple[tuple[str, str], ...],
) -> list[FirstCallClosingOut]:
    """把收尾必确认项对齐到模板（恰好 4 项、key 与名称逐字取模板）。

    参数:
    - items (Sequence[FirstCallClosingOut]): 模型返回的收尾确认项。
    - template (tuple[tuple[str, str], ...]): 模板常量（key, name 有序）。

    返回:
    - list[FirstCallClosingOut]: 模板顺序、名称覆盖后的收尾项。

    异常:
    - CustomException: 数量不符 / key 重复或不在模板时抛出（502）。
    """
    expected = [key for key, _ in template]
    if len(items) != len(template):
        raise CustomException(
            msg=(
                f"模型返回的收尾确认项不符合首轮沟通模板（需恰好 {len(template)} 项："
                f"{expected[0]}–{expected[-1]}）"
            ),
            code=RET.BAD_GATEWAY.code,
        )
    keys = [item.key for item in items]
    if len(set(keys)) != len(keys) or set(keys) != set(expected):
        raise CustomException(
            msg=(
                f"模型返回的收尾确认项不符合首轮沟通模板（key 必须是 "
                f"{expected[0]}–{expected[-1]}，不得重复、缺漏或自创）"
            ),
            code=RET.BAD_GATEWAY.code,
        )

    by_key = {item.key: item for item in items}
    aligned: list[FirstCallClosingOut] = []
    for key, name in template:
        item = by_key[key]
        aligned.append(item.model_copy(update={"key": key, "name": name}))
    return aligned


def align_brief(
    result: FirstCallBriefOut,
    source_index: Mapping[str, SourceEntry],
) -> FirstCallBriefOut:
    """把模型产出清洗为「可追溯、可落库」的要点快照。

    清洗规则：
    1. ``facts``：``source_id`` 不在来源表 → **丢弃该 fact**；重复 id 只保留第一条；
       来源字段（``source_type`` / ``source_ref`` / ``credibility``）由服务端按来源表覆盖；
    2. ``entry_points``：``basis_fact_ids`` 清洗为现存事实 id，空 → ``basis_status="待核实"``；
       按 priority 升序、最多保留 3 条；
    3. ``motivations`` / ``resistances``：对齐模板（恰好 10+10）、依据清洗、判定重置；
    4. ``closing_checks``：对齐模板（恰好 4 项）；
    5. ``career_problem_type`` / ``call_goal`` 不在枚举 → 归一为 ``其他`` / ``边聊边判断``。

    参数:
    - result (FirstCallBriefOut): 模型返回的原始结构。
    - source_index (Mapping[str, SourceEntry]): 输入来源表（``build_source_index`` 的结果）。

    返回:
    - FirstCallBriefOut: 清洗后的要点快照。

    异常:
    - CustomException: 模板对齐失败时抛出（502）。
    """
    facts = []
    seen_fact_ids: set[str] = set()
    for fact in result.facts:
        entry = source_index.get(fact.source_id)
        if entry is None:
            continue
        if fact.id in seen_fact_ids:
            continue
        seen_fact_ids.add(fact.id)
        facts.append(
            fact.model_copy(
                update={
                    "source_type": entry.source_type,
                    "source_ref": entry.source_ref,
                    "credibility": entry.credibility,
                }
            )
        )
    valid_fact_ids = {fact.id for fact in facts}

    entry_points = []
    for entry_point in result.entry_points:
        cleaned = _clean_basis(entry_point.basis_fact_ids, valid_fact_ids)
        entry_points.append(
            entry_point.model_copy(
                update={
                    "basis_fact_ids": cleaned,
                    "basis_status": BASIS_VERIFIED_TEXT if cleaned else BASIS_PENDING_TEXT,
                }
            )
        )
    entry_points = sorted(entry_points, key=lambda ep: ep.priority)[:3]

    motivations = align_points(result.motivations, MOTIVATION_POINTS, "动力点", valid_fact_ids)
    resistances = align_points(result.resistances, RESISTANCE_POINTS, "阻力点", valid_fact_ids)
    closing_checks = align_closing_checks(result.closing_checks, CLOSING_CHECKS)
    career_problem_type = (
        result.career_problem_type if result.career_problem_type in CAREER_PROBLEM_TYPES else "其他"
    )
    call_goal = result.call_goal if result.call_goal in CALL_GOALS else "边聊边判断"

    return result.model_copy(
        update={
            "facts": facts,
            "entry_points": entry_points,
            "motivations": motivations,
            "resistances": resistances,
            "closing_checks": closing_checks,
            "career_problem_type": career_problem_type,
            "call_goal": call_goal,
        }
    )


# ============================================================
# 服务层
# ============================================================


def to_brief_out(row: CoachFirstCallBriefModel) -> BriefOutSchema:
    """把要点行转成响应模型（解析 ``brief_json`` 为结构化快照）。

    参数:
    - row (CoachFirstCallBriefModel): 要点行。

    返回:
    - BriefOutSchema: 响应模型（含解析后的完整要点）。
    """
    return BriefOutSchema(
        id=int(row.id),
        case_id=int(row.case_id),
        version=int(row.version),
        status=int(row.status),
        created_time=row.created_time,
        brief=FirstCallBriefOut.model_validate_json(row.brief_json),
    )


class FirstCallService:
    """首轮深度沟通服务层 —— 对外唯一入口。

    **可见性（G8）**：写操作前先过 ``case/scope.py::ensure_case_visible`` 闸门；
    读 / 改 / 删一律经注入了案件维度条件的 CRUD（``scoped_materials_crud`` /
    ``scoped_briefs_crud``）—— 绕过 Service 也不会看到更宽的数据。

    **事件纪律**：生成成功写 ``firstcall.generated``、首次确认定稿写
    ``firstcall.confirmed``；载荷**只有** ``brief_id`` 与 ``version`` ——
    要点正文与候选人原话绝不进事件。

    **幂等口径**：生成**不幂等**（每次产出新版本快照，同案件 version 严格递增，
    旧版保留）；PATCH 判定**幂等**（同值重复保存结果一致；重复 confirm 不再写事件）。
    """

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

    async def scoped_materials_crud(self) -> CoachFirstCallMaterialCRUD:
        """构造带案件可见性条件的材料 CRUD。

        返回:
        - CoachFirstCallMaterialCRUD: 已带可见性条件的材料 CRUD。
        """
        condition = await build_case_scoped_condition(CoachFirstCallMaterialModel, self.auth, self.db)
        return CoachFirstCallMaterialCRUD(self.auth, self.db, scope_condition=condition)

    async def scoped_briefs_crud(self) -> CoachFirstCallBriefCRUD:
        """构造带案件可见性条件的要点 CRUD。

        返回:
        - CoachFirstCallBriefCRUD: 已带可见性条件的要点 CRUD。
        """
        condition = await build_case_scoped_condition(CoachFirstCallBriefModel, self.auth, self.db)
        return CoachFirstCallBriefCRUD(self.auth, self.db, scope_condition=condition)

    # ============================================================
    # 材料 CRUD
    # ============================================================

    async def add_material(self, data: MaterialCreateSchema) -> CoachFirstCallMaterialModel:
        """为某个案件录入一条网搜/内线材料。

        参数:
        - data (MaterialCreateSchema): 材料入参。

        返回:
        - CoachFirstCallMaterialModel: 新建的材料行。

        异常:
        - CustomException: 案件不可见、类型/可信度不合法、正文空白或超长时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=data.case_id,
            auth=self.auth,
            db=self.db,
            action="无法添加首轮沟通材料",
        )
        if data.source_type not in SOURCE_TYPES:
            raise CustomException(msg="材料类型不合法：只能是网搜·个人 / 网搜·公司 / 市场反馈 / 内线·转介绍 / 其他")
        credibility = (data.credibility or DEFAULT_CREDIBILITY).strip()
        if credibility not in CREDIBILITIES:
            raise CustomException(msg="可信度只能是 高 / 中 / 低")
        if not data.content.strip():
            raise CustomException(msg="材料正文不能为空")
        if len(data.content) > MATERIAL_CONTENT_MAX_CHARS:
            raise CustomException(msg=f"材料正文过长：最多 {MATERIAL_CONTENT_MAX_CHARS} 字")

        crud = await self.scoped_materials_crud()
        return await crud.create(
            data=MaterialCreateSchema(
                case_id=data.case_id,
                source_type=data.source_type,
                title=data.title.strip(),
                url=data.url,
                content=data.content,
                credibility=credibility,
                collected_at=data.collected_at,
            )
        )

    async def list_materials(self, case_id: int) -> list[CoachFirstCallMaterialModel]:
        """列出某个案件的全部首轮材料（按 id 升序）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - list[CoachFirstCallMaterialModel]: 材料列表。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法查看首轮沟通材料",
        )
        crud = await self.scoped_materials_crud()
        return list(await crud.get_list(search={"case_id": case_id}, order_by=[{"id": "asc"}]))

    async def delete_material(self, material_id: int) -> None:
        """删除一条首轮材料（软删）。

        参数:
        - material_id (int): 材料 ID。

        异常:
        - CustomException: 材料不存在或当前用户无权查看时抛出（4xx）。
        """
        crud = await self.scoped_materials_crud()
        row = await crud.get(id=material_id)
        if not row:
            raise CustomException(msg="该材料不存在或无权查看")
        await crud.delete(ids=[material_id])

    # ============================================================
    # 生成 / 读取 / 回填
    # ============================================================

    async def generate(self, case_id: int) -> BriefOutSchema:
        """生成一份新的《首轮深度沟通要点》快照。

        **顺序**：闸门 → 取输入（简历 / 材料 / JD / 档案）→ 缺料判定 → 调模型 →
        模板与来源对齐 → 版本递增落库 → 写事件。模型失败或对齐失败（502）时
        **不落任何行**（校验先于写库）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - BriefOutSchema: 新建的要点快照（version = 同案件最大版本 + 1）。

        异常:
        - CustomException: 案件不可见（4xx）、无已解析简历且无材料（4xx）、
          模型/网关失败（5xx）、模型产出不符合模板（502）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法生成首轮深度沟通要点",
        )
        case_row = await (await CaseService(self.auth, self.db).scoped_crud()).get(id=case_id)
        resume_text = await self._latest_resume_text(case_id)
        material_rows = list(
            await (await self.scoped_materials_crud()).get_list(
                search={"case_id": case_id},
                order_by=[{"id": "asc"}],
            )
        )
        if not resume_text and not material_rows:
            raise CustomException(
                msg="该案件暂无已解析简历，也暂无网搜/内线材料；请先上传简历或录入至少一条网搜材料，再生成首轮深度沟通要点"
            )

        jd_text = case_row.jd_text if case_row else None
        material_inputs = [
            MaterialInput(
                source_type=row.source_type,
                title=row.title,
                url=row.url,
                content=row.content,
                credibility=row.credibility,
            )
            for row in material_rows
        ]
        source_index = build_source_index(
            resume_text=resume_text,
            materials=material_inputs,
            jd_text=jd_text,
        )
        prompt = build_firstcall_prompt(
            case_profile={
                "name": case_row.name if case_row else None,
                "job_title": case_row.job_title if case_row else None,
                "job_company": case_row.job_company if case_row else None,
                "current_company": case_row.current_company if case_row else None,
                "current_title": case_row.current_title if case_row else None,
            },
            resume_text=resume_text,
            materials=material_inputs,
            jd_text=jd_text,
            source_index=source_index,
        )
        result = await LLMClient().chat_json(
            system=FIRSTCALL_SYSTEM_PROMPT,
            user=prompt,
            schema=FirstCallBriefOut,
            model_tier="default",
        )
        aligned = align_brief(result, source_index)
        row = await self._create_brief_with_version(
            case_id=case_id,
            brief_json=aligned.model_dump_json(),
        )
        await CaseEventService(self.auth, self.db).record(
            case_id=case_id,
            event_type=EVENT_FIRSTCALL_GENERATED,
            payload={"brief_id": int(row.id), "version": int(row.version)},
        )
        return to_brief_out(row)

    async def list_briefs(self, case_id: int) -> list[BriefOutSchema]:
        """列出某个案件的全部要点快照（按版本倒序）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - list[BriefOutSchema]: 要点列表（最新版本在最前）。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法查看首轮深度沟通要点",
        )
        rows = await (await self.scoped_briefs_crud()).get_list(
            search={"case_id": case_id},
            order_by=[{"version": "desc"}],
        )
        return [to_brief_out(row) for row in rows]

    async def get_brief(self, brief_id: int) -> BriefOutSchema:
        """读取一份首轮要点快照。

        参数:
        - brief_id (int): 要点 ID。

        返回:
        - BriefOutSchema: 要点快照。

        异常:
        - CustomException: 要点不存在或当前用户无权查看时抛出（4xx）。
        """
        row = await (await self.scoped_briefs_crud()).get(id=brief_id)
        if not row:
            raise CustomException(msg="该首轮要点不存在或无权查看")
        return to_brief_out(row)

    async def update_brief(self, brief_id: int, data: BriefUpdateSchema) -> BriefOutSchema:
        """回填 20 点判定 / 确认定稿（PATCH 幂等）。

        参数:
        - brief_id (int): 要点 ID。
        - data (BriefUpdateSchema): 判定更新与确认标记。

        返回:
        - BriefOutSchema: 更新后的要点快照。

        异常:
        - CustomException: 要点不存在或无权查看（4xx）、空更新 / 非法 key / 非法 verdict /
          非法 strength / 重复 key（4xx）。
        """
        crud = await self.scoped_briefs_crud()
        row = await crud.get(id=brief_id)
        if not row:
            raise CustomException(msg="该首轮要点不存在或无权查看")
        if not data.point_updates and not data.confirm:
            raise CustomException(msg="缺少可更新内容：请提供 point_updates 或 confirm")

        seen: set[str] = set()
        for update in data.point_updates:
            if update.key not in POINT_KEYS:
                raise CustomException(msg="要点 key 不合法：不在首轮沟通模板的 20 点之内")
            if update.key in seen:
                raise CustomException(msg=f"同一要点不能重复更新：{update.key}")
            seen.add(update.key)
            if update.verdict not in VERDICTS:
                raise CustomException(msg="判定只能是 命中 / 排除 / 待确认")
            if update.strength not in ("", *STRENGTHS):
                raise CustomException(msg="强度只能是 强 / 中 / 弱（或留空）")

        brief = FirstCallBriefOut.model_validate_json(row.brief_json)
        updates_by_key = {update.key: update for update in data.point_updates}

        def _apply(points: list[FirstCallPointOut]) -> list[FirstCallPointOut]:
            applied: list[FirstCallPointOut] = []
            for point in points:
                update = updates_by_key.get(point.key)
                if update is None:
                    applied.append(point)
                else:
                    applied.append(
                        point.model_copy(
                            update={
                                "verdict": update.verdict,
                                "strength": update.strength,
                                "evidence": update.evidence,
                            }
                        )
                    )
            return applied

        brief = brief.model_copy(
            update={
                "motivations": _apply(brief.motivations),
                "resistances": _apply(brief.resistances),
            }
        )
        was_draft = int(row.status) == BRIEF_STATUS_DRAFT
        new_status = BRIEF_STATUS_CONFIRMED if (data.confirm and was_draft) else int(row.status)
        updated = await crud.update(
            id=brief_id,
            data={"brief_json": brief.model_dump_json(), "status": new_status},
        )
        if data.confirm and was_draft:
            await CaseEventService(self.auth, self.db).record(
                case_id=int(row.case_id),
                event_type=EVENT_FIRSTCALL_CONFIRMED,
                payload={"brief_id": int(row.id), "version": int(row.version)},
            )
        return to_brief_out(updated)

    # ============================================================
    # 内部辅助
    # ============================================================

    async def _latest_resume_text(self, case_id: int) -> str | None:
        """取该案件**最新一份已解析**简历的纯文本。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - str | None: 简历正文；没有已解析简历时返回 None。
        """
        condition = await build_case_scoped_condition(CoachResumeModel, self.auth, self.db)
        rows = await CoachResumeCRUD(self.auth, self.db, scope_condition=condition).get_list(
            search={"case_id": case_id, "status": 1},
            order_by=[{"id": "desc"}],
        )
        for row in rows:
            if row.raw_text:
                return row.raw_text
        return None

    async def _create_brief_with_version(self, case_id: int, brief_json: str) -> CoachFirstCallBriefModel:
        """按「同案件最大版本 + 1」落一份新快照（组合唯一冲突重试一次）。

        参数:
        - case_id (int): 案件 ID。
        - brief_json (str): 对齐后的要点 JSON。

        返回:
        - CoachFirstCallBriefModel: 新建的要点行。

        异常:
        - CustomException: 两次都撞版本号（并发）时抛出（409）。
        """
        crud = await self.scoped_briefs_crud()
        for attempt in range(2):
            existing = await crud.get_list(
                search={"case_id": case_id},
                order_by=[{"version": "desc"}],
            )
            next_version = (int(existing[0].version) if existing else 0) + 1
            try:
                async with self.db.begin_nested():
                    return await crud.create(
                        data=BriefCreateSchema(
                            case_id=case_id,
                            version=next_version,
                            status=BRIEF_STATUS_DRAFT,
                            brief_json=brief_json,
                        )
                    )
            except IntegrityError:
                if attempt == 1:
                    raise CustomException(
                        msg="生成首轮要点时版本号冲突，请稍后重试",
                        code=RET.CONFLICT.code,
                    ) from None
        raise AssertionError("unreachable")  # pragma: no cover
