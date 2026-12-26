"""方法论 → Agent 技能包的编译器（agentskills.io 规范）。

**人侧写作面的产出端**：方法论（``rubric/<scene>/v<n>.yaml``）是**业务资产**，
编译期把它变成规范形状的技能包（``skills/<scene>/v<n>/``）：

    <skill>/SKILL.md              frontmatter + 维度索引（常驻上下文，约百 token 量级）
    <skill>/references/<key>.md   每个评判维度一个分片（**只允许一层深**）
    <skill>/meta.yaml             场景/版本/内容指纹/维度清单/token 占位

这个形状就是**渐进式披露**：索引常驻、细节按需读入（装载与预算由 Task 5 负责）。

**编译期离线、产物入 Git**（G6：编译产物不走存储适配器；G10：方法论不含 PII）：
产物里**禁止**出现时间戳、随机值、机器名与绝对路径 ——
否则「同一份方法论编译两次字节相同」这条不变式就破了，产物也没法 diff、没法 review。
"""

from __future__ import annotations

from pathlib import Path

import yaml

from app.plugin.module_coach.common.core_adapter import CustomException

from .schema import RubricDimension, RubricSnapshot
from .skill_schema import (
    SKILL_COMPATIBILITY_MAX_LENGTH,
    SKILL_DESCRIPTION_MAX_LENGTH,
    SKILL_NAME_MAX_LENGTH,
    SkillDimensionRef,
    SkillFrontmatter,
    SkillManifest,
)

# 「何时用」关键词组 —— agentskills.io 规范要求 description 写明**何时**该用这个技能。
# 出处：agentskills.io 规范的 description 规则（须同时写清「做什么」与「何时用」）。
DESCRIPTION_WHEN_KEYWORDS: tuple[str, ...] = ("当", "何时", "适用")
# 「做什么」关键词组 —— 同上规范：description 还要写明这个技能**做什么**。
DESCRIPTION_WHAT_KEYWORDS: tuple[str, ...] = ("诊断", "评估", "分析", "评审", "检查", "生成", "编译", "整理", "解读", "对照", "打分", "产出")

# 场景 → 人读名称（description 与 SKILL.md 标题用）
SCENE_LABELS: dict[str, str] = {
    "resume": "简历",
    "call": "电话沟通",
}

# 技能包的兼容环境说明（agentskills.io 的 compatibility 字段，≤500 字符）
SKILL_COMPATIBILITY: str = "需要 coach 方法论技能装载器按需装载 references 分片；产物为 Markdown + YAML，无外部依赖与网络调用"

# 维度 key 会直接变成**文件名**（``references/<key>.md``）—— 含路径分隔符就会跳出 references/，
# 破坏「references 只允许一层深」这条规范约束，故在写盘前挡掉。
_UNSAFE_KEY_CHARS: tuple[str, ...] = ("/", "\\", "\x00")


def skill_name(scene: str, version: int) -> str:
    """技能名。

    参数:
    - scene (str): 场景（resume / call）。
    - version (int): 方法论版本号。

    返回:
    - str: 技能名（小写字母数字与连字符，≤64 字符）。
    """
    return f"coach-{scene}-v{version}"


def build_description(snapshot: RubricSnapshot) -> str:
    """构造技能描述 —— **必须同时写清「做什么」与「何时用」**。

    编译器自己生成的 description 按构造就命中两个关键词组
    （否则产物过不了自己的 ``validate_frontmatter``）。

    参数:
    - snapshot (RubricSnapshot): 方法论快照。

    返回:
    - str: 技能描述（1–1024 字符）。
    """
    label = SCENE_LABELS.get(snapshot.scene, snapshot.scene)
    return (
        f"按{label}方法论逐维度诊断与评估素材质量："
        f"当你需要对照档位标准打分、产出可执行的改进建议时，适用本技能包"
        f"（共 {len(snapshot.dimensions)} 个评判维度）。"
    )


def dimension_summary(dim: RubricDimension) -> str:
    """维度的一句摘要。

    rubric 里**没有** summary 字段 → 定版取该维度**最高档位（level 最大）**的判定描述；
    档位表为空时退回方法论出处。确定性取值，不含时间戳。

    参数:
    - dim (RubricDimension): 评判维度。

    返回:
    - str: 一句摘要。
    """
    if not dim.criteria:
        return dim.source_ref
    return max(dim.criteria, key=lambda criterion: criterion.level).desc


def render_dimension_markdown(dim: RubricDimension) -> str:
    """渲染维度的分片 markdown（``references/<key>.md``）。

    内容取 rubric 自己的措辞：维度 key、名称、权重、方法论出处与**全部**档位；
    档位带 ``evidence_hint`` 时一并输出 —— 它是 rubric 里现成的取证提示，
    丢掉即丢方法论细节。

    参数:
    - dim (RubricDimension): 评判维度。

    返回:
    - str: markdown 文本。
    """
    lines: list[str] = [
        f"# {dim.name}（{dim.key}）",
        "",
        f"- 维度 key：`{dim.key}`",
        f"- 维度名称：{dim.name}",
        f"- 权重：{dim.weight}",
        f"- 方法论出处：{dim.source_ref}",
        "",
        "## 评判档位",
        "",
    ]
    # 按 level 升序（与源文件里的书写顺序无关）→ 产物稳定、与源文件顺序解耦
    for criterion in sorted(dim.criteria, key=lambda item: item.level):
        lines.append(f"- **level {criterion.level}**：{criterion.desc}")
        if criterion.evidence_hint:
            lines.append(f"  - 取证提示：{criterion.evidence_hint}")
    lines.append("")
    return "\n".join(lines)


def validate_frontmatter(fm: SkillFrontmatter) -> None:
    """校验 frontmatter 是否满足 agentskills.io 规则。

    逐条判定（字符集与长度另有 ``SkillFrontmatter`` 的 ``Field`` 兜底，这里再判一遍，
    保证本函数自身是**完整**的一道闸门，不依赖模型配置）：
    ① name ≤64 字符，且不首尾连字符、不连续连字符；
    ② description 1–1024 字符，且**同时**写明「何时用」与「做什么」；
    ③ compatibility ≤500 字符。

    参数:
    - fm (SkillFrontmatter): 待校验的 frontmatter。

    返回:
    - None: 校验通过。

    异常:
    - CustomException: 违反 agentskills.io 规则（4xx）。
    """
    if len(fm.name) > SKILL_NAME_MAX_LENGTH:
        raise CustomException(msg=f"技能名不能超过 {SKILL_NAME_MAX_LENGTH} 字符：{fm.name}")
    if fm.name.startswith("-") or fm.name.endswith("-"):
        raise CustomException(msg=f"技能名不能以连字符开头或结尾：{fm.name}")
    if "--" in fm.name:
        raise CustomException(msg=f"技能名不能包含连续连字符：{fm.name}")

    if len(fm.description) > SKILL_DESCRIPTION_MAX_LENGTH:
        raise CustomException(msg=f"技能描述不能超过 {SKILL_DESCRIPTION_MAX_LENGTH} 字符")
    if not any(keyword in fm.description for keyword in DESCRIPTION_WHEN_KEYWORDS):
        raise CustomException(msg="技能描述必须写明「何时用」（含「当」「何时」或「适用」之一）")
    if not any(keyword in fm.description for keyword in DESCRIPTION_WHAT_KEYWORDS):
        raise CustomException(msg="技能描述必须写明「做什么」（含「诊断」「评估」等动词之一）")

    if fm.compatibility is not None and len(fm.compatibility) > SKILL_COMPATIBILITY_MAX_LENGTH:
        raise CustomException(msg=f"compatibility 不能超过 {SKILL_COMPATIBILITY_MAX_LENGTH} 字符")


def render_skill_md(frontmatter: SkillFrontmatter, snapshot: RubricSnapshot, dimensions: list[SkillDimensionRef]) -> str:
    """渲染 ``SKILL.md``（frontmatter + 维度索引表）。

    参数:
    - frontmatter (SkillFrontmatter): 技能 frontmatter。
    - snapshot (RubricSnapshot): 方法论快照。
    - dimensions (list[SkillDimensionRef]): 维度索引项。

    返回:
    - str: SKILL.md 全文。
    """
    label = SCENE_LABELS.get(snapshot.scene, snapshot.scene)
    front = yaml.safe_dump(
        frontmatter.model_dump(exclude_none=True),
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    table: list[str] = [
        "| 维度 key | 名称 | 权重 | 一句摘要 |",
        "| --- | --- | --- | --- |",
    ]
    for dim in dimensions:
        table.append(f"| `{dim.key}` | {dim.name} | {dim.weight} | {dim.summary} |")
    body = "\n".join(
        [
            f"# {label}方法论 · v{snapshot.version}",
            "",
            f"> 编译来源：`rubric/{snapshot.scene}/v{snapshot.version}.yaml`（内容指纹 `{snapshot.checksum}`）",
            "> 本文件是**索引**：维度清单常驻上下文，完整档位标准在 `references/<维度 key>.md`（**只允许一层深**）。",
            "",
            "## 何时用",
            "",
            f"- 当需要按{label}方法论评估素材质量、逐维度打分并给出改进建议时，适用本技能包。",
            "",
            "## 维度索引",
            "",
            *table,
            "",
            "## 使用方式",
            "",
            "1. 先读上表，判断**哪些维度与当前任务相关**（维度多时按需装载，不必全量读入）。",
            "2. 需要某维度细节时读 `references/<维度 key>.md` —— 该文件含该维度的权重、方法论出处与全部档位标准。",
            "",
        ]
    )
    return f"---\n{front}---\n\n{body}"


def render_meta_yaml(manifest: SkillManifest) -> str:
    """渲染 ``meta.yaml``（编译元信息）。

    参数:
    - manifest (SkillManifest): 技能包清单。

    返回:
    - str: meta.yaml 文本。
    """
    header = (
        "# 方法论技能包元信息（由 rubric 编译生成，请勿手改）\n"
        "# tokens / total_tokens：各维度分片的**真实 token 数**（tiktoken 计数，见 rubric/manifest.py）\n"
    )
    body = yaml.safe_dump(manifest.model_dump(), allow_unicode=True, sort_keys=False, default_flow_style=False)
    return header + body


def skill_file_names(snapshot: RubricSnapshot) -> list[str]:
    """技能包内的文件清单（相对技能包目录，顺序稳定）。

    与 ``compile_skill`` 的写盘口径同源 —— 写什么、报什么，只有一处定义。

    参数:
    - snapshot (RubricSnapshot): 方法论快照。

    返回:
    - list[str]: 相对文件路径列表。
    """
    return ["SKILL.md", "meta.yaml", *[f"references/{dim.key}.md" for dim in snapshot.dimensions]]


def _drop_stale_references(references_dir: Path, snapshot: RubricSnapshot) -> None:
    """删掉本次编译不再需要的旧分片（维度被删后不留残影）。

    参数:
    - references_dir (Path): references 目录。
    - snapshot (RubricSnapshot): 方法论快照。
    """
    current = {f"{dim.key}.md" for dim in snapshot.dimensions}
    for path in references_dir.glob("*.md"):
        if path.name not in current:
            path.unlink()


def _ensure_safe_dimension_key(key: str) -> None:
    """校验维度 key 能安全地当文件名用。

    维度 key 直接决定分片文件名（``references/<key>.md``）：
    含路径分隔符的 key 会把产物写到 references/ 之外，破坏「只允许一层深」的规范约束。

    参数:
    - key (str): 维度 key。

    异常:
    - CustomException: key 不是合法文件名（4xx）。
    """
    if key in {".", ".."} or any(char in key for char in _UNSAFE_KEY_CHARS):
        raise CustomException(msg=f"维度 key 不能包含路径分隔符：{key}")


def compile_skill(snapshot: RubricSnapshot, out_dir: Path) -> SkillManifest:
    """把方法论快照编译成技能包并落盘。

    产物目录：``<out_dir>/v<version>/`` —— ``out_dir`` 是**场景目录**
    （调用方给 ``SKILLS_DIR / scene``），版本目录由版本号决定。

    写入 ``SKILL.md`` + ``references/<key>.md`` + ``meta.yaml``，
    返回技能包清单。产物**只由快照决定**（无时间戳/随机值/绝对路径），
    故同一份方法论编译两次逐字节相同。

    参数:
    - snapshot (RubricSnapshot): 方法论快照。
    - out_dir (Path): 场景目录（技能包根目录下的场景层）。

    返回:
    - SkillManifest: 技能包清单。

    异常:
    - CustomException: frontmatter 不满足 agentskills.io 规则。
    - OSError: 产物落盘失败（由调用方转成业务异常）。
    """
    version_dir = Path(out_dir) / f"v{snapshot.version}"
    references_dir = version_dir / "references"
    references_dir.mkdir(parents=True, exist_ok=True)

    for dim in snapshot.dimensions:
        _ensure_safe_dimension_key(dim.key)

    dimensions: list[SkillDimensionRef] = [
        SkillDimensionRef(
            key=dim.key,
            name=dim.name,
            weight=dim.weight,
            summary=dimension_summary(dim),
            tokens=0,  # 本函数产出「骨架版」产物（token 数为 0 占位）；
            # 真实计数与 meta.yaml 回填由 rubric/manifest.py 的 build_manifest 负责
        )
        for dim in snapshot.dimensions
    ]
    manifest = SkillManifest(
        scene=snapshot.scene,
        version=snapshot.version,
        checksum=snapshot.checksum,
        dimensions=dimensions,
        total_tokens=0,  # 同上：本函数只出骨架
    )

    frontmatter = SkillFrontmatter(
        name=skill_name(snapshot.scene, snapshot.version),
        description=build_description(snapshot),
        compatibility=SKILL_COMPATIBILITY,
        metadata={"scene": snapshot.scene, "version": str(snapshot.version)},
    )
    validate_frontmatter(frontmatter)

    for dim in snapshot.dimensions:
        (references_dir / f"{dim.key}.md").write_text(render_dimension_markdown(dim), encoding="utf-8", newline="\n")
    _drop_stale_references(references_dir, snapshot)
    (version_dir / "SKILL.md").write_text(
        render_skill_md(frontmatter, snapshot, dimensions),
        encoding="utf-8",
        newline="\n",
    )
    (version_dir / "meta.yaml").write_text(render_meta_yaml(manifest), encoding="utf-8", newline="\n")
    return manifest
