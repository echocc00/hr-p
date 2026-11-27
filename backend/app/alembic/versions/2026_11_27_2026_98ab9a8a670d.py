"""新建 coach_recording 表（Stage 2 · 语音/文字聊天记录材料）

Revision ID: 98ab9a8a670d
Revises: 563df0e838f7
Create Date: 2026-11-27 20:26:40.875636

**这张表装什么**：顾问上传的通话录音（或直接贴的文字聊天记录），以及三样加工结果 ——
转写全文、分说话人结果、AI 抽出的**沟通记录草稿**。

**为什么草稿单独存、不直接进 coach_communication**（用户 2026-11-27 决策② / N2 的同一条原则）：
AI 抽错会污染沟通事实 —— 而沟通事实是后续诊断、推进、复盘的依据。
草稿先落本表，顾问在档案页看过、点「确认」才落沟通记录（``recording/service.py::confirm``）。

**为什么材料本身必须先落库再加工**：转写或抽取失败时，录音**仍在库里**
（``status=3`` + ``error`` 记原因）—— AI 挂了不该让顾问的通话记录「消失」。

**为什么 status 单独一列**：0待处理 / 1已转写 / 2已抽取 / 3失败 ——
「转写出来了但草稿没抽出来」是常态（网关挂了），一个布尔位表达不了这四态。

**索引**：``case_id``（档案页按案件列材料）与 ``status``（筛「还没抽出草稿的」）是热列。

**不建真实 FK**：与 ``coach_case`` / ``coach_resume`` 同款约定 ——
底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为 ``ibfk_1``，跨方言不可靠；
这里用索引 + Service 层校验。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "98ab9a8a670d"
down_revision: str | None = "563df0e838f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """新建 coach_recording 表。

    返回:
    - None。
    """
    op.create_table(
        "coach_recording",
        sa.Column("case_id", sa.Integer(), nullable=False, comment="所属案件ID"),
        sa.Column("round_id", sa.Integer(), nullable=True, comment="所属轮次ID(可空)"),
        sa.Column("kind", sa.Integer(), nullable=False, comment="材料类型(0文字 1语音)"),
        sa.Column("file_name", sa.String(length=255), nullable=False, comment="原始文件名"),
        sa.Column("storage_path", sa.String(length=512), nullable=False, comment="存储适配器中的相对路径"),
        sa.Column("file_size", sa.Integer(), nullable=False, comment="文件字节数"),
        sa.Column("mime_type", sa.String(length=128), nullable=True, comment="MIME 类型"),
        sa.Column("duration_seconds", sa.Integer(), nullable=True, comment="语音时长(秒)"),
        sa.Column("transcript", sa.Text(), nullable=True, comment="转写全文"),
        sa.Column("speakers_json", sa.Text(), nullable=True, comment="分说话人结果(JSON)"),
        sa.Column("extracted_json", sa.Text(), nullable=True, comment="抽取出的沟通草稿(JSON)"),
        sa.Column("status", sa.Integer(), nullable=False, comment="处理状态(0待处理 1已转写 2已抽取 3失败)"),
        sa.Column("error", sa.String(length=512), nullable=True, comment="失败原因"),
        sa.Column("confirmed_communication_id", sa.Integer(), nullable=True, comment="确认后落下的沟通记录ID(幂等确认)"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_recording")),
        comment="聊天记录材料(录音/文字)",
    )
    with op.batch_alter_table("coach_recording", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_coach_recording_case_id"), ["case_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_recording_uuid"), ["uuid"], unique=True)


def downgrade() -> None:
    """回滚 coach_recording 表。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_recording", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_recording_uuid"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_updated_id"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_status"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_id"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_created_time"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_created_id"))
        batch_op.drop_index(batch_op.f("ix_coach_recording_case_id"))

    op.drop_table("coach_recording")
