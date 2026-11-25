"""诊断服务单元测试：提示词装配、LLM 调用契约与 G9 候选边界。

本文件**不碰数据库**（可直接在门禁 A 的 SQLite 环境下跑），只钉住「纯函数 + 调用契约」，
让「诊断流程跑不通」与「装配/契约写错」两类故障能分开定位：

1. **提示词必须贴着方法论**：维度、权重、档位、**方法论出处**、结构化简历与原文都要进提示词
   —— 这是「AI 的判断必须贴着猎头本人的方法论跑」这一产品前提的落地点；
2. **协程契约（裁决 F）**：``LLMClient.chat_json`` 与 ``extract_resume_structure`` 都是协程，
   调用点缺 ``await`` 会拿到 coroutine 对象，后续取属性直接 ``AttributeError``；
3. **一个 monkeypatch 覆盖两次 LLM 调用（裁决 G）**：patch 打在 ``LLMClient`` **类**上，
   ``resume/structure.py`` 的抽取调用同样被 patch 到 → fake **必须按 ``schema`` 分派**，
   否则第 1 次抽取会拿到 ``FindingList``，断言会挂在跟真实原因无关的地方；
4. **G9 硬边界**：AI 只能提「待审」候选（``status`` 恒为 0），不得自动改 rubric。

**修复轮 1 补的守护**（Task 5 review 的 Important 5）：

5. **severity 方向必须在提示词里声明**（裁决 R）：rubric 档位是「level 越大越符合标准」，
   severity 是「越大越严重」—— 方向相反；而 ``chat_json`` 只发 ``response_format=json_object``，
   pydantic 的字段描述到不了模型 → 方向只能靠提示词字符串声明。
6. **``_overall_score`` 的口径**：无漏洞 100.0；只扣有漏洞的维度；得分恒在 [0, 100]；
   权重和 ≠ 1.0 时按权重和**归一化**（M-5 的处置选择）。
7. **``_align_to_rubric`` 的出处单一事实源**：模型回写的 ``source_ref`` 必须被方法论原值覆盖。

**修复轮 2 补的守护**（Task 5 独立复审：M20 那段 ``weight_sum <= 0`` 兜底**不可达**，
写不出能杀死它的行为用例 —— 只能把「不可达」这件事本身钉住）：

8. **权重恒 > 0、维度清单非空**：``RubricDimension.weight`` 有 ``gt=0`` 约束且
   ``RubricSnapshot.dimensions`` 至少一条 → 权重和恒 > 0 → 那个兜底分支永远走不到。
   一旦放开约束，本用例立刻失败 → 那时才需要给该分支补行为用例。
"""

from __future__ import annotations

import inspect

import pytest
from pydantic import ValidationError

from app.plugin.module_coach.diagnosis.prompt import build_diagnosis_prompt
from app.plugin.module_coach.diagnosis.schema import Finding, FindingList
from app.plugin.module_coach.diagnosis.service import DiagnosisService
from app.plugin.module_coach.feedback.schema import (
    CANDIDATE_STATUS_PENDING,
    RubricCandidateCreateSchema,
)
from app.plugin.module_coach.llm.client import LLMClient
from app.plugin.module_coach.resume.schema import ResumeExperience, ResumeStructure
from app.plugin.module_coach.resume.structure import extract_resume_structure
from app.plugin.module_coach.rubric.schema import RubricCriterion, RubricDimension, RubricSnapshot


def _snapshot() -> RubricSnapshot:
    """构造一份方法论快照（维度权重之和为 1.0）。

    返回:
    - RubricSnapshot: 方法论快照。
    """
    return RubricSnapshot(
        scene="resume",
        version=1,
        dimensions=[
            RubricDimension(
                key="impact_quantification",
                name="成果量化",
                weight=0.6,
                source_ref="手册 §1",
                criteria=[RubricCriterion(level=3, desc="每段经历含可验证的数字")],
            ),
            RubricDimension(
                key="narrative_consistency",
                name="叙事一致性",
                weight=0.4,
                source_ref="手册 §2",
                criteria=[RubricCriterion(level=2, desc="时间线有小跳跃但可解释")],
            ),
        ],
        checksum="abc123",
    )


def test_build_diagnosis_prompt_contains_rubric_and_resume() -> None:
    """提示词必须带方法论维度、出处、档位、结构化简历与简历原文。"""
    structure = ResumeStructure(
        name="张三",
        summary="后端工程师",
        experiences=[
            ResumeExperience(company="某司", title="后端", period="2023-2025", bullets=["负责支付系统"])
        ],
        education=["某大学 本科"],
        skills=["Python"],
        projects=[],
    )
    prompt = build_diagnosis_prompt(_snapshot(), structure, "负责支付系统开发")

    # 方法论维度与出处必须在场（AI 的每条判断都要能回引到方法论原文）
    assert "impact_quantification" in prompt
    assert "手册 §1" in prompt
    assert "narrative_consistency" in prompt
    assert "手册 §2" in prompt
    # 档位标准必须在场（模型要知道每一档长什么样）
    assert "每段经历含可验证的数字" in prompt
    # 结构化简历与原文必须在场
    assert "张三" in prompt
    assert "负责支付系统开发" in prompt
    # 维度 key 是机器可读标识 —— 落库靠它对齐方法论维度
    assert "impact_quantification" in prompt


def test_build_diagnosis_prompt_forbids_inventing_dimensions() -> None:
    """提示词必须明令「不得自创维度」，否则模型可能返回方法论里没有的 key。"""
    prompt = build_diagnosis_prompt(_snapshot(), ResumeStructure(name="张三"), "原文")
    assert "不得自创维度" in prompt


def test_finding_severity_is_bounded() -> None:
    """severity 只允许 1-3（1轻微 2一般 3严重）—— 越界的判断无法入库。"""
    assert Finding(dimension_key="k", severity=1, evidence="e", suggestion="s", source_ref="r").severity == 1
    with pytest.raises(ValidationError):
        Finding(dimension_key="k", severity=4, evidence="e", suggestion="s", source_ref="r")
    with pytest.raises(ValidationError):
        Finding(dimension_key="k", severity=0, evidence="e", suggestion="s", source_ref="r")


def test_finding_requires_source_ref() -> None:
    """source_ref 必填 —— 「AI 跑的是你的方法论」这句话必须可验证。"""
    with pytest.raises(ValidationError):
        Finding(dimension_key="k", severity=1, evidence="e", suggestion="s")


def test_finding_list_defaults_to_empty() -> None:
    """空清单是合法结果（没有漏洞 ≠ 故障）。"""
    assert FindingList().findings == []


def test_llm_calls_are_coroutines() -> None:
    """裁决 F：LLM 调用点与抽取函数都是协程，缺 ``await`` 会在运行期炸。"""
    assert inspect.iscoroutinefunction(LLMClient.chat_json)
    assert inspect.iscoroutinefunction(extract_resume_structure)


async def test_one_monkeypatch_covers_extraction_and_diagnosis(monkeypatch: pytest.MonkeyPatch) -> None:
    """裁决 G：一个 monkeypatch 同时覆盖「抽取」与「诊断」两次调用，fake 须按 schema 分派。

    patch 目标是 ``diagnosis.service.LLMClient.chat_json``，解析到的是**类对象**，
    因此 ``resume/structure.py`` 里新建的 ``LLMClient()`` 实例同样被替换 ——
    本测试钉住这个事实（否则后人会去 patch 第二个路径，反而互相覆盖）。
    """
    calls: list[type] = []

    async def _fake_chat(self, system: str, user: str, schema: type, model_tier: str = "default"):
        calls.append(schema)
        if schema is ResumeStructure:
            return ResumeStructure(name="Zhang San", summary="backend engineer", experiences=[], skills=["Python"])
        return FindingList(
            findings=[
                Finding(
                    dimension_key="impact_quantification",
                    severity=2,
                    evidence="负责支付系统开发",
                    suggestion="补充系统规模与性能指标",
                    before_text="负责支付系统开发",
                    after_text="负责支付系统开发，支撑日均 100 万笔交易",
                    source_ref="手册 §1",
                )
            ]
        )

    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.LLMClient.chat_json", _fake_chat)

    structure = await extract_resume_structure("Zhang San backend engineer")

    assert isinstance(structure, ResumeStructure), "抽取调用必须拿到 ResumeStructure，而不是被诊断的 FindingList"
    assert structure.name == "Zhang San"
    assert calls == [ResumeStructure], f"抽取只应触发一次 LLM 调用，实际 {calls}"


def test_rubric_candidate_status_is_always_pending() -> None:
    """G9：AI 只能提「待审」候选 —— ``status`` 恒为 0，写入别的状态直接被拒。"""
    assert CANDIDATE_STATUS_PENDING == 0

    candidate = RubricCandidateCreateSchema(
        scene="resume",
        dimension_key="impact_quantification",
        suggestion="这条维度对本岗位不适用",
        evidence_count=1,
    )
    assert candidate.status == 0

    with pytest.raises(ValidationError):
        RubricCandidateCreateSchema(
            scene="resume",
            dimension_key="impact_quantification",
            suggestion="x",
            evidence_count=1,
            status=1,
        )


# ============================================================
# 修复轮 1：提示词方向声明 + 得分口径 + 出处单一事实源
# ============================================================


def _service() -> DiagnosisService:
    """构造一个不依赖数据库的诊断服务实例（只测纯函数，不碰 auth/db）。"""
    return DiagnosisService.__new__(DiagnosisService)


def test_prompt_declares_severity_direction() -> None:
    """severity「越大越严重」的方向必须写进提示词（裁决 R）。

    理由：rubric 的档位是「level 越大越符合标准」，而 severity 是「越大越严重」——
    两者**方向相反**；而 ``LLMClient.chat_json`` 只发 ``response_format={"type":"json_object"}``，
    pydantic 的字段描述（含「严重度 1轻微 2一般 3严重」）**根本不会到达模型** →
    方向只能靠提示词字符串声明，否则模型会把 level 的档位直觉套到 severity 上，
    导致严重度系统性反转、``overall_score`` 反向。

    断言写成「能找到说明 severity 越大越严重的片段」，**不**钉某个英文字面量。
    """
    prompt = build_diagnosis_prompt(_snapshot(), ResumeStructure(name="张三"), "原文")

    severity_rule = "\n".join(line for line in prompt.splitlines() if "severity" in line or "相反" in line)
    assert severity_rule, "提示词必须出现 severity 相关规则"
    assert "越大" in severity_rule, "severity 的方向（越大越严重）必须在提示词里写明"
    assert "严重" in severity_rule, "severity 的档位含义（严重）必须在提示词里写明"
    assert "相反" in severity_rule, "必须说明 severity 与评判标准 level 的方向相反"


def test_overall_score_is_100_without_findings() -> None:
    """没有漏洞 → 满分 100.0（得分口径的边界）。"""
    assert _service()._overall_score([], _snapshot()) == 100.0


def test_overall_score_deducts_only_the_affected_dimension() -> None:
    """只有出现漏洞的维度扣分；某维度无漏洞 → 该维度不扣分。

    ``_snapshot()`` 的权重是 0.6 + 0.4 = 1.0（真实方法论路径），
    单维度 ``severity=3`` → ``100 * (1 - w * 3/3)`` = ``100 * (1 - 0.6)`` = 40.0。
    """
    rubric = _snapshot()
    findings = [
        Finding(
            dimension_key="impact_quantification",
            severity=3,
            evidence="e",
            suggestion="s",
            source_ref="手册 §1",
        )
    ]
    assert _service()._overall_score(findings, rubric) == 40.0

    # 另一个维度（叙事一致性）没有漏洞 → 不扣分；给它加上漏洞后分数必须更低
    with_both = findings + [
        Finding(
            dimension_key="narrative_consistency",
            severity=3,
            evidence="e2",
            suggestion="s2",
            source_ref="手册 §2",
        )
    ]
    assert _service()._overall_score(with_both, rubric) < 40.0


def test_overall_score_is_clamped_into_valid_range() -> None:
    """极端场景（所有维度都被判最严重）→ 得分 0.0，且得分恒落在 [0, 100]。"""
    rubric = _snapshot()
    findings = [
        Finding(dimension_key=key, severity=3, evidence="e", suggestion="s", source_ref="r")
        for key in ("impact_quantification", "narrative_consistency")
    ]
    score = _service()._overall_score(findings, rubric)
    assert score == 0.0, "扣分打到 100% 时得分必须是 0"
    assert 0.0 <= score <= 100.0, "得分必须恒在 [0, 100]"


def test_overall_score_normalizes_weight_sum() -> None:
    """权重和 ≠ 1.0 时按权重和**归一化**（M-5 的处置：归一化，不抛错）。

    为什么选归一化而不是抛错：① 得分口径必须**全定义**（方法论资产异常不该把
    「算分」变成抛错路径）；② 真实方法论权重和为 1.0，归一化在正常路径下**不改变结果**；
    ③ 归一化把「权重和 ≠ 1.0」从「被钳位静默掩盖」变成「显式的相对权重语义」。
    """
    rubric = RubricSnapshot(
        scene="resume",
        version=1,
        dimensions=[
            RubricDimension(
                key="a",
                name="维度A",
                weight=0.4,
                source_ref="手册 §1",
                criteria=[RubricCriterion(level=1, desc="x")],
            ),
            RubricDimension(
                key="b",
                name="维度B",
                weight=0.4,
                source_ref="手册 §2",
                criteria=[RubricCriterion(level=1, desc="y")],
            ),
        ],
    )
    findings = [
        Finding(
            dimension_key="a",
            severity=3,
            evidence="e",
            suggestion="s",
            source_ref="手册 §1",
        )
    ]
    # 归一化后 a 的相对权重 = 0.4 / 0.8 = 0.5 → 100 * (1 - 0.5 * 3/3) = 50.0
    assert _service()._overall_score(findings, rubric) == 50.0


def test_align_to_rubric_takes_source_ref_from_methodology() -> None:
    """出处以方法论为**单一事实源**：模型回写的 ``source_ref`` 一律被方法论原值覆盖。

    没有这条断言，「模型回写的出处恰好与方法论相同」的假数据会让契约**测不出来**。
    """
    result = FindingList(
        findings=[
            Finding(
                dimension_key="impact_quantification",
                severity=2,
                evidence="e",
                suggestion="s",
                source_ref="FAKE_MODEL_REF",
            )
        ]
    )
    aligned = _service()._align_to_rubric(result, _snapshot())
    assert len(aligned) == 1
    assert aligned[0].source_ref == "手册 §1", "出处必须取方法论里的值"
    assert aligned[0].source_ref != "FAKE_MODEL_REF", "不得采信模型回写的出处"


def test_rubric_weight_is_strictly_positive_and_dimensions_not_empty() -> None:
    """权重恒 **> 0**、维度至少一条 → ``_overall_score`` 的 ``weight_sum <= 0`` 分支**不可达**。

    这是 M20（把那段兜底分支改成 ``return 0.0``）**写不出行为用例**的原因：
    权重和恒 > 0 → 那个分支永远走不到 → 任何针对它的用例都只能是假通过。

    本用例是那段分支的「存在性证明」：一旦将来放开权重下限
    （``gt=0`` → ``ge=0``）或允许空维度清单，本用例会立刻失败 →
    那时必须给那个分支补一条真正的行为用例（并把 M20 重新纳入变异电池）。
    """
    with pytest.raises(ValidationError):
        RubricDimension(
            key="k",
            name="维度K",
            weight=0,
            source_ref="手册 §1",
            criteria=[RubricCriterion(level=1, desc="x")],
        )
    with pytest.raises(ValidationError):
        RubricDimension(
            key="k",
            name="维度K",
            weight=-0.1,
            source_ref="手册 §1",
            criteria=[RubricCriterion(level=1, desc="x")],
        )
    with pytest.raises(ValidationError):
        RubricSnapshot(scene="resume", version=1, dimensions=[])
