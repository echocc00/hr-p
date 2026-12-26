"""诊断报告与漏洞记录表。

设计要点：

- **报告存 ``rubric_version`` + ``rubric_checksum``**：方法论改了以后仍能解释
  「当时按哪一版**内容**判的」—— 只存版本号不够，同一版本号的 YAML 内容可以被改
  （Task 3 的「同版本号重发布原地覆盖」就是这种情况）。这是「AI 的判断必须贴着
  猎头本人的方法论跑」这一产品前提的落地点（裁决 D / H-2）。
- **漏洞逐条存储**而非只存 JSON：采纳率要按条聚合，逐条审核也要能单独追溯。
- **两张表都带 ``case_id``**：诊断是**案件的下游数据**，可见性统一经案件维度推导
  （G8 / 裁决 K），三张案件下游表共用一个 scope helper。

注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from sqlalchemy import Float, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachDiagnosisReportModel(ModelMixin, UserMixin):
    """一次诊断的报告头。

    字段说明：
    - ``case_id``：所属案件（可见性维度）；
    - ``scene``：**诊断场景**（``resume`` 简历诊断 / ``call`` 沟通记录诊断）——
      **必须有**：方法论是按场景分版本的（resume v1/v2 与 call v1 **版本号会重号**），
      报告不记场景 → 聚合只能靠「版本表里有没有这一号」去猜 → 同号时**互相串味**（A11）；
    - ``resume_id``：被诊断的简历（**可空**：call 场景的被诊断对象是聊天记录，不是简历）；
    - ``round_id``：被诊断的沟通轮次（**可空**：简历诊断没有轮次）；
    - ``rubric_version`` / ``rubric_checksum``：诊断时生效的方法论版本与内容指纹；
    - ``model_name``：实际使用的模型名（档位 → 模型的映射在配置里，代码不写死模型名）；
    - ``findings_json``：漏洞清单快照（JSON 文本，便于事后回看模型原始产出）；
    - ``overall_score``：整体得分（按**方法论权重**推导，不是 AI 自定的口径）。
    """

    __tablename__: str = "coach_diagnosis_report"
    __table_args__: dict[str, str] = {"comment": "诊断报告"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID")
    # ⚠️ **必须有 server_default**：老库里已有报告行 → 自动生成的迁移是
    # 「ADD COLUMN scene NOT NULL」→ 老行全是 NULL → 直接违反 NOT NULL → **迁移失败**。
    # DDL 侧带默认值 → 老行自动补成 'resume'（老报告本来就是简历诊断，语义正确）。
    scene: Mapped[str] = mapped_column(
        String(16),
        default="resume",
        server_default=text("'resume'"),
        nullable=False,
        index=True,
        comment="诊断场景(resume简历/call沟通记录)",
    )
    resume_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="被诊断的简历ID(call场景可空)")
    round_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="被诊断的沟通轮次ID(简历场景可空)")
    rubric_version: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="诊断时生效的方法论版本号")
    rubric_checksum: Mapped[str] = mapped_column(String(64), default="", nullable=False, comment="方法论内容指纹(sha256前16位)")
    model_name: Mapped[str] = mapped_column(String(128), default="", nullable=False, comment="实际使用的模型名")
    findings_json: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="漏洞清单快照(JSON)")
    overall_score: Mapped[float | None] = mapped_column(Float, default=None, nullable=True, comment="整体得分(按方法论权重推导)")


class CoachDiagnosisFindingModel(ModelMixin, UserMixin):
    """一条简历漏洞（逐条存储，供猎头逐条审核）。

    字段说明：
    - ``case_id``：所属案件（可见性维度，NOT NULL —— 每条漏洞必属某报告、报告必有案件）；
    - ``report_id``：所属报告；
    - ``dimension_key``：方法论维度 key（跨版本稳定，落库靠它对齐方法论维度）；
    - ``source_ref``：方法论出处（**以方法论为准**，不采信模型回写的字符串）；
    - ``adopt_state``：审核状态（0未审 1采纳 2不采纳 3改写）；
    - ``adopt_note``：审核备注（不采纳理由 —— 它是「方法论修订候选」的证据原文）。
    """

    __tablename__: str = "coach_diagnosis_finding"
    __table_args__: dict[str, str] = {"comment": "简历诊断漏洞条目"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    report_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属报告ID")
    dimension_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="方法论维度key")
    severity: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="严重度(1轻微 2一般 3严重)")
    evidence: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="简历证据原文")
    suggestion: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="修改建议")
    before_text: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="改写前原文")
    after_text: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="改写后建议文本")
    source_ref: Mapped[str] = mapped_column(String(512), default="", nullable=False, comment="方法论出处")
    adopt_state: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="审核状态(0未审 1采纳 2不采纳 3改写)")
    adopt_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="审核备注")
