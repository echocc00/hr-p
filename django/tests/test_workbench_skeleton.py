from __future__ import annotations

from http import HTTPStatus

import pytest
from django.urls import reverse

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Case
from hrp.rubric.models import RubricVersion
from hrp.workbench.steps import STEP_KEYS

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(
        username="consultant",
        team=team_a,
        data_scope=DataScope.SELF,
    )
    other = User.objects.create_user(
        username="other",
        team=team_b,
        data_scope=DataScope.SELF,
    )
    own_case = Case.objects.create(
        team=team_a,
        owner=user,
        code="C-001",
        title="自己的案件",
        stage=Case.Stage.DIAGNOSIS,
    )
    other_case = Case.objects.create(
        team=team_b,
        owner=other,
        code="C-002",
        title="他组案件",
    )
    return {
        "user": user,
        "other": other,
        "own_case": own_case,
        "other_case": other_case,
    }


def test_anonymous_redirected_to_login(client, org):
    for url in [
        "/",
        "/cases/",
        f"/cases/{org['own_case'].pk}/",
        f"/cases/{org['own_case'].pk}/first-call/",
        f"/cases/{org['own_case'].pk}/interview/",
        "/rubric/",
        f"/htmx/cases/{org['own_case'].pk}/step/diagnosis/",
    ]:
        r = client.get(url)
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url


def test_login_and_logout_flow(client, org):
    user = org["user"]
    user.set_password("pass-12345")
    user.save()
    r = client.post("/login/", {"username": "consultant", "password": "pass-12345"})
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == "/"

    r = client.post("/logout/")
    assert r.status_code == HTTPStatus.FOUND
    assert "/login/" in r["Location"]


def test_theme_switch_rendered_on_login_and_workbench(client, org):
    r = client.get("/login/")
    assert r.status_code == HTTPStatus.OK
    login_body = r.content.decode()
    for option in ("light", "dark", "auto"):
        assert f'data-theme-option="{option}"' in login_body
    assert "workbench/js/theme.js" in login_body
    assert "workbench/js/theme-init.js" in login_body

    client.force_login(org["user"])
    r = client.get("/")
    assert r.status_code == HTTPStatus.OK
    workbench_body = r.content.decode()
    for option in ("light", "dark", "auto"):
        assert f'data-theme-option="{option}"' in workbench_body
    assert "workbench/js/theme.js" in workbench_body
    assert "workbench/js/theme-init.js" in workbench_body


def test_case_list_only_shows_visible_cases(client, org):
    client.force_login(org["user"])
    r = client.get("/cases/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "自己的案件" in body
    assert "他组案件" not in body


def test_interview_page_has_six_step_skeleton_and_htmx(client, org):
    client.force_login(org["user"])
    case = org["own_case"]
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
    assert "当前" in body


def test_case_detail_forbidden_for_other_scope_and_404_missing(client, org):
    client.force_login(org["user"])
    r = client.get(f"/cases/{org['other_case'].pk}/")
    assert r.status_code == HTTPStatus.FORBIDDEN
    r = client.get("/cases/999999/")
    assert r.status_code == HTTPStatus.NOT_FOUND


def test_htmx_step_returns_partial(client, org):
    client.force_login(org["user"])
    case = org["own_case"]
    r = client.get(f"/htmx/cases/{case.pk}/step/callprep/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "<html" not in body.lower()
    assert "提纲" in body
    assert "后续阶段" in body

    assert (
        client.get(f"/htmx/cases/{case.pk}/step/nope/").status_code
        == HTTPStatus.NOT_FOUND
    )
    assert (
        client.get("/htmx/cases/999999/step/profile/").status_code
        == HTTPStatus.NOT_FOUND
    )
    r = client.get(f"/htmx/cases/{org['other_case'].pk}/step/profile/")
    assert r.status_code == HTTPStatus.FORBIDDEN


def test_first_call_page_shows_five_node_chain(client, org):
    client.force_login(org["user"])
    r = client.get(f"/cases/{org['own_case'].pk}/first-call/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "首轮沟通" in body
    assert 'data-node="resume_analysis"' in body
    assert "后续 phase 实现" not in body


def test_rubric_list_empty_and_with_data(client, org):
    client.force_login(org["user"])
    r = client.get("/rubric/")
    assert r.status_code == HTTPStatus.OK
    assert "还没有评分表" in r.content.decode()

    RubricVersion.objects.create(name="猎头辅导评分表", version="v1")
    r = client.get("/rubric/")
    assert r.status_code == HTTPStatus.OK
    assert "猎头辅导评分表" in r.content.decode()


def test_home_empty_state_and_shell(client, org):
    user = User.objects.create_user(username="fresh", data_scope=DataScope.SELF)
    client.force_login(user)
    r = client.get("/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "fresh" in body
    assert "unfold/js/htmx/htmx.js" in body
    assert "unfold/js/alpine/alpine.js" in body
    assert "x-data" in body
    assert reverse("workbench:case_list") in body
    assert reverse("workbench:rubric_list") in body
