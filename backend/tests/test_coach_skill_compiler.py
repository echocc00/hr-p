"""方法论技能包编译器（rubric → agentskills.io 技能包）单元测试。

守护点（Task 4 简报 Step 1 的五个用例）：

1. **产物形状**：编译后目录含 ``SKILL.md``、``meta.yaml``、每个维度一个
   ``references/<key>.md``（references 只允许一层深）；
2. **frontmatter 校验**：name 含大写/首尾连字符/连续连字符/超 64 字符一律被拒
   （抄 agentskills.io 规则）；
3. **description 语义**：必须**同时**写清「做什么」与「何时用」，缺一即拒；
4. **维度分片内容**：``references/<key>.md`` 含维度 key、名称、权重、方法论出处
   与全部 level 档位（取证提示不能丢 —— 丢掉即丢方法论细节）；
5. **幂等**：同一份 rubric 编译两次，产物**逐字节相同**（可 diff、可 review）。

另加一条守护：仓库里已入库的 ``skills/resume/v1/`` 必须与编译器当前输出逐字节一致
—— 方法论改了却忘了重编译，产物就会静默停留在旧版本。

本文件是**单元测试**：不依赖数据库、不依赖网络，用一份最小的合法 rubric 当输入。
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.plugin.module_coach.rubric.loader import RubricLoader, parse_rubric_yaml
from app.plugin.module_coach.rubric.manifest import build_manifest
from app.plugin.module_coach.rubric.schema import RubricSnapshot
from app.plugin.module_coach.rubric.service import RubricService
from app.plugin.module_coach.rubric.skill import compile_skill, render_dimension_markdown, validate_frontmatter
from app.plugin.module_coach.rubric.skill_schema import SkillFrontmatter
from app.plugin.module_coach.setting import REPO_ROOT, coach_settings

# 一份**完全合法**的方法论 YAML（权重和 1.0、每个维度带 source_ref 与 criteria）：
# 两个维度才能覆盖「多维度」这条真实形状（权重和仍是**整个场景**的约束）。
VALID_RUBRIC = textwrap.dedent("""
    scene: resume
    version: 1
    dimensions:
      - key: impact_quantification
        name: 成果量化
        weight: 0.6
        source_ref: "方法论手册 §2.3"
        criteria:
          - level: 3
            desc: 每段经历含可验证的数字
            evidence_hint: "含数字的 bullet 占比 > 80%"
          - level: 2
            desc: 部分经历含数字
          - level: 1
            desc: 全部为职责描述，无量化结果
      - key: job_alignment
        name: 岗位对齐
        weight: 0.4
        source_ref: "方法论手册 §2.4"
        criteria:
          - level: 3
            desc: 简历核心卖点与 JD 首要要求一一对应
""")

# 合法的 description：同时命中「做什么」组（诊断/评估）与「何时用」组（当/适用）。
VALID_DESCRIPTION = "按简历方法论诊断与评估素材质量：当你需要对照档位标准打分时，适用本技能包。"


def _snapshot() -> RubricSnapshot:
    """构造被编译的方法论快照。

    返回:
    - RubricSnapshot: 解析校验通过的方法论快照。
    """
    return parse_rubric_yaml(VALID_RUBRIC, "resume/v1.yaml")


def _read_tree(root: Path) -> dict[str, bytes]:
    """读出目录下全部文件的相对路径 → 字节内容。

    参数:
    - root (Path): 目录。

    返回:
    - dict[str, bytes]: 相对路径 → 文件字节（用于逐字节比对幂等性）。
    """
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class _FakeDb:
    """``AsyncSession`` 的最小替身：编译路径只读文件、不落库。"""

    async def execute(self, statement: object) -> None:
        """编译路径不查库 —— 真被调到说明服务层越界了。

        参数:
        - statement (object): SQLAlchemy 语句。

        返回:
        - None: 不返回结果。
        """
        raise AssertionError("编译路径不应访问数据库")


def test_compile_produces_skill_md_and_references(tmp_path: Path) -> None:
    """编译后目录含 SKILL.md、meta.yaml、每个维度一个 references/<key>.md。"""
    snapshot = _snapshot()
    out_dir = tmp_path / "skills" / "resume"

    manifest = compile_skill(snapshot, out_dir)

    skill_dir = out_dir / "v1"
    assert (skill_dir / "SKILL.md").is_file()
    assert (skill_dir / "meta.yaml").is_file()
    for dim in snapshot.dimensions:
        assert (skill_dir / "references" / f"{dim.key}.md").is_file()
    # references 只允许一层深：分片下面不能再有子目录
    assert not any(p.is_dir() for p in (skill_dir / "references").iterdir())

    assert manifest.scene == "resume"
    assert manifest.version == 1
    assert [dim.key for dim in manifest.dimensions] == ["impact_quantification", "job_alignment"]
    # summary = 最高档位（level 最大）的 desc
    assert manifest.dimensions[0].summary == "每段经历含可验证的数字"


@pytest.mark.parametrize(
    "bad_name",
    [
        "ResumeCoach",  # 大写
        "-resume-coach",  # 首连字符
        "resume-coach-",  # 尾连字符
        "resume--coach",  # 连续连字符
        "r" * 65,  # 超 64 字符
    ],
)
def test_frontmatter_validation_rejects_bad_name(bad_name: str) -> None:
    """name 含大写/首尾连字符/超 64 字符 → 抛错（抄 agentskills.io 规则）。

    两道闸门都算数：字符集与长度由 ``SkillFrontmatter`` 的 ``Field(pattern=...)`` 挡（构造即拒），
    连字符结构由 ``validate_frontmatter`` 挡（业务异常 ``CustomException``）—— 两条路都不放过坏名字。
    """
    with pytest.raises((ValidationError, CustomException)):
        validate_frontmatter(SkillFrontmatter(name=bad_name, description=VALID_DESCRIPTION))


def test_frontmatter_description_must_state_what_and_when() -> None:
    """description 缺「何时用」或缺「做什么」关键词 → 抛错。"""
    only_what = SkillFrontmatter(name="coach-resume-v1", description="按简历方法论诊断与评估素材质量。")
    with pytest.raises(CustomException) as exc:
        validate_frontmatter(only_what)
    assert "何时用" in str(exc.value)

    only_when = SkillFrontmatter(name="coach-resume-v1", description="当你需要一份简历改进清单时，适用本技能包。")
    with pytest.raises(CustomException) as exc:
        validate_frontmatter(only_when)
    assert "做什么" in str(exc.value)

    # 两条都写清 → 放行
    validate_frontmatter(SkillFrontmatter(name="coach-resume-v1", description=VALID_DESCRIPTION))


def test_dimension_markdown_contains_weight_and_criteria() -> None:
    """references/<key>.md 含权重与全部 level 档位。"""
    dim = _snapshot().dimensions[0]

    markdown = render_dimension_markdown(dim)

    assert "impact_quantification" in markdown
    assert "成果量化" in markdown
    assert "0.6" in markdown
    assert "方法论手册 §2.3" in markdown
    # 全部档位都在（不能只留最高档）
    assert "level 3" in markdown
    assert "level 2" in markdown
    assert "level 1" in markdown
    assert "每段经历含可验证的数字" in markdown
    assert "全部为职责描述，无量化结果" in markdown
    # 取证提示是 rubric 里现成的取证线索，丢掉即丢方法论细节
    assert "含数字的 bullet 占比 > 80%" in markdown


def test_compile_is_idempotent(tmp_path: Path) -> None:
    """同一份 rubric 编译两次，产物逐字相同（可 diff、可 review）。"""
    snapshot = _snapshot()
    first_dir = tmp_path / "first" / "resume"
    second_dir = tmp_path / "second" / "resume"

    compile_skill(snapshot, first_dir)
    compile_skill(snapshot, second_dir)

    first_tree = _read_tree(first_dir)
    second_tree = _read_tree(second_dir)
    assert first_tree == second_tree
    # 产物里不得出现时间戳/机器名/绝对路径：跨目录编译字节相同即证据
    assert first_tree, "编译产物不能为空"

    # 原地重编译同样逐字相同（覆盖写不留痕迹）
    compile_skill(snapshot, first_dir)
    assert _read_tree(first_dir) == first_tree


def test_committed_resume_skill_package_matches_compiler_output(tmp_path: Path) -> None:
    """仓库里已入库的 ``skills/resume/v1/`` 必须与编译器当前输出逐字节一致。

    编译产物是**仓库资产**（入 Git）：方法论改了却忘了重编译，产物就会静默停留在旧版本。
    这条守护让「忘了重编译」变成一次明确的失败，而不是运行期才发现的口径漂移。

    **比对对象是 ``build_manifest``**（现行编译器）而不是 ``compile_skill``：
    Task 5 起，编译器会用 tiktoken 真实计数并把真实 token 数回填进 ``meta.yaml``
    —— 入库的产物带的是真实计数，拿骨架版（0 占位）去比必然对不上。
    """
    snapshot = RubricLoader(root=REPO_ROOT / "rubric").load("resume", 1)
    out_dir = tmp_path / "skills" / "resume"

    build_manifest(snapshot, out_dir)

    committed = REPO_ROOT / "skills" / "resume" / "v1"
    assert committed.is_dir(), "仓库里缺少已编译的技能包 skills/resume/v1/"
    # 两边都按**版本目录**为根比对（否则相对路径层级不同，比的不是同一棵树）
    assert _read_tree(out_dir / "v1") == _read_tree(committed), "已入库的技能包与编译器输出不一致，请重新编译并提交"
    # 入库产物必须带**真实** token 数（不是 0 占位）
    assert "tokens: 0" not in (committed / "meta.yaml").read_text(encoding="utf-8")


async def test_service_compile_writes_skill_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """服务层编译：产物落到 ``SKILLS_DIR/<scene>/v<n>/``，返回目录、文件清单与清单体。

    路径一律**相对技能包根目录** —— 不外泄宿主机绝对路径（G1）。
    """
    rubric_root = tmp_path / "rubric"
    (rubric_root / "resume").mkdir(parents=True)
    (rubric_root / "resume" / "v1.yaml").write_text(VALID_RUBRIC, encoding="utf-8")
    skills_root = tmp_path / "skills"
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", rubric_root)
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", skills_root)

    service = RubricService(AuthSchema(user=CoreUserSchema(id=1, username="tester")), _FakeDb())
    result = await service.compile(scene="resume", file_path="resume/v1.yaml")

    assert result.skill_dir == "resume/v1"
    assert result.files[0] == "resume/v1/SKILL.md"
    assert "resume/v1/references/impact_quantification.md" in result.files
    assert result.manifest.scene == "resume"
    assert result.manifest.version == 1
    assert (skills_root / "resume" / "v1" / "SKILL.md").is_file()
    assert (skills_root / "resume" / "v1" / "meta.yaml").is_file()


async def test_service_compile_rejects_path_outside_rubric_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """编译入参的文件路径必须限定在方法论根目录内（防目录穿越）。

    拒绝理由必须是「路径越界」而不是「YAML 不合法」—— 根外的合法 YAML 同样要拒。
    """
    rubric_root = tmp_path / "rubric"
    (rubric_root / "resume").mkdir(parents=True)
    outside = tmp_path / "outside.yaml"
    outside.write_text(VALID_RUBRIC, encoding="utf-8")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", rubric_root)
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", tmp_path / "skills")

    service = RubricService(AuthSchema(user=CoreUserSchema(id=1, username="tester")), _FakeDb())
    with pytest.raises(CustomException) as exc:
        await service.compile(scene="resume", file_path=str(outside))
    assert "方法论目录内" in str(exc.value)


async def test_service_compile_rejects_filename_version_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """文件名版本号与内容版本号对不上必须拒绝（否则产物目录名与资产对不上）。"""
    rubric_root = tmp_path / "rubric"
    (rubric_root / "resume").mkdir(parents=True)
    (rubric_root / "resume" / "v5.yaml").write_text(VALID_RUBRIC, encoding="utf-8")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", rubric_root)
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", tmp_path / "skills")

    service = RubricService(AuthSchema(user=CoreUserSchema(id=1, username="tester")), _FakeDb())
    with pytest.raises(CustomException) as exc:
        await service.compile(scene="resume", file_path="resume/v5.yaml")
    assert "版本号不一致" in str(exc.value)


def test_compile_rejects_unsafe_dimension_key(tmp_path: Path) -> None:
    """维度 key 含路径分隔符必须拒绝 —— 它直接决定分片文件名，会跳出 references/。"""
    snapshot = parse_rubric_yaml(VALID_RUBRIC.replace("key: impact_quantification", "key: ../escape"), "resume/v1.yaml")

    with pytest.raises(CustomException) as exc:
        compile_skill(snapshot, tmp_path / "skills" / "resume")
    assert "路径分隔符" in str(exc.value)
