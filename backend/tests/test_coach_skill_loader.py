"""方法论按需装载器与装载预算单元测试。

守护点（Task 5 简报 Step 1 的用例 + 边界）：

1. **token 计数是真的**：tiktoken 真实计数 —— 非零、随文本变长单调不减，
   且与 tiktoken 自身的口径一致（不是「随便估个数」）；
2. **计数离线**：编码表 vendored 进仓库 → 计数过程**不联网**（掐掉网络也不炸）；
3. **编码表取不到要报错**：绝不静默返回 0 —— 静默 0 会让装载预算形同虚设；
4. **超预算抛错、绝不截断**（N1）：宁可失败也不注入超预算内容；
5. **只装载被点名的维度**：未点名的维度文本一个字符都不许出现；
6. **publish 落库带真实 token 数**：``coach_rubric_version.manifest`` 里有每维度真实计数与合计；
7. **manifest 列跨方言**：必须用 ``JSONType``（PG=JSONB / SQLite·MySQL=JSON），
   不是裸 ``sqlalchemy.JSON``（Task 1 的既有教训）；
8. **新迁移是当前 head 且加的就是 manifest 列**（存量行为 NULL）。

本文件是**单元测试**：不依赖数据库、不依赖网络。
"""

from __future__ import annotations

import importlib
import textwrap
from pathlib import Path
from typing import Any, get_args

import pytest
import requests
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite

from app.config.path_conf import ALEMBIC_VERSION_DIR
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.plugin.module_coach.rubric.loader import parse_rubric_yaml
from app.plugin.module_coach.rubric.manifest import (
    build_manifest,
    count_tokens,
    load_dimension_payload,
)
from app.plugin.module_coach.rubric.model import CoachRubricVersionModel
from app.plugin.module_coach.rubric.schema import RubricSnapshot
from app.plugin.module_coach.rubric.service import RubricService
from app.plugin.module_coach.rubric.skill import render_dimension_markdown
from app.plugin.module_coach.rubric.skill_schema import SkillManifest
from app.plugin.module_coach.setting import coach_settings

# 一份**完全合法**的方法论 YAML（权重和 1.0、每维度带 source_ref 与 criteria）：
# 三个维度 —— 与仓库里 resume 场景的真实形状一致（两段式阈值是 2，三维度才会进两段式）。
VALID_RUBRIC = textwrap.dedent("""
    scene: resume
    version: 1
    dimensions:
      - key: impact_quantification
        name: 成果量化
        weight: 0.4
        source_ref: "方法论手册 §2.3"
        criteria:
          - level: 3
            desc: 每段经历含可验证的数字
            evidence_hint: "含数字的 bullet 占比 > 80%"
          - level: 1
            desc: 全部为职责描述，无量化结果
      - key: narrative_consistency
        name: 叙事一致性
        weight: 0.3
        source_ref: "方法论手册 §2.4"
        criteria:
          - level: 3
            desc: 经历时间线连续
      - key: job_alignment
        name: 岗位对齐
        weight: 0.3
        source_ref: "方法论手册 §2.5"
        criteria:
          - level: 3
            desc: 简历核心卖点与 JD 首要要求一一对应
""")

# 上一版迁移的 revision（Task 2 的）—— 新迁移必须接在它后面，成为新的 head。
PREVIOUS_HEAD: str = "e3547b0f02c7"


def _snapshot() -> RubricSnapshot:
    """构造被编译的方法论快照。

    返回:
    - RubricSnapshot: 解析校验通过的方法论快照。
    """
    return parse_rubric_yaml(VALID_RUBRIC, "resume/v1.yaml")


@pytest.fixture
def skills_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把技能包根目录指向临时目录并把配置改到那里。

    参数:
    - tmp_path (Path): pytest 临时目录。
    - monkeypatch (pytest.MonkeyPatch): 夹具。

    返回:
    - Path: 技能包根目录（临时）。
    """
    root = tmp_path / "skills"
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", root)
    return root


@pytest.fixture
def manifest(skills_root: Path) -> SkillManifest:
    """编译一份带**真实 token 数**的清单（技能包落在临时目录）。

    参数:
    - skills_root (Path): 技能包根目录（临时）。

    返回:
    - SkillManifest: 带真实 token 计数的技能包清单。
    """
    snapshot = _snapshot()
    return build_manifest(snapshot, skills_root / "resume")


# ============================================================
# 1. token 计数是真的
# ============================================================


def test_count_tokens_is_real_and_monotonic() -> None:
    """计数非零、随文本变长单调不减，且与 tiktoken 自身口径一致。"""
    short = count_tokens("成果量化")
    longer = count_tokens("成果量化" + "更多内容" * 100)

    assert short > 0, "真实文本的 token 数必须大于 0（占位 0 会让装载预算形同虚设）"
    assert longer >= short, "文本变长，计数不得变小"
    # 与 tiktoken 的口径对齐（cl100k_base 下 "hello world" 是 2 个 token）
    assert count_tokens("hello world") == 2


def test_count_tokens_is_monotonic_across_lengths() -> None:
    """逐级加长，计数单调不减（防计数实现坏掉）。"""
    counts = [count_tokens("x" * n) for n in (1, 10, 100, 1000)]
    assert counts == sorted(counts), f"计数必须单调不减，实际 {counts}"


def test_count_tokens_works_offline_with_vendored_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """编码表 vendored 进仓库 → 计数**不联网**（掐掉网络也不炸）。

    为什么这条重要：装载预算依赖真实计数，而真实计数依赖那张 1.6MB 的编码表 ——
    它若在运行期下载，容器首次启动就要出网，测试也会随网络抖动而失败。
    """
    cache_dir = Path(coach_settings.LLM_TOKENIZER_CACHE_DIR)
    assert cache_dir.is_dir(), f"仓库里缺少 vendored 编码表目录：{cache_dir}"
    assert any(cache_dir.iterdir()), f"vendored 编码表目录是空的：{cache_dir}"

    def _no_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("token 计数不得联网（编码表应已 vendored 进仓库）")

    monkeypatch.setattr(requests, "get", _no_network)
    assert count_tokens("成果量化") > 0


def test_count_tokens_raises_readable_error_when_encoding_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """编码表取不到 → 抛**可读**错误，**绝不静默返回 0**。"""
    monkeypatch.setattr(coach_settings, "LLM_TOKENIZER_ENCODING", "no-such-encoding")

    with pytest.raises(CustomException) as exc:
        count_tokens("成果量化")

    message = str(exc.value)
    assert "no-such-encoding" in message, "错误消息必须指明编码名"
    assert str(coach_settings.LLM_TOKENIZER_CACHE_DIR) in message, "错误消息必须指明缓存目录"


# ============================================================
# 2. 清单里的 token 数
# ============================================================


def test_build_manifest_has_real_token_counts() -> None:
    """清单里每维度的 token 数 = 该维度分片的真实计数，合计 = 各维度之和。"""
    snapshot = _snapshot()

    manifest = build_manifest(snapshot)

    assert manifest.scene == "resume"
    assert manifest.version == 1
    assert len(manifest.dimensions) == 3
    for dim, ref in zip(snapshot.dimensions, manifest.dimensions, strict=True):
        assert ref.key == dim.key
        assert ref.tokens == count_tokens(render_dimension_markdown(dim)), "清单里的 token 数必须是真实计数"
        assert ref.tokens > 0, "维度 token 数不得为 0 占位"
    assert manifest.total_tokens == sum(ref.tokens for ref in manifest.dimensions)
    assert manifest.total_tokens > 0


def test_build_manifest_without_out_dir_does_not_touch_disk(tmp_path: Path) -> None:
    """不给出目录时只算清单、**不落盘**（发布路径不该改仓库资产）。"""
    out_dir = tmp_path / "skills" / "resume"

    build_manifest(_snapshot())

    assert not out_dir.exists(), "不给出目录时不得写产物"


# ============================================================
# 3. 装载器：只装被点名的维度 / 超预算抛错
# ============================================================


def test_loader_returns_only_requested_dimensions(manifest: SkillManifest) -> None:
    """只装载被点名的维度；未点名的维度文本不出现。"""
    payload = load_dimension_payload(manifest, ["impact_quantification"], budget=100_000)

    assert "impact_quantification" in payload
    assert "成果量化" in payload
    # 未点名的维度：key、名称、档位描述都不得出现
    assert "narrative_consistency" not in payload
    assert "叙事一致性" not in payload
    assert "job_alignment" not in payload
    assert "岗位对齐" not in payload


def test_loader_follows_requested_order(manifest: SkillManifest) -> None:
    """按请求顺序拼接（装载顺序可预期）。"""
    payload = load_dimension_payload(manifest, ["job_alignment", "impact_quantification"], budget=100_000)

    assert payload.index("job_alignment") < payload.index("impact_quantification")


def test_loader_raises_instead_of_truncating(manifest: SkillManifest) -> None:
    """装载量超预算 → 抛错，且断言没有任何维度被静默截断（Review Focus 第 4 条）。

    宁可失败也不注入超预算内容 —— 截断会让模型拿到「半套方法论」，
    产出看起来正常、实则按残缺标准判分的结果。
    """
    with pytest.raises(CustomException) as exc:
        load_dimension_payload(manifest, ["impact_quantification"], budget=1)

    message = str(exc.value)
    assert "预算" in message
    assert "token" in message
    # 边界：恰好等于该维度所需 token 数 → 放行；少 1 个 → 拒绝
    needed = next(ref.tokens for ref in manifest.dimensions if ref.key == "impact_quantification")
    load_dimension_payload(manifest, ["impact_quantification"], budget=needed)
    with pytest.raises(CustomException):
        load_dimension_payload(manifest, ["impact_quantification"], budget=needed - 1)


def test_loader_rejects_unknown_dimension_key(manifest: SkillManifest) -> None:
    """点了不存在的维度 → 抛错（不能装出一段空文本糊弄过去）。"""
    with pytest.raises(CustomException) as exc:
        load_dimension_payload(manifest, ["not_a_dimension"], budget=100_000)

    assert "not_a_dimension" in str(exc.value)


def test_loader_with_empty_dimension_list_returns_empty_text(manifest: SkillManifest) -> None:
    """空维度清单 → 空文本（不抛错、不装任何东西）。"""
    assert load_dimension_payload(manifest, [], budget=100) == ""


def test_loader_reports_missing_skill_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """技能包没编译 → 抛错并说清「要先编译」（不能默默注入空标准）。"""
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", tmp_path / "skills")
    manifest = build_manifest(_snapshot())

    with pytest.raises(CustomException) as exc:
        load_dimension_payload(manifest, ["impact_quantification"], budget=100_000)

    assert "编译" in str(exc.value)


# ============================================================
# 4. 发布时把清单（带真实 token 数）落库
# ============================================================


class _EmptyResult:
    """``db.execute()`` 的最小替身：一行也没有。"""

    def scalars(self) -> _EmptyResult:
        """返回自身（模拟 ``ScalarResult`` 的链式调用）。

        返回:
        - _EmptyResult: 自身。
        """
        return self

    def all(self) -> list[Any]:
        """返回空列表。

        返回:
        - list[Any]: 空列表。
        """
        return []


class _FakePublishDb:
    """发布路径的最小数据库替身：记录 ``add`` 进去的版本行。"""

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> _EmptyResult:
        """执行语句（不落库），返回空结果集。

        参数:
        - statement (Any): SQLAlchemy 语句。

        返回:
        - _EmptyResult: 空结果集。
        """
        self.statements.append(statement)
        return _EmptyResult()

    def add(self, obj: Any) -> None:
        """收下要落库的对象，并补上落库时才会有的默认值（模拟自增与列默认值）。

        参数:
        - obj (Any): 待落库对象。
        """
        obj.id = 1
        obj.is_deleted = False
        self.added.append(obj)

    async def flush(self) -> None:
        """刷库（替身里什么都不做）。

        返回:
        - None: 无。
        """
        return None


async def test_publish_stores_manifest_with_token_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """publish 后 coach_rubric_version.manifest 里有每维度真实 token 数与 total_tokens。"""
    rubric_root = tmp_path / "rubric"
    (rubric_root / "resume").mkdir(parents=True)
    (rubric_root / "resume" / "v1.yaml").write_text(VALID_RUBRIC, encoding="utf-8")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", rubric_root)
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", tmp_path / "skills")

    db = _FakePublishDb()
    service = RubricService(AuthSchema(user=CoreUserSchema(id=1, username="tester", is_superuser=True)), db)

    await service.publish(scene="resume", file_path="resume/v1.yaml")

    assert len(db.added) == 1, "发布必须落一行版本记录"
    stored = db.added[0].manifest
    assert stored is not None, "发布必须把技能包清单落库"
    assert stored["scene"] == "resume"
    assert stored["version"] == 1
    assert len(stored["dimensions"]) == 3
    assert all(dim["tokens"] > 0 for dim in stored["dimensions"]), "落库的必须是真实 token 数，不是 0 占位"
    assert stored["total_tokens"] == sum(dim["tokens"] for dim in stored["dimensions"])
    # 落库的计数必须与「同一段文本的现场计数」一致（口径同源）
    snapshot = _snapshot()
    for dim, ref in zip(snapshot.dimensions, stored["dimensions"], strict=True):
        assert ref["tokens"] == count_tokens(render_dimension_markdown(dim))


# ============================================================
# 5. manifest 列的跨方言类型 + 新迁移
# ============================================================


class _SingleResult:
    """``db.execute()`` 的最小替身：一行。"""

    def __init__(self, row: Any) -> None:
        self._row = row

    def scalars(self) -> _SingleResult:
        """返回自身（模拟 ``ScalarResult`` 的链式调用）。

        返回:
        - _SingleResult: 自身。
        """
        return self

    def first(self) -> Any:
        """返回那一行。

        返回:
        - Any: 那一行。
        """
        return self._row


class _FakeManifestRow:
    """版本行的最小替身（只带清单）。"""

    def __init__(self, manifest: dict[str, Any] | None) -> None:
        self.manifest = manifest


class _FakeManifestDb:
    """读取清单的最小数据库替身。"""

    def __init__(self, row: Any) -> None:
        self.row = row

    async def execute(self, statement: Any) -> _SingleResult:
        """执行语句（不落库），返回那一行。

        参数:
        - statement (Any): SQLAlchemy 语句。

        返回:
        - _SingleResult: 携带那一行的结果。
        """
        return _SingleResult(self.row)


async def test_service_manifest_reads_stored_manifest() -> None:
    """服务层能读回落库的清单（含每维度真实 token 数）。"""
    stored = {
        "scene": "resume",
        "version": 1,
        "checksum": "abc123",
        "dimensions": [{"key": "impact_quantification", "name": "成果量化", "weight": 1.0, "summary": "s", "tokens": 42}],
        "total_tokens": 42,
    }
    service = RubricService(
        AuthSchema(user=CoreUserSchema(id=1, username="tester")),
        _FakeManifestDb(_FakeManifestRow(stored)),
    )

    manifest = await service.manifest(scene="resume", version=1)

    assert manifest.scene == "resume"
    assert manifest.version == 1
    assert manifest.dimensions[0].tokens == 42
    assert manifest.total_tokens == 42


async def test_service_manifest_rejects_version_without_manifest() -> None:
    """清单功能之前发布的版本（清单为 NULL）→ 明确报错，不返回空清单糊弄。"""
    service = RubricService(
        AuthSchema(user=CoreUserSchema(id=1, username="tester")),
        _FakeManifestDb(_FakeManifestRow(None)),
    )

    with pytest.raises(CustomException) as exc:
        await service.manifest(scene="resume", version=1)

    assert "清单" in str(exc.value)


def test_manifest_endpoint_route_is_registered() -> None:
    """清单接口已注册（路径与响应模型都要对）。"""
    from app.plugin.module_coach.rubric.controller import CoachRubricRouter

    routes = [route for route in CoachRubricRouter.routes if getattr(route, "path", "") == "/rubric/versions/{version}/manifest"]
    assert routes, "清单接口未注册"
    response_model = getattr(routes[0], "response_model", None)
    assert response_model is not None
    data_annotation = response_model.model_fields["data"].annotation
    assert SkillManifest in get_args(data_annotation), f"响应体必须包着 SkillManifest，实际 {data_annotation}"


def test_manifest_column_uses_cross_dialect_json_type() -> None:
    """manifest 列必须用 JSONType：PG 上是 JSONB，SQLite/MySQL 上是 JSON。"""
    column = CoachRubricVersionModel.__table__.c.manifest

    assert column.nullable, "存量行没有清单 → 列必须可空"
    assert isinstance(column.type.dialect_impl(dialect=postgresql.dialect()), postgresql.JSONB), "PG 上必须是 JSONB"
    assert isinstance(column.type.dialect_impl(dialect=sqlite.dialect()), sa.JSON), "SQLite 上必须是 JSON"


def _new_migration_module() -> Any:
    """找出以 ``PREVIOUS_HEAD`` 为父版本的新迁移模块。

    返回:
    - Any: 迁移模块。
    """
    for path in sorted(ALEMBIC_VERSION_DIR.glob("*.py")):
        if path.stem == "__init__":
            continue
        module = importlib.import_module(f"app.alembic.versions.{path.stem}")
        if getattr(module, "down_revision", None) == PREVIOUS_HEAD:
            return module
    pytest.fail(f"未找到以 {PREVIOUS_HEAD} 为父版本的新迁移")


def test_new_migration_adds_manifest_column_and_is_head() -> None:
    """新迁移必须接在上一版 head 后面，且加的就是 manifest 列（JSONB + 变体）。"""
    module = _new_migration_module()

    assert module.revision not in {PREVIOUS_HEAD}
    calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    class _Batch:
        def __getattr__(self, name: str) -> Any:
            def _call(*args: Any, **kwargs: Any) -> None:
                calls.append((name, args, kwargs))

            return _call

        def __enter__(self) -> _Batch:
            return self

        def __exit__(self, *args: Any) -> bool:
            return False

    class _Op:
        def __getattr__(self, name: str) -> Any:
            def _call(*args: Any, **kwargs: Any) -> Any:
                calls.append((name, args, kwargs))
                return _Batch() if name == "batch_alter_table" else None

            return _call

        def f(self, name: str) -> str:
            return name

    original_op = module.op
    module.op = _Op()  # type: ignore[assignment]
    try:
        module.upgrade()
    finally:
        module.op = original_op  # type: ignore[assignment]

    add_columns = [args[1] for name, args, _ in calls if name == "add_column"]
    assert add_columns, "新迁移必须加列"
    column = add_columns[0]
    assert column.name == "manifest", f"加的列必须叫 manifest，实际 {column.name}"
    assert column.nullable, "存量行为 NULL → 列必须可空"
    assert isinstance(column.type.dialect_impl(dialect=postgresql.dialect()), postgresql.JSONB), "PG 上必须是 JSONB"
    assert isinstance(column.type.dialect_impl(dialect=sqlite.dialect()), sa.JSON), "SQLite 上必须是 JSON"
