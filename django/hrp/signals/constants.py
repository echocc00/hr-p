# ruff: noqa: RUF002
"""signals 模块常量：上限、协议版本、状态标签。"""

from __future__ import annotations

PROMPT_VERSION = "lead_judgment/v1"
SCHEMA_VERSION = "lead_output/v1"

RAW_MATERIAL_MAX = 20_000
CONTEXT_MAX = 4_000
JUDGMENT_AT_MAX = 50
TITLE_MAX = 200
COMPANY_MAX = 200
NOTE_MAX = 2_000
FEEDBACK_MAX = 4_000
ERROR_MAX = 300
JUDGMENT_CONTEXT_MAX = 2_000
JUDGMENT_AT_HASH_SOURCE_SUFFIX = ""

STATE_LABELS: dict[str, str] = {
    "new": "未判断",
    "pending_review": "待审核",
    "needs_revision": "需修订",
    "failed": "判断失败",
    "adopted": "已采纳",
    "rejected": "已驳回",
}

RUN_STATUS_LABELS: dict[str, str] = {
    "generated_pending_review": "待审核",
    "needs_revision": "需修订",
    "failed": "判断失败",
}

REVIEW_STATUS_LABELS: dict[str, str] = {
    "pending": "待审核",
    "adopted": "已采纳",
    "rejected": "已驳回",
}

REVIEW_DECISIONS: tuple[str, ...] = ("adopted", "rejected")

PRIORITIES: tuple[str, ...] = ("high", "medium", "low")

SCOPE_LABELS: dict[str, str] = {
    "in_scope": "范围内",
    "out_of_scope": "范围外",
    "unknown": "范围未知",
}

PURPOSE_LABELS: dict[str, str] = {
    "role": "具体岗位机会",
    "client_entry": "目标客户进入",
    "candidate_supply": "候选人供给机会",
}

ACTION_LABELS: dict[str, str] = {
    "no_active_followup": "不新增专门动作",
    "zero_investment": "当前零投入",
    "light_verify": "只核实决定性未知",
    "active_bd": "建立入口并核实合作",
    "active_delivery": "重点交付/寻访推荐",
    "limited_forward": "降寻访并条件性顺推",
    "stop_delivery": "停止当前推荐",
    "undetermined": "动作待判断",
}

ROUTE_LABELS: dict[str, str] = {
    "identify_first": "先识别公司身份",
    "evaluate_bd": "评估目标客户进入",
    "combine_roles": "合并同类岗位寻访",
    "standalone_delivery": "独立交付",
    "undetermined": "路径待判断",
}

TARGET_CUSTOMER_LABELS: dict[str, str] = {
    "target": "目标客户",
    "non_target": "非目标客户",
    "unknown": "目标客户属性未知",
}

INTERVENTION_LABELS: dict[str, str] = {
    "demand": "需求",
    "headhunter": "猎头合作",
    "supplier": "供应商准入",
    "mandate": "岗位授权",
}

INTERVENTION_STATUS_LABELS: dict[str, str] = {
    "confirmed": "已确认",
    "reported": "口述确认",
    "unknown": "未知",
    "blocked": "受限",
    "not_applicable": "不适用",
}

REASON_KIND_LABELS: dict[str, str] = {
    "source_report": "来源转述",
    "inference": "推断",
    "unknown": "未知",
}

NEXT_STEP_KIND_LABELS: dict[str, str] = {
    "material_review": "材料核实",
    "client_contact": "联系客户",
}
SOURCE_URL_MAX = 500
