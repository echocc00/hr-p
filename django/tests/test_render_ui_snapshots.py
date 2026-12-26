from __future__ import annotations

import json

import pytest
from django.core.management import call_command

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Case

pytestmark = pytest.mark.django_db


def test_render_ui_snapshots(tmp_path):
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="snap", team=team, data_scope=DataScope.SELF
    )
    Case.objects.create(team=team, owner=user, code="C-SNAP", title="快照案件")

    out = tmp_path / "snaps"
    call_command(
        "render_ui_snapshots",
        out=str(out),
        static_base="http://127.0.0.1:9999",
        username="snap",
    )

    for page in ["login", "home", "case_list", "case_detail"]:
        assert (out / f"{page}.html").exists()

    detail = (out / "case_detail.html").read_text(encoding="utf-8")
    assert 'data-step="profile"' in detail
    assert "http://127.0.0.1:9999/static/workbench/css/tokens.css" in detail
    assert 'href="/static/' not in detail

    login = (out / "login.html").read_text(encoding="utf-8")
    assert "http://127.0.0.1:9999/static/workbench/css/tokens.css" in login

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert {page["name"] for page in manifest["pages"]} == {
        "login",
        "home",
        "case_list",
        "case_detail",
    }
