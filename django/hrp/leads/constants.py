"""职位线索模块常量。"""

from __future__ import annotations

SOURCE_KINDS: tuple[str, ...] = (
    "paste",
    "url",
    "csv",
    "json",
    "html",
    "liepin_crawler",
)
SOURCE_KIND_LABELS: dict[str, str] = {
    "paste": "粘贴文本",
    "url": "链接导入",
    "csv": "CSV",
    "json": "JSON",
    "html": "HTML 快照",
    "liepin_crawler": "猎聘抓取",
}

STATUS_LABELS: dict[str, str] = {
    "new": "待比对",
    "pending_confirm": "待确认雇主",
    "confirmed": "已确认雇主",
    "converted": "已转案件",
    "excluded": "已排除",
}

PRIORITIES: tuple[str, ...] = ("high", "medium", "low")
PRIORITY_LABELS: dict[str, str] = {"high": "高", "medium": "中", "low": "低"}

CONFIDENCES: tuple[str, ...] = ("high", "medium", "low")
CONFIDENCE_LABELS: dict[str, str] = {"high": "高", "medium": "中", "low": "低"}
CONFIDENCE_ALIASES: dict[str, str] = {
    "高": "high",
    "high": "high",
    "中": "medium",
    "medium": "medium",
    "低": "low",
    "low": "low",
}

CANDIDATE_STATUS_LABELS: dict[str, str] = {
    "pending": "待确认",
    "confirmed": "已确认",
    "excluded": "已排除",
}

TITLE_MAX_CHARS = 200
COMPANY_MAX_CHARS = 200
DESCRIPTION_PROMPT_MAX_CHARS = 4000
MAX_SEARCH_QUERIES = 4
MAX_CANDIDATES = 5
SEARCH_RESULT_LIMIT = 5
MAX_EVIDENCE_POINTS = 6
MAX_POINT_TEXT_CHARS = 120

# 领域关键词表 用于确定性特征抽取与规则分
DOMAIN_KEYWORDS: tuple[str, ...] = (
    "期货",
    "期权",
    "证券",
    "基金",
    "量化",
    "交易",
    "风控",
    "合规",
    "清算",
    "结算",
    "衍生品",
    "投研",
    "研究员",
    "交易员",
    "分析师",
    "策略",
    "资管",
    "财富",
    "银行",
    "保险",
    "信托",
    "算法",
    "后端",
    "前端",
    "微服务",
    "分布式",
    "高并发",
    "架构",
    "数据库",
    "云原生",
    "机器学习",
    "数据分析",
    "支付",
    "账务",
    "研发",
    "测试",
    "运维",
    "安全",
    "产品",
    "运营",
    "团队管理",
)

CITY_NAMES: tuple[str, ...] = (
    "上海",
    "北京",
    "深圳",
    "广州",
    "杭州",
    "成都",
    "南京",
    "武汉",
    "苏州",
    "西安",
    "重庆",
    "天津",
    "厦门",
    "青岛",
    "郑州",
    "长沙",
    "合肥",
    "济南",
    "福州",
    "大连",
)

EDUCATION_LEVELS: tuple[str, ...] = ("博士", "硕士", "本科", "大专")

JUDGMENT_CONTEXT_PROMPT_MAX = 2_000
