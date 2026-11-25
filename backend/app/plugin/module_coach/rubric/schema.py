"""方法论引擎的 Pydantic 模型。

三个核心模型对应「方法论资产」的三层语义：

- ``RubricCriterion``：**档位** —— 某一维度上「多算几分」长什么样；
- ``RubricDimension``：**维度** —— 猎头方法论里的一个评判角度（带权重与出处）；
- ``RubricSnapshot``：**快照** —— 某场景某版本的完整评判依据（AI 判分的输入）。

``source_ref`` 必填：AI 的每条判断都要能回引到方法论原文出处，
否则「AI 跑的是你的方法论」这句话无法验证（见 docs/wheel-first-方案-20261125.md §4.5）。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr

# 方法论场景取值：必须与 rubric/<scene>/ 目录名严格对应（loader 靠目录名定位场景）
RUBRIC_SCENES: tuple[str, ...] = ("resume", "call")

# 版本状态：1 = 当前生效；0 = 历史版本（旧版本发布后自动置 0）
RUBRIC_STATUS_ACTIVE: int = 1
RUBRIC_STATUS_HISTORY: int = 0


class RubricCriterion(BaseModel):
    """评判档位。

    字段说明：
    - ``level``：档位分值（同一维度内不同档位可自定义序号）；
    - ``desc``：该档位的判定描述；
    - ``evidence_hint``：取证提示（AI 判断时要找的证据形态），可空。
    """

    level: int = Field(..., description="档位分值")
    desc: str = Field(..., min_length=1, description="该档位的判定描述")
    evidence_hint: str | None = Field(default=None, description="取证提示（AI 要找的证据形态）")


class RubricDimension(BaseModel):
    """评判维度。

    字段说明：
    - ``key``：机器可读的维度标识（跨版本稳定，diff 靠它对齐）；
    - ``name``：人读的维度名称；
    - ``weight``：权重（**同一场景下所有维度权重之和必须为 1.0**）；
    - ``criteria``：各档位判定标准（至少一条）；
    - ``source_ref``：方法论原文出处（必填）。
    """

    key: str = Field(..., min_length=1, description="维度标识")
    name: str = Field(..., min_length=1, description="维度名称")
    weight: float = Field(..., gt=0, description="权重（场景内所有维度之和为 1.0）")
    criteria: list[RubricCriterion] = Field(..., min_length=1, description="各档位判定标准")
    source_ref: str = Field(..., min_length=1, description="方法论原文出处（必填）")


class RubricSnapshot(BaseModel):
    """方法论快照 —— AI 判分依据的完整形态。

    ``checksum`` 是方法论文件的内容指纹（sha256 前 16 位），
    由 loader 在加载文件时计算；纯文本解析（``parse_rubric_yaml``）拿不到文件，
    故默认为空串。
    """

    scene: str = Field(..., min_length=1, description="场景(resume|call)")
    version: int = Field(..., ge=1, description="方法论版本号")
    dimensions: list[RubricDimension] = Field(..., min_length=1, description="评判维度")
    checksum: str = Field(default="", description="内容指纹(sha256 前16位)")


class RubricPublishSchema(BaseModel):
    """发布请求模型。

    ``file_path`` 是**相对方法论根目录**的路径（如 ``resume/v1.yaml``）；
    服务层会把它限定在方法论根目录内，不允许借发布接口读目录外的文件。
    """

    scene: str = Field(..., min_length=1, description="场景(resume|call)")
    file_path: str = Field(..., min_length=1, description="方法论文件路径(相对 RUBRIC_DIR，如 resume/v1.yaml)")


class RubricVersionOutSchema(BaseSchema):
    """方法论版本记录（列表项）。"""

    model_config = ConfigDict(from_attributes=True)

    scene: str = Field(..., description="场景(resume|call)")
    version: int = Field(..., description="方法论版本号")
    status: int = Field(..., description="状态(1生效 0历史)")
    file_path: str = Field(..., description="方法论文件相对路径")
    checksum: str = Field(..., description="内容指纹(sha256 前16位)")
    published_at: DateTimeStr | None = Field(default=None, description="发布时间")
    published_by: int | None = Field(default=None, description="发布人ID")


class RubricOutSchema(RubricVersionOutSchema):
    """发布结果 —— 版本记录 + 当时生效的方法论内容。

    发布方需要「看到自己发布了什么」，故返回体带完整维度快照。
    """

    dimensions: list[RubricDimension] = Field(default_factory=list, description="该版本的方法论维度")


class RubricDimensionDiff(BaseModel):
    """维度级差异。"""

    key: str = Field(..., description="维度标识")
    name: str = Field(..., description="维度名称")
    weight_before: float | None = Field(default=None, description="变更前权重")
    weight_after: float | None = Field(default=None, description="变更后权重")
    source_ref_before: str | None = Field(default=None, description="变更前出处")
    source_ref_after: str | None = Field(default=None, description="变更后出处")
    criteria_before: list[RubricCriterion] = Field(default_factory=list, description="变更前档位")
    criteria_after: list[RubricCriterion] = Field(default_factory=list, description="变更后档位")


class RubricDiffSchema(BaseModel):
    """两个方法论版本的差异。

    用途：方法论升级后要能回答「这次改了什么」——对应「v2 vs v3 采纳率对比」的前提。
    """

    scene: str = Field(..., description="场景(resume|call)")
    from_version: int = Field(..., description="对比基准版本")
    to_version: int = Field(..., description="对比目标版本")
    added: list[str] = Field(default_factory=list, description="新增维度 key")
    removed: list[str] = Field(default_factory=list, description="删除维度 key")
    changed: list[RubricDimensionDiff] = Field(default_factory=list, description="发生变化的维度")
    unchanged: list[str] = Field(default_factory=list, description="未变化的维度 key")
