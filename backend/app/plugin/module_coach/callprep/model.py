"""沟通提纲表 —— 一次沟通的「本次怎么聊」。

设计要点：

- **五段结构**：本次目标（goals）/ 必问清单（must_ask）/ 建议话术（talking_points）/
  风险预警（risks）/ 收尾确认项（closings）。五段都是**自由文本**（Text）——
  它们是猎头直接照着念的话术与清单，按行存储、按行读出。
- **``case_id``**：提纲是**案件的下游数据**，可见性随案件维度走
  （G8 / 裁决 K），与事件 / 轮次 / 沟通三张表同一口径。
- **``round_id``**：提纲落在**某一轮**上（轮次是「一次沟通」的容器）。
- **``rubric_version``**：装配本次提纲所用的方法论版本号 —— 方法论会改，
  只记版本号才能事后解释「当时按哪一版**内容**判的」。
- **必须带 ``created_id``**（底座 ``UserMixin`` 提供）：底座
  ``_filter_by_data_scope`` 见到没有 ``created_id`` 的模型会判定「不受限」→
  案件可见性条件整条失效 → 顾问 A 能读到顾问 B 的提纲。

注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from sqlalchemy import Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachCallPrepModel(ModelMixin, UserMixin):
    """一次沟通的提纲。

    字段说明：
    - ``case_id``：所属案件（**可见性维度**）；
    - ``round_id``：所属轮次（提纲是「这一轮怎么聊」的产物）；
    - ``rubric_version``：装配本次提纲所用的方法论版本号；
    - ``goals`` / ``must_ask`` / ``talking_points`` / ``risks`` / ``closings``：
      提纲五段（均为自由文本，可空）。
    """

    __tablename__: str = "coach_call_prep"
    __table_args__: dict[str, str] = {"comment": "沟通前准备提纲"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    round_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属轮次ID")
    rubric_version: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="装配本次提纲所用方法论版本号")
    goals: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="本次目标")
    must_ask: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="必问清单")
    talking_points: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="建议话术")
    risks: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="风险预警")
    closings: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="收尾确认项")
