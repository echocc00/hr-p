# ruff: noqa: RUF001, RUF002, E501
"""首轮深度沟通的模板 v1 常量（唯一事实来源：docs/双三角/模板-首轮深度沟通要点-v1.md）。"""

from __future__ import annotations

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

CLOSING_CHECKS: tuple[tuple[str, str], ...] = (
    ("C1", "可入职时间点"),
    ("C2", "决策人 / 决策链"),
    ("C3", "在面机会（含优先级与时间表）"),
    ("C4", "薪酬：当前值 / 期望区间 / 让步边界"),
)

POINT_KEYS: frozenset[str] = frozenset(
    [key for key, _ in MOTIVATION_POINTS] + [key for key, _ in RESISTANCE_POINTS]
)
MOTIVATION_KEYS: tuple[str, ...] = tuple(key for key, _ in MOTIVATION_POINTS)
RESISTANCE_KEYS: tuple[str, ...] = tuple(key for key, _ in RESISTANCE_POINTS)
CLOSING_KEYS: tuple[str, ...] = tuple(key for key, _ in CLOSING_CHECKS)

VERDICTS: tuple[str, ...] = ("命中", "排除", "待确认")
DEFAULT_VERDICT: str = "待确认"
STRENGTHS: tuple[str, ...] = ("强", "中", "弱")
DEFAULT_STRENGTH: str = ""

BASIS_PENDING_TEXT: str = "待核实"
BASIS_VERIFIED_TEXT: str = "有依据"

SOURCE_TYPES: tuple[str, ...] = (
    "web_person",
    "web_company",
    "market",
    "internal",
    "social_platform",
    "other",
)
SOURCE_TYPE_LABELS: dict[str, str] = {
    "web_person": "网搜·个人",
    "web_company": "网搜·公司",
    "market": "市场反馈",
    "internal": "内线/转介绍",
    "social_platform": "社交平台",
    "other": "其他",
}
CREDIBILITIES: tuple[str, ...] = ("高", "中", "低")
DEFAULT_CREDIBILITY: str = "中"

CAREER_PROBLEM_TYPES: tuple[str, ...] = (
    "职业转型",
    "跃迁到更高价值场景",
    "公司合并/变动导致的被迫求职",
    "正常看机会",
    "其他",
)
CALL_GOALS: tuple[str, ...] = ("直接推荐", "先建深度链接", "边聊边判断")

NO_RESUME_TEXT: str = "暂无简历"
NO_MATERIALS_TEXT: str = "暂无网搜材料"
NO_JD_TEXT: str = "暂无岗位JD"

MATERIAL_CONTENT_MAX_CHARS: int = 8000
MATERIAL_TITLE_MAX_CHARS: int = 128
RESUME_PROMPT_MAX_CHARS: int = 6000
JD_PROMPT_MAX_CHARS: int = 4000

NODE_LABELS: dict[str, str] = {
    "resume_analysis": "简历分析",
    "web_research": "网搜事实",
    "analysis": "动力/阻力分析",
    "talking_points": "沟通要点",
    "script": "结构化话术",
}
NODE_ORDER: tuple[str, ...] = (
    "resume_analysis",
    "web_research",
    "analysis",
    "talking_points",
    "script",
)
