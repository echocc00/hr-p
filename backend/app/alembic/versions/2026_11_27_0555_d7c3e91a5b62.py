"""coach_rubric_candidate 加 reject_note 列

Revision ID: d7c3e91a5b62
Revises: b4e6d5c2f7a1
Create Date: 2026-11-27 05:55:00.000000

给方法论修订候选表加一列 ``reject_note``：存管理员**驳回**候选时填的**驳回理由**。

**为什么必须存**：brief 明写「驳回**必须**填理由」—— 理由若不落库，
这条要求就只剩形式：填了就没了，方法论团队也永远学不到「这条建议为什么被否」。

**与裁决 P 不冲突**：裁决 P 禁的是候选表承载**猎头**的用户自由文本
（候选表不套 data_scope，猎头原话放进来即跨用户泄露）；
而驳回理由是**管理员**对全局方法论资产的判断 —— 与「谁可以发布方法论」同一信任层。

**为什么单独一条迁移**：``draft_yaml`` 那条迁移（``b4e6d5c2f7a1``）**已提交且已应用**
到若干库 —— 改写已发布的历史迁移会让「已在该 revision 上的库」**静默漏掉**这一列。
历史迁移不可改，故在其后**追加**一条（链仍是单 head）。

**可空**：未驳回（或被采纳）的候选没有驳回理由，保持 NULL（存量行为不变）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7c3e91a5b62"
down_revision: str | None = "b4e6d5c2f7a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coach_rubric_candidate",
        sa.Column(
            "reject_note",
            sa.Text(),
            nullable=True,
            comment="驳回理由(管理员填写)",
        ),
    )


def downgrade() -> None:
    op.drop_column("coach_rubric_candidate", "reject_note")
