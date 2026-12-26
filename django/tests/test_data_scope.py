from __future__ import annotations

from http import HTTPStatus

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied

from hrp.accounts.models import DataScope
from hrp.accounts.models import Role
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.accounts.services import assert_can_access
from hrp.accounts.services import bulk_delete_for_user
from hrp.accounts.services import bulk_update_for_user
from hrp.accounts.services import can_access
from hrp.audit.models import AuditLog
from hrp.cases.models import Case

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    hq = Team.objects.create(name="华东一组", code="east-1")
    sub = Team.objects.create(name="华东一组A队", code="east-1-a", parent=hq)
    other = Team.objects.create(name="华北一组", code="north-1")
    Role.objects.create(name="顾问", code="consultant", data_scope=DataScope.SELF)

    u_self = User.objects.create_user(
        username="self1", team=hq, data_scope=DataScope.SELF
    )
    u_team = User.objects.create_user(
        username="team1", team=hq, data_scope=DataScope.TEAM
    )
    u_all = User.objects.create_user(
        username="all1", team=other, data_scope=DataScope.ALL
    )
    u_other = User.objects.create_user(
        username="other1", team=other, data_scope=DataScope.SELF
    )
    u_sub = User.objects.create_user(
        username="sub1", team=sub, data_scope=DataScope.SELF
    )
    u_noteam = User.objects.create_user(
        username="noteam", team=None, data_scope=DataScope.TEAM
    )
    boss = User.objects.create_user(
        username="boss",
        team=None,
        data_scope=DataScope.SELF,
        is_superuser=True,
    )

    c_self = Case.objects.create(
        team=hq, owner=u_self, code="C-001", title="自己的案件"
    )
    c_team = Case.objects.create(team=hq, owner=u_team, code="C-002", title="同组案件")
    c_sub = Case.objects.create(team=sub, owner=u_sub, code="C-003", title="子组案件")
    c_other = Case.objects.create(
        team=other, owner=u_other, code="C-004", title="他组案件"
    )
    c_noteam = Case.objects.create(
        team=None, owner=u_noteam, code="C-005", title="无组案件"
    )

    return {
        "teams": {"hq": hq, "sub": sub, "other": other},
        "users": {
            "self": u_self,
            "team": u_team,
            "all": u_all,
            "other": u_other,
            "sub": u_sub,
            "noteam": u_noteam,
            "boss": boss,
        },
        "cases": {
            "self": c_self,
            "team": c_team,
            "sub": c_sub,
            "other": c_other,
            "noteam": c_noteam,
        },
    }


def _ids(qs) -> set[int]:
    return set(qs.values_list("pk", flat=True))


def test_scope_self_only_sees_own(org):
    u = org["users"]["self"]
    c = org["cases"]
    assert _ids(Case.objects.for_user(u)) == {c["self"].pk}


def test_scope_team_sees_team_and_descendants(org):
    u = org["users"]["team"]
    c = org["cases"]
    assert _ids(Case.objects.for_user(u)) == {c["self"].pk, c["team"].pk, c["sub"].pk}


def test_scope_all_sees_everything(org):
    u = org["users"]["all"]
    assert _ids(Case.objects.for_user(u)) == _ids(Case.objects.all())


def test_superuser_sees_everything(org):
    boss = org["users"]["boss"]
    assert _ids(Case.objects.for_user(boss)) == _ids(Case.objects.all())


def test_scope_team_without_team_falls_back_to_self(org):
    u = org["users"]["noteam"]
    c = org["cases"]
    assert _ids(Case.objects.for_user(u)) == {c["noteam"].pk}


def test_anonymous_sees_nothing(org):
    assert _ids(Case.objects.for_user(AnonymousUser())) == set()


def test_can_access(org):
    c = org["cases"]
    users = org["users"]
    assert can_access(users["self"], c["self"])
    assert not can_access(users["self"], c["other"])
    assert can_access(users["team"], c["sub"])
    assert not can_access(users["team"], c["other"])
    assert can_access(users["all"], c["other"])
    assert can_access(users["boss"], c["other"])
    assert not can_access(AnonymousUser(), c["self"])


def test_assert_can_access_denies_and_audits(org):
    u = org["users"]["self"]
    other_case = org["cases"]["other"]
    with pytest.raises(PermissionDenied):
        assert_can_access(u, other_case, action="view")
    log = AuditLog.objects.get(action="permission_denied")
    assert log.actor_id == u.pk
    assert log.object_type == "cases.Case"
    assert log.object_id == str(other_case.pk)
    assert log.after == {"action": "view"}

    own_case = org["cases"]["self"]
    assert assert_can_access(u, own_case) is True
    assert AuditLog.objects.filter(action="permission_denied").count() == 1


def test_forbidden_request_persists_permission_denied_audit(client, org):
    """Regression: ATOMIC_REQUESTS rollback must not discard the denial audit."""
    user = org["users"]["self"]
    other_case = org["cases"]["other"]
    client.force_login(user)

    r = client.get(f"/cases/{other_case.pk}/")

    assert r.status_code == HTTPStatus.FORBIDDEN
    log = AuditLog.objects.get(action="permission_denied")
    assert log.actor_id == user.pk
    assert log.object_type == "cases.Case"
    assert log.object_id == str(other_case.pk)
    assert log.after == {"action": "view"}


def test_bulk_update_only_touches_visible_rows(org):
    u = org["users"]["self"]
    c = org["cases"]
    updated = bulk_update_for_user(
        u,
        Case,
        [c["self"].pk, c["other"].pk],
        title="批量改名",
    )
    assert updated == 1
    c["self"].refresh_from_db()
    c["other"].refresh_from_db()
    assert c["self"].title == "批量改名"
    assert c["other"].title == "他组案件"


def test_bulk_delete_only_touches_visible_rows(org):
    u = org["users"]["team"]
    c = org["cases"]
    deleted = bulk_delete_for_user(u, Case, [c["self"].pk, c["other"].pk])
    assert deleted == 1
    assert not Case.objects.filter(pk=c["self"].pk).exists()
    assert Case.objects.filter(pk=c["other"].pk).exists()
