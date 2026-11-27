"""coach_case 加档案（客户信息）列

Revision ID: 9279b542ddd5
Revises: d7c3e91a5b62
Create Date: 2026-11-27 17:53:52.984076

给辅导案件主档加 10 个**档案（客户信息）**列：手机号、微信、邮箱、来源渠道、
当前公司、当前职位、期望薪资、意向强度、标签、备注。

**为什么加在这里（而不是新建档案表）**：用户 2026-11-27 定版「档案 = 案件」——
顾问维护的「一个客户的信息」与这一次求职辅导**共用同一份可见性口径**
（案件看不到就等于档案看不到，不存在「案件看不见但档案看得见」的缝）。
新建档案表则要双层数据权限 + 双层可见性 + 两套前端入口，
收益只有「一个客户同时投多个岗位」，该场景本轮不出现。

**全部可空**：建档只需姓名，其余字段都是后补的 —— 顾问往往先收到一份简历、
把人建上档，再逐步把信息填进去。**不为存量行填默认值**（存量行保持 NULL，
「未知」与「没填」在业务上不是一回事）。

**意向强度用 Integer 且建索引**：0未知 1很低 2较低 3一般 4较高 5很高。
用 Integer 而非字符串，是为了能按意向度**筛选**（「先看意向高的」），
故加索引；取值范围由 schema 层 ``ge=0, le=5`` 钉死，不靠数据库约束。

**期望薪资用自由文本**：简历与沟通里出现的写法五花八门（「30-40K」「面议」「35K×13」），
强行数字化会引入币种/期数/面议的歧义 —— 原文存下来，比猜出来的数字诚实。

**手机号 / 来源渠道 / 意向强度建索引**：这三个是顾问实际会用来筛档案的维度。

**为什么单独一条迁移**：历史迁移不可改（已在该 revision 上的库会静默漏掉这一列），
故在其后**追加**一条（链仍是单 head）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9279b542ddd5"
down_revision: str | None = "d7c3e91a5b62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """给 coach_case 加档案列。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_case", schema=None) as batch_op:
        batch_op.add_column(sa.Column("phone", sa.String(length=32), nullable=True, comment="手机号"))
        batch_op.add_column(sa.Column("wechat", sa.String(length=64), nullable=True, comment="微信"))
        batch_op.add_column(sa.Column("email", sa.String(length=128), nullable=True, comment="邮箱"))
        batch_op.add_column(sa.Column("source", sa.String(length=64), nullable=True, comment="来源渠道"))
        batch_op.add_column(sa.Column("current_company", sa.String(length=128), nullable=True, comment="当前公司"))
        batch_op.add_column(sa.Column("current_title", sa.String(length=128), nullable=True, comment="当前职位"))
        batch_op.add_column(sa.Column("expected_salary", sa.String(length=64), nullable=True, comment="期望薪资(自由文本)"))
        batch_op.add_column(
            sa.Column(
                "intention",
                sa.Integer(),
                nullable=True,
                comment="意向强度(0未知 1很低 2较低 3一般 4较高 5很高)",
            )
        )
        batch_op.add_column(sa.Column("tags", sa.String(length=256), nullable=True, comment="标签(逗号分隔)"))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=True, comment="备注"))
        batch_op.create_index(batch_op.f("ix_coach_case_intention"), ["intention"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_phone"), ["phone"], unique=False)
        batch_op.create_index(batch_op.f("ix_coach_case_source"), ["source"], unique=False)


def downgrade() -> None:
    """回滚档案列。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_case", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_case_source"))
        batch_op.drop_index(batch_op.f("ix_coach_case_phone"))
        batch_op.drop_index(batch_op.f("ix_coach_case_intention"))
        batch_op.drop_column("notes")
        batch_op.drop_column("tags")
        batch_op.drop_column("intention")
        batch_op.drop_column("expected_salary")
        batch_op.drop_column("current_title")
        batch_op.drop_column("current_company")
        batch_op.drop_column("source")
        batch_op.drop_column("email")
        batch_op.drop_column("wechat")
        batch_op.drop_column("phone")
