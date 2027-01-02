# ruff: noqa: RUF001, RUF002, PLR2004
"""signals 领域服务：创建信号 / 版本化判断 / 审核 / 反馈 / 转线索 / 统计与范围。"""

from __future__ import annotations

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import LLMError
from hrp.leads.models import LeadPost
from hrp.signals import prompts
from hrp.signals import services
from hrp.signals.errors import SignalError
from hrp.signals.models import MarketSignal
from hrp.signals.models import SignalAssessmentFeedback
from hrp.signals.models import SignalAssessmentRun

pytestmark = pytest.mark.django_db

MATERIAL = "某期货公司总部拟新设 AI 应用团队，公开招聘算法负责人。"
CLIENT_CONTEXT = "该客户属于我们想进入的目标客户。"


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    teammate = User.objects.create_user(
        username="teammate", team=team_a, data_scope=DataScope.TEAM
    )
    return {
        "team_a": team_a,
        "team_b": team_b,
        "user": user,
        "other": other,
        "teammate": teammate,
    }


class _BadOutputLLM:
    name = "bad-llm"
    model = "bad-model"

    def __init__(self, output):
        self.output = output
        self.calls = 0

    def chat_json(self, system: str, user: str):
        self.calls += 1
        return self.output


class _RaisingLLM:
    name = "raising-llm"
    model = "raising-model"

    def __init__(self):
        self.calls = 0

    def chat_json(self, system: str, user: str):
        self.calls += 1
        msg = "模型网关不可用"
        raise LLMError(msg)


def _make_signal(org, **overrides) -> MarketSignal:
    data = {
        "user": org["user"],
        "material": MATERIAL,
        "judgment_at": "2026-10-10",
        "client_context": CLIENT_CONTEXT,
    }
    data.update(overrides)
    return services.create_signal(**data)


def _run(org, signal=None, llm=None) -> SignalAssessmentRun:
    signal = signal or _make_signal(org)
    return services.run_assessment(
        signal=signal, user=org["user"], llm=llm or FakeLLMClient()
    )


# ── create_signal ───────────────────────────────────────────────────────


def test_create_signal_normalizes_sources_and_audits(org):
    signal = _make_signal(org)
    assert signal.pk is not None
    assert signal.team == org["team_a"]
    assert signal.owner == org["user"]
    assert signal.created_by == org["user"]
    assert [s["id"] for s in signal.source_items] == ["S1", "S2"]
    assert signal.source_items[0]["text"] == MATERIAL
    assert signal.source_items[1]["text"] == CLIENT_CONTEXT
    assert AuditLog.objects.filter(
        action="signal_create",
        object_type="signals.MarketSignal",
        object_id=str(signal.pk),
    ).exists()


def test_create_signal_rejects_blank_material(org):
    with pytest.raises(SignalError) as exc:
        services.create_signal(user=org["user"], material="  ")
    assert exc.value.status == 400
    assert MarketSignal.objects.count() == 0


def test_create_signal_rejects_too_long_material(org):
    with pytest.raises(SignalError) as exc:
        services.create_signal(user=org["user"], material="字" * 20001)
    assert exc.value.status == 400
    assert MarketSignal.objects.count() == 0


def test_create_signal_rejects_too_long_judgment_at(org):
    with pytest.raises(SignalError):
        services.create_signal(
            user=org["user"], material=MATERIAL, judgment_at="x" * 51
        )


def test_create_signal_rejects_too_long_context(org):
    with pytest.raises(SignalError):
        services.create_signal(
            user=org["user"], material=MATERIAL, client_context="x" * 4001
        )


# ── run_assessment ──────────────────────────────────────────────────────


def test_run_assessment_with_fake_llm_generated_pending_review(org):
    signal = _make_signal(org)
    run = services.run_assessment(signal=signal, user=org["user"], llm=FakeLLMClient())
    assert run.version == 1
    assert run.status == SignalAssessmentRun.Status.GENERATED
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING
    assert run.checks == []
    assert (
        run.output_payload["decision_path"]["investment"]["route"] == "identify_first"
    )
    assert run.error == ""
    assert run.prompt_version == "lead_judgment/v1"
    assert run.schema_version == "lead_output/v1"
    assert run.llm_provider == "fake"
    assert run.input_snapshot["material"] == MATERIAL
    assert run.input_snapshot["sources"][0]["id"] == "S1"
    assert len(run.input_snapshot["input_hash"]) == 64
    assert signal.latest_run.pk == run.pk
    assert LeadPost.objects.count() == 0
    assert AuditLog.objects.filter(action="signal_assessment_run").exists()


def test_run_assessment_increments_version(org):
    signal = _make_signal(org)
    first = services.run_assessment(
        signal=signal, user=org["user"], llm=FakeLLMClient()
    )
    second = services.run_assessment(
        signal=signal, user=org["user"], llm=FakeLLMClient()
    )
    assert (first.version, second.version) == (1, 2)
    assert signal.latest_run.pk == second.pk
    assert signal.runs.count() == 2


def test_run_assessment_invalid_output_is_needs_revision(org):
    signal = _make_signal(org)
    bad = _BadOutputLLM({"assessment": {"actions": ["active_bd"]}})
    run = services.run_assessment(signal=signal, user=org["user"], llm=bad)
    assert run.status == SignalAssessmentRun.Status.NEEDS_REVISION
    assert run.checks
    assert any("结构错误" in e for e in run.checks)
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING
    assert run.is_reviewable is False
    assert bad.calls == 1


def test_run_assessment_unknown_ref_is_needs_revision(org):
    signal = _make_signal(org)
    output = FakeLLMClient().chat_json(
        *__import__("hrp.signals.prompts", fromlist=["build_prompt"]).build_prompt(
            {
                "material": MATERIAL,
                "sources": signal.source_items,
            }
        )
    )
    output["reasons"]["support"][0]["refs"] = ["S9"]
    run = _run(org, signal, llm=_BadOutputLLM(output))
    assert run.status == SignalAssessmentRun.Status.NEEDS_REVISION
    assert "引用了输入中不存在的来源编号。" in run.checks


def test_run_assessment_contradiction_is_needs_revision(org):
    signal = _make_signal(org)
    output = FakeLLMClient().chat_json(
        *prompts.build_prompt({"material": MATERIAL, "sources": signal.source_items})
    )
    output["decision_path"]["investment"]["route"] = "identify_first"
    output["assessment"]["actions"] = ["active_bd"]
    run = _run(org, signal, llm=_BadOutputLLM(output))
    assert run.status == SignalAssessmentRun.Status.NEEDS_REVISION
    assert "尚在身份识别阶段却建议当前BD或推荐。" in run.checks


def test_run_assessment_llm_error_records_failed_run(org):
    signal = _make_signal(org)
    raising = _RaisingLLM()
    run = services.run_assessment(signal=signal, user=org["user"], llm=raising)
    assert run.status == SignalAssessmentRun.Status.FAILED
    assert "模型网关不可用" in run.error
    assert run.output_payload == {}
    assert run.checks == []
    assert run.is_reviewable is False
    assert raising.calls == 1
    assert AuditLog.objects.filter(action="signal_assessment_failed").exists()
    assert LeadPost.objects.count() == 0


def test_run_assessment_fail_closed_when_llm_unavailable(org, monkeypatch):
    signal = _make_signal(org)

    def _boom():
        msg = "未配置真实 LLM 网关（HRP_LLM_BASE_URL）"
        raise LLMError(msg)

    monkeypatch.setattr(services, "get_llm_client", _boom)
    run = services.run_assessment(signal=signal, user=org["user"])
    assert run.status == SignalAssessmentRun.Status.FAILED
    assert "未配置真实 LLM 网关" in run.error


# ── review_run ──────────────────────────────────────────────────────────


def test_review_run_adopt_sets_reviewer_and_audits(org):
    run = _run(org)
    reviewed = services.review_run(
        run=run, user=org["user"], decision="adopted", note="同意跟进"
    )
    assert reviewed.review_status == SignalAssessmentRun.ReviewStatus.ADOPTED
    assert reviewed.reviewed_by == org["user"]
    assert reviewed.reviewed_at is not None
    assert reviewed.review_note == "同意跟进"
    assert AuditLog.objects.filter(action="signal_assessment_review").exists()


def test_review_run_reject(org):
    run = _run(org)
    reviewed = services.review_run(
        run=run, user=org["user"], decision="rejected", note="不建议"
    )
    assert reviewed.review_status == SignalAssessmentRun.ReviewStatus.REJECTED


def test_review_run_rejects_unknown_decision(org):
    run = _run(org)
    with pytest.raises(SignalError) as exc:
        services.review_run(run=run, user=org["user"], decision="maybe")
    assert exc.value.status == 400


def test_review_run_cannot_review_twice(org):
    run = _run(org)
    services.review_run(run=run, user=org["user"], decision="adopted")
    with pytest.raises(SignalError) as exc:
        services.review_run(run=run, user=org["teammate"], decision="rejected")
    assert exc.value.status == 400
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.ADOPTED
    assert run.reviewed_by == org["user"]


def test_review_run_cannot_adopt_needs_revision(org):
    signal = _make_signal(org)
    run = services.run_assessment(
        signal=signal,
        user=org["user"],
        llm=_BadOutputLLM({"limitations": []}),
    )
    assert run.status == SignalAssessmentRun.Status.NEEDS_REVISION
    with pytest.raises(SignalError) as exc:
        services.review_run(run=run, user=org["user"], decision="adopted")
    assert exc.value.status == 400
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING


def test_review_run_cannot_adopt_failed(org):
    run = services.run_assessment(
        signal=_make_signal(org), user=org["user"], llm=_RaisingLLM()
    )
    assert run.status == SignalAssessmentRun.Status.FAILED
    with pytest.raises(SignalError) as exc:
        services.review_run(run=run, user=org["user"], decision="adopted")
    assert exc.value.status == 400


def test_review_note_too_long_is_rejected(org):
    run = _run(org)
    with pytest.raises(SignalError) as exc:
        services.review_run(
            run=run, user=org["user"], decision="adopted", note="x" * 3000
        )
    assert exc.value.status == 400
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING


# ── add_feedback ────────────────────────────────────────────────────────


def test_add_feedback_records_without_changing_run(org):
    run = _run(org)
    before = (
        run.status,
        run.review_status,
        run.version,
        run.output_payload,
    )
    feedback = services.add_feedback(
        run=run, user=org["user"], text="这里应轻量核实公司主体"
    )
    assert feedback.reviewer == org["user"]
    assert feedback.feedback_text == "这里应轻量核实公司主体"
    assert feedback.rules_changed is False
    assert feedback.run_id == run.pk
    assert SignalAssessmentFeedback.objects.count() == 1
    run.refresh_from_db()
    assert (
        run.status,
        run.review_status,
        run.version,
        run.output_payload,
    ) == before
    assert AuditLog.objects.filter(action="signal_feedback_add").exists()


def test_add_feedback_rejects_blank_text(org):
    run = _run(org)
    with pytest.raises(SignalError):
        services.add_feedback(run=run, user=org["user"], text="   ")


def test_add_feedback_rejects_too_long_text(org):
    run = _run(org)
    with pytest.raises(SignalError):
        services.add_feedback(run=run, user=org["user"], text="字" * 4001)


# ── convert_to_lead ─────────────────────────────────────────────────────


def test_convert_to_lead_requires_adopted(org):
    run = _run(org)
    with pytest.raises(SignalError) as exc:
        services.convert_to_lead(run=run, user=org["user"])
    assert exc.value.status == 400
    assert LeadPost.objects.count() == 0


def test_convert_to_lead_after_adopted_creates_lead_and_links(org):
    signal = _make_signal(org)
    run = _run(org, signal)
    services.review_run(run=run, user=org["user"], decision="adopted")
    lead = services.convert_to_lead(
        run=run, user=org["user"], title="某期货 AI 团队信号"
    )
    assert lead.pk is not None
    assert lead.title == "某期货 AI 团队信号"
    assert lead.description == MATERIAL
    assert lead.raw_text == MATERIAL
    assert lead.team == org["team_a"]
    assert lead.source_kind == LeadPost.SourceKind.PASTE
    assert lead.status == LeadPost.Status.NEW
    assert lead.dedup_key
    signal.refresh_from_db()
    assert signal.lead_post_id == lead.pk
    assert AuditLog.objects.filter(action="signal_convert_lead").exists()


def test_convert_to_lead_is_idempotent(org):
    signal = _make_signal(org)
    run = _run(org, signal)
    services.review_run(run=run, user=org["user"], decision="adopted")
    first = services.convert_to_lead(run=run, user=org["user"])
    second = services.convert_to_lead(run=run, user=org["user"])
    assert second.pk == first.pk
    assert LeadPost.objects.count() == 1


def test_convert_to_lead_default_title_from_material(org):
    run = _run(org)
    services.review_run(run=run, user=org["user"], decision="adopted")
    lead = services.convert_to_lead(run=run, user=org["user"])
    assert lead.title == MATERIAL[:60]


def test_convert_to_lead_with_confirmed_company_confirms_lead(org):
    run = _run(org)
    services.review_run(run=run, user=org["user"], decision="adopted")
    lead = services.convert_to_lead(
        run=run, user=org["user"], confirmed_company="申江期货股份有限公司"
    )
    assert lead.status == LeadPost.Status.CONFIRMED
    assert lead.confirmed_company == "申江期货股份有限公司"
    assert lead.confirmed_by == org["user"]
    assert lead.confirmed_at is not None


def test_convert_to_lead_rejects_bad_priority(org):
    run = _run(org)
    services.review_run(run=run, user=org["user"], decision="adopted")
    with pytest.raises(SignalError):
        services.convert_to_lead(run=run, user=org["user"], priority="urgent")


def test_convert_to_lead_rejects_after_rejected_review(org):
    run = _run(org)
    services.review_run(run=run, user=org["user"], decision="rejected")
    with pytest.raises(SignalError):
        services.convert_to_lead(run=run, user=org["user"])


# ── stats / queryset ────────────────────────────────────────────────────


def test_signal_stats_and_state_filtering(org):
    s_new = _make_signal(org)
    s_pending = _make_signal(org)
    _run(org, s_pending)
    s_revision = _make_signal(org)
    services.run_assessment(
        signal=s_revision, user=org["user"], llm=_BadOutputLLM({"limitations": []})
    )
    s_adopted = _make_signal(org)
    run = _run(org, s_adopted)
    services.review_run(run=run, user=org["user"], decision="adopted")
    s_other = _make_signal(org, user=org["other"])

    stats = services.signal_stats(org["user"])
    assert stats["total"] == 4
    assert stats["new"] == 1
    assert stats["pending_review"] == 1
    assert stats["needs_revision"] == 1
    assert stats["adopted"] == 1
    assert stats["failed"] == 0

    visible = services.signals_queryset(org["user"])
    assert {s.pk for s in visible} == {
        s_new.pk,
        s_pending.pk,
        s_revision.pk,
        s_adopted.pk,
    }
    assert s_other.pk not in {s.pk for s in visible}
    assert services.signal_stats(org["other"])["total"] == 1

    pending_only = services.signals_queryset(org["user"], status="pending_review")
    assert [s.pk for s in pending_only] == [s_pending.pk]

    by_keyword = services.signals_queryset(org["user"], q="AI 应用团队")
    assert len(by_keyword) == 4
    assert services.signals_queryset(org["user"], q="不存在的关键词") == []


def test_team_scope_can_see_team_signals(org):
    signal = _make_signal(org)
    visible = services.signals_queryset(org["teammate"])
    assert signal.pk in {s.pk for s in visible}


def test_signal_state_labels(org):
    signal = _make_signal(org)
    assert signal.state_code == "new"
    assert signal.state_label == "未判断"
    run = _run(org, signal)
    assert signal.state_code == "pending_review"
    assert signal.state_label == "待审核"
    services.review_run(run=run, user=org["user"], decision="adopted")
    signal = MarketSignal.objects.get(pk=signal.pk)
    assert signal.state_code == "adopted"
    assert signal.state_label == "已采纳"
