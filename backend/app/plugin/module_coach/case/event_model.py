"""辅导案件的事件流模型 —— **只追加**。

事件表回答一个问题：**这个案件上到底发生过什么？**
诊断完成、阶段流转、后续的沟通轮次都会往这里写一行（裁决 M1）。

**为什么只继承 ``UserMixin``、不继承 ``ModelMixin``**：

- ``ModelMixin`` 强制带 ``is_deleted`` + ``status``（并建 ``ix_<table>_status_deleted``
  索引）—— 那两列是「可改可删」的业务表语义，与「只追加」相悖；
- ``UserMixin`` 给 ``created_id`` / ``updated_id`` / ``deleted_id`` 三个审计列，
  **不含** ``is_deleted`` / ``status`` / ``updated_time``。

**``UserMixin`` 在这里不只是审计，更是数据权限的前提**（F1）：
底座 ``app/core/permission.py`` 的 ``_filter_by_data_scope`` 第一句就是
``if not hasattr(self.model, "created_id"): return None`` —— 而 ``None`` 在底座
语义里是「**不受限**」（超管 / data_scope=全部 的同一支）。事件表若没有
``created_id``，案件可见性条件会整条失效 → **顾问 A 能读到顾问 B 的案件时间轴**。
继承 ``UserMixin`` 后，底座判定照常生效，事件查询再叠加「案件可见」维度
（见 ``case/event_service.py``）。

**为什么没有 ``uuid``**：``uuid`` 属于 ``ModelMixin``。事件行不参与任何业务对象的
外键引用（没有任何表指向事件），一个自增主键足够；带 ``uuid`` 反而要求全局唯一索引，
对一张只追加的流水表是纯成本。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import JSONType, UserMixin


class CoachCaseEventModel(UserMixin):
    """辅导案件事件（只追加）。

    字段说明：
    - ``case_id``：所属案件。**可见性维度** —— 事件的可见性随案件走
      （``case_id ∈ 可见案件``），与诊断报告 / 漏洞 / 反馈同一口径；
    - ``event_type``：事件类型字面量（如 ``case.stage_changed`` / ``diagnosis.completed``）；
    - ``payload``：事件载荷（JSON）。**只装系统派生的事实**（阶段 from/to、
      报告 ID、方法论版本号），不装用户自由文本 —— 事件的可见性随案件走，
      但仍按「最小必要」原则只存事实；
    - ``actor_id``：触发人（可空 —— 系统触发的事件没有具体人）；
    - ``occurred_at``：发生时间（与写入时间可能不同：补录的历史事件按发生时间排）。
      **同时**有 Python 侧 ``default`` 与数据库侧 ``server_default=now()`` ——
      绕过 ORM 直接 INSERT 的路径（如数据修复脚本）也能拿到默认值，不会被 NOT NULL 拒掉。
    """

    __tablename__: str = "coach_case_event"
    __table_args__: dict[str, str] = {"comment": "辅导案件事件流(只追加)"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID(可见性维度)")
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, comment="事件类型")
    payload: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="事件载荷(JSON)")
    actor_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="触发人ID")
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        nullable=False,
        comment="发生时间",
    )
