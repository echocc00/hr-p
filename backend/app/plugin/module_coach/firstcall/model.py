"""首轮深度沟通的两张表：材料与要点快照。

设计要点：

- **两张表都带 ``case_id``**：首轮要点是**案件的下游数据**，可见性随案件维度走
  （``diagnosis/scope.py::build_case_scoped_condition``），与事件 / 轮次 / 沟通 / 提纲同一口径；
- **必须继承 ``UserMixin``（带 ``created_id``）**：底座 ``Permission._filter_by_data_scope``
  见到没有 ``created_id`` 的模型会判定「不受限」→ 案件可见性条件整条失效 →
  顾问 A 能读到顾问 B 的材料与要点（与 ``CoachCallPrepModel`` 同一条注意事项）；
- **材料（``coach_first_call_material``）**：顾问录入的网搜 / 内线 / 市场材料，
  带类型、标题、出处链接、正文、可信度（高/中/低）、采集时间；
- **要点快照（``coach_first_call_brief``）**：``brief_json`` 存对齐后的完整结构
  （事实 / 切入点 / 10 动力 + 10 阻力 / 收尾四项 / 话术，含每点判定与证据）；
  ``version`` 同案件严格递增（组合唯一约束兜底，重生成是新版本快照）；
  ``status``：0 草稿 / 1 已确认（顾问「确认定稿」后置 1）。

不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from sqlalchemy import Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachFirstCallMaterialModel(ModelMixin, UserMixin):
    """一条首轮深度沟通材料（网搜 / 内线 / 市场反馈）。"""

    __tablename__: str = "coach_first_call_material"
    __table_args__: dict[str, str] = {"comment": "首轮深度沟通材料(网搜/内线)"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    source_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        index=True,
        comment="材料类型(web_person网搜个人 web_company网搜公司 market市场反馈 internal内线/转介绍 other其他)",
    )
    title: Mapped[str] = mapped_column(String(128), nullable=False, comment="材料标题")
    url: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="出处链接")
    content: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="材料正文")
    credibility: Mapped[str] = mapped_column(String(8), default="中", nullable=False, comment="可信度(高/中/低)")
    collected_at: Mapped[str | None] = mapped_column(String(32), default=None, nullable=True, comment="采集时间(自由文本)")


class CoachFirstCallBriefModel(ModelMixin, UserMixin):
    """一份首轮深度沟通要点快照（同案件版本递增）。"""

    __tablename__: str = "coach_first_call_brief"
    __table_args__ = (
        # 版本号在案件内唯一（组合唯一约束；命名显式给出 —— 底座命名约定不含 "uq"）
        UniqueConstraint("case_id", "version", name="uq_coach_first_call_brief_case_version"),
        {"comment": "首轮深度沟通要点快照"},
    )

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    version: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="同案件版本号(严格递增)")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="状态(0草稿 1已确认)")
    brief_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False, comment="要点快照(JSON)")
