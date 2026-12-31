# ruff: noqa: RUF001, RUF002, RUF003
"""触达模块常量：轮次规格、状态/渠道/可信度枚举与字段上限。"""

from __future__ import annotations

import re
from typing import Any

TARGET_STATUSES: tuple[str, ...] = (
    "new",
    "active",
    "replied",
    "phone_obtained",
    "declined",
)
TARGET_STATUS_LABELS: dict[str, str] = {
    "new": "待触达",
    "active": "触达中",
    "replied": "已回复",
    "phone_obtained": "已拿电话",
    "declined": "已拒绝",
}
STOPPED_STATUSES: tuple[str, ...] = ("replied", "phone_obtained", "declined")

CREDIBILITIES: tuple[str, ...] = ("high", "medium", "low")
CREDIBILITY_LABELS: dict[str, str] = {"high": "高", "medium": "中", "low": "低"}
CREDIBILITY_ALIASES: dict[str, str] = {
    "高": "high",
    "high": "high",
    "中": "medium",
    "medium": "medium",
    "低": "low",
    "low": "low",
}

SEQUENCE_STATUSES: tuple[str, ...] = ("draft", "confirmed", "superseded")
SEQUENCE_STATUS_LABELS: dict[str, str] = {
    "draft": "草稿",
    "confirmed": "已确认",
    "superseded": "已替代",
}

CHANNELS: tuple[str, ...] = ("email", "linkedin", "github")
CHANNEL_LABELS: dict[str, str] = {
    "email": "邮件",
    "linkedin": "领英",
    "github": "GitHub",
}

TOUCH_STATUSES: tuple[str, ...] = ("pending", "sent", "skipped")
TOUCH_STATUS_LABELS: dict[str, str] = {
    "pending": "待执行",
    "sent": "已发送",
    "skipped": "已停止",
}

EVENT_KINDS: tuple[str, ...] = ("sent", "reply", "phone_obtained", "declined")
EVENT_KIND_LABELS: dict[str, str] = {
    "sent": "已发送",
    "reply": "已回复",
    "phone_obtained": "已拿电话",
    "declined": "已拒绝",
}

LOOKUP_SOURCES: tuple[str, ...] = ("public_web", "third_party", "social")
LOOKUP_SOURCE_LABELS: dict[str, str] = {
    "public_web": "公开网页",
    "third_party": "第三方数据",
    "social": "社交检索",
}
LOOKUP_KINDS: tuple[str, ...] = ("email", "phone", "linkedin", "github", "social")
LOOKUP_KIND_LABELS: dict[str, str] = {
    "email": "邮箱",
    "phone": "电话",
    "linkedin": "领英",
    "github": "GitHub",
    "social": "社交主页",
}
LOOKUP_CANDIDATE_STATUSES: tuple[str, ...] = ("pending", "adopted", "dismissed")
LOOKUP_CANDIDATE_STATUS_LABELS: dict[str, str] = {
    "pending": "待确认",
    "adopted": "已采纳",
    "dismissed": "已忽略",
}
LOOKUP_PROVIDER_MAX = 100
LOOKUP_VALUE_MAX = 500
LOOKUP_LABEL_MAX = 200
LOOKUP_EVIDENCE_MAX = 1000
LOOKUP_MAX_PUBLIC_URLS = 5
LOOKUP_ADOPT_LABELS: dict[str, str] = {
    "email": "采纳邮箱",
    "phone": "采纳电话（标记已拿电话）",
    "linkedin": "采纳领英",
    "github": "采纳 GitHub",
    "social": "采纳社交主页",
}

NAME_MAX = 100
COMPANY_MAX = 200
POSITION_MAX = 200
EMAIL_MAX = 254
URL_MAX = 500
NOTES_MAX = 2000
PHONE_MAX = 32
FACT_TITLE_MAX = 200
FACT_CONTENT_MAX = 2000
ANGLE_MAX = 120
SUBJECT_MAX = 200
BODY_MAX = 4000
CTA_MAX = 200
MAX_BASIS = 3
EXCERPT_MAX = 160

EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
PHONE_RE = r"^[0-9+\-\s()]{3,32}$"
PHONE_MIN_DIGITS = 7
PHONE_MAX_DIGITS = 20


def is_valid_phone_number(value: str) -> bool:
    """电话号码统一校验：仅允许数字/空格/+/-/括号，且 7–20 位数字、最长 32 字符。"""
    text = (value or "").strip()
    if not text or len(text) > PHONE_MAX:
        return False
    if not re.fullmatch(PHONE_RE, text):
        return False
    digits = sum(1 for ch in text if ch.isdigit())
    return PHONE_MIN_DIGITS <= digits <= PHONE_MAX_DIGITS


# 固定 4 轮节奏（服务端生成结构，模型只填内容）
ROUND_SPECS: tuple[dict[str, Any], ...] = (
    {
        "round_no": 1,
        "day_offset": 1,
        "channel": "email",
        "goal": "初次触达",
        "angle": "用一条已确认事实切入，说明来意与价值，不群发感",
        "default_cta": "如果您愿意，回复一个方便的时间，我先发一页简要介绍。",
    },
    {
        "round_no": 2,
        "day_offset": 3,
        "channel": "social",
        "goal": "换渠道跟进",
        "angle": "领英/GitHub 短消息，轻量跟进并引用同一事实",
        "default_cta": "方便的话在这里回我一句，我发您详细一点的信息。",
    },
    {
        "round_no": 3,
        "day_offset": 5,
        "channel": "email",
        "goal": "补充价值",
        "angle": "换角度补充一条新事实或行业观察，不催问",
        "default_cta": "如果这个方向值得聊，回复一个您方便的时间。",
    },
    {
        "round_no": 4,
        "day_offset": 7,
        "channel": "email",
        "goal": "收尾轻推",
        "angle": "礼貌收尾，给出低门槛下一步并尊重对方节奏",
        "default_cta": "不打扰您，若之后想看机会，随时回我。",
    },
)

ROUND_SPEC_BY_NO: dict[int, dict[str, object]] = {
    int(spec["round_no"]): spec for spec in ROUND_SPECS
}

SEND_DISABLED_MESSAGE = (
    "邮件发送默认关闭（未启用 SMTP）。请人工外发后点击「标记已发送」，"
    "或由管理员显式配置 HRP_OUTREACH_SEND_ENABLED=1 与 SMTP 环境变量后重试。"
)
