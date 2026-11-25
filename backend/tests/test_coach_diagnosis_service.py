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
"""

from __future__ import annotations

import inspect

import pytest
from pydantic import ValidationError

from app.plugin.module_coach.diagnosis.prompt import build_diagnosis_prompt
from app.plugin.module_coach.diagnosis.schema import Finding, FindingList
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
