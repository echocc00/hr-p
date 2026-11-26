"""方法论技能包（agentskills.io 规范）的数据模型。

技能包是**方法论的编译产物**：``rubric/<scene>/v<n>.yaml`` → ``skills/<scene>/v<n>/``，
目录形状按 agentskills.io 规范（Apache-2.0，可照抄其约定）::

    <skill>/SKILL.md              必需：YAML frontmatter + 维度索引（常驻上下文）
    <skill>/references/<key>.md   分片：每个评判维度一个文件（**只允许一层深**）
    <skill>/meta.yaml             编译元信息（场景/版本/内容指纹/维度清单/token 占位）

frontmatter 的约束分**两道闸门**，职责不重叠：

- **形状**（长度、字符集）：由 pydantic 的 ``Field`` 表达 —— 非法值在**构造时**就拒；
- **语义**（连字符结构、description 必须写清「做什么 + 何时用」）：由
  ``skill.validate_frontmatter`` 判 —— 违规抛业务异常 ``CustomException``（4xx）。

两条路都拒同一个坏名字，是刻意的冗余：模型挡住「形状」，闸门挡住「语义」，
闸门自身仍是**完整**的一遍逐条判定（不依赖模型配置）。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

# agentskills.io 规范：技能名 ≤64 字符
SKILL_NAME_MAX_LENGTH: int = 64
# agentskills.io 规范：description 1–1024 字符
SKILL_DESCRIPTION_MAX_LENGTH: int = 1024
# agentskills.io 规范：compatibility ≤500 字符
SKILL_COMPATIBILITY_MAX_LENGTH: int = 500
# agentskills.io 规范：技能名只允许小写字母、数字与连字符
# （**不首尾连字符、不连续连字符**由 validate_frontmatter 判 —— 那两条正则表达不了）
SKILL_NAME_PATTERN: str = r"^[a-z0-9-]+$"


class SkillFrontmatter(BaseModel):
    """``SKILL.md`` 的 YAML frontmatter。

    字段说明：
    - ``name``：技能名（≤64，小写字母数字与连字符）；
    - ``description``：技能描述（1–1024），**必须同时写清「做什么」与「何时用」** ——
      规范的原意是「AI 靠它判断该不该加载这个技能」；
    - ``license``：许可证标识（可空）；
    - ``compatibility``：兼容环境说明（≤500，可空）；
    - ``metadata``：附加元信息（键值均为字符串，可空）。
    """

    name: str = Field(..., min_length=1, max_length=SKILL_NAME_MAX_LENGTH, pattern=SKILL_NAME_PATTERN, description="技能名（≤64，小写字母数字与连字符）")
    description: str = Field(..., min_length=1, max_length=SKILL_DESCRIPTION_MAX_LENGTH, description="技能描述（须写清「做什么」与「何时用」）")
    license: str | None = Field(default=None, description="许可证标识")
    compatibility: str | None = Field(default=None, max_length=SKILL_COMPATIBILITY_MAX_LENGTH, description="兼容环境说明（≤500 字符）")
    metadata: dict[str, str] | None = Field(default=None, description="附加元信息（键值均为字符串）")


class SkillDimensionRef(BaseModel):
    """维度索引项。

    ``SKILL.md`` 的索引表与 ``meta.yaml`` 的维度清单**共用**这一行形状，
    保证「索引里写的」与「清单里列的」不会各说各话。

    字段说明：
    - ``summary``：一句摘要 —— 取该维度**最高档位**的判定描述（rubric 没有 summary 字段）；
    - ``tokens``：该维度分片的 token 数 —— ``compile_skill`` 出骨架时先占位 0，
      由 ``rubric.manifest.build_manifest`` 用 tiktoken 真实计数后回填。
    """

    key: str = Field(..., min_length=1, description="维度标识")
    name: str = Field(..., min_length=1, description="维度名称")
    weight: float = Field(..., gt=0, description="权重（场景内所有维度之和为 1.0）")
    summary: str = Field(..., min_length=1, description="一句摘要（取最高档位判定描述）")
    tokens: int = Field(default=0, ge=0, description="该维度分片的 token 数（骨架版占位 0，装载器回填真实计数）")


class SkillManifest(BaseModel):
    """技能包清单。

    ``checksum`` 取方法论源文件的内容指纹（sha256 前 16 位）——
    与 ``coach_rubric_version`` 的发布记录同源，便于核对「产物对应哪一版方法论」。
    """

    scene: str = Field(..., min_length=1, description="场景(resume|call)")
    version: int = Field(..., ge=1, description="方法论版本号")
    checksum: str = Field(default="", description="方法论内容指纹(sha256 前16位)")
    dimensions: list[SkillDimensionRef] = Field(default_factory=list, description="维度索引清单")
    total_tokens: int = Field(default=0, ge=0, description="全量 token 数（骨架版占位 0，装载器回填真实计数）")


class SkillCompileResult(BaseModel):
    """编译结果（``POST /coach/rubric/compile`` 的返回体）。

    路径一律**相对技能包根目录**（配置项 ``SKILLS_DIR``）—— 不外泄宿主机绝对路径（G1）。
    """

    skill_dir: str = Field(..., min_length=1, description="技能包目录（相对技能包根目录）")
    files: list[str] = Field(default_factory=list, description="产物文件清单（相对技能包根目录）")
    manifest: SkillManifest = Field(..., description="技能包清单")


class SkillCompileRequest(BaseModel):
    """编译请求（``POST /coach/rubric/compile`` 的请求体）。

    ``file_path`` 是**相对方法论根目录**的路径（如 ``resume/v1.yaml``）；
    服务层会把它限定在方法论根目录内，不允许借编译接口读目录外的文件。
    """

    scene: str = Field(..., min_length=1, description="场景(resume|call)")
    file_path: str = Field(..., min_length=1, description="方法论文件路径(相对 RUBRIC_DIR，如 resume/v1.yaml)")
