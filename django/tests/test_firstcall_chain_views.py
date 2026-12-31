# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

from http import HTTPStatus

import pytest
from django.core.management import call_command

from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.cases.models import Candidate
from hrp.cases.models import Case
from hrp.cases.models import Resume
from hrp.firstcall.models import FirstCallMaterial
from hrp.firstcall.models import FirstCallNode
from hrp.firstcall.services import NodeError
from hrp.integrations.long_tasks import long_task_slot
from hrp.workbench.steps import STEP_KEYS

pytestmark = pytest.mark.django_db

NODE_KEYS = [
    "resume_analysis",
    "web_research",
    "analysis",
    "talking_points",
    "script",
]


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(username="consultant", team=team_a)
    other = User.objects.create_user(username="other", team=team_b)
    case = Case.objects.create(
        team=team_a,
        owner=user,
        code="C-001",
        title="自己的案件",
        jd_text="负责核心服务设计与交付",
        stage=Case.Stage.DIAGNOSIS,
    )
    Candidate.objects.create(
        case=case, name="张三", company="某科技", position="后端工程师"
    )
    Resume.objects.create(
        candidate=case.candidate,
        file_name="张三.pdf",
        raw_text="五年后端经验\n负责支付核心服务重构",
        is_primary=True,
    )
    other_case = Case.objects.create(
        team=team_b, owner=other, code="C-002", title="他组案件"
    )
    return {
        "user": user,
        "other": other,
        "case": case,
        "other_case": other_case,
    }


def _login(client, user):
    client.force_login(user)


def _generate(client, case, node, **data):
    return client.post(f"/cases/{case.pk}/first-call/nodes/{node}/generate/", data)


def _add_material(client, case, **data):
    payload = {
        "source_type": "web_person",
        "title": "公开报道",
        "url": "https://example.com/report",
        "content": "主导过核心系统重构",
        "credibility": "高",
    }
    payload.update(data)
    return client.post(f"/cases/{case.pk}/first-call/materials/add/", payload)


def _full_chain_via_views(client, case):
    client.post(
        f"/cases/{case.pk}/first-call/nodes/resume_analysis/generate/",
        {"resume_text": "五年后端经验\n负责支付核心服务重构"},
    )
    _add_material(client, case)
    for node in NODE_KEYS[1:]:
        _generate(client, case, node)


# ── 未登录与权限 ───────────────────────────────────────────────────────────


def test_anonymous_redirected_to_login(client, org):
    case = org["case"]
    for url in [
        f"/cases/{case.pk}/",
        f"/cases/{case.pk}/first-call/",
        f"/cases/{case.pk}/interview/",
    ]:
        r = client.get(url)
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url
    for url in [
        f"/cases/{case.pk}/first-call/nodes/resume_analysis/generate/",
        f"/cases/{case.pk}/first-call/materials/add/",
        f"/cases/{case.pk}/first-call/materials/1/delete/",
        f"/cases/{case.pk}/first-call/talking-points/judgments/",
    ]:
        r = client.post(url, {})
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url
    assert FirstCallNode.objects.count() == 0
    assert FirstCallMaterial.objects.count() == 0


def test_other_scope_gets_403_and_no_write(client, org):
    _login(client, org["other"])
    case = org["case"]
    r = client.get(f"/cases/{case.pk}/")
    assert r.status_code == HTTPStatus.FORBIDDEN
    r = client.get(f"/cases/{case.pk}/interview/")
    assert r.status_code == HTTPStatus.FORBIDDEN
    before_audit = AuditLog.objects.filter(action="permission_denied").count()
    r = _generate(client, case, "resume_analysis", resume_text="简历文本")
    assert r.status_code == HTTPStatus.FORBIDDEN
    assert FirstCallNode.objects.count() == 0
    assert (
        AuditLog.objects.filter(action="permission_denied").count() == before_audit + 1
    )


def test_missing_case_404(client, org):
    _login(client, org["user"])
    assert client.get("/cases/999999/").status_code == HTTPStatus.NOT_FOUND
    assert (
        client.post(
            "/cases/999999/first-call/nodes/resume_analysis/generate/"
        ).status_code
        == HTTPStatus.NOT_FOUND
    )


# ── 主流程与次级入口 ───────────────────────────────────────────────────────


def test_case_detail_shows_five_node_chain_main_flow(client, org):
    _login(client, org["user"])
    r = client.get(f"/cases/{org['case'].pk}/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    for key in NODE_KEYS:
        assert f'data-node="{key}"' in body
    assert body.count("data-node=") == len(NODE_KEYS)
    assert body.count("data-node-input") == len(NODE_KEYS)
    assert body.count("data-node-output") == len(NODE_KEYS)
    assert body.count("data-node-status=") == len(NODE_KEYS)
    assert "data-final-result" in body
    assert f'href="/cases/{org["case"].pk}/interview/"' in body
    assert "面试流程（6 步）" in body
    assert "data-step=" not in body
    assert "后续 phase 实现" not in body
    assert 'name="csrfmiddlewaretoken"' in body


def test_first_call_page_reuses_chain(client, org):
    _login(client, org["user"])
    r = client.get(f"/cases/{org['case'].pk}/first-call/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    for key in NODE_KEYS:
        assert f'data-node="{key}"' in body
    assert body.count("data-node=") == len(NODE_KEYS)
    assert "data-final-result" in body


def test_interview_page_keeps_six_step_skeleton_and_htmx(client, org):
    _login(client, org["user"])
    case = org["case"]
    r = client.get(f"/cases/{case.pk}/interview/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    for key in STEP_KEYS:
        assert f'data-step="{key}"' in body
    assert body.count("data-step=") == len(STEP_KEYS)
    assert 'aria-current="step"' in body
    assert "hx-get=" in body
    assert 'hx-target="#step-panel"' in body
    assert 'hx-swap="innerHTML"' in body

    r = client.get(f"/htmx/cases/{case.pk}/step/callprep/")
    assert r.status_code == HTTPStatus.OK
    partial = r.content.decode()
    assert "<html" not in partial.lower()
    assert "提纲" in partial


def test_chapter_errors_render_banner_with_status(client, org):
    _login(client, org["user"])
    case = Case.objects.create(
        team=org["case"].team, owner=org["user"], code="C-NORESUME", title="无简历案件"
    )
    r = _generate(client, case, "resume_analysis", resume_text=" ")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    body = r.content.decode()
    assert "请先填写或上传简历文本" in body
    assert "data-node=" in body
    assert FirstCallNode.objects.count() == 0

    r = _generate(client, case, "web_research")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "请先录入至少一条网搜/内线材料" in r.content.decode()

    r = _generate(client, case, "analysis")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "请先完成上游节点" in r.content.decode()
    assert FirstCallNode.objects.count() == 0


def test_node_generate_redirects_and_persists_chain(client, org):
    _login(client, org["user"])
    case = org["case"]

    r = _generate(
        client,
        case,
        "resume_analysis",
        resume_text="五年后端经验\n负责支付核心服务重构",
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/cases/{case.pk}/#node-resume_analysis"
    assert FirstCallNode.objects.filter(case=case, node="resume_analysis").count() == 1

    r = _add_material(client, case)
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/cases/{case.pk}/#node-web_research"
    material = FirstCallMaterial.objects.get(case=case)
    body = client.get(f"/cases/{case.pk}/").content.decode()
    assert material.title in body

    child_codes = [_generate(client, case, node).status_code for node in NODE_KEYS[1:]]
    assert child_codes == [HTTPStatus.FOUND] * 4
    assert FirstCallNode.objects.filter(case=case).count() == 5

    body = client.get(f"/cases/{case.pk}/").content.decode()
    assert body.count('data-node-status="generated"') == 5
    assert 'data-upstream="resume_analysis"' in body
    assert 'data-upstream="web_research"' in body
    assert 'data-upstream="analysis"' in body
    assert 'data-upstream="talking_points"' in body
    assert "data-final-result" in body
    assert "开场" in body
    assert "结构化岗位推荐话术" in body
    # 最终结果区同时包含沟通要点摘要
    assert "可入职时间点" in body
    assert "沟通要点" in body


def test_generate_502_error_renders_banner(client, org, monkeypatch):
    _login(client, org["user"])

    def boom(**_kwargs):
        msg = "模型网关连接失败或超时，请稍后重试"
        raise NodeError(msg, status=502)

    monkeypatch.setattr("hrp.firstcall.services.generate_node", boom)
    r = _generate(client, org["case"], "resume_analysis", resume_text="简历")
    assert r.status_code == HTTPStatus.BAD_GATEWAY
    body = r.content.decode()
    assert "模型网关连接失败或超时" in body
    assert "data-final-result" in body


# ── 材料录入 / 删除 ────────────────────────────────────────────────────────


def test_material_add_validation_errors(client, org):
    _login(client, org["user"])
    case = org["case"]
    r = _add_material(client, case, source_type="web")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "材料来源类型不合法" in r.content.decode()
    assert FirstCallMaterial.objects.count() == 0

    r = _add_material(client, case, title="  ")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "材料标题不能为空" in r.content.decode()


def test_material_delete_and_cross_case_404(client, org):
    _login(client, org["user"])
    case = org["case"]
    _add_material(client, case)
    material = FirstCallMaterial.objects.get(case=case)
    other_case = Case.objects.create(
        team=case.team, owner=org["user"], code="C-003", title="同一用户的另一案件"
    )
    r = client.post(
        f"/cases/{other_case.pk}/first-call/materials/{material.pk}/delete/"
    )
    assert r.status_code == HTTPStatus.NOT_FOUND
    assert FirstCallMaterial.objects.filter(pk=material.pk).exists()

    r = client.post(f"/cases/{case.pk}/first-call/materials/{material.pk}/delete/")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/cases/{case.pk}/#node-web_research"
    assert not FirstCallMaterial.objects.filter(pk=material.pk).exists()


def test_first_call_page_redirect_preserved_for_material_forms(client, org):
    _login(client, org["user"])
    case = org["case"]
    r = _add_material(client, case, page="first_call")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/cases/{case.pk}/first-call/#node-web_research"


# ── 判定回填 ───────────────────────────────────────────────────────────────


def test_talking_point_judgment_post_and_validation(client, org, monkeypatch):
    _login(client, org["user"])
    case = org["case"]
    # 未生成沟通要点时保存判定 → 400
    r = client.post(
        f"/cases/{case.pk}/first-call/talking-points/judgments/",
        {
            "judgment-M1-verdict": "命中",
            "judgment-M1-strength": "强",
            "judgment-M1-evidence": "原话",
        },
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "请先生成沟通要点" in r.content.decode()

    _full_chain_via_views(client, case)
    r = client.post(
        f"/cases/{case.pk}/first-call/talking-points/judgments/",
        {
            "judgment-M1-verdict": "命中",
            "judgment-M1-strength": "强",
            "judgment-M1-evidence": "「涨幅到 30% 我会考虑」",
            "judgment-R2-verdict": "排除",
            "judgment-R2-strength": "",
            "judgment-R2-evidence": "「头衔不是问题」",
        },
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/cases/{case.pk}/#node-talking_points"
    row = FirstCallNode.objects.filter(case=case, node="talking_points").get()
    points = {
        p["key"]: p
        for p in row.output_payload["motivations"] + row.output_payload["resistances"]
    }
    assert points["M1"]["verdict"] == "命中"
    assert points["M1"]["strength"] == "强"
    assert points["M1"]["evidence"] == "「涨幅到 30% 我会考虑」"
    assert points["R2"]["verdict"] == "排除"
    assert points["M2"]["verdict"] == "待确认"

    body = client.get(f"/cases/{case.pk}/").content.decode()
    assert "「涨幅到 30% 我会考虑」" in body

    # 非法 key / 非法 verdict → 400 且不落库
    r = client.post(
        f"/cases/{case.pk}/first-call/talking-points/judgments/",
        {"judgment-X9-verdict": "命中"},
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "存在未知要点 key" in r.content.decode()

    r = client.post(
        f"/cases/{case.pk}/first-call/talking-points/judgments/",
        {
            "judgment-M1-verdict": "maybe",
            "judgment-M1-strength": "",
            "judgment-M1-evidence": "",
        },
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    row.refresh_from_db()
    assert row.version == 1
    points = {
        p["key"]: p
        for p in row.output_payload["motivations"] + row.output_payload["resistances"]
    }
    assert points["M1"]["verdict"] == "命中"


def test_judgment_fields_render_for_all_points(client, org):
    _login(client, org["user"])
    case = org["case"]
    _full_chain_via_views(client, case)
    body = client.get(f"/cases/{case.pk}/").content.decode()
    for key in ("M1", "M10", "R1", "R10"):
        assert f'name="judgment-{key}-verdict"' in body
        assert f'name="judgment-{key}-strength"' in body
        assert f'name="judgment-{key}-evidence"' in body
    assert 'for="judgment-M1-verdict"' in body
    assert body.count('for="judgment-') >= 60


def test_seed_demo_injects_resume_idempotently():
    call_command("seed_demo", "--force")
    call_command("seed_demo", "--force")
    case = Case.objects.get(code="C-DEMO-001")
    resumes = Resume.objects.filter(candidate__case=case)
    assert resumes.count() == 1
    assert resumes.first().raw_text.strip()
    assert FirstCallMaterial.objects.filter(case=case).count() == 0


def test_add_material_rejects_non_http_url(client, org):
    _login(client, org["user"])
    case = org["case"]
    r = _add_material(client, case, url="javascript:alert(1)")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "材料链接" in r.content.decode()
    assert FirstCallMaterial.objects.count() == 0


def test_generate_rejects_when_long_task_slots_full(client, org, monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    _login(client, org["user"])
    case = org["case"]
    with long_task_slot():
        r = _generate(client, case, "resume_analysis", resume_text="简历文本")
    assert r.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in r.content.decode()
    assert FirstCallNode.objects.count() == 0
