"""coach 沟通轮次与沟通记录

Revision ID: e3547b0f02c7
Revises: baff917e1b6f
Create Date: 2026-11-26 16:00:51.805351

「简历诊断 → 沟通 → 多轮迭代」这条流水线的**容器**与**内容**：

- ``coach_case_round``：一轮沟通的**容器**（轮次序号、目标、状态、起止时间、小结）；
- ``coach_communication``：一轮沟通的**内容**（聊了什么、顾虑、结论、下一步）。

两张表都是**案件下游表**，都带 ``case_id``（NOT NULL，建索引）——
可见性随**案件**维度走（``case_id ∈ 可见案件``），与诊断报告 / 漏洞 / 反馈同一口径。

**两张表都必须有 ``created_id``**（底座 ``UserMixin`` 提供）—— 底座
``app/core/permission.py`` 的 ``_filter_by_data_scope`` 见到没有 ``created_id``
的模型会判定「不受限」→ 案件可见性条件整条失效 → 顾问 A 能读到顾问 B 的沟通记录。

**``coach_case_round.status`` 是轮次生命周期**（0准备中 / 1沟通中 / 2已复盘 / 3已放弃），
与底座其它表常用的「1生效 / 0历史」**不是一回事**，勿混用。

**``coach_communication`` 的写者是底座的 ``created_id``** —— 需求书里写的
``created_by`` 在底座是 UserModel 的**关系**（``app/core/base_model.py``），
不是列，故不另造同名列。

``(case_id, round_no)`` 唯一约束：轮次序号在**案件内**递增，
并发建轮次时靠它兜底（分配序号时还会对案件行加 ``SELECT ... FOR UPDATE`` 锁）。

不建 FK 约束（匿名 FK 跨方言渲染不可靠），与 coach 其余表风格一致。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3547b0f02c7"
down_revision: str | None = "baff917e1b6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coach_case_round",
        sa.Column("case_id", sa.Integer(), nullable=False, comment="所属案件ID(可见性维度)"),
        sa.Column("round_no", sa.Integer(), nullable=False, comment="轮次序号(案件内递增)"),
        sa.Column("status", sa.Integer(), nullable=False, comment="轮次状态(0准备中 1沟通中 2已复盘 3已放弃)"),
        sa.Column("goal", sa.Text(), nullable=True, comment="本轮目标"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True, comment="沟通开始时间"),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True, comment="沟通结束时间"),
        sa.Column("summary", sa.Text(), nullable=True, comment="本轮小结"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_case_round")),
        sa.UniqueConstraint("case_id", "round_no", name="uq_coach_case_round_case_round_no"),
        comment="辅导案件沟通轮次",
    )
    with op.batch_alter_table("coach_case_round", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_case_round_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_round_uuid"), ["uuid"], unique=True)

    op.create_table(
        "coach_communication",
        sa.Column("case_id", sa.Integer(), nullable=False, comment="所属案件ID(可见性维度)"),
        sa.Column("round_id", sa.Integer(), nullable=True, comment="所属轮次ID(可空)"),
        sa.Column("kind", sa.Integer(), nullable=False, comment="来源(0人工录入 1AI产出)"),
        sa.Column("goal", sa.Text(), nullable=True, comment="沟通目标"),
        sa.Column("discussed", sa.Text(), nullable=True, comment="沟通内容原文"),
        sa.Column("concerns", sa.Text(), nullable=True, comment="候选人顾虑"),
        sa.Column("outcome", sa.Text(), nullable=True, comment="沟通结论"),
        sa.Column("next_action", sa.Text(), nullable=True, comment="下一步动作"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_communication")),
        comment="辅导案件沟通记录",
    )
    with op.batch_alter_table("coach_communication", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_communication_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_kind"), ["kind"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_round_id"), ["round_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_communication_uuid"), ["uuid"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("coach_communication", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_communication_uuid"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_round_id"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_kind"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_id"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_created_time"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_communication_case_id"))

    op.drop_table("coach_communication")
    with op.batch_alter_table("coach_case_round", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_case_round_uuid"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_status"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_created_time"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_case_round_case_id"))

    op.drop_table("coach_case_round")
