"""create coach case event table

Revision ID: baff917e1b6f
Revises: 37dc2c79827d
Create Date: 2026-11-26 14:34:43.825913

辅导案件的**事件流**表（只追加）：

- ``coach_case_event``：案件上发生过的每一件事（诊断完成、阶段流转、后续的沟通轮次）。
  带 ``case_id``（NOT NULL，建索引）—— 事件的可见性随**案件**维度走
  （``case_id ∈ 可见案件``），与诊断报告 / 漏洞 / 反馈同一口径。

**这张表刻意没有** ``is_deleted`` / ``status`` / ``updated_time`` / ``uuid``：
事件只追加，没有「软删除」与「状态」这回事（底座 ``ModelMixin`` 会强制带前两者，
与只追加语义相悖，故事件模型只继承 ``UserMixin``）。
它也**必须有** ``created_id``（``UserMixin`` 提供）—— 底座 data_scope 判定见到没有
``created_id`` 的模型会判定「不受限」，那会让案件可见性条件整条失效。

``payload`` 用 ``JSONB().with_variant(JSON(), "sqlite", "mysql")`` ——
与底座 ``app.core.base_model.JSONType`` 逐字一致（PG 用 JSONB，SQLite/MySQL 降级为 JSON）。
这里**不 import 底座代码**：历史迁移不该依赖会变的应用代码，故内联同样的 variant 写法。

``occurred_at`` 同时带 ``server_default=now()``：绕过 ORM 直接 INSERT 的路径
（如数据修复脚本）也能拿到默认值，不会被 NOT NULL 拒掉（与模型上的
``server_default`` 一致）。

不建 FK 约束（匿名 FK 跨方言渲染不可靠），与 coach 其余表风格一致。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "baff917e1b6f"
down_revision: str | None = "37dc2c79827d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coach_case_event",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("case_id", sa.Integer(), nullable=False, comment="所属案件ID(可见性维度)"),
        sa.Column("event_type", sa.String(length=64), nullable=False, comment="事件类型"),
        sa.Column(
            "payload",
            JSONB().with_variant(sa.JSON(), "sqlite", "mysql"),
            nullable=True,
            comment="事件载荷(JSON)",
        ),
        sa.Column("actor_id", sa.Integer(), nullable=True, comment="触发人ID"),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, comment="发生时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_case_event")),
        comment="辅导案件事件流(只追加)",
    )
    with op.batch_alter_table("coach_case_event", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_case_event_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_event_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_event_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_event_deleted_id"), ["deleted_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("coach_case_event", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_case_event_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_event_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_event_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_event_case_id"))

    op.drop_table("coach_case_event")
