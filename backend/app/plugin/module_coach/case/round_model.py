"""辅导案件的**沟通轮次**表 —— 一轮沟通的容器。

「简历诊断 → 沟通 → 多轮迭代」这条流水线里，**轮次**回答的是
「这是第几轮、这轮要干什么、这轮谈到哪了」；**沟通记录**回答的是
「这轮具体聊了什么」（内容在 ``communication_model.py``）。

设计要点：

- **``round_no`` 是案件内序号**（从 1 开始），不是全局序号 ——
  一个案件的多轮迭代才是「同一个候选人的同一段辅导过程」，
  跨案件比较轮次序号没有意义。``(case_id, round_no)`` 唯一。
- **``status`` 的语义与底座其它表不同**：本表是
  ``0 准备中 / 1 沟通中 / 2 已复盘 / 3 已放弃 / 4 已结束``（轮次生命周期），
  **不是**底座常见的「1 生效 / 0 历史」（那条语义用于方法论版本等表）。
  两者混用会让「轮次状态」读成「是否生效」→ 显式写死注释，避免误用。
- **必须继承 ``ModelMixin``（软删除 + 审计时间）与 ``UserMixin``（``created_id``）**：
  ``created_id`` 不是「顺手加的审计列」，而是**数据权限的前提**（F1）——
  底座 ``app/core/permission.py`` 的 ``_filter_by_data_scope`` 第一句就是
  ``if not hasattr(self.model, "created_id"): return None``，
  而 ``None`` 在底座语义里是「**不受限**」→ 案件可见性条件整条失效 →
  顾问 A 能读到顾问 B 的沟通轮次。

注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachCaseRoundModel(ModelMixin, UserMixin):
    """一轮沟通。

    字段说明：
    - ``case_id``：所属案件（**可见性维度** —— 轮次的可见性随案件走）；
    - ``round_no``：轮次序号（**案件内**递增，从 1 开始；与 ``case_id`` 组成唯一约束）；
    - ``status``：轮次状态（0 准备中 / 1 沟通中 / 2 已复盘 / 3 已放弃 / 4 已结束）；
    - ``goal``：本轮目标（这轮要解决什么）；
    - ``started_at`` / ``ended_at``：沟通开始 / 结束时间（可空）；
    - ``summary``：本轮小结（复盘时写）。
    """

    __tablename__: str = "coach_case_round"
    __table_args__ = (
        # 轮次序号在案件内唯一（组合唯一约束；命名显式给出 —— 底座命名约定不含 "uq"）
        UniqueConstraint("case_id", "round_no", name="uq_coach_case_round_case_round_no"),
        {"comment": "辅导案件沟通轮次"},
    )

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    round_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="轮次序号(案件内递增)")
    status: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        index=True,
        comment="轮次状态(0准备中 1沟通中 2已复盘 3已放弃 4已结束)",
    )
    goal: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="本轮目标")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="沟通开始时间")
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="沟通结束时间")
    summary: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="本轮小结")
