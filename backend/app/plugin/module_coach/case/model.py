from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class CoachCaseModel(ModelMixin, UserMixin):
    """辅导案件主档 —— 一个候选人的一次求职辅导过程。

    字段说明：
    - ``stage``：案件在辅导链路中的阶段（0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失）；
    - ``owner_id``：当前归属顾问。底座的 data_scope 只看「创建人」，
      案件转交后新顾问并非创建人，故额外保留归属人维度（见 ``case/scope.py``）。

    注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
    ``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
    """

    __tablename__: str = "coach_case"
    __table_args__: dict[str, str] = {"comment": "辅导案件主档"}

    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="候选人姓名")
    job_title: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="目标岗位")
    job_company: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="目标公司")
    jd_text: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="岗位JD原文")
    stage: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="阶段(0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失)")
    owner_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="当前归属顾问ID")
