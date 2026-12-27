from __future__ import annotations

import json

import pytest
from django.core.management import call_command

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Case
from hrp.firstcall.models import FirstCallNode

pytestmark = pytest.mark.django_db

EXPECTED_NODE_COUNT = 5


def test_render_ui_snapshots(tmp_path):
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="snap", team=team, data_scope=DataScope.SELF
    )
    Case.objects.create(team=team, owner=user, code="C-SNAP", title="快照案件")
    User.objects.create_superuser(
        username="snap_admin", team=team, data_scope=DataScope.ALL
    )

    out = tmp_path / "snaps"
    call_command(
        "render_ui_snapshots",
        out=str(out),
        static_base="http://127.0.0.1:9999",
        username="snap",
        with_chain=True,
        admin_username="snap_admin",
    )

    for page in [
        "login",
        "home",
        "case_list",
        "case_detail",
        "first_call",
        "interview",
        "rubric_list",
        "case_detail_expanded",
        "first_call_expanded",
        "admin_login",
        "admin_index",
        "admin_case_list",
        "admin_case_change",
    ]:
        assert (out / f"{page}.html").exists()

    detail = (out / "case_detail.html").read_text(encoding="utf-8")
    assert 'data-node="resume_analysis"' in detail
    assert 'data-node="script"' in detail
    assert "data-final-result" in detail
    assert "http://127.0.0.1:9999/static/workbench/css/tokens.css" in detail
    assert 'href="/static/' not in detail
    assert FirstCallNode.objects.count() == EXPECTED_NODE_COUNT

    # 再次运行应保持幂等且不新增版本
    call_command(
        "render_ui_snapshots",
        out=str(tmp_path / "snaps2"),
        static_base="http://127.0.0.1:9999",
        username="snap",
        with_chain=True,
        admin_username="snap_admin",
    )
    assert FirstCallNode.objects.count() == EXPECTED_NODE_COUNT

    login = (out / "login.html").read_text(encoding="utf-8")
    assert "http://127.0.0.1:9999/static/workbench/css/tokens.css" in login

    admin_index = (out / "admin_index.html").read_text(encoding="utf-8")
    assert "HRP 管理后台" in admin_index

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert {page["name"] for page in manifest["pages"]} == {
        "login",
        "home",
        "case_list",
        "case_detail",
        "first_call",
        "interview",
        "rubric_list",
        "case_detail_expanded",
        "first_call_expanded",
        "admin_login",
        "admin_index",
        "admin_case_list",
        "admin_case_change",
    }
    assert manifest["admin_username"] == "snap_admin"
