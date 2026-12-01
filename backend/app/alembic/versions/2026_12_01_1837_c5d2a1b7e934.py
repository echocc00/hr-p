"""轮次状态列补「4 已结束」注释（A24：轮次状态生命周期补齐）

**背景**：轮次状态新增第 5 个取值 ``4 已结束``（被下一轮接替 —— 这一轮过去了），
但 ``coach_case_round.status`` 列的 **DB 注释**仍写着旧口径
「0准备中 1沟通中 2已复盘 3已放弃」→ 存量库的 schema 文档与模型 metadata 漂移
（模型侧已改，存量库的列注释没跟上）。

**为什么连注释都要迁移**：本仓库有**模型 ↔ 库零漂移**的硬守卫
（``tests/test_migrations.py::test_bootstrap_matches_metadata``），
autogenerate 会把列注释差异也算成漂移 → 不补这条迁移，守卫在存量库升级路径上
会产出漂移文件。本条迁移把**存量库的列注释**同步到模型口径，
让「注释也是事实来源的一部分」这条纪律在库层面也成立。

**只改注释，不改列定义**：``status`` 本来就是 ``integer`` 且**没有 CHECK 约束**
（取值 0–4 全放行）→ 新取值 ``4`` 落库不需要任何 DDL 变更。
本迁移 ``downgrade`` 把注释改回旧文案，便于回滚。

Revision ID: c5d2a1b7e934
Revises: 9de7639fd9ab
Create Date: 2026-12-01 18:37:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c5d2a1b7e934"
down_revision: str | None = "9de7639fd9ab"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "coach_case_round",
        "status",
        existing_type=sa.INTEGER(),
        nullable=False,
        comment="轮次状态(0准备中 1沟通中 2已复盘 3已放弃 4已结束)",
        existing_comment="轮次状态(0准备中 1沟通中 2已复盘 3已放弃)",
    )


def downgrade() -> None:
    op.alter_column(
        "coach_case_round",
        "status",
        existing_type=sa.INTEGER(),
        nullable=False,
        comment="轮次状态(0准备中 1沟通中 2已复盘 3已放弃)",
        existing_comment="轮次状态(0准备中 1沟通中 2已复盘 3已放弃 4已结束)",
    )
