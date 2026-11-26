"""coach 沟通提纲

Revision ID: 72b3c1be3707
Revises: c7f1a3d92b48
Create Date: 2026-11-27 02:10:00.000000

「沟通前准备」这一步的落库表 ``coach_call_prep``：一次沟通的**提纲**
（本次目标 / 必问清单 / 建议话术 / 风险预警 / 收尾确认项）。

设计要点：

- **案件下游表**：带 ``case_id``（NOT NULL，建索引）——
  可见性随**案件**维度走（``case_id ∈ 可见案件``），
  与事件 / 轮次 / 沟通三张表同一口径（Task 1 · D-4：兜底走案件维度，不走创建人维度）。
- **``round_id``**：提纲落在**某一轮**上（轮次是「一次沟通」的容器）。
- **``rubric_version``**：装配本次提纲所用的方法论版本号 —— 方法论会改，
  只记版本号事后解释不了「当时按哪一版**内容**问的」。
- 五段都是 **Text**：猎头直接照着念的话术与清单，按行存、按行读。

**必须带 ``created_id``**（底座 ``UserMixin`` 提供）—— 底座
``app/core/permission.py`` 的 ``_filter_by_data_scope`` 见到没有 ``created_id``
的模型会判定「不受限」→ 案件可见性条件整条失效 → 顾问 A 能读到顾问 B 的提纲。

不建 FK 约束（匿名 FK 跨方言渲染不可靠），与 coach 其余表风格一致。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "72b3c1be3707"
down_revision: str | None = "c7f1a3d92b48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coach_call_prep",
        sa.Column("case_id", sa.Integer(), nullable=False, comment="所属案件ID(可见性维度)"),
        sa.Column("round_id", sa.Integer(), nullable=False, comment="所属轮次ID"),
        sa.Column("rubric_version", sa.Integer(), nullable=False, comment="装配本次提纲所用方法论版本号"),
        sa.Column("goals", sa.Text(), nullable=False, comment="本次目标"),
        sa.Column("must_ask", sa.Text(), nullable=False, comment="必问清单"),
        sa.Column("talking_points", sa.Text(), nullable=False, comment="建议话术"),
        sa.Column("risks", sa.Text(), nullable=False, comment="风险预警"),
        sa.Column("closings", sa.Text(), nullable=False, comment="收尾确认项"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_call_prep")),
        comment="沟通前准备提纲",
    )
    with op.batch_alter_table("coach_call_prep", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_call_prep_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_round_id"), ["round_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_rubric_version"), ["rubric_version"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_call_prep_uuid"), ["uuid"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("coach_call_prep", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_uuid"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_rubric_version"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_round_id"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_id"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_created_time"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_call_prep_case_id"))

    op.drop_table("coach_call_prep")
