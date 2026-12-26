"""案件数据来源标记 —— 「这是业务数据，还是验收脚本造的数据？」

**为什么需要这个口径**

采纳率是本项目唯一在跑的效果指标（方案 §1.1 成功标准：采纳率 ≥ 60% → 付费转化率）。
但验收脚本（``scripts/verify_skeleton_flow.sh``）会造案件、跑诊断、写审核反馈，
这些反馈**与真实业务反馈落在同一张表**（``coach_feedback``）里，且脚本按设计
「逐条不采纳」（第 ⑥ 步）—— 于是：

- 分母被测试数据撑大：实测 229 行反馈里 **225 行来自验收脚本**，真实业务样本只剩 4 行；
- 分子被测试数据污染：脚本里那 3 行「采纳」是脚本自测**采纳路径**造的，不是顾问的判断；
- 接口还返回 ``sample_sufficient=true``（样本量 229 ≥ 门槛 20）——
  **样本「充足」，但样本几乎全部无效**。

**为什么打标在案件上，而不是反馈行上**

一次验收跑出一个案件，其下的 finding / report / feedback 一并归为验收数据。
在案件上打一处标，聚合时用 ``EXISTS`` 关联即可 —— 与已有的 ``_scene_attribution``
同款写法（``EXISTS`` 不产生行膨胀，求和不会翻倍）。

**为什么只允许管理员标 acceptance**

若顾问能把自己的案件标成 ``acceptance``，他就能把自己的数据从采纳率里摘出去，
**指标就成了可自选的数字** —— 指标必须不可被被度量的人挑选。故该闸门复用
``RubricService.ensure_admin()``（``is_superuser`` 或启用中的 ADMIN/SUPER_ADMIN 角色）。

**口径不可变**

``data_origin`` **只在建案时设定，之后不可改**（不在 ``CaseUpdateSchema`` 里）。
理由：来源标记一旦可改，"这条数据算不算业务数据"就成了可随时翻案的账 ——
指标口径必须比数据活得久。
"""

DATA_ORIGIN_BUSINESS: str = "business"
"""真实业务数据（默认）。"""

DATA_ORIGIN_ACCEPTANCE: str = "acceptance"
"""验收脚本产生的数据（金路径 / eval 跑出来的案件）。"""

DATA_ORIGINS: frozenset[str] = frozenset({DATA_ORIGIN_BUSINESS, DATA_ORIGIN_ACCEPTANCE})
"""全部合法来源标记。"""
