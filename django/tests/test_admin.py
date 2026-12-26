from __future__ import annotations

from http import HTTPStatus

import pytest
from django.conf import settings
from django.contrib import admin as dj_admin
from django.template.loader import get_template

from hrp.accounts.models import User
from hrp.audit.models import AuditLog

pytestmark = pytest.mark.django_db


def test_unfold_is_first_installed_app():
    assert settings.INSTALLED_APPS[0] == "unfold"


def test_admin_login_page_uses_unfold(client):
    r = client.get("/admin/login/")
    assert r.status_code == HTTPStatus.OK
    assert "unfold" in r.content.decode()

    tpl = get_template("admin/login.html")
    origin = str(
        getattr(tpl.origin, "name", "") or getattr(tpl.origin, "template_name", "")
    )
    assert "unfold" in origin


def test_staff_admin_index_lists_registered_models(admin_client):
    r = admin_client.get("/admin/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "审计日志" in body
    assert "案件" in body


def test_non_staff_user_cannot_access_admin(client):
    user = User.objects.create_user(username="plain")
    user.set_password("pass-12345")
    user.save()
    client.force_login(user)
    r = client.get("/admin/")
    assert r.status_code == HTTPStatus.FOUND
    assert "/admin/login/" in r["Location"]


def test_anonymous_redirected_to_admin_login(client):
    r = client.get("/admin/")
    assert r.status_code == HTTPStatus.FOUND
    assert "/admin/login/" in r["Location"]


def test_audit_log_admin_is_read_only(rf):
    staff = User.objects.create_user(username="root", is_staff=True, is_superuser=True)
    request = rf.get("/admin/")
    request.user = staff

    model_admin = dj_admin.site._registry[AuditLog]  # noqa: SLF001
    assert model_admin.has_add_permission(request) is False
    assert model_admin.has_change_permission(request) is False
    assert model_admin.has_delete_permission(request) is False
    assert model_admin.has_view_permission(request) is True
