"""诊断的「两段式」按需装载单元测试。

两段式 = **先让模型挑维度，再只装载被挑中维度的评判标准**（省 token）。

守护点（Task 5 简报 Step 1 的用例 + 边界）：

1. **默认关闭**：默认配置下 diagnose 只发 **1 次** LLM 请求（诊断那一次）——
   两段式多一次调用会**让成本翻倍**，所以它必须默认关；
2. **开启后真的两段**：选维度那一次走 ``fast`` 档（省成本），诊断那一次走 ``default`` 档；
3. **只送维度索引**：选维度那一次的提示词里**没有**完整档位标准（否则省不下 token）；
4. **只装载被挑中的维度**：诊断提示词里不得出现未挑中维度的文本；
5. **产出闸门仍生效**：findings 的 dimension_key 必须都在方法论内；
6. **超预算宁可失败**：两段式装不下就抛错，**绝不静默截断**；
7. **单段路径逐字不变**：不带 ``criteria_text`` 时，提示词与既有渲染完全一致。

本文件是**单元测试**：不依赖数据库、不依赖网络（模型调用用替身，只回放结构化输出）。
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.plugin.module_coach.diagnosis.prompt import build_diagnosis_prompt
from app.plugin.module_coach.diagnosis.schema import DiagnosisOutSchema, Finding, FindingList
from app.plugin.module_coach.diagnosis.select import DimensionSelection
from app.plugin.module_coach.diagnosis.service import DiagnosisService
from app.plugin.module_coach.resume.schema import ResumeStructure
from app.plugin.module_coach.rubric.loader import parse_rubric_yaml
from app.plugin.module_coach.rubric.manifest import build_manifest
from app.plugin.module_coach.rubric.schema import RubricSnapshot
from app.plugin.module_coach.setting import coach_settings

# 三个维度（权重和 1.0）—— 与仓库里 resume 场景的真实形状一致：
# 两段式阈值是 2，三维度才会进两段式（两维度时保持单段）。
THREE_DIMENSION_RUBRIC = textwrap.dedent("""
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

# 两个维度（权重和 1.0）—— 用来钉住「维度数**超过**阈值才进两段式」这条边界。
TWO_DIMENSION_RUBRIC = textwrap.dedent("""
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
      - key: narrative_consistency
        name: 叙事一致性
        weight: 0.4
        source_ref: "方法论手册 §2.4"
        criteria:
          - level: 3
            desc: 经历时间线连续
""")

RESUME_TEXT: str = "张三 后端工程师 负责支付系统开发 2019-2023 某科技公司"


def _snapshot(raw: str = THREE_DIMENSION_RUBRIC) -> RubricSnapshot:
    """构造方法论快照。

    参数:
    - raw (str): 方法论 YAML 文本。

    返回:
    - RubricSnapshot: 解析校验通过的方法论快照。
    """
    return parse_rubric_yaml(raw, "resume/v1.yaml")


@dataclass
class _Run:
    """一次诊断跑动的记录：模型调用与提示词。"""

    prompts: list[str] = field(default_factory=list)
    tiers: list[str] = field(default_factory=list)
    schemas: list[type] = field(default_factory=list)

    @property
    def diagnosis_prompt(self) -> str:
        """诊断那一次的提示词（最后一次调用）。

        返回:
        - str: 诊断提示词。
        """
        return self.prompts[-1]


class _FakeResume:
    """被诊断的简历（最小替身）。

    ``structure_status`` / ``structure_json`` 是「上传即抽取」后简历行上多出来的两列 ——
    诊断侧会先看有没有现成的抽取结果可复用，替身必须带上这两个字段
    （否则诊断连「有没有现成结果」都问不出来）。
    """

    def __init__(self) -> None:
        self.id = 3
        self.case_id = 7
        self.raw_text = RESUME_TEXT
        # 没有现成的抽取结果 → 诊断会现场抽一次（与本文件其余用例的预期一致）
        self.structure_status = 0
        self.structure_json = None


class _FakeDb:
    """``AsyncSession`` 的最小替身：诊断路径的落库动作都被替换掉了。"""

    async def execute(self, statement: Any) -> Any:
        """执行语句（替身里不落库）。

        参数:
        - statement (Any): SQLAlchemy 语句。

        返回:
        - Any: 空结果。
        """
        raise AssertionError("诊断路径不应直接访问数据库（可见性由 scoped CRUD 承担）")


class _NoReportCrud:
    """报告 CRUD 的替身：没有已有报告。"""

    async def get(self, **kwargs: Any) -> None:
        """查不到已有报告。

        参数:
        - **kwargs (Any): 查询条件。

        返回:
        - None: 没有已有报告。
        """
        return None


class _FakeReport:
    """刚落库的报告行（最小替身）。"""

    def __init__(self) -> None:
        self.id = 11


def _install_service_fakes(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: RubricSnapshot,
    run: _Run,
    selected_keys: list[str],
    findings: list[Finding],
    created_findings: list[Any] | None = None,
) -> DiagnosisService:
    """把诊断流程里的协作者换成替身，只留「模型调用」与「提示词装配」是真的。

    参数:
    - monkeypatch (pytest.MonkeyPatch): 夹具。
    - snapshot (RubricSnapshot): 生效的方法论快照。
    - run (_Run): 调用记录。
    - selected_keys (list[str]): 选维度那一次模型返回的维度 key。
    - findings (list[Finding]): 诊断那一次模型返回的漏洞。
    - created_findings (list[Any] | None): 落库的漏洞收集器（None 表示不收集）。

    返回:
    - DiagnosisService: 装配好的诊断服务层。
    """
    sink: list[Any] = created_findings if created_findings is not None else []

    class _FakeResumeCrud:
        async def get(self, **kwargs: Any) -> _FakeResume:
            """返回被诊断的简历。

            参数:
            - **kwargs (Any): 查询条件。

            返回:
            - _FakeResume: 简历替身。
            """
            return _FakeResume()

    class _FakeResumeService:
        def __init__(self, auth: Any, db: Any) -> None:
            self.auth = auth
            self.db = db

        async def scoped_crud(self) -> _FakeResumeCrud:
            """返回简历 CRUD 替身。

            返回:
            - _FakeResumeCrud: 简历 CRUD 替身。
            """
            return _FakeResumeCrud()

    class _FakeRubricService:
        def __init__(self, auth: Any, db: Any) -> None:
            self.auth = auth
            self.db = db

        async def current(self, scene: str) -> RubricSnapshot:
            """返回生效的方法论快照。

            参数:
            - scene (str): 场景。

            返回:
            - RubricSnapshot: 方法论快照。
            """
            return snapshot

    class _FakeReportCrud:
        def __init__(self, auth: Any, db: Any) -> None:
            self.auth = auth
            self.db = db

        async def create(self, data: Any) -> _FakeReport:
            """假装落了报告。

            参数:
            - data (Any): 入库数据。

            返回:
            - _FakeReport: 报告替身。
            """
            return _FakeReport()

    class _FakeFindingCrud:
        def __init__(self, auth: Any, db: Any) -> None:
            self.auth = auth
            self.db = db

        async def create(self, data: Any) -> None:
            """假装落了漏洞（并记录下来，供断言用）。

            参数:
            - data (Any): 入库数据。

            返回:
            - None: 无。
            """
            sink.append(data)
            return None

    class _FakeEventService:
        def __init__(self, auth: Any, db: Any) -> None:
            self.auth = auth
            self.db = db

        async def record(self, **kwargs: Any) -> None:
            """假装记了事件。

            参数:
            - **kwargs (Any): 事件内容。

            返回:
            - None: 无。
            """
            return None

    async def _fake_chat(self: Any, system: str, user: str, schema: type, model_tier: str = "default") -> Any:
        """模型调用的替身：按 schema 分派，并记录提示词与档位。

        参数:
        - self (Any): 客户端实例（未用）。
        - system (str): 系统提示词。
        - user (str): 用户提示词。
        - schema (type): 期望的返回结构。
        - model_tier (str): 模型档位。

        返回:
        - Any: 结构化输出。
        """
        run.prompts.append(user)
        run.tiers.append(model_tier)
        run.schemas.append(schema)
        if schema is DimensionSelection:
            return DimensionSelection(dimension_keys=list(selected_keys))
        if schema is FindingList:
            return FindingList(findings=list(findings))
        raise AssertionError(f"未预期的模型调用结构：{schema}")

    async def _fake_extract(raw_text: str) -> ResumeStructure:
        """结构化简历的替身。

        参数:
        - raw_text (str): 简历原文。

        返回:
        - ResumeStructure: 结构化简历。
        """
        return ResumeStructure(name="张三", summary="后端工程师")

    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.ResumeService", _FakeResumeService)
    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.RubricService", _FakeRubricService)
    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.CoachDiagnosisReportCRUD", _FakeReportCrud)
    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.CoachDiagnosisFindingCRUD", _FakeFindingCrud)
    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.CaseEventService", _FakeEventService)
    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.extract_resume_structure", _fake_extract)
    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.LLMClient.chat_json", _fake_chat)

    service = DiagnosisService(AuthSchema(user=CoreUserSchema(id=1, username="tester")), _FakeDb())

    async def _scoped_report_crud() -> _NoReportCrud:
        """报告 CRUD 替身（可见性条件不参与）。

        返回:
        - _NoReportCrud: 报告 CRUD 替身。
        """
        return _NoReportCrud()

    async def _report_detail(report_id: int) -> DiagnosisOutSchema:
        """报告详情替身。

        参数:
        - report_id (int): 报告 ID。

        返回:
        - DiagnosisOutSchema: 报告替身。
        """
        return DiagnosisOutSchema(
            case_id=7,
            resume_id=3,
            rubric_version=1,
            rubric_checksum="abc",
            model_name="fake",
            findings_json=None,
            overall_score=100.0,
            findings=[],
        )

    service.scoped_report_crud = _scoped_report_crud  # type: ignore[method-assign]
    service.report_detail = _report_detail  # type: ignore[method-assign]
    return service


@pytest.fixture
def compiled_skills(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把技能包编译到临时目录并把配置指过去（两段式要读分片）。

    参数:
    - tmp_path (Path): pytest 临时目录。
    - monkeypatch (pytest.MonkeyPatch): 夹具。

    返回:
    - Path: 技能包根目录（临时）。
    """
    root = tmp_path / "skills"
    monkeypatch.setattr(coach_settings, "SKILLS_DIR", root)
    build_manifest(_snapshot(), root / "resume")
    build_manifest(_snapshot(TWO_DIMENSION_RUBRIC), root / "resume")
    return root


# ============================================================
# 1. 默认关闭
# ============================================================


def test_two_stage_is_disabled_by_default() -> None:
    """默认配置下两段式是**关**的（默认路径成本不翻倍）。"""
    assert coach_settings.LLM_TWO_STAGE_ENABLED is False, "两段式必须默认关闭"
    assert coach_settings.LLM_TWO_STAGE_MIN_DIMENSIONS == 2, "阈值必须是 2（resume 场景恰好 3 个维度）"


async def test_diagnose_makes_one_llm_call_by_default(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """默认配置下 diagnose 只发 1 次 LLM 请求（单段）。"""
    run = _Run()
    service = _install_service_fakes(monkeypatch, _snapshot(), run, [], [])

    await service.diagnose(case_id=7, resume_id=3)

    assert len(run.prompts) == 1, f"默认必须是单段（1 次模型调用），实际 {len(run.prompts)} 次"
    assert run.tiers == ["default"], "默认走 default 档"


async def test_single_stage_prompt_is_unchanged(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """单段路径的提示词与「不传 criteria_text」的渲染逐字一致。"""
    run = _Run()
    snapshot = _snapshot()
    service = _install_service_fakes(monkeypatch, snapshot, run, [], [])

    await service.diagnose(case_id=7, resume_id=3)

    expected = build_diagnosis_prompt(snapshot, ResumeStructure(name="张三", summary="后端工程师"), RESUME_TEXT)
    assert run.diagnosis_prompt == expected, "单段提示词必须与既有渲染逐字一致"


# ============================================================
# 2. 开启两段式
# ============================================================


async def test_two_stage_when_enabled_selects_then_diagnoses(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """开启两段式后：先选维度（fast 档），再诊断（default 档）。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    run = _Run()
    service = _install_service_fakes(monkeypatch, _snapshot(), run, ["impact_quantification"], [])

    await service.diagnose(case_id=7, resume_id=3)

    assert len(run.prompts) == 2, f"两段式应是 2 次模型调用，实际 {len(run.prompts)} 次"
    assert run.tiers == ["fast", "default"], "选维度走 fast 档（省成本），诊断走 default 档"
    assert run.schemas[0] is DimensionSelection, "第一次调用必须只回维度 key 列表"


async def test_selection_prompt_carries_index_not_full_criteria(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """选维度那一次只送**维度索引** —— 完整档位标准不能进（否则省不下 token）。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    run = _Run()
    service = _install_service_fakes(monkeypatch, _snapshot(), run, ["impact_quantification"], [])

    await service.diagnose(case_id=7, resume_id=3)

    selection_prompt = run.prompts[0]
    assert "impact_quantification" in selection_prompt, "索引里必须有维度 key"
    assert "成果量化" in selection_prompt, "索引里必须有维度名称"
    # 最低档的判定描述只在完整标准里出现 → 它不在索引里
    assert "全部为职责描述，无量化结果" not in selection_prompt, "选维度时不得送完整档位标准"


async def test_two_stage_injects_only_selected_dimensions(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """诊断提示词里只应有被挑中维度的评判标准。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    run = _Run()
    service = _install_service_fakes(monkeypatch, _snapshot(), run, ["impact_quantification"], [])

    await service.diagnose(case_id=7, resume_id=3)

    prompt = run.diagnosis_prompt
    assert "impact_quantification" in prompt
    assert "成果量化" in prompt
    assert "每段经历含可验证的数字" in prompt, "被挑中维度的档位标准必须在场"
    # 未被挑中的维度：文本不得出现
    assert "narrative_consistency" not in prompt
    assert "叙事一致性" not in prompt
    assert "岗位对齐" not in prompt


async def test_two_stage_keeps_single_stage_below_threshold(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """维度数**不超过**阈值时保持单段（两段式不是无条件生效）。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    run = _Run()
    service = _install_service_fakes(monkeypatch, _snapshot(TWO_DIMENSION_RUBRIC), run, ["impact_quantification"], [])

    await service.diagnose(case_id=7, resume_id=3)

    assert len(run.prompts) == 1, f"维度数不超过阈值时必须是单段，实际 {len(run.prompts)} 次调用"


async def test_two_stage_over_budget_fails_loudly(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """两段式装不下 → 抛错，**绝不静默截断**（宁可失败也不注入超预算内容）。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    monkeypatch.setattr(coach_settings, "LLM_CONTEXT_BUDGET", 1)
    run = _Run()
    service = _install_service_fakes(monkeypatch, _snapshot(), run, ["impact_quantification"], [])

    with pytest.raises(CustomException) as exc:
        await service.diagnose(case_id=7, resume_id=3)

    assert "预算" in str(exc.value)


# ============================================================
# 3. 产出闸门仍然生效
# ============================================================


async def test_two_stage_findings_must_stay_within_methodology(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """模型返回方法论之外的维度 → 仍被产出闸门拦下（两段式不放宽这条）。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    run = _Run()
    bogus = Finding(
        dimension_key="self_invented_dimension",
        severity=2,
        evidence="负责支付系统开发",
        suggestion="补充量化结果",
        source_ref="模型自己编的出处",
    )
    service = _install_service_fakes(monkeypatch, _snapshot(), run, ["impact_quantification"], [bogus])

    with pytest.raises(CustomException) as exc:
        await service.diagnose(case_id=7, resume_id=3)

    assert exc.value.status_code == 502, "方法论之外的维度必须按 502（上游产出不合约定）拒掉"


async def test_two_stage_aligns_source_ref_to_methodology(monkeypatch: pytest.MonkeyPatch, compiled_skills: Path) -> None:
    """产出闸门照旧把出处换成方法论里的值（单一事实源）。"""
    monkeypatch.setattr(coach_settings, "LLM_TWO_STAGE_ENABLED", True)
    run = _Run()
    finding = Finding(
        dimension_key="impact_quantification",
        severity=2,
        evidence="负责支付系统开发",
        suggestion="补充量化结果",
        source_ref="模型自己编的出处",
    )
    created: list[Any] = []
    service = _install_service_fakes(monkeypatch, _snapshot(), run, ["impact_quantification"], [finding], created)

    await service.diagnose(case_id=7, resume_id=3)

    assert created, "诊断必须落漏洞记录"
    assert created[0].source_ref == "方法论手册 §2.3", "出处必须取方法论里的值，不得采信模型回写的出处"
    assert created[0].source_ref != "模型自己编的出处"


# ============================================================
# 4. 提示词装配：criteria_text 只替换「评判维度」块
# ============================================================


def test_criteria_text_replaces_only_the_criteria_block() -> None:
    """给了 criteria_text → 只替换评判维度块，其余逐字不变。"""
    snapshot = _snapshot()
    structure = ResumeStructure(name="张三", summary="后端工程师")

    baseline = build_diagnosis_prompt(snapshot, structure, RESUME_TEXT)
    replaced = build_diagnosis_prompt(snapshot, structure, RESUME_TEXT, criteria_text="只有这一个维度")

    assert "只有这一个维度" in replaced
    assert "叙事一致性" not in replaced, "被替换后不得残留未选维度的文本"
    # 除评判维度块外，前后文逐字不变
    head, _, tail = baseline.partition("评判维度（方法论版本 v1）：\n")
    assert replaced.startswith(head), "评判维度块之前的内容必须逐字不变"
    _, _, after = baseline.partition("评判维度（方法论版本 v1）：\n")
    _, _, baseline_after = after.partition("\n\n结构化简历：")
    _, _, replaced_after = replaced.partition("评判维度（方法论版本 v1）：\n")
    _, _, replaced_tail = replaced_after.partition("\n\n结构化简历：")
    assert baseline_after == replaced_tail, "评判维度块之后的内容必须逐字不变"


def test_single_stage_prompt_keeps_all_dimensions() -> None:
    """不传 criteria_text → 三个维度全在（单段路径逐字不变）。

    断言的**形状**也要钉住：单段用的是既有渲染格式（``  - key: …`` +
    ``      - level N: …``），不是分片 markdown 格式（``- 维度 key：`…```）——
    否则「不小心把单段也换成装载口径」这种回归就测不出来了。
    """
    prompt = build_diagnosis_prompt(_snapshot(), ResumeStructure(name="张三"), RESUME_TEXT)

    assert "impact_quantification" in prompt
    assert "narrative_consistency" in prompt
    assert "job_alignment" in prompt
    assert "每段经历含可验证的数字" in prompt
    assert "经历时间线连续" in prompt
    assert "简历核心卖点与 JD 首要要求一一对应" in prompt
    # 既有渲染格式（逐字不变的那条路）
    assert "  - key: impact_quantification\n    名称: 成果量化\n    权重: 0.4\n" in prompt
    assert "      - level 3: 每段经历含可验证的数字" in prompt
    # 分片 markdown 格式**不该**出现在单段提示词里
    assert "- 维度 key：" not in prompt
