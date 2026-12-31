"""外部服务适配器运行期策略: 生产 fail-closed 回归."""

from __future__ import annotations

import types

import pytest
from django.test import override_settings

from hrp.integrations import runtime
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import get_llm_client
from hrp.leads.search_providers import FakeSearchProvider
from hrp.leads.search_providers import SearchError
from hrp.leads.search_providers import get_search_provider
from hrp.leads.search_providers import search_provider_status
from hrp.outreach.errors import LookupSourceError
from hrp.outreach.lookup_providers import FakeContactProvider
from hrp.outreach.lookup_providers import get_contact_provider

_ENV_KEYS = (
    "HRP_LLM_BASE_URL",
    "HRP_LEAD_SEARCH_PROVIDER",
    "HRP_LEAD_SEARCH_BASE_URL",
    "HRP_CONTACT_PROVIDER",
    "HRP_CONTACT_PROVIDER_BASE_URL",
    "HRP_PDL_API_KEY",
)


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch):
    for name in _ENV_KEYS:
        monkeypatch.delenv(name, raising=False)


def test_fake_providers_allowed_by_default_in_local_and_test_settings(monkeypatch):
    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "fake")
    assert isinstance(get_llm_client(), FakeLLMClient)
    assert isinstance(get_search_provider(), FakeSearchProvider)
    assert isinstance(get_contact_provider(), FakeContactProvider)


@override_settings(ALLOW_FAKE_PROVIDERS=False)
def test_llm_fails_closed_when_fake_disabled():
    with pytest.raises(LLMError) as exc:
        get_llm_client()
    assert "HRP_LLM_BASE_URL" in str(exc.value)
    assert "HRP_ALLOW_FAKE=1" in str(exc.value)


@override_settings(ALLOW_FAKE_PROVIDERS=False)
def test_search_fails_closed_when_fake_disabled():
    with pytest.raises(SearchError) as exc:
        get_search_provider()
    assert "HRP_ALLOW_FAKE=1" in exc.value.message
    ok, hint = search_provider_status()
    assert ok is False
    assert "HRP_ALLOW_FAKE=1" in hint


@override_settings(ALLOW_FAKE_PROVIDERS=False)
def test_contact_provider_fake_requires_explicit_flag(monkeypatch):
    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "fake")
    with pytest.raises(LookupSourceError) as exc:
        get_contact_provider()
    assert "HRP_ALLOW_FAKE=1" in exc.value.message
    assert "演示数据" in exc.value.message


@override_settings(ALLOW_FAKE_PROVIDERS=False)
def test_contact_provider_unconfigured_still_reports_missing_config():
    with pytest.raises(LookupSourceError) as exc:
        get_contact_provider()
    assert "未配置第三方数据服务" in exc.value.message


@override_settings(ALLOW_FAKE_PROVIDERS=True)
def test_explicit_allow_flag_restores_fake_providers(monkeypatch):
    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "fake")
    assert isinstance(get_llm_client(), FakeLLMClient)
    assert isinstance(get_search_provider(), FakeSearchProvider)
    assert isinstance(get_contact_provider(), FakeContactProvider)


def test_fake_providers_default_denied_when_setting_missing(monkeypatch):
    monkeypatch.setattr(runtime, "settings", types.SimpleNamespace())
    assert runtime.fake_providers_allowed() is False
