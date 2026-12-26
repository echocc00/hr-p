"""首轮深度沟通（firstcall）的结构定义。

分两类（与 ``diagnosis/schema.py`` / ``callprep/schema.py`` 同款分法）：

- **LLM 产出结构**（``FirstCallBriefOut`` 及其子模型）：模型必须按它返回；
- **接口出入参**（``MaterialCreateSchema`` / ``BriefUpdateSchema`` / ``BriefOutSchema`` 等）：
  与 LLM 产出结构分开，避免「模型契约」和「接口契约」耦在一起。

**AI 只预判、不判定**：``FirstCallPointOut`` 里带 ``verdict`` / ``strength`` / ``evidence``
三个字段是为了让落库快照与回填判定共用同一个结构；模型即使回写了这些字段，
服务层 ``align_brief`` 也会把它们**重置**为初始态（``待确认`` / ``""`` / ``""``）——
判定只能由顾问在通话中回填。

**依据状态（``basis_status``）**：服务端按「该点的 ``basis_fact_ids`` 是否指向现存事实」
强制标 ``有依据`` / ``待核实``；模型回写的值不被采信。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr

from .constants import (
    DEFAULT_CREDIBILITY,
    DEFAULT_STRENGTH,
    MATERIAL_CONTENT_MAX_CHARS,
    MATERIAL_TITLE_MAX_CHARS,
)


class FirstCallFactOut(BaseModel):
    """一条事实（必须挂回输入材料来源）。"""

    id: str = Field(..., min_length=1, description="事实ID（basis_fact_ids 引用它）")
    source_id: str = Field(..., min_length=1, description="来源编号（S1..Sn，必须来自输入材料）")
    source_type: str = Field(default="", description="来源类型（服务端按来源表覆盖）")
    source_ref: str = Field(default="", description="来源出处（服务端按来源表覆盖）")
    content: str = Field(..., min_length=1, description="关键事实")
    value: str = Field(default="", description="对本次沟通的作用")
    credibility: str = Field(default="", description="可信度（服务端按来源表覆盖）")


class FirstCallEntryPointOut(BaseModel):
    """一个切入点（1–3 个，按优先级）。"""

    priority: int = Field(..., ge=1, le=3, description="优先级（1 最高）")
    type: str = Field(..., min_length=1, description="切入点类型（市场动态/简历问题/个人成果/公司变化/其他）")
    basis_fact_ids: list[str] = Field(default_factory=list, description="依据的事实ID")
    script: str = Field(..., min_length=1, description="一句话切入脚本")
    basis_status: str = Field(default="待核实", description="依据状态（服务端覆盖）")


class FirstCallPointOut(BaseModel):
    """一个动力/阻力点（key 取 M1..M10 / R1..R10）。"""

    key: str = Field(..., min_length=1, description="模板 key（M1..M10 / R1..R10）")
    name: str = Field(default="", description="模板名称（服务端按模板覆盖）")
    prediction: str = Field(default="", description="预判（依据）")
    basis_fact_ids: list[str] = Field(default_factory=list, description="依据的事实ID")
    light_question: str = Field(default="", description="轻问")
    deep_question: str = Field(default="", description="深问")
    hit_signal: str = Field(default="", description="命中信号")
    leverage: str = Field(default="", description="动力：可放大的抓手")
    elimination: str = Field(default="", description="阻力：消除方向")
    # ── 以下由服务端管理（模型回写会被覆盖）───────────────────────────
    basis_status: str = Field(default="待核实", description="依据状态（有依据/待核实）")
    verdict: str = Field(default="待确认", description="判定（命中/排除/待确认，初始恒为待确认）")
    strength: str = Field(default="", description="强度（强/中/弱/空）")
    evidence: str = Field(default="", description="原话/证据")


class FirstCallClosingOut(BaseModel):
    """一条收尾必确认项（key 取 C1..C4）。"""

    key: str = Field(..., min_length=1, description="模板 key（C1..C4）")
    name: str = Field(default="", description="模板名称（服务端按模板覆盖）")
    question: str = Field(default="", description="可以这么问")
    answer_hint: str = Field(default="", description="记录提示")


class FirstCallObjectionOut(BaseModel):
    """一条异议应对。"""

    candidate_says: str = Field(default="", description="候选人说")
    response: str = Field(default="", description="应对（先接住，再轻推）")


class FirstCallScriptOut(BaseModel):
    """结构化话术。"""

    opening_30s: str = Field(default="", description="开场（30 秒内，不卖职位）")
    entry: str = Field(default="", description="切入")
    transition: str = Field(default="", description="过渡到排查")
    motivation_probes: list[str] = Field(default_factory=list, description="动力试探话术")
    resistance_reframes: list[str] = Field(default_factory=list, description="阻力消除话术")
    objection_handling: list[FirstCallObjectionOut] = Field(default_factory=list, description="常见异议应对")
    closing_next_step: str = Field(default="", description="收尾与下一步")
    structured_pitch: str = Field(default="", description="结构化岗位推荐话术（不用于开场）")


class FirstCallBriefOut(BaseModel):
    """模型产出的《首轮深度沟通要点》完整结构（也是落库快照的结构）。"""

    candidate_snapshot: str = Field(default="", description="候选人速览")
    career_problem_type: str = Field(default="", description="职业问题类型（单选枚举）")
    career_problem_reason: str = Field(default="", description="判断理由")
    call_goal: str = Field(default="", description="本次通话目标（单选枚举）")
    goal_reason: str = Field(default="", description="目标理由")
    facts: list[FirstCallFactOut] = Field(default_factory=list, description="事实采集")
    entry_points: list[FirstCallEntryPointOut] = Field(default_factory=list, description="切入点（1–3）")
    motivations: list[FirstCallPointOut] = Field(default_factory=list, description="10 个动力点")
    resistances: list[FirstCallPointOut] = Field(default_factory=list, description="10 个阻力点")
    closing_checks: list[FirstCallClosingOut] = Field(default_factory=list, description="收尾必确认四项")
    notice_points: list[str] = Field(default_factory=list, description="本次通话注意点")
    script: FirstCallScriptOut = Field(default_factory=FirstCallScriptOut, description="结构化话术")


# ============================================================
# HTTP 出入参
# ============================================================


class MaterialCreateSchema(BaseModel):
    """录入一条网搜/内线材料的请求模型。"""

    case_id: int = Field(..., ge=1, description="所属案件ID")
    source_type: str = Field(..., min_length=1, description="材料类型（web_person/web_company/market/internal/other）")
    title: str = Field(..., min_length=1, max_length=MATERIAL_TITLE_MAX_CHARS, description="材料标题")
    url: str | None = Field(default=None, max_length=512, description="出处链接")
    content: str = Field(..., min_length=1, max_length=MATERIAL_CONTENT_MAX_CHARS, description="材料正文")
    credibility: str | None = Field(default=None, description="可信度（高/中/低，留空按中）")
    collected_at: str | None = Field(default=None, max_length=32, description="采集时间（自由文本）")


class MaterialOutSchema(BaseSchema):
    """材料响应模型。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int = Field(..., description="所属案件ID")
    source_type: str = Field(..., description="材料类型")
    title: str = Field(..., description="材料标题")
    url: str | None = Field(default=None, description="出处链接")
    content: str = Field(default="", description="材料正文")
    credibility: str = Field(default=DEFAULT_CREDIBILITY, description="可信度")
    collected_at: str | None = Field(default=None, description="采集时间")


class BriefGenerateSchema(BaseModel):
    """生成首轮深度沟通要点的请求模型。"""

    case_id: int = Field(..., ge=1, description="所属案件ID")


class PointUpdateSchema(BaseModel):
    """单点判定回填。"""

    key: str = Field(..., min_length=1, description="要点 key（M1..M10 / R1..R10）")
    verdict: str = Field(..., min_length=1, description="判定（命中/排除/待确认）")
    strength: str = Field(default=DEFAULT_STRENGTH, description="强度（强/中/弱/空）")
    evidence: str = Field(default="", description="原话/证据")


class BriefUpdateSchema(BaseModel):
    """回填判定 / 确认定稿的请求模型。"""

    point_updates: list[PointUpdateSchema] = Field(default_factory=list, description="要点判定更新列表")
    confirm: bool = Field(default=False, description="是否确认定稿（草稿→已确认）")


class BriefCreateSchema(BaseModel):
    """首轮要点入库模型（Service 内部使用）。"""

    case_id: int = Field(..., ge=1, description="所属案件ID(可见性维度)")
    version: int = Field(..., ge=1, description="同案件版本号(严格递增)")
    status: int = Field(default=0, description="状态(0草稿 1已确认)")
    brief_json: str = Field(default="{}", description="要点快照(JSON)")


class BriefOutSchema(BaseModel):
    """首轮要点响应模型（由 service 构造，不对 ORM 行直读）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="要点ID")
    case_id: int = Field(..., description="所属案件ID")
    version: int = Field(..., description="同案件版本号（严格递增）")
    status: int = Field(..., description="状态（0草稿 1已确认）")
    created_time: DateTimeStr | None = Field(default=None, description="生成时间")
    brief: FirstCallBriefOut = Field(..., description="要点快照")
