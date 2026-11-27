"""coach_resume 加结构化抽取结果列

Revision ID: 563df0e838f7
Revises: 9279b542ddd5
Create Date: 2026-11-27 17:57:33.014112

给简历表加三列：``structure_json``（抽取结果原文）、``structure_status``（抽取状态）、
``structure_error``（失败原因）。

**为什么抽取结果存在简历上、不直接写档案**（用户 2026-11-27 决策② / N2）：
AI 抽出的信息先落「待确认」区，顾问显式「应用」才写档案、且**只填空位** ——
AI 一手改客户信息出错时，主数据不会被污染。

**``structure_status`` 用「先带默认值、后删默认」加 NOT NULL**：
直接 ``ADD COLUMN ... NOT NULL``（无默认值）会在**有存量行**的库上直接炸
（PostgreSQL 报 ``column contains null values``）——
自动生成的迁移就是这么写的，本迁移把它改对：

1. 先加列并带 ``server_default='0'`` → 存量行自动回填「未抽取」；
2. 再 ``DROP DEFAULT`` → 之后新行必须显式给值，脏数据进不来。

**为什么不干脆留 NULL**：``structure_status`` 是状态位，「没设过」与「未抽取」不是一回事；
留 NOT NULL + 默认 0 语义更干净。**存量行一律是 0（未抽取）** ——
旧简历本来就没抽过。

**为什么加索引**：档案页要按「哪些简历还没抽出结果」筛，状态位是热列。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "563df0e838f7"
down_revision: str | None = "9279b542ddd5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 抽取状态：0未抽取 1已抽取 2抽取失败（与 resume/schema.py 同口径）
STRUCTURE_STATUS_NOT_EXTRACTED = 0


def upgrade() -> None:
    """给 coach_resume 加结构化抽取结果列。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_resume", schema=None) as batch_op:
        batch_op.add_column(sa.Column("structure_json", sa.Text(), nullable=True, comment="结构化抽取结果原文(JSON)"))
        # 先带 server_default 加 NOT NULL 列：存量行自动回填「未抽取」
        batch_op.add_column(
            sa.Column(
                "structure_status",
                sa.Integer(),
                nullable=False,
                server_default=str(STRUCTURE_STATUS_NOT_EXTRACTED),
                comment="结构化抽取状态(0未抽取 1已抽取 2抽取失败)",
            )
        )
        batch_op.add_column(sa.Column("structure_error", sa.String(length=512), nullable=True, comment="结构化抽取失败原因"))
        batch_op.create_index(batch_op.f("ix_coach_resume_structure_status"), ["structure_status"], unique=False)

    # server_default 只用来回填存量行，之后删掉 → 新行必须显式给值
    op.alter_column("coach_resume", "structure_status", server_default=None)


def downgrade() -> None:
    """回滚结构化抽取结果列。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_resume", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_resume_structure_status"))
        batch_op.drop_column("structure_error")
        batch_op.drop_column("structure_status")
        batch_op.drop_column("structure_json")
