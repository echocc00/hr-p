"""辅导案件的**沟通记录**表 —— 一轮沟通的**内容**。

沟通记录回答「这轮具体聊了什么」：目标（goal）、聊到的内容（discussed）、
顾虑（concerns）、结论（outcome）、下一步（next_action）。

设计要点：

- **``round_id`` 可空**：沟通记录可以先记下来、之后再归到某一轮
  （猎头的常态：电话里临时记一条，回头再归轮次）。不挂轮次的沟通照样可见
  （可见性随**案件**走，与轮次无关）。
- **写者是底座的 ``created_id``**（``UserMixin`` 提供），**不是**自造的
  ``created_by`` 同名列 —— 底座里 ``created_by`` 是指向 UserModel 的**关系**
  （见 ``app/core/base_model.py``），自造同名列会与关系属性撞名。
- **必须带 ``created_id``**（F1）：底座 ``_filter_by_data_scope`` 见到没有
  ``created_id`` 的模型会判定「不受限」→ 案件可见性条件整条失效 →
  顾问 A 能读到顾问 B 的沟通记录。

**G10（敏感数据不入 Git）**：``discussed`` / ``concerns`` / ``outcome`` /
``next_action`` 是**用户自由文本**，只入库、只经接口读出，**不落到任何仓库文件**。
事件流里也**不允许**出现这些原文（见 ``case/event_service.py`` 的载荷键白名单）。
"""

from sqlalchemy import Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachCommunicationModel(ModelMixin, UserMixin):
    """一条沟通记录。

    字段说明：
    - ``case_id``：所属案件（**可见性维度**）；
    - ``round_id``：所属轮次（可空 —— 未归轮的沟通先记着）；
    - ``kind``：来源（0 人工录入 / 1 AI 产出）；
    - ``goal`` / ``discussed`` / ``concerns`` / ``outcome`` / ``next_action``：
      沟通内容（均为自由文本，可空）；
    - ``created_id``：**写者**（底座 ``UserMixin`` 的审计列，非自造同名列）。
    """

    __tablename__: str = "coach_communication"
    __table_args__: dict[str, str] = {"comment": "辅导案件沟通记录"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    round_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="所属轮次ID(可空)")
    kind: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="来源(0人工录入 1AI产出)")
    goal: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="沟通目标")
    discussed: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="沟通内容原文")
    concerns: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="候选人顾虑")
    outcome: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="沟通结论")
    next_action: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="下一步动作")
