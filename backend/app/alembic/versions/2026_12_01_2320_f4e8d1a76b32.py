"""coach_case 加 data_origin 列 + 回填验收数据

Revision ID: f4e8d1a76b32
Revises: c5d2a1b7e934
Create Date: 2026-12-01 23:20:00.000000

给辅导案件主档加一列 ``data_origin``（business / acceptance），把**验收脚本造的数据**
与**真实业务数据**在库层面分开。

**为什么必须分**

采纳率是本项目唯一在跑的效果指标（方案 §1.1 成功标准：采纳率 ≥ 60% → 付费转化率）。
但验收脚本（``scripts/verify_skeleton_flow.sh``）会造案件、跑诊断、写审核反馈，
这些反馈与真实业务反馈**落在同一张表**（``coach_feedback``），而且脚本按设计
「逐条不采纳」（金路径第 ⑥ 步）—— 于是：

- 分母被撑大：实测 229 行反馈里 **225 行来自验收脚本**，真实业务样本只剩 4 行；
- 分子被写脏：其中 3 行「采纳」是脚本自测**采纳路径**造的，不是顾问的判断；
- 而接口还返回 ``sample_sufficient=true``（样本量 229 ≥ 门槛 20）——
  **样本「充足」，但样本几乎全部无效。**

分不清「AI 的判断被否得多」和「验收脚本按设计全否」，这个指标就没法用来做决策。

**为什么打在案件上而不是反馈行上**

一次验收跑出一个案件，其下的 finding / report / feedback 一并归为验收数据。
在案件上打一处标，聚合时用 ``EXISTS`` 关联即可（与已有的 ``_scene_attribution``
同款写法：不 JOIN，避免求和翻倍）。

**回填依据（一次性、可审计）**

存量案件靠两个**互相独立**的特征认：

1. 案件名形如 ``验收候选人-<RUN_TAG>`` —— 验收脚本第 ④ 步建案时的固定命名；
2. 其反馈行的 ``reason`` 形如 ``HRP-ACCEPT-<RUN_TAG>`` —— 脚本第 ⑥ 步写的标记串。

实测两个特征圈出**完全相同**的 225 行反馈 / 76 个案件，互为佐证。
迁移用特征 1（案件名）回填 —— 它在案件表上，一次 UPDATE 即可，不必碰反馈表。

**为什么回填要单独一条 UPDATE 而不是靠默认值**

DDL 侧的 ``server_default='business'`` 只能把存量行补成"业务数据"。
但那 76 个验收案件**本来就是验收数据**，留在 business 里就等于隔离没做 ——
所以必须显式回填成 ``acceptance``。其余 56 个案件保持 ``business``（默认）。

**NOT NULL + server_default（不可省）**

老库里已有案件行 → 无默认值的 ADD COLUMN NOT NULL 会让老行全是 NULL →
违反 NOT NULL → **迁移失败 → 容器起不来**（本仓库在 ``scene`` 列上已踩过一次，
见 ``diagnosis/model.py`` 同款注释）。

**索引**

``data_origin`` 建索引：采纳率聚合要按它过滤，且案件量增长后过滤是热路径。

**口径不可变**

该列**不在 ``CaseUpdateSchema`` 里** —— 来源标记一旦可改，
"这条数据算不算业务数据"就成了可随时翻案的账。见 ``case/origin.py``。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4e8d1a76b32"
down_revision: str | None = "c5d2a1b7e934"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """给 coach_case 加 data_origin 列，并把存量验收案件回填成 acceptance。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_case", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "data_origin",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'business'"),
                comment="数据来源(business业务 acceptance验收脚本)",
            )
        )
        batch_op.create_index(batch_op.f("ix_coach_case_data_origin"), ["data_origin"], unique=False)

    # 回填：验收脚本造的案件（案件名形如「验收候选人-<RUN_TAG>」）
    op.execute(sa.text("UPDATE coach_case SET data_origin = 'acceptance' WHERE name LIKE '验收候选人-%'"))


def downgrade() -> None:
    """回滚 data_origin 列。

    返回:
    - None。
    """
    with op.batch_alter_table("coach_case", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coach_case_data_origin"))
        batch_op.drop_column("data_origin")
