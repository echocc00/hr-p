from __future__ import annotations

from http import HTTPStatus

import pytest
from django.conf import settings
from django.test import RequestFactory
from django.test import override_settings
from django.urls import reverse

from hrp.accounts.adapters import AccountAdapter
from hrp.accounts.adapters import SocialAccountAdapter
from hrp.accounts.models import User

pytestmark = pytest.mark.django_db

SIGNUP_PAYLOAD = {
    "email": "stranger@example.com",
    "username": "stranger",
    "password1": "Str0ng-pass-12345",
    "password2": "Str0ng-pass-12345",
}


def test_registration_is_closed_by_default():
    assert settings.ACCOUNT_ALLOW_REGISTRATION is False


def test_signup_adapters_refuse_by_default():
    request = RequestFactory().get("/accounts/signup/")
    assert AccountAdapter().is_open_for_signup(request) is False
    assert SocialAccountAdapter().is_open_for_signup(request, None) is False


def test_signup_endpoint_closed_by_default(client):
    response = client.post(reverse("account_signup"), SIGNUP_PAYLOAD)
    assert response.status_code == HTTPStatus.OK
    assert User.objects.filter(username="stranger").count() == 0
    assert "form" not in response.context


@override_settings(ACCOUNT_ALLOW_REGISTRATION=True)
def test_signup_endpoint_open_when_explicitly_enabled(client):
    response = client.get(reverse("account_signup"))
    assert response.status_code == HTTPStatus.OK
    assert "form" in response.context
