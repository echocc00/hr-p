from http import HTTPStatus

import pytest

pytestmark = pytest.mark.django_db


def test_login_page_ok(client):
    r = client.get("/login/")
    assert r.status_code == HTTPStatus.OK
    assert "登录" in r.content.decode()


def test_home_requires_login(client):
    r = client.get("/")
    assert r.status_code == HTTPStatus.FOUND
    assert "/login/" in r["Location"]


def test_home_ok_after_login(client, django_user_model):
    user = django_user_model.objects.create_user(username="u1")
    user.set_password("pass12345")
    user.save()
    client.force_login(user)
    r = client.get("/")
    assert r.status_code == HTTPStatus.OK
    assert "u1" in r.content.decode()
