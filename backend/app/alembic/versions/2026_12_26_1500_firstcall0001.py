"""coach 首轮深度沟通（材料 + 要点快照）

Revision ID: firstcall0001
Revises: f4e8d1a76b32
Create Date: 2026-12-26 15:00:00.000000

新增两张表：

- ``coach_first_call_material``：顾问录入的网搜 / 内线 / 市场材料
  （类型、标题、出处链接、正文、可信度、采集时间）；
- ``coach_first_call_brief``：首轮深度沟通要点快照（``brief_json`` 存对齐后的完整结构，
  ``version`` 同案件严格递增并由组合唯一约束兜底，``status`` 0 草稿 / 1 已确认）。

两张表都带 ``case_id``（可见性随案件维度走，与事件 / 轮次 / 沟通 / 提纲同一口径），
且都带 ``created_id``（底座 data_scope 判定需要它，否则案件可见性条件整条失效）。

不建 FK 约束（匿名 FK 跨方言渲染不可靠），与 coach 其余表风格一致。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "firstcall0001"
down_revision: str | None = "f4e8d1a76b32"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """建两张首轮深度沟通表。

    返回:
    - None。
    """
    op.create_table(
        "coach_first_call_material",
        sa.Column(
            "case_id",
            sa.Integer(),
            nullable=False,
            comment="所属案件ID(可见性维度)",
        ),
        sa.Column(
            "source_type",
            sa.String(length=16),
            nullable=False,
            comment="材料类型(web_person网搜个人 web_company网搜公司 market市场反馈 internal内线/转介绍 other其他)",
        ),
        sa.Column("title", sa.String(length=128), nullable=False, comment="材料标题"),
        sa.Column("url", sa.String(length=512), nullable=True, comment="出处链接"),
        sa.Column("content", sa.Text(), nullable=False, comment="材料正文"),
        sa.Column("credibility", sa.String(length=8), nullable=False, comment="可信度(高/中/低)"),
        sa.Column("collected_at", sa.String(length=32), nullable=True, comment="采集时间(自由文本)"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_first_call_material")),
        comment="首轮深度沟通材料(网搜/内线)",
    )
    with op.batch_alter_table("coach_first_call_material", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_source_type"), ["source_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_material_uuid"), ["uuid"], unique=True)

    op.create_table(
        "coach_first_call_brief",
        sa.Column(
            "case_id",
            sa.Integer(),
            nullable=False,
            comment="所属案件ID(可见性维度)",
        ),
        sa.Column("version", sa.Integer(), nullable=False, comment="同案件版本号(严格递增)"),
        sa.Column("status", sa.Integer(), nullable=False, comment="状态(0草稿 1已确认)"),
        sa.Column("brief_json", sa.Text(), nullable=False, comment="要点快照(JSON)"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_first_call_brief")),
        sa.UniqueConstraint("case_id", "version", name="uq_coach_first_call_brief_case_version"),
        comment="首轮深度沟通要点快照",
    )
    with op.batch_alter_table("coach_first_call_brief", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_uuid"), ["uuid"], unique=True)
        batch_op.create_index(batch_op.f("ix_coach_first_call_brief_version"), ["version"], unique=False)


def downgrade() -> None:
    """回滚两张首轮深度沟通表。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_first_call_brief", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_version"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_uuid"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_status"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_created_time"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_brief_case_id"))
    op.drop_table("coach_first_call_brief")

    with op.batch_alter_table("coach_first_call_material", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_uuid"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_source_type"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_created_time"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_first_call_material_case_id"))
    op.drop_table("coach_first_call_material")
