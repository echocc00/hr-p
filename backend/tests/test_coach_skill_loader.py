"""方法论按需装载器与装载预算单元测试。

守护点（Task 5 简报 Step 1 的用例 + 边界）：

1. **token 计数是真的**：tiktoken 真实计数 —— 非零、随文本变长单调不减，
   且与 tiktoken 自身的口径一致（不是「随便估个数」）；
2. **计数离线**：编码表 vendored 进仓库 → 计数过程**不联网**（掐掉 socket 也不炸）；
   这条守护必须**真能杀死**「表不在仓库里」的回归（见该用例的注释）；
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

import hashlib
import importlib
import socket
import textwrap
from pathlib import Path
from typing import Any, get_args

import pytest
import requests
import sqlalchemy as sa
import tiktoken.registry
from sqlalchemy.dialects import postgresql, sqlite

from app.config.path_conf import ALEMBIC_VERSION_DIR
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.plugin.module_coach.rubric import manifest as manifest_module
from app.plugin.module_coach.rubric.loader import RubricLoader, parse_rubric_yaml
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

# tiktoken 缓存文件的命名规则：``sha1(blob 下载 URL)`` 的十六进制
# （见 ``tiktoken.load.read_file_cached``）—— 文件名必须**逐字**是这个值，
# 改了名 tiktoken 就找不到它、转去联网下载。
CL100K_BASE_BLOB_URL: str = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
VENDORED_CACHE_FILE: str = hashlib.sha1(CL100K_BASE_BLOB_URL.encode()).hexdigest()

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


def _reset_encoding_cache() -> None:
    """清掉进程内的编码器缓存（自己的 lru_cache + tiktoken 的全局注册表）。

    不清的话，后面的用例会直接拿到**前面用例已经建好**的编码器 ——
    那时既不会去碰缓存目录、也不会联网，「离线」这条守护就成了摆设
    （变异 M4：把缓存目录指到空目录，守护依然存活）。

    返回:
    - None: 无。
    """
    manifest_module._get_encoding.cache_clear()
    tiktoken.registry.ENCODINGS.clear()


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
    """编码表 vendored 进仓库 → 计数**完全离线**（掐掉 socket 也不炸）。

    为什么这条重要：装载预算依赖真实计数，而真实计数依赖那张 1.6MB 的编码表 ——
    它若在运行期下载，容器首次启动就要出网，测试也会随网络抖动而失败。

    **这条守护必须真能杀死「表不在仓库里」这个回归**，所以四件事一件都不能省：
    ① 断言**精确的**缓存文件名存在且非空（只断言「目录非空」会被 README.md 骗过）；
    ② 清掉进程内的编码器缓存（自己的 lru_cache **和** tiktoken 的全局注册表）——
       不清的话本例会**复用**前面用例已经建好的编码器，等于一次网络都没试过；
    ③ 堵 **socket 层**（不只是 ``requests.get``）：下载走的是 socket，堵 HTTP 库不够；
    ④ 断言这次运行**没有**把编码表重新下载出来（mtime 不变）。
    """
    cache_dir = Path(coach_settings.LLM_TOKENIZER_CACHE_DIR)
    table_path = cache_dir / VENDORED_CACHE_FILE
    assert table_path.is_file(), f"仓库里缺少 vendored 编码表：{table_path}"
    assert table_path.stat().st_size > 1_000_000, f"vendored 编码表不完整：{table_path}"
    mtime_before = table_path.stat().st_mtime_ns

    # ② 清缓存：否则本例拿到的是前面用例建好的编码器，压根不会去碰缓存目录
    _reset_encoding_cache()

    def _no_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("token 计数不得联网（编码表应已 vendored 进仓库）")

    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(requests, "get", _no_network)

    assert count_tokens("成果量化") > 0

    # ④ 这次运行没有把表重新下载出来（否则「离线」就是假的）
    assert table_path.is_file(), "vendored 编码表不得被删掉"
    assert table_path.stat().st_mtime_ns == mtime_before, "vendored 编码表被重新下载了（mtime 变了）"


def test_count_tokens_fails_loudly_when_vendored_table_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """缓存目录里没有编码表 → **立刻失败**（不许静默去网上下载）。

    这条是「离线」那条的**反面**：缓存目录指到空目录 + 断网 → 必须抛可读错误。
    没有它，缺表时 tiktoken 会**默默联网下载**（容器首次启动就要出网，
    无出网环境里则表现为运行期 500，而不是一条红测试）。

    ⚠️ **这条必须能区分「离线预检拦下」与「断网后异常被兜住」**（修复轮 3 补）：
    断网后 tiktoken 的下载失败会被 ``manifest.py`` 里宽泛的 ``except Exception``
    转成 ``CustomException``，而那条**通用**消息里**也含缓存目录** ——
    所以只断言「消息里有缓存目录」，**把预检整段删掉这条测试照样绿**（守护无牙）。
    预检自己的消息含特征片段「不允许运行时联网下载」，通用兜底的那条**没有**这半句 →
    下面的特征断言才是**有牙**的那条。
    """
    monkeypatch.setattr(coach_settings, "LLM_TOKENIZER_CACHE_DIR", tmp_path / "empty-cache")
    _reset_encoding_cache()

    def _no_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("缓存目录里没有编码表时不得联网下载")

    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(requests, "get", _no_network)

    with pytest.raises(CustomException) as exc:
        count_tokens("成果量化")

    assert "no-such" not in str(exc.value)
    assert str(coach_settings.LLM_TOKENIZER_CACHE_DIR) in str(exc.value), "错误消息必须指明缓存目录"

    # **区分力断言（修复轮 3 补）**：必须是「离线预检」主动拦下的，
    # 而不是「断网后 tiktoken 抛错、被宽泛 except 兜住」顺带带出缓存目录。
    # 特征片段取自生产代码里预检那条消息（manifest.py 的 _get_encoding），
    # 宽泛兜底转出来的那条通用消息里**没有**这半句 —— 撤掉预检，这条必红。
    assert "不允许运行时联网下载" in str(exc.value), "必须由离线预检拦下（而不是靠断网后异常被兜住）"
    assert not list(coach_settings.LLM_TOKENIZER_CACHE_DIR.glob("*")), "失败后不得把编码表下载下来"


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


class _FakeRows:
    """``db.execute()`` 的最小替身：一组行（支持 ``all()`` 与 ``first()``）。"""

    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> _FakeRows:
        """返回自身（模拟 ``ScalarResult`` 的链式调用）。

        返回:
        - _FakeRows: 自身。
        """
        return self

    def all(self) -> list[Any]:
        """返回全部行。

        返回:
        - list[Any]: 全部行。
        """
        return list(self._rows)

    def first(self) -> Any:
        """返回第一行（没有则 None）。

        返回:
        - Any: 第一行。
        """
        return self._rows[0] if self._rows else None


class _FakePublishDb:
    """发布路径的最小数据库替身：记录 ``add`` 进去的版本行，并可预置存量行。"""

    def __init__(self, rows: list[Any] | None = None) -> None:
        """初始化替身。

        参数:
        - rows (list[Any] | None): 预置的存量行（模拟库里已有的版本记录）。
        """
        self.added: list[Any] = []
        self.statements: list[Any] = []
        self.rows: list[Any] = list(rows or [])

    async def execute(self, statement: Any) -> _FakeRows:
        """执行语句（不落库），返回预置的行。

        参数:
        - statement (Any): SQLAlchemy 语句。

        返回:
        - _FakeRows: 预置的行。
        """
        self.statements.append(statement)
        return _FakeRows(self.rows)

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


def _legacy_row(checksum: str) -> CoachRubricVersionModel:
    """造一条「Task 5 之前发布过」的存量行（清单为空、生效中）。

    参数:
    - checksum (str): 方法论文件的内容指纹。

    返回:
    - CoachRubricVersionModel: 存量版本行。
    """
    row = CoachRubricVersionModel(
        scene="resume",
        version=1,
        status=1,
        file_path="resume/v1.yaml",
        checksum=checksum,
        manifest=None,
    )
    row.id = 5
    row.is_deleted = False
    return row


async def test_publish_backfills_manifest_for_legacy_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """存量已发布行（清单为空）→ 幂等发布时**回填**清单，且回填是幂等的。

    为什么必须有这条：``publish`` 对「同一 checksum 且已生效」会**早退**（幂等），
    早退点在写清单**之前** → Task 5 之前发布过的行永远拿不到清单，
    而清单接口给的补救建议「重新发布后再读取」恰好走的是这条早退路径 —— **空操作**。
    """
    rubric_root = tmp_path / "rubric"
    (rubric_root / "resume").mkdir(parents=True)
    (rubric_root / "resume" / "v1.yaml").write_text(VALID_RUBRIC, encoding="utf-8")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", rubric_root)
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", tmp_path / "skills")

    checksum = RubricLoader(root=rubric_root).checksum_of(rubric_root / "resume" / "v1.yaml")
    legacy = _legacy_row(checksum)
    db = _FakePublishDb([legacy])
    service = RubricService(AuthSchema(user=CoreUserSchema(id=1, username="tester", is_superuser=True)), db)

    await service.publish(scene="resume", file_path="resume/v1.yaml")

    assert not db.added, "幂等发布不得新增行"
    assert legacy.manifest is not None, "存量行必须被回填清单（否则接口给的补救建议是空操作）"
    assert legacy.manifest["total_tokens"] > 0
    assert all(dim["tokens"] > 0 for dim in legacy.manifest["dimensions"])
    # 回填的内容与正常发布落库的一致（同一段文本、同一套计数）
    expected = build_manifest(RubricLoader(root=rubric_root).load("resume", 1))
    assert legacy.manifest == expected.model_dump()

    # 再发布一次：内容逐字相同（回填幂等，不产生不同内容）
    first = dict(legacy.manifest)
    await service.publish(scene="resume", file_path="resume/v1.yaml")
    assert legacy.manifest == first, "重复发布不得改变已回填的清单"

    # 清单接口此时能读出清单（不再报「没有技能包清单」）
    read = await service.manifest(scene="resume", version=1)
    assert read.total_tokens == legacy.manifest["total_tokens"]
    assert read.dimensions[0].tokens == legacy.manifest["dimensions"][0]["tokens"]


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
