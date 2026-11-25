"""方法论引擎（rubric）加载与校验单元测试。

覆盖三组：

1. **YAML 解析校验** —— 必填字段、维度权重和为 1.0（±0.01）、每个维度必须有
   ``source_ref`` 与 ``criteria``、YAML 语法错误必须带上文件名；
2. **``RUBRIC_DIR`` 的解析顺序**（裁决 A）—— env 绝对路径直接用 / 相对路径按**仓库根**
   解析 / 兜底 ``<仓库根>/rubric``；三种分支都要有证据；
3. **``RubricLoader`` 的文件定位** —— 版本枚举、加载、内容指纹（sha256 前 16 位）。

本文件是**单元测试**：不依赖数据库、不依赖真实方法论文件内容（真实资产的一致性
由 ``test_repo_placeholder_rubrics_are_valid`` 单独守护）。
"""

from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_coach.rubric.loader import RubricLoader, parse_rubric_yaml
from app.plugin.module_coach.rubric.schema import RUBRIC_SCENES
from app.plugin.module_coach.setting import REPO_ROOT, CoachSettings, resolve_rubric_dir

# 单维度场景下权重必须为 1.0 —— 权重和是**整个场景**的约束，不���单个维度。
# 注：简报 Step 1 的示例用了 weight 0.25 且只有 1 个维度，与「权重和为 1.0」的
# 校验规则自相矛盾（示例的 0.25 来自多维度文档示例）。此处按规则取值 1.0，
# 偏离说明见 task-3-report.md §「与简报的偏离」。
VALID_RUBRIC = textwrap.dedent("""
    scene: resume
    version: 1
    dimensions:
      - key: impact_quantification
        name: 成果量化
        weight: 1.0
        source_ref: "方法论手册 §2.3"
        criteria:
          - level: 3
            desc: 每段经历含可验证的数字
            evidence_hint: "含数字的 bullet 占比"
          - level: 1
            desc: 职责描述，无量化结果
""")


def _write_rubric(root: Path, scene: str, version: int, raw: str | None = None) -> Path:
    """在临时方法论根目录下写一个版本文件。

    参数:
    - root (Path): 方法论根目录。
    - scene (str): 场景目录名。
    - version (int): 版本号。
    - raw (str | None): YAML 文本；None 表示用 VALID_RUBRIC 并把版本号改成 version。

    返回:
    - Path: 写入的文件路径。
    """
    path = root / scene / f"v{version}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = raw if raw is not None else VALID_RUBRIC.replace("version: 1", f"version: {version}")
    path.write_text(content, encoding="utf-8")
    return path


# ============================================================
# 1. YAML 解析校验
# ============================================================


def test_parse_valid_rubric() -> None:
    """合法 rubric 能解析出场景、版本、维度与出处。"""
    snap = parse_rubric_yaml(VALID_RUBRIC, "test/v1.yaml")
    assert snap.scene == "resume"
    assert snap.version == 1
    assert len(snap.dimensions) == 1
    assert snap.dimensions[0].source_ref == "方法论手册 §2.3"
    assert snap.dimensions[0].criteria[0].evidence_hint == "含数字的 bullet 占比"
    assert snap.dimensions[0].criteria[1].evidence_hint is None


def test_parse_missing_source_ref_raises() -> None:
    """维度缺少 source_ref（方法论出处）必须报错。"""
    raw = textwrap.dedent("""
        scene: resume
        version: 1
        dimensions:
          - key: k
            name: 名称
            weight: 1.0
            criteria:
              - level: 1
                desc: 无出处
    """)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "bad/v1.yaml")
    assert "source_ref" in str(exc.value)


def test_parse_syntax_error_raises_with_filename() -> None:
    """YAML 语法错误必须带上文件名，便于定位是哪份方法论坏了。"""
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml("scene: [unclosed", "broken/v1.yaml")
    assert "broken/v1.yaml" in str(exc.value)


def test_parse_weights_not_normalized_raises() -> None:
    """维度权重之和不为 1.0 必须报错（AI 的评判才有可比性）。"""
    raw = textwrap.dedent("""
        scene: resume
        version: 1
        dimensions:
          - key: a
            name: A
            weight: 0.9
            source_ref: "x"
            criteria: [{level: 1, desc: d}]
          - key: b
            name: B
            weight: 0.9
            source_ref: "y"
            criteria: [{level: 1, desc: d}]
    """)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "w/v1.yaml")
    assert "权重" in str(exc.value)


def test_parse_weights_tolerance_allows_rounding() -> None:
    """权重之和允许 ±0.01 的浮点容差。"""
    raw = textwrap.dedent("""
        scene: resume
        version: 1
        dimensions:
          - key: a
            name: A
            weight: 0.333
            source_ref: "x"
            criteria: [{level: 1, desc: d}]
          - key: b
            name: B
            weight: 0.334
            source_ref: "y"
            criteria: [{level: 1, desc: d}]
          - key: c
            name: C
            weight: 0.333
            source_ref: "z"
            criteria: [{level: 1, desc: d}]
    """)
    snap = parse_rubric_yaml(raw, "tol/v1.yaml")
    assert len(snap.dimensions) == 3


def test_parse_single_dimension_with_partial_weight_raises() -> None:
    """单维度但权重不足 1.0 同样要拒绝（简报示例的 0.25 即属此类）。"""
    raw = textwrap.dedent("""
        scene: resume
        version: 1
        dimensions:
          - key: a
            name: A
            weight: 0.25
            source_ref: "x"
            criteria: [{level: 1, desc: d}]
    """)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "partial/v1.yaml")
    assert "权重" in str(exc.value)


@pytest.mark.parametrize(
    "missing",
    [
        "scene",
        "version",
        "dimensions",
    ],
)
def test_parse_missing_required_field_raises(missing: str) -> None:
    """顶层必填字段缺失必须报错，且报出缺的是哪个字段。"""
    full = {
        "scene": "scene: resume",
        "version": "version: 1",
        "dimensions": textwrap.dedent("""
            dimensions:
              - key: a
                name: A
                weight: 1.0
                source_ref: "x"
                criteria: [{level: 1, desc: d}]
        """).rstrip(),
    }
    raw = "\n".join(line for key, line in full.items() if key != missing)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "miss/v1.yaml")
    assert missing in str(exc.value)


def test_parse_dimension_without_criteria_raises() -> None:
    """维度缺少评判标准必须报错。"""
    raw = textwrap.dedent("""
        scene: resume
        version: 1
        dimensions:
          - key: a
            name: A
            weight: 1.0
            source_ref: "x"
    """)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "nocriteria/v1.yaml")
    assert "criteria" in str(exc.value)


def test_parse_unknown_scene_raises() -> None:
    """未知场景必须报错（场景取值与 rubric/<scene>/ 目录名严格对应）。"""
    raw = textwrap.dedent("""
        scene: nonexist
        version: 1
        dimensions:
          - key: a
            name: A
            weight: 1.0
            source_ref: "x"
            criteria: [{level: 1, desc: d}]
    """)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "scene/v1.yaml")
    assert "nonexist" in str(exc.value)


def test_parse_empty_dimensions_raises() -> None:
    """没有任何评判维度的方法论文件必须报错。"""
    raw = textwrap.dedent("""
        scene: resume
        version: 1
        dimensions: []
    """)
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml(raw, "empty/v1.yaml")
    assert "维度" in str(exc.value)


def test_parse_non_mapping_top_level_raises() -> None:
    """顶层不是对象的方法论文件必须报错。"""
    with pytest.raises(CustomException) as exc:
        parse_rubric_yaml("- a\n- b\n", "list/v1.yaml")
    assert "list/v1.yaml" in str(exc.value)


# ============================================================
# 2. RUBRIC_DIR 解析顺序（裁决 A）
# ============================================================


def test_resolve_rubric_dir_absolute_branch() -> None:
    """绝对路径分支：env 给的是绝对路径就原样使用（容器内 /app/rubric）。"""
    assert resolve_rubric_dir("/app/rubric") == Path("/app/rubric")


def test_resolve_rubric_dir_relative_branch_resolves_against_repo_root() -> None:
    """相对路径分支：按**仓库根**解析，而不是 BASE_DIR（= backend/）。"""
    resolved = resolve_rubric_dir("rubric")
    assert resolved == (REPO_ROOT / "rubric").resolve()
    # 明确排除「按 backend/ 解析」这种会把路径指偏的写法
    assert resolved != (REPO_ROOT / "backend" / "rubric").resolve()


def test_resolve_rubric_dir_relative_nested_path() -> None:
    """相对路径分支：多级相对路径同样按仓库根解析。"""
    assert resolve_rubric_dir("assets/rubric") == (REPO_ROOT / "assets" / "rubric").resolve()


def test_resolve_rubric_dir_fallback_branch() -> None:
    """兜底分支：未配置时落到 <仓库根>/rubric。"""
    expected = (REPO_ROOT / "rubric").resolve()
    assert resolve_rubric_dir("") == expected
    assert resolve_rubric_dir(None) == expected


def test_coach_settings_resolves_relative_rubric_dir_to_repo_root() -> None:
    """CoachSettings 把相对 RUBRIC_DIR 按仓库根解析（与 RESUME_* 的 BASE_DIR 解析不同层）。"""
    settings = CoachSettings(RUBRIC_DIR="rubric")
    assert settings.RUBRIC_DIR == (REPO_ROOT / "rubric").resolve()


def test_coach_settings_keeps_absolute_rubric_dir() -> None:
    """CoachSettings 保留绝对 RUBRIC_DIR（容器内挂载点）。"""
    settings = CoachSettings(RUBRIC_DIR="/app/rubric")
    assert settings.RUBRIC_DIR == Path("/app/rubric")


def test_coach_settings_default_rubric_dir_points_to_repo_root() -> None:
    """未配置 RUBRIC_DIR 时默认指向仓库根的 rubric/（本地直跑与容器挂载同一份资产）。"""
    settings = CoachSettings()
    assert settings.RUBRIC_DIR == (REPO_ROOT / "rubric").resolve()


def test_repo_root_is_above_backend_dir() -> None:
    """仓库根必须高于 BASE_DIR（backend/）—— 裁决 A 的前提，防止路径指偏一层。"""
    from app.config.path_conf import BASE_DIR

    assert REPO_ROOT == BASE_DIR.parent
    assert (REPO_ROOT / "rubric").is_dir(), "仓库根下应存在 rubric/ 方法论资产目录"


# ============================================================
# 3. RubricLoader
# ============================================================


def test_loader_list_versions_sorted(tmp_path: Path) -> None:
    """版本枚举按版本号升序。"""
    _write_rubric(tmp_path, "resume", 2)
    _write_rubric(tmp_path, "resume", 10)
    _write_rubric(tmp_path, "resume", 1)
    versions = RubricLoader(root=tmp_path).list_versions("resume")
    assert [v for v, _ in versions] == [1, 2, 10]


def test_loader_load_returns_snapshot_with_checksum(tmp_path: Path) -> None:
    """加载返回带内容指纹的快照。"""
    path = _write_rubric(tmp_path, "resume", 1)
    snap = RubricLoader(root=tmp_path).load("resume", 1)
    assert snap.scene == "resume"
    assert snap.version == 1
    assert snap.checksum == RubricLoader.checksum_of(path)
    assert len(snap.checksum) == 16


def test_loader_load_without_version_picks_latest(tmp_path: Path) -> None:
    """不指定版本时取磁盘上最大版本。"""
    _write_rubric(tmp_path, "resume", 1)
    _write_rubric(tmp_path, "resume", 3)
    snap = RubricLoader(root=tmp_path).load("resume")
    assert snap.version == 3


def test_loader_rejects_version_mismatch_between_file_name_and_content(tmp_path: Path) -> None:
    """文件名版本号与内容里的 version 对不上必须报错（否则方法论版本会串）。"""
    _write_rubric(tmp_path, "resume", 9, raw=VALID_RUBRIC)
    with pytest.raises(CustomException) as exc:
        RubricLoader(root=tmp_path).load("resume", 9)
    assert "resume/v9.yaml" in str(exc.value)


def test_loader_load_missing_file_raises_with_filename(tmp_path: Path) -> None:
    """文件不存在必须报错并带上文件名。"""
    with pytest.raises(CustomException) as exc:
        RubricLoader(root=tmp_path).load("resume", 7)
    assert "v7.yaml" in str(exc.value)


def test_loader_load_unknown_scene_raises(tmp_path: Path) -> None:
    """未知场景必须报错并带上场景名。"""
    with pytest.raises(CustomException) as exc:
        RubricLoader(root=tmp_path).load("nonexistent", 1)
    assert "nonexistent" in str(exc.value)


def test_loader_load_path_error_reports_relative_name(tmp_path: Path) -> None:
    """报错信息用相对文件名，不外泄宿主机绝对路径（G1）。"""
    broken = tmp_path / "resume" / "v1.yaml"
    broken.parent.mkdir(parents=True, exist_ok=True)
    broken.write_text("scene: [unclosed", encoding="utf-8")
    with pytest.raises(CustomException) as exc:
        RubricLoader(root=tmp_path).load_path(broken)
    assert "resume/v1.yaml" in str(exc.value)
    assert str(tmp_path) not in str(exc.value)


def test_checksum_of_is_sha256_prefix16(tmp_path: Path) -> None:
    """内容指纹 = sha256 前 16 位。"""
    path = tmp_path / "x.yaml"
    path.write_text("hello", encoding="utf-8")
    expected = hashlib.sha256(b"hello").hexdigest()[:16]
    assert RubricLoader.checksum_of(path) == expected


def test_version_of_parses_file_name(tmp_path: Path) -> None:
    """文件名版本号解析：v3.yaml → 3；不带版本号的命名 → None。"""
    assert RubricLoader.version_of(tmp_path / "v3.yaml") == 3
    assert RubricLoader.version_of(tmp_path / "v12.yaml") == 12
    assert RubricLoader.version_of(tmp_path / "method.yaml") is None
    assert RubricLoader.version_of(tmp_path / "vX.yaml") is None


def test_loader_list_versions_unknown_scene_raises(tmp_path: Path) -> None:
    """未知场景直接报错，不返回空列表（避免上层把「场景写错」当成「没有方法论」）。"""
    with pytest.raises(CustomException):
        RubricLoader(root=tmp_path).list_versions("nonexistent")


# ============================================================
# 4. 真实占位资产与代码的一致性
# ============================================================


def test_repo_placeholder_rubrics_are_valid() -> None:
    """仓库根 rubric/<scene>/v1.yaml 必须存在且能通过全部校验规则。

    这条守护「代码里的加载规则」与「猎头本人要补内容的资产目录」不会各走各的。
    """
    root = REPO_ROOT / "rubric"
    for scene in RUBRIC_SCENES:
        path = root / scene / "v1.yaml"
        assert path.is_file(), f"缺少占位方法论文件：{path}"
        snap = parse_rubric_yaml(path.read_text(encoding="utf-8"), f"{scene}/v1.yaml")
        assert snap.scene == scene
        assert snap.version == 1
        assert snap.dimensions, f"{scene}/v1.yaml 至少要有一个评判维度"
        assert all(dim.source_ref for dim in snap.dimensions)
        total = sum(dim.weight for dim in snap.dimensions)
        assert abs(total - 1.0) <= 0.01, f"{scene}/v1.yaml 维度权重之和为 {total}"
