from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import text

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachCaseModel(ModelMixin, UserMixin):
    """辅导案件主档 —— 一个候选人的一次求职辅导过程，**同时是候选人的档案**。

    字段说明：
    - ``stage``：案件在辅导链路中的阶段（0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失）；
    - ``owner_id``：当前归属顾问。底座的 data_scope 只看「创建人」，
      案件转交后新顾问并非创建人，故额外保留归属人维度（见 ``case/scope.py``）；
    - ``data_origin``：**这份数据是业务数据还是验收数据**（business / acceptance）。
      存在的理由：验收脚本会造案件、跑诊断、写审核反馈 —— 这些反馈**与真实业务
      反馈在同一个表里**，若不标记，采纳率就分不清「AI 的判断被否得多」和
      「验收脚本按设计全否」—— 分母被测试数据撑大，指标失真（实测 229 行里
      225 行来自验收脚本，真实业务样本只剩 1 行）。
      **在案件上打标**而不是在反馈行上打标：一次验收跑出一个案件，
      其下所有 finding / report / feedback 一并归为验收数据，一处打标即可。
      只允许**管理员**在建案时标 acceptance（见 ``case/service.py``）——
      否则顾问可以把自己的数据标成验收数据来藏起来。

    **档案字段（客户信息）**：本表同时承担「候选人档案」的职责（用户决策①：
    档案 = 案件，不另建档案表）—— 联系方式、来源渠道、当前公司与职位、期望薪资、
    意向强度、标签、备注都挂在这里，与案件共用**同一套可见性口径**
    （客户信息与案件同一维度隔离，不存在「案件看不到但档案能看到」的缝）。

    **为什么全部可空**：建档只需姓名，其余字段都是**后补**的 ——
    顾问往往是先收到一份简历、把人建上档，再逐步把信息填进去。

    注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
    ``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
    """

    __tablename__: str = "coach_case"
    __table_args__: dict[str, str] = {"comment": "辅导案件主档"}

    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="候选人姓名")
    job_title: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="目标岗位")
    job_company: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="目标公司")
    jd_text: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="岗位JD原文")
    stage: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="阶段(0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失)")
    owner_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="当前归属顾问ID")
    data_origin: Mapped[str] = mapped_column(
        String(16),
        default="business",
        # ⚠️ **必须有 server_default**（同 ``diagnosis.model.scene`` 的理由）：
        # 老库里已有案件行 → 自动生成的迁移是「ADD COLUMN data_origin NOT NULL」
        # → 老行全是 NULL → 直接违反 NOT NULL → **迁移失败**。
        # DDL 侧带默认值 → 老行自动补成 'business'（存量案件本来就是业务案件，语义正确），
        # 再由迁移把**验收脚本造的**那批回填成 'acceptance'。
        server_default=text("'business'"),
        nullable=False,
        index=True,
        comment="数据来源(business业务 acceptance验收脚本)",
    )

    # ── 档案字段（客户信息）────────────────────────────────────────
    phone: Mapped[str | None] = mapped_column(String(32), default=None, nullable=True, index=True, comment="手机号")
    wechat: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="微信")
    email: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="邮箱")
    source: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="来源渠道")
    current_company: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="当前公司")
    current_title: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="当前职位")
    expected_salary: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="期望薪资(自由文本)")
    intention: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="意向强度(0未知 1很低 2较低 3一般 4较高 5很高)")
    tags: Mapped[str | None] = mapped_column(String(256), default=None, nullable=True, comment="标签(逗号分隔)")
    notes: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="备注")
