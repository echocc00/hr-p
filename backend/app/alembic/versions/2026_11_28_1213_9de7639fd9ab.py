"""诊断报告加「场景」列（A11：同号版本跨场景串味）

**背景**：``coach_diagnosis_report`` 原先**没有** ``scene`` 列 → 场景归因只能靠
「EXISTS（版本号相同、且该场景有这一版）」去**猜** → 两个场景的方法论版本号重号时
（resume v1 与 call v1 **都存在**，这是常态）**互相被算进去** → 采纳率串味、
方法论改版的效果被污染。本迁移给报告补上自己的场景。

**为什么 ``scene`` 带 ``server_default``**：老库里**已有**报告行 →
``ADD COLUMN ... NOT NULL``（无默认值）会让老行全是 NULL → 直接违反 NOT NULL →
**迁移失败**（实测：NotNullViolationError）。DDL 侧带默认值 → 老行自动补成
``'resume'``（老报告本来就是简历诊断，语义正确）。

**为什么 ``resume_id`` 改可空**：call 场景的被诊断对象是**聊天记录**，不是简历 →
没有简历可指；``round_id`` 同理（简历诊断没有轮次）。

自动生成后又**人工校正**过一处：Alembic 的 ``add_column`` 渲染**不携带**
``server_default``（``compare_server_default=True`` 时默认值差异被拆成独立的
``alter_column`` 指令，而新列没有那条指令 → 默认值丢失）→ 这里显式补上。

Revision ID: 9de7639fd9ab
Revises: 98ab9a8a670d
Create Date: 2026-11-28 12:13:54.938113

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9de7639fd9ab"
down_revision: Union[str, None] = "98ab9a8a670d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 老报告行自动补 'resume'（server_default 只在这一步起作用）
    op.add_column(
        "coach_diagnosis_report",
        sa.Column(
            "scene",
            sa.String(length=16),
            nullable=False,
            server_default="resume",
            comment="诊断场景(resume简历/call沟通记录)",
        ),
    )
    op.add_column(
        "coach_diagnosis_report",
        sa.Column(
            "round_id",
            sa.Integer(),
            nullable=True,
            comment="被诊断的沟通轮次ID(简历场景可空)",
        ),
    )
    op.alter_column(
        "coach_diagnosis_report",
        "resume_id",
        existing_type=sa.INTEGER(),
        nullable=True,
        comment="被诊断的简历ID(call场景可空)",
        existing_comment="被诊断的简历ID",
    )
    op.create_index(
        op.f("ix_coach_diagnosis_report_scene"),
        "coach_diagnosis_report",
        ["scene"],
        unique=False,
    )
    op.create_index(
        op.f("ix_coach_diagnosis_report_round_id"),
        "coach_diagnosis_report",
        ["round_id"],
        unique=False,
    )
    op.create_table_comment(
        "coach_diagnosis_report",
        comment="诊断报告",
        existing_comment="简历诊断报告",
    )


def downgrade() -> None:
    op.create_table_comment(
        "coach_diagnosis_report",
        comment="简历诊断报告",
        existing_comment="诊断报告",
    )
    op.drop_index(op.f("ix_coach_diagnosis_report_round_id"), table_name="coach_diagnosis_report")
    op.drop_index(op.f("ix_coach_diagnosis_report_scene"), table_name="coach_diagnosis_report")
    op.alter_column(
        "coach_diagnosis_report",
        "resume_id",
        existing_type=sa.INTEGER(),
        nullable=False,
        comment="被诊断的简历ID",
        existing_comment="被诊断的简历ID(call场景可空)",
    )
    op.drop_column("coach_diagnosis_report", "round_id")
    op.drop_column("coach_diagnosis_report", "scene")
