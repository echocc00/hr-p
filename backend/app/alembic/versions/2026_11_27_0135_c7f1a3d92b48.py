"""coach_rubric_version 加 manifest 列

Revision ID: c7f1a3d92b48
Revises: e3547b0f02c7
Create Date: 2026-11-27 01:35:00.000000

给方法论版本表加一列 ``manifest``：存**该版本编译出的技能包清单**
（维度 key / 名称 / 权重 / 摘要 / **每维度真实 token 数** + 合计）。

**为什么要存**：装载预算（单次装载的方法论 token 预算）按清单算 ——
清单不落库，事后就答不出「当时按多少 token 的方法论判的」，
也没法在接口上核对预算口径。

``manifest`` 用 ``JSONB().with_variant(JSON(), "sqlite", "mysql")`` ——
与底座 ``app.core.base_model.JSONType`` 逐字一致（PG 用 JSONB，SQLite/MySQL 降级为 JSON）。
这里**不 import 底座代码**：历史迁移不该依赖会变的应用代码，故内联同样的 variant 写法。

**可空**：清单功能之前发布的版本没有清单，保持 NULL（存量行为不变）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "c7f1a3d92b48"
down_revision: str | None = "e3547b0f02c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coach_rubric_version",
        sa.Column(
            "manifest",
            JSONB().with_variant(sa.JSON(), "sqlite", "mysql"),
            nullable=True,
            comment="技能包清单(含每维度真实token数)",
        ),
    )


def downgrade() -> None:
    op.drop_column("coach_rubric_version", "manifest")
