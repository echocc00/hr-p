"""诊断产出的结构定义。

分两类：

- **LLM 产出结构**（``Finding`` / ``FindingList``）：模型必须按它返回；
- **接口出入参**（请求 / 响应）：与 ``Finding`` 分开，避免把「模型契约」和
  「接口契约」耦在一起 —— 改接口字段不该改到模型的输出协议。

``source_ref`` 必填：AI 的每条判断都要能回引到方法论原文出处，
否则「AI 跑的是你的方法论」这句话无法验证。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.plugin.module_coach.common.core_adapter import BaseSchema

# 诊断场景 = 方法论场景（简历诊断走 resume 场景的方法论）
DIAGNOSIS_SCENE: str = "resume"

# 沟通记录诊断场景：被诊断对象是**聊天记录**，走 call 场景的方法论
DIAGNOSIS_SCENE_CALL: str = "call"

# 审核状态：漏洞记录与反馈决策共用同一套取值
ADOPT_STATE_UNREVIEWED: int = 0  # 未审
ADOPT_STATE_ADOPTED: int = 1  # 采纳
ADOPT_STATE_REJECTED: int = 2  # 不采纳
ADOPT_STATE_REWRITTEN: int = 3  # 改写


class Finding(BaseModel):
    """单条简历漏洞。必须逐条带证据与出处，否则猎头无法审核。"""

    dimension_key: str = Field(description="对应 rubric 维度 key")
    severity: int = Field(ge=1, le=3, description="严重度 1轻微 2一般 3严重")
    evidence: str = Field(description="简历中的证据片段原文")
    suggestion: str = Field(description="修改建议")
    before_text: str = Field(default="", description="改写前原文")
    after_text: str = Field(default="", description="改写后建议文本")
    source_ref: str = Field(description="方法论出处，必须来自 rubric 的 source_ref")


class FindingList(BaseModel):
    """一组漏洞。"""

    findings: list[Finding] = Field(default_factory=list, description="漏洞清单")


class DiagnosisRunSchema(BaseModel):
    """诊断请求模型。"""

    case_id: int = Field(..., ge=1, description="案件ID")
    resume_id: int = Field(..., ge=1, description="简历ID")


class DiagnosisChatRunSchema(BaseModel):
    """聊天记录诊断请求模型。

    ``round_id`` 可空：不给时取该案件**最新一轮**的沟通记录（与沟通提纲的
    「上一轮」口径一致 —— 两处必须同口径，否则猎头会拿到「提纲讲的是这轮、
    诊断判的是另一轮」的对不上的结论）。
    """

    case_id: int = Field(..., ge=1, description="案件ID")
    round_id: int | None = Field(default=None, ge=1, description="被诊断的沟通轮次ID(不给则取最新一轮)")


class DiagnosisReportCreateSchema(BaseModel):
    """诊断报告入库模型。"""

    case_id: int = Field(..., ge=1, description="所属案件ID")
    scene: str = Field(default=DIAGNOSIS_SCENE, max_length=16, description="诊断场景(resume简历/call沟通记录)")
    resume_id: int | None = Field(default=None, ge=1, description="被诊断的简历ID(call场景可空)")
    round_id: int | None = Field(default=None, ge=1, description="被诊断的沟通轮次ID(简历场景可空)")
    rubric_version: int = Field(..., ge=1, description="诊断时生效的方法论版本号")
    rubric_checksum: str = Field(default="", max_length=64, description="方法论内容指纹(sha256前16位)")
    model_name: str = Field(default="", max_length=128, description="实际使用的模型名")
    findings_json: str | None = Field(default=None, description="漏洞清单快照(JSON)")
    overall_score: float | None = Field(default=None, ge=0, le=100, description="整体得分(按方法论权重推导)")


class DiagnosisReportUpdateSchema(BaseModel):
    """诊断报告更新模型。"""

    rubric_version: int | None = Field(default=None, ge=1, description="方法论版本号")
    rubric_checksum: str | None = Field(default=None, max_length=64, description="方法论内容指纹")
    model_name: str | None = Field(default=None, max_length=128, description="实际使用的模型名")
    findings_json: str | None = Field(default=None, description="漏洞清单快照(JSON)")
    overall_score: float | None = Field(default=None, ge=0, le=100, description="整体得分")


class FindingCreateSchema(BaseModel):
    """漏洞条目入库模型。"""

    case_id: int = Field(..., ge=1, description="所属案件ID(可见性维度)")
    report_id: int = Field(..., ge=1, description="所属报告ID")
    dimension_key: str = Field(..., min_length=1, max_length=64, description="方法论维度key")
    severity: int = Field(..., ge=1, le=3, description="严重度(1轻微 2一般 3严重)")
    evidence: str = Field(default="", description="简历证据原文")
    suggestion: str = Field(default="", description="修改建议")
    before_text: str = Field(default="", description="改写前原文")
    after_text: str = Field(default="", description="改写后建议文本")
    source_ref: str = Field(default="", max_length=512, description="方法论出处")
    adopt_state: int = Field(default=ADOPT_STATE_UNREVIEWED, ge=0, le=3, description="审核状态(0未审 1采纳 2不采纳 3改写)")
    adopt_note: str | None = Field(default=None, description="审核备注")


class FindingUpdateSchema(BaseModel):
    """漏洞条目更新模型。"""

    severity: int | None = Field(default=None, ge=1, le=3, description="严重度(1轻微 2一般 3严重)")
    evidence: str | None = Field(default=None, description="简历证据原文")
    suggestion: str | None = Field(default=None, description="修改建议")
    before_text: str | None = Field(default=None, description="改写前原文")
    after_text: str | None = Field(default=None, description="改写后建议文本")
    source_ref: str | None = Field(default=None, max_length=512, description="方法论出处")
    adopt_state: int | None = Field(default=None, ge=0, le=3, description="审核状态(0未审 1采纳 2不采纳 3改写)")
    adopt_note: str | None = Field(default=None, description="审核备注")


class FindingStateUpdateSchema(BaseModel):
    """审核请求模型（猎头逐条给出采纳/不采纳）。"""

    adopt_state: int = Field(..., ge=0, le=3, description="审核状态(0未审 1采纳 2不采纳 3改写)")
    adopt_note: str | None = Field(default=None, max_length=2000, description="审核备注（不采纳理由会作为方法论修订候选的证据）")


class FindingOutSchema(BaseSchema):
    """漏洞条目响应模型。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int = Field(description="所属案件ID")
    report_id: int = Field(description="所属报告ID")
    dimension_key: str = Field(description="方法论维度key")
    dimension_name: str = Field(default="", description="方法论维度中文名(解析不到时回落为 key)")
    severity: int = Field(description="严重度(1轻微 2一般 3严重)")
    evidence: str = Field(description="简历证据原文")
    suggestion: str = Field(description="修改建议")
    before_text: str = Field(description="改写前原文")
    after_text: str = Field(description="改写后建议文本")
    source_ref: str = Field(description="方法论出处")
    adopt_state: int = Field(description="审核状态(0未审 1采纳 2不采纳 3改写)")
    adopt_note: str | None = Field(default=None, description="审核备注")


class DiagnosisReportOutSchema(BaseSchema):
    """诊断报告响应模型（不含漏洞明细）。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int = Field(description="所属案件ID")
    scene: str = Field(default="resume", description="诊断场景(resume简历/call沟通记录)")
    resume_id: int | None = Field(default=None, description="被诊断的简历ID(call场景可空)")
    round_id: int | None = Field(default=None, description="被诊断的沟通轮次ID(简历场景可空)")
    rubric_version: int = Field(description="诊断时生效的方法论版本号")
    rubric_checksum: str = Field(description="方法论内容指纹(sha256前16位)")
    model_name: str = Field(description="实际使用的模型名")
    findings_json: str | None = Field(default=None, description="漏洞清单快照(JSON)")
    overall_score: float | None = Field(default=None, description="整体得分(按方法论权重推导)")


class DiagnosisOutSchema(DiagnosisReportOutSchema):
    """诊断报告响应模型（含逐条漏洞）。"""

    findings: list[FindingOutSchema] = Field(default_factory=list, description="逐条漏洞")
