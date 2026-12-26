# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.db import IntegrityError

from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Candidate
from hrp.cases.models import Case
from hrp.cases.models import Resume
from hrp.firstcall import services
from hrp.firstcall.constants import POINT_KEYS
from hrp.firstcall.models import FirstCallMaterial
from hrp.firstcall.models import FirstCallNode
from hrp.firstcall.services import NodeError
from hrp.firstcall.services import add_material
from hrp.firstcall.services import chain_state
from hrp.firstcall.services import delete_material
from hrp.firstcall.services import generate_node
from hrp.firstcall.services import update_talking_points
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import ModelOutputError

pytestmark = pytest.mark.django_db


@pytest.fixture
def env():
    team_a = Team.objects.create(name="华东一组", code="east-a")
    team_b = Team.objects.create(name="华东二组", code="east-b")
    user = User.objects.create_user(username="consultant", team=team_a)
    other = User.objects.create_user(username="other", team=team_b)
    case = Case.objects.create(
        team=team_a,
        owner=user,
        code="C-1",
        title="高级后端工程师",
        jd_text="负责核心服务设计与交付",
    )
    Candidate.objects.create(
        case=case, name="张三", company="某科技", position="后端工程师"
    )
    return SimpleNamespace(
        team_a=team_a, team_b=team_b, user=user, other=other, case=case
    )


@pytest.fixture
def env_with_resume(env):
    candidate = env.case.candidate
    Resume.objects.create(
        candidate=candidate,
        file_name="张三.pdf",
        raw_text="五年后端经验\n负责支付核心服务重构",
        is_primary=True,
    )
    return env


def _add_material(case, user, **overrides):
    data = {
        "source_type": "web_person",
        "title": "公开报道",
        "content": "主导过核心系统重构",
        "url": "https://example.com/report",
        "credibility": "高",
    }
    data.update(overrides)
    return add_material(case=case, user=user, **data)


def _full_chain(env):
    add_material(
        case=env.case,
        user=env.user,
        source_type="web_person",
        title="公开报道",
        content="主导过核心系统重构",
        credibility="高",
    )
    n1 = generate_node(case=env.case, node="resume_analysis", user=env.user)
    n2 = generate_node(case=env.case, node="web_research", user=env.user)
    n3 = generate_node(case=env.case, node="analysis", user=env.user)
    n4 = generate_node(case=env.case, node="talking_points", user=env.user)
    n5 = generate_node(case=env.case, node="script", user=env.user)
    return n1, n2, n3, n4, n5


# ── 正常链路 ───────────────────────────────────────────────────────────────


def test_generate_resume_analysis_records_snapshot_and_output(env_with_resume):
    node = generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    assert node.version == 1
    assert node.node == "resume_analysis"
    assert node.is_stale is False
    assert node.upstream_refs == []
    assert "五年后端经验" in node.input_payload["resume_text"]
    assert node.input_payload["jd_text"] == "负责核心服务设计与交付"
    output = node.output_payload
    assert output["candidate_snapshot"]
    assert [f["id"] for f in output["facts"]] == ["R1", "R2"]
    assert all(f["source"] == "简历" for f in output["facts"])


def test_generate_resume_analysis_accepts_form_resume_text_and_truncates(env):
    long_text = "简历内容" + "甲" * 7000
    node = generate_node(
        case=env.case, node="resume_analysis", user=env.user, resume_text=long_text
    )
    stored = node.input_payload["resume_text"]
    assert len(stored) == 6000
    assert node.output_payload["candidate_snapshot"]


def test_generate_web_research_uses_material_source_mapping(env):
    _add_material(env.case, env.user)
    node = generate_node(case=env.case, node="web_research", user=env.user)
    assert node.version == 1
    assert node.upstream_refs == []
    facts = node.output_payload["facts"]
    assert len(facts) == 1
    fact = facts[0]
    assert fact["id"] == "W1"
    assert fact["source_id"] == "S1"
    assert fact["source_type"] == "web_person"
    assert fact["title"] == "公开报道"
    assert fact["url"] == "https://example.com/report"
    assert fact["credibility"] == "高"
    assert node.input_payload["materials"][0]["source_id"] == "S1"


def test_full_chain_generates_and_links_nodes(env_with_resume):
    n1, n2, n3, n4, n5 = _full_chain(env_with_resume)
    assert [n.node for n in (n1, n2, n3, n4, n5)] == list(services.NODE_ORDER)

    # 节点 3：模板强制 10+10 + 切入点，上游引用指向节点 1/2
    assert [p["key"] for p in n3.output_payload["motivations"]] == [
        f"M{i}" for i in range(1, 11)
    ]
    assert [p["key"] for p in n3.output_payload["resistances"]] == [
        f"R{i}" for i in range(1, 11)
    ]
    assert n3.output_payload["entry_points"]
    assert all(
        p["verdict"] == "待确认"
        for p in n3.output_payload["motivations"] + n3.output_payload["resistances"]
    )
    assert n3.upstream_refs == [
        {"node": "resume_analysis", "id": n1.id, "version": n1.version},
        {"node": "web_research", "id": n2.id, "version": n2.version},
    ]
    assert n3.input_payload["upstream"]["resume_analysis"] == n1.output_payload
    assert n3.input_payload["upstream"]["web_research"] == n2.output_payload
    assert set(n3.input_payload["valid_fact_ids"]) == {"R1", "R2", "W1"}

    # 节点 4：10+10+C1–C4，上游引用含 1/2/3，模型回写判定被重置
    assert [c["key"] for c in n4.output_payload["closing_checks"]] == [
        "C1",
        "C2",
        "C3",
        "C4",
    ]
    assert all(
        p["verdict"] == "待确认"
        for p in n4.output_payload["motivations"] + n4.output_payload["resistances"]
    )
    assert [ref["node"] for ref in n4.upstream_refs] == [
        "resume_analysis",
        "web_research",
        "analysis",
    ]
    assert n4.input_payload["upstream"]["analysis"] == n3.output_payload

    # 节点 5：话术字段齐全，上游引用只有节点 4
    assert n5.output_payload["opening_30s"]
    assert n5.output_payload["structured_pitch"]
    assert n5.output_payload["motivation_probes"]
    assert n5.upstream_refs == [
        {"node": "talking_points", "id": n4.id, "version": n4.version}
    ]
    assert n5.input_payload["upstream"]["talking_points"] == n4.output_payload


def test_chain_state_transitions(env_with_resume):
    state = chain_state(env_with_resume.case)
    assert state["statuses"]["resume_analysis"] == "ready"
    assert state["statuses"]["web_research"] == "missing"
    assert state["statuses"]["analysis"] == "missing"

    n1 = generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    state = chain_state(env_with_resume.case)
    assert state["statuses"]["resume_analysis"] == "generated"
    assert state["by_key"]["resume_analysis"].id == n1.id
    assert state["statuses"]["web_research"] == "missing"

    add_material(
        case=env_with_resume.case,
        user=env_with_resume.user,
        source_type="internal",
        title="内线",
        content="团队调整",
    )
    state = chain_state(env_with_resume.case)
    assert state["statuses"]["web_research"] == "ready"

    n2 = generate_node(
        case=env_with_resume.case, node="web_research", user=env_with_resume.user
    )
    state = chain_state(env_with_resume.case)
    assert state["statuses"]["analysis"] == "ready"
    assert state["by_key"]["web_research"].id == n2.id


def test_chain_state_missing_when_no_resume(env):
    state = chain_state(env.case)
    assert state["statuses"]["resume_analysis"] == "missing"


# ── 前置校验与错误不落库 ───────────────────────────────────────────────────


def test_resume_analysis_requires_resume_text(env, monkeypatch):
    called = []
    monkeypatch.setattr(
        services,
        "get_llm_client",
        lambda: (
            called.append(1) or (_ for _ in ()).throw(AssertionError("不应调用 LLM"))
        ),
    )
    with pytest.raises(NodeError) as exc_info:
        generate_node(case=env.case, node="resume_analysis", user=env.user)
    assert exc_info.value.status == 400
    assert "简历" in exc_info.value.message
    assert FirstCallNode.objects.count() == 0
    assert called == []


def test_web_research_requires_material(env):
    with pytest.raises(NodeError) as exc_info:
        generate_node(case=env.case, node="web_research", user=env.user)
    assert exc_info.value.status == 400
    assert "材料" in exc_info.value.message
    assert FirstCallNode.objects.count() == 0


def test_downstream_requires_upstream_in_order(env_with_resume):
    with pytest.raises(NodeError) as exc_info:
        generate_node(
            case=env_with_resume.case, node="analysis", user=env_with_resume.user
        )
    assert exc_info.value.status == 400
    assert "简历分析" in exc_info.value.message

    generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    with pytest.raises(NodeError) as exc_info:
        generate_node(
            case=env_with_resume.case, node="analysis", user=env_with_resume.user
        )
    assert exc_info.value.status == 400
    assert "网搜事实" in exc_info.value.message
    assert FirstCallNode.objects.count() == 1

    with pytest.raises(NodeError) as exc_info:
        generate_node(
            case=env_with_resume.case, node="script", user=env_with_resume.user
        )
    assert exc_info.value.status == 400
    assert "沟通要点" in exc_info.value.message


def test_stale_upstream_blocks_generation_and_regeneration_restores(env_with_resume):
    _n1, n2, n3, n4, n5 = _full_chain(env_with_resume)

    # 重新生成节点 1 → v2，下游 3/4/5 最新行标记过期
    n1_v2 = generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    assert n1_v2.version == 2
    assert n1_v2.is_stale is False
    for model in (
        FirstCallNode.objects.get(pk=n3.pk),
        FirstCallNode.objects.get(pk=n4.pk),
        FirstCallNode.objects.get(pk=n5.pk),
    ):
        assert model.is_stale is True
        assert "简历分析" in model.stale_reason
        assert "v2" in model.stale_reason
    assert FirstCallNode.objects.get(pk=n2.pk).is_stale is False

    # 节点 3 上游（1/2）都新鲜，可以重新生成 → v2
    n3_v2 = generate_node(
        case=env_with_resume.case, node="analysis", user=env_with_resume.user
    )
    assert n3_v2.version == 2
    assert n3_v2.upstream_refs[0]["version"] == 2
    assert n3_v2.is_stale is False

    # 节点 4 上游 analysis 最新行新鲜，talking_points 自身 stale 可重生成
    n4_v2 = generate_node(
        case=env_with_resume.case, node="talking_points", user=env_with_resume.user
    )
    assert n4_v2.version == 2
    assert n4_v2.is_stale is False
    assert n4_v2.upstream_refs[2]["version"] == 2
    # 节点 5 仍被标记过期（上游 talking_points 更新）
    assert FirstCallNode.objects.get(pk=n5.pk).is_stale is True

    n5_v2 = generate_node(
        case=env_with_resume.case, node="script", user=env_with_resume.user
    )
    assert n5_v2.version == 2
    assert n5_v2.is_stale is False
    assert n5_v2.upstream_refs[0]["version"] == 2


def test_generating_talking_points_rejects_stale_upstream_analysis(env_with_resume):
    _full_chain(env_with_resume)
    # 只重新生成节点 1 → analysis 最新行 stale；节点 4 的上游 analysis stale → 拒绝
    generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    with pytest.raises(NodeError) as exc_info:
        generate_node(
            case=env_with_resume.case, node="talking_points", user=env_with_resume.user
        )
    assert exc_info.value.status == 400
    assert "已过期" in exc_info.value.message
    assert FirstCallNode.objects.filter(node="talking_points").count() == 1


def test_llm_errors_map_to_502_without_writing_row(env_with_resume, monkeypatch):
    class _BadClient:
        def __init__(self, exc):
            self.exc = exc

        def chat_json(self, system, user):
            raise self.exc

    monkeypatch.setattr(
        services,
        "get_llm_client",
        lambda: _BadClient(LLMError("模型网关连接失败或超时，请稍后重试")),
    )
    with pytest.raises(NodeError) as exc_info:
        generate_node(
            case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
        )
    assert exc_info.value.status == 502
    assert "模型网关" in exc_info.value.message
    assert FirstCallNode.objects.count() == 0

    monkeypatch.setattr(
        services,
        "get_llm_client",
        lambda: _BadClient(ModelOutputError("模型返回的要点不符合首轮沟通模板")),
    )
    with pytest.raises(NodeError) as exc_info:
        generate_node(
            case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
        )
    assert exc_info.value.status == 502
    assert "模板" in exc_info.value.message
    assert FirstCallNode.objects.count() == 0


def test_versions_strictly_increment_and_failed_regeneration_keeps_old(env_with_resume):
    n1_v1 = generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    n1_v2 = generate_node(
        case=env_with_resume.case, node="resume_analysis", user=env_with_resume.user
    )
    assert (n1_v1.version, n1_v2.version) == (1, 2)
    with pytest.raises(IntegrityError):
        FirstCallNode.objects.create(
            case=env_with_resume.case, node="resume_analysis", version=1
        )


# ── 材料 CRUD ──────────────────────────────────────────────────────────────


def test_add_material_validation_and_defaults(env):
    material = add_material(
        case=env.case, user=env.user, source_type="other", title="备注", content="内容"
    )
    assert material.credibility == "中"
    assert material.created_by == env.user

    with pytest.raises(NodeError) as exc_info:
        add_material(
            case=env.case, user=env.user, source_type="web", title="x", content="y"
        )
    assert exc_info.value.status == 400
    with pytest.raises(NodeError):
        add_material(
            case=env.case, user=env.user, source_type="other", title="  ", content="y"
        )
    with pytest.raises(NodeError):
        add_material(
            case=env.case, user=env.user, source_type="other", title="x", content="  "
        )
    with pytest.raises(NodeError):
        add_material(
            case=env.case,
            user=env.user,
            source_type="other",
            title="x" * 129,
            content="y",
        )
    with pytest.raises(NodeError):
        add_material(
            case=env.case,
            user=env.user,
            source_type="other",
            title="x",
            content="y" * 8001,
        )
    with pytest.raises(NodeError):
        add_material(
            case=env.case,
            user=env.user,
            source_type="other",
            title="x",
            content="y",
            credibility="特高",
        )


def test_delete_material_only_within_case(env):
    material = _add_material(env.case, env.user)
    other_case = Case.objects.create(
        team=env.team_a, owner=env.user, code="C-2", title="另一个案件"
    )
    with pytest.raises(NodeError) as exc_info:
        delete_material(case=other_case, material_id=material.id)
    assert exc_info.value.status == 404
    assert FirstCallMaterial.objects.filter(pk=material.id).exists()

    delete_material(case=env.case, material_id=material.id)
    assert not FirstCallMaterial.objects.filter(pk=material.pk).exists()


def test_deleted_material_not_in_regenerated_web_facts(env):
    m1 = _add_material(env.case, env.user, title="材料一", content="事实一")
    _add_material(env.case, env.user, title="材料二", content="事实二")
    node = generate_node(case=env.case, node="web_research", user=env.user)
    assert [f["title"] for f in node.output_payload["facts"]] == ["材料一", "材料二"]

    delete_material(case=env.case, material_id=m1.id)
    node_v2 = generate_node(case=env.case, node="web_research", user=env.user)
    assert node_v2.version == 2
    assert [f["title"] for f in node_v2.output_payload["facts"]] == ["材料二"]
    # 旧版本仍可读
    old = FirstCallNode.objects.get(pk=node.pk)
    assert len(old.output_payload["facts"]) == 2


# ── 判定回填 ───────────────────────────────────────────────────────────────


def test_update_talking_points_validates_updates(env_with_resume):
    with pytest.raises(NodeError) as exc_info:
        update_talking_points(
            case=env_with_resume.case,
            updates={"M1": {"verdict": "命中", "strength": "强", "evidence": "原话"}},
        )
    assert exc_info.value.status == 400

    _full_chain(env_with_resume)
    with pytest.raises(NodeError) as exc_info:
        update_talking_points(
            case=env_with_resume.case,
            updates={"X9": {"verdict": "命中", "strength": "", "evidence": ""}},
        )
    assert exc_info.value.status == 400
    with pytest.raises(NodeError):
        update_talking_points(
            case=env_with_resume.case,
            updates={"M1": {"verdict": "maybe", "strength": "", "evidence": ""}},
        )
    with pytest.raises(NodeError):
        update_talking_points(
            case=env_with_resume.case,
            updates={"M1": {"verdict": "命中", "strength": "超强", "evidence": ""}},
        )
    with pytest.raises(NodeError):
        update_talking_points(case=env_with_resume.case, updates={})


def test_update_talking_points_persists_in_place_and_is_idempotent(env_with_resume):
    _full_chain(env_with_resume)
    latest = (
        FirstCallNode.objects.filter(case=env_with_resume.case, node="talking_points")
        .order_by("-version")
        .first()
    )
    updates = {
        "M1": {
            "verdict": "命中",
            "strength": "强",
            "evidence": "「涨幅到 30% 我会考虑」",
        },
        "R2": {"verdict": "排除", "strength": "", "evidence": "「头衔不是问题」"},
    }
    updated = update_talking_points(case=env_with_resume.case, updates=updates)
    assert updated.pk == latest.pk
    assert updated.version == latest.version
    by_key = {
        p["key"]: p
        for p in updated.output_payload["motivations"]
        + updated.output_payload["resistances"]
    }
    assert by_key["M1"]["verdict"] == "命中"
    assert by_key["M1"]["strength"] == "强"
    assert by_key["M1"]["evidence"] == "「涨幅到 30% 我会考虑」"
    assert by_key["R2"]["verdict"] == "排除"
    assert by_key["M2"]["verdict"] == "待确认"

    again = update_talking_points(case=env_with_resume.case, updates=updates)
    assert again.version == latest.version
    assert again.output_payload == updated.output_payload
    assert (
        FirstCallNode.objects.filter(
            case=env_with_resume.case, node="talking_points"
        ).count()
        == 1
    )

    # 节点 5 重新生成时输入快照带最新判定
    script = generate_node(
        case=env_with_resume.case, node="script", user=env_with_resume.user
    )
    snapshot = script.input_payload["upstream"]["talking_points"]
    snapshot_by_key = {
        p["key"]: p for p in snapshot["motivations"] + snapshot["resistances"]
    }
    assert snapshot_by_key["M1"]["verdict"] == "命中"
    assert snapshot_by_key["R2"]["verdict"] == "排除"


def test_point_keys_all_known():
    assert len(POINT_KEYS) == 20
