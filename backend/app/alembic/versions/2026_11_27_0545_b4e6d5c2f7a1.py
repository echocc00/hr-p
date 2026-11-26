"""coach_rubric_candidate 加 draft_yaml 列

Revision ID: b4e6d5c2f7a1
Revises: 72b3c1be3707
Create Date: 2026-11-27 05:45:00.000000

给方法论修订候选表加一列 ``draft_yaml``：存管理员**采纳**候选时产出的
**方法论草案 YAML 文本**。

**为什么要存**：草案若只在内存里生成，「审批当时返回的那份」与
「事后再取的那份」会漂移 —— 管理员评审的、后来存盘的、后来再读到的
必须是**同一份字节**。故审批时落库，读取时逐字返回。

**可空**：未审批（或被驳回）的候选没有草案，保持 NULL（存量行为不变）。

⚠️ 草案**不是发布**：它不写方法论版本表、不改生效版本 ——
方法论的生效只走管理员显式 ``POST /coach/rubric/publish``（G9）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4e6d5c2f7a1"
down_revision: str | None = "72b3c1be3707"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coach_rubric_candidate",
        sa.Column(
            "draft_yaml",
            sa.Text(),
            nullable=True,
            comment="审批产出的方法论草案YAML文本(未审批过时为空)",
        ),
    )


def downgrade() -> None:
    op.drop_column("coach_rubric_candidate", "draft_yaml")
