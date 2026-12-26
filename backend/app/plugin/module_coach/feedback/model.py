"""诊断反馈与「方法论修订候选」表。

- ``coach_feedback``：猎头对某条诊断漏洞的**逐条审核记录**（反馈不丢失的载体）。
  ``case_id`` 可空：``target_type=2``（沟通记录）在本骨架范围内还没有对应实体，
  没有案件可挂；``target_type=1``（诊断漏洞）时必定有案件。
- ``coach_rubric_candidate``：**方法论修订候选** —— AI 提候选、等人审。
  它描述的是「方法论本身被否了几次」，是**全局方法论资产**，与
  ``coach_rubric_version`` 同性质，故不套 data_scope（理由见 ``feedback/crud.py``）。
  ``status``：**0 待审 / 1 已采纳 / 2 已驳回** —— **AI 只能写 0**（G9）。

注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachFeedbackModel(ModelMixin, UserMixin):
    """一条审核反馈（归因到方法论维度）。"""

    __tablename__: str = "coach_feedback"
    __table_args__: dict[str, str] = {"comment": "诊断审核反馈"}

    case_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="所属案件ID(可空：沟通类反馈无案件)")
    target_type: Mapped[int] = mapped_column(Integer, default=1, nullable=False, index=True, comment="目标类型(1诊断 2沟通)")
    target_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="目标记录ID")
    decision: Mapped[int] = mapped_column(Integer, default=1, nullable=False, index=True, comment="决策(1采纳 2不采纳 3改写)")
    reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="反馈理由")
    rubric_dim: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="归因的方法论维度key")


class CoachRubricCandidateModel(ModelMixin, UserMixin):
    """方法论修订候选（AI 提候选、等人审）。

    字段说明：
    - ``scene``：场景（resume / call），与 ``coach_rubric_version.scene`` 同一取值域；
    - ``dimension_key``：被否/被质疑的方法论维度 key；
    - ``source_ref``：该维度在方法论里的出处（便于管理员评审时直接翻原文）；
    - ``suggestion``：**系统派生**的修订建议（维度标识 + 维度名 + 被否次数）——
      **零用户输入**（裁决 P）：本表不套 data_scope，猎头的审核备注放进来即跨用户泄露；
      猎头原话只留在 ``coach_feedback.reason``（案件维度、受 scope）；
    - ``evidence_count``：**证据计数** —— 该维度被否过的**不同漏洞**数
      （按 ``target_id`` 去重，同一漏洞的多次不采纳只计 1；这条候选的全部价值）；
    - ``status``：0 待审 / 1 已采纳 / 2 已驳回。**AI 只能写 0**（G9）；
    - ``draft_yaml``：管理员**采纳**时产出的**方法论草案 YAML 文本**（可空）。
      草案**必须落库**：只在内存里生成会让「审批结果」与「事后取草案」漂移；
      它是**未发布**的资产 —— 生效仍需管理员显式发布（G9）。
    - ``reject_note``：管理员**驳回**时填的**驳回理由**（可空）。
      理由是**治理记录**（为什么不采纳这条候选）—— 不落库，「驳回必须填理由」
      就只剩形式，方法论团队也学不到「这条建议为什么被否」。
      与裁决 P 不冲突：裁决 P 禁的是**猎头**的用户自由文本（跨用户泄露），
      而这里是**管理员**对全局方法论资产的判断 —— 与「谁可以发布方法论」同一信任层。
    """

    __tablename__: str = "coach_rubric_candidate"
    __table_args__: dict[str, str] = {"comment": "方法论修订候选"}

    scene: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="场景(resume|call)")
    dimension_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="方法论维度key")
    source_ref: Mapped[str] = mapped_column(String(512), default="", nullable=False, comment="方法论出处")
    suggestion: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="系统派生的修订建议(零用户输入)")
    evidence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="证据计数(被否过的不同漏洞数)")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="状态(0待审 1已采纳 2已驳回)")
    draft_yaml: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="审批产出的方法论草案YAML文本(未审批过时为空)")
    reject_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="驳回理由(管理员填写)")
