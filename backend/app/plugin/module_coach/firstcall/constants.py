"""首轮深度沟通（firstcall）的常量与模板 v1 逐字常量。

**模板 v1 是唯一事实来源**：``docs/双三角/模板-首轮深度沟通要点-v1.md`` 里的
10 个动力点 + 10 个阻力点 + 收尾必确认四项，在这里逐字抄录为常量 ——
提示词按它渲染、服务端按它强制对齐（缺 / 多 / 重复 / 未知 key → 502）。
逐字一致性由 ``tests/test_coach_firstcall_prompt.py::test_template_points_match_v1_doc``
直接读文档比对守护（防止手抄漂移）。

**为什么名称也由服务端覆盖**：模型可以回写 ``name``，但「点是哪一个」只能以模板为准
（模型改个名字不改变它是 M1，但会让顾问看到的清单与模板对不上）。
"""

from __future__ import annotations

# ── 模板 v1：10 个动力点（key 稳定，name 逐字对齐模板）────────────────────
MOTIVATION_POINTS: tuple[tuple[str, str], ...] = (
    ("M1", "薪酬与物质回报（钱）"),
    ("M2", "职级、头衔与管理幅度（名）"),
    ("M3", "职业发展空间与晋升通道"),
    ("M4", "平台与公司质量升级"),
    ("M5", "业务赛道与转型诉求"),
    ("M6", "能力成长与挑战"),
    ("M7", "当下推力：公司或业务变动（合并 / 收缩 / 监管 / 组织调整）"),
    ("M8", "当下推力：与上级关系 / 团队氛围 / 内耗"),
    ("M9", "稳定性与生活平衡（城市 / 强度 / 家庭）"),
    ("M10", "市场验证、同辈比较与时间窗口"),
)

# ── 模板 v1：10 个阻力点 ─────────────────────────────────────────────────
RESISTANCE_POINTS: tuple[tuple[str, str], ...] = (
    ("R1", "薪酬落差 / 涨幅有限 / 总包结构"),
    ("R2", "职级 / 汇报线 / 平台品牌可能降级"),
    ("R3", "舒适区与沉没成本"),
    ("R4", "市场与外部环境风险感知"),
    ("R5", "家庭 / 地域 / 城市绑定"),
    ("R6", "时间精力 / 工作强度与通勤"),
    ("R7", "能力焦虑与转型不确定性"),
    ("R8", "人际关系与愧疚（领导信任 / 团队情谊）"),
    ("R9", "合约 / 手续 / 制度约束（竞业、保密、期权、编制、资格、服务期）"),
    ("R10", "决策拖延、家人意见与观望心态"),
)

# ── 模板 v1 §5.1：收尾必确认四项 ─────────────────────────────────────────
CLOSING_CHECKS: tuple[tuple[str, str], ...] = (
    ("C1", "可入职时间点"),
    ("C2", "决策人 / 决策链"),
    ("C3", "在面机会（含优先级与时间表）"),
    ("C4", "薪酬：当前值 / 期望区间 / 让步边界"),
)

# 20 个动力/阻力点的 key 全集（PATCH 校验用）
POINT_KEYS: frozenset[str] = frozenset(
    [key for key, _ in MOTIVATION_POINTS] + [key for key, _ in RESISTANCE_POINTS]
)

# ── 判定口径（三档，AI 不自动判命中/排除）─────────────────────────────────
VERDICTS: tuple[str, ...] = ("命中", "排除", "待确认")
DEFAULT_VERDICT: str = "待确认"

STRENGTHS: tuple[str, ...] = ("强", "中", "弱")
DEFAULT_STRENGTH: str = ""

# ── 依据状态 ─────────────────────────────────────────────────────────────
BASIS_PENDING_TEXT: str = "待核实"
BASIS_VERIFIED_TEXT: str = "有依据"

# ── 材料类型 / 可信度 ─────────────────────────────────────────────────────
SOURCE_TYPES: tuple[str, ...] = ("web_person", "web_company", "market", "internal", "other")
SOURCE_TYPE_LABELS: dict[str, str] = {
    "web_person": "网搜·个人",
    "web_company": "网搜·公司",
    "market": "市场反馈",
    "internal": "内线/转介绍",
    "other": "其他",
}
CREDIBILITIES: tuple[str, ...] = ("高", "中", "低")
DEFAULT_CREDIBILITY: str = "中"

# ── 职业问题类型 / 本次通话目标（模板 v1 §1.2 单选枚举）───────────────────
CAREER_PROBLEM_TYPES: tuple[str, ...] = (
    "职业转型",
    "跃迁到更高价值场景",
    "公司合并/变动导致的被迫求职",
    "正常看机会",
    "其他",
)
CALL_GOALS: tuple[str, ...] = ("直接推荐", "先建深度链接", "边聊边判断")

# ── 缺料固定文案（提示词里显式写出，不许模型自己编）───────────────────────
NO_RESUME_TEXT: str = "暂无简历"
NO_MATERIALS_TEXT: str = "暂无网搜材料"
NO_JD_TEXT: str = "暂无岗位JD"

# ── 长度上限（防止提示词爆长；材料入库校验口径）───────────────────────────
MATERIAL_CONTENT_MAX_CHARS: int = 8000
MATERIAL_TITLE_MAX_CHARS: int = 128
RESUME_PROMPT_MAX_CHARS: int = 6000
JD_PROMPT_MAX_CHARS: int = 4000

# 版本状态（0 草稿 / 1 已确认）
BRIEF_STATUS_DRAFT: int = 0
BRIEF_STATUS_CONFIRMED: int = 1
