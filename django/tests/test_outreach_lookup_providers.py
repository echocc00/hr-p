# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.firstcall.social_search import SocialCandidate
from hrp.firstcall.social_search import SocialSearchError
from hrp.firstcall.social_search import SocialSearchResult
from hrp.outreach import lookup_providers
from hrp.outreach import services
from hrp.outreach.constants import LOOKUP_VALUE_MAX
from hrp.outreach.errors import LookupSourceError
from hrp.outreach.lookup_providers import FakeContactProvider
from hrp.outreach.lookup_providers import HttpJsonContactProvider
from hrp.outreach.lookup_providers import PeopleDataLabsProvider
from hrp.outreach.lookup_providers import contact_provider_status
from hrp.outreach.lookup_providers import get_contact_provider
from hrp.outreach.lookup_social import collect_social_candidates
from hrp.outreach.lookup_social import derive_usernames


class _FakeResponse:
    def __init__(self, payload: bytes | str) -> None:
        self._data = payload.encode("utf-8") if isinstance(payload, str) else payload

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            data, self._data = self._data, b""
            return data
        data, self._data = self._data[:size], self._data[size:]
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class _Recorder:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append((request, timeout))
        if self.error is not None:
            raise self.error
        return _FakeResponse(self.response)


pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        "HRP_CONTACT_PROVIDER",
        "HRP_CONTACT_PROVIDER_BASE_URL",
        "HRP_CONTACT_PROVIDER_API_KEY",
        "HRP_CONTACT_PROVIDER_TIMEOUT",
        "HRP_PDL_API_KEY",
        "HRP_PDL_BASE_URL",
        "HRP_PDL_TIMEOUT",
        "HRP_LEAD_SEARCH_PROVIDER",
        "HRP_LEAD_SEARCH_BASE_URL",
        "HRP_LEAD_SEARCH_API_KEY",
        "HRP_LEAD_SEARCH_TIMEOUT",
        "HRP_MAIGRET_BIN",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def target():
    team = Team.objects.create(name="华东一组", code="east-prov")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return services.create_target(
        user=user,
        name="周明",
        company="某量化私募",
        position="量化研究员",
        email="zhou.ming@example.com",
        linkedin_url="https://www.linkedin.com/in/zhouming-demo",
    )


def test_unconfigured_provider_raises_and_never_falls_back_to_fake():
    with pytest.raises(LookupSourceError) as excinfo:
        get_contact_provider()
    assert "未配置第三方数据服务" in excinfo.value.message
    assert "HRP_PDL_API_KEY" in excinfo.value.message
    assert "HRP_CONTACT_PROVIDER_BASE_URL" in excinfo.value.message
    configured, hint = contact_provider_status()
    assert configured is False
    assert "未配置第三方数据服务" in hint
    assert "fake_demo" not in hint


def test_get_contact_provider_explicit_modes(monkeypatch):
    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "fake")
    provider = get_contact_provider()
    assert isinstance(provider, FakeContactProvider)
    configured, hint = contact_provider_status()
    assert configured is True
    assert "fake_demo" in hint

    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "http_json")
    with pytest.raises(LookupSourceError) as excinfo:
        get_contact_provider()
    assert "HRP_CONTACT_PROVIDER_BASE_URL" in excinfo.value.message

    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "pdl")
    with pytest.raises(LookupSourceError) as excinfo:
        get_contact_provider()
    assert "HRP_PDL_API_KEY" in excinfo.value.message

    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "bogus")
    with pytest.raises(LookupSourceError) as excinfo:
        get_contact_provider()
    assert "不支持的第三方数据服务配置" in excinfo.value.message


def test_get_contact_provider_auto_prefers_pdl_then_http_json(monkeypatch):
    monkeypatch.setenv("HRP_CONTACT_PROVIDER_BASE_URL", "http://127.0.0.1:9999/enrich")
    provider = get_contact_provider()
    assert isinstance(provider, HttpJsonContactProvider)
    assert provider.base_url == "http://127.0.0.1:9999/enrich"

    monkeypatch.setenv("HRP_PDL_API_KEY", "pdl-secret")
    monkeypatch.setenv("HRP_PDL_BASE_URL", "http://127.0.0.1:9998")
    monkeypatch.setenv("HRP_PDL_TIMEOUT", "3.5")
    provider = get_contact_provider()
    assert isinstance(provider, PeopleDataLabsProvider)
    assert provider.base_url == "http://127.0.0.1:9998"
    assert provider.timeout == 3.5


def test_fake_provider_marks_demo_and_matches_keywords(target):
    provider = FakeContactProvider()
    items = provider.enrich(target)
    assert {item.kind for item in items} == {"email", "linkedin", "social"}
    assert all(item.label.startswith("【演示数据】") for item in items)
    assert all(item.provider == "fake_demo" for item in items)
    assert all(item.evidence for item in items)

    other = services.create_target(user=target.owner, name="不存在的人")
    assert provider.enrich(other) == []


def test_http_json_provider_posts_target_and_parses_results(target, monkeypatch):
    recorder = _Recorder(
        response=json.dumps(
            {
                "results": [
                    {
                        "kind": "email",
                        "value": "zhou.ming@example.com",
                        "label": "工作邮箱",
                        "source_url": "https://provider.example.com/profile/1",
                        "evidence": "公开来源",
                    },
                    {
                        "kind": "phone",
                        "value": "+86 138 0000 1234",
                        "label": "工作电话",
                    },
                    {"kind": "social", "value": "https://x.com/zhouming_demo"},
                ]
            }
        )
    )
    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", recorder
    )
    provider = HttpJsonContactProvider(
        "http://127.0.0.1:9999/enrich/", api_key="secret-token", timeout=4.0
    )
    items = provider.enrich(target)
    assert len(recorder.requests) == 1
    request, timeout = recorder.requests[0]
    assert request.full_url == "http://127.0.0.1:9999/enrich"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer secret-token"
    assert timeout == 4.0
    body = json.loads(request.data.decode("utf-8"))
    assert body["name"] == "周明"
    assert body["company"] == "某量化私募"
    assert body["email"] == "zhou.ming@example.com"
    assert body["linkedin_url"] == "https://www.linkedin.com/in/zhouming-demo"
    assert [item.kind for item in items] == ["email", "phone", "social"]
    assert all(item.provider == "http_json" for item in items)
    assert items[0].source_url == "https://provider.example.com/profile/1"
    assert items[0].evidence == "公开来源"


def test_http_json_provider_maps_errors(monkeypatch, target):
    provider = HttpJsonContactProvider("http://127.0.0.1:9999/enrich")
    with pytest.raises(LookupSourceError) as excinfo:
        HttpJsonContactProvider("ftp://127.0.0.1/enrich").enrich(target)
    assert "http 或 https" in excinfo.value.message

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", _raise_http_401
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    assert "鉴权失败（HTTP 401）" in excinfo.value.message

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", _raise_http_500
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    assert "HTTP 500" in excinfo.value.message

    def _raise_network(request, timeout=None):
        msg = "refused"
        raise urllib.error.URLError(msg)

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", _raise_network
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    assert "连接失败或超时" in excinfo.value.message

    for payload, expected in (
        ("not json", "返回结构不符合预期"),
        (json.dumps({"results": "oops"}), "需 results 列表"),
        (
            json.dumps({"results": [{"kind": "bogus", "value": "x"}]}),
            "不支持的候选类型",
        ),
        (json.dumps({"results": [{"kind": "email", "value": ""}]}), "缺少值"),
        (
            json.dumps(
                {
                    "results": [
                        {
                            "kind": "email",
                            "value": "a@example.com",
                            "source_url": "javascript:alert(1)",
                        }
                    ]
                }
            ),
            "不是 http/https",
        ),
    ):
        monkeypatch.setattr(
            "hrp.outreach.lookup_providers.urllib.request.urlopen",
            _Recorder(response=payload),
        )
        with pytest.raises(LookupSourceError) as excinfo:
            provider.enrich(target)
        assert expected in excinfo.value.message


def _raise_http_401(request, timeout=None):
    url = "http://127.0.0.1:9999/enrich"
    msg = "unauthorized"
    raise urllib.error.HTTPError(url, 401, msg, {}, io.BytesIO(b""))


def _raise_http_500(request, timeout=None):
    url = "http://127.0.0.1:9999/enrich"
    msg = "error"
    raise urllib.error.HTTPError(url, 500, msg, {}, io.BytesIO(b""))


def test_pdl_provider_request_and_mapping(target, monkeypatch):
    payload = {
        "status": 200,
        "data": {
            "emails": [{"address": "zhou.ming@example.com"}],
            "phone_numbers": ["+86 138 0000 1234", {"phone": "021-12345678"}],
            "profiles": [
                {
                    "network": "linkedin",
                    "url": "https://www.linkedin.com/in/zhouming-demo",
                },
                {"network": "twitter", "url": "https://x.com/zhouming_demo"},
            ],
            "linkedin_url": "https://www.linkedin.com/in/zhouming-demo",
            "github_url": "https://github.com/zhouming",
        },
    }
    recorder = _Recorder(response=json.dumps(payload))
    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", recorder
    )
    provider = PeopleDataLabsProvider(
        "pdl-secret", base_url="http://127.0.0.1:9998", timeout=5.0
    )
    items = provider.enrich(target)
    assert len(recorder.requests) == 1
    request, timeout = recorder.requests[0]
    assert request.full_url == "http://127.0.0.1:9998/v5/person/enrich"
    assert request.get_method() == "POST"
    assert request.get_header("X-api-key") == "pdl-secret"
    assert timeout == 5.0
    body = json.loads(request.data.decode("utf-8"))
    assert body == {
        "name": "周明",
        "company": "某量化私募",
        "profile": "https://www.linkedin.com/in/zhouming-demo",
        "email": "zhou.ming@example.com",
    }
    kinds = [item.kind for item in items]
    assert kinds.count("email") == 1
    assert kinds.count("phone") == 2
    assert kinds.count("linkedin") == 1  # profiles 与 linkedin_url 去重
    assert kinds.count("social") == 1
    assert kinds.count("github") == 1
    assert all(item.provider == "people_data_labs" for item in items)
    social = next(item for item in items if item.kind == "social")
    assert social.label == "twitter"
    assert social.value == "https://x.com/zhouming_demo"
    email = next(item for item in items if item.kind == "email")
    assert email.evidence.startswith("PDL Person Enrichment")
    assert email.source_url == "https://www.peopledatalabs.com"


def test_pdl_provider_404_and_errors(target, monkeypatch):
    provider = PeopleDataLabsProvider("pdl-secret")

    def _raise_404(request, timeout=None):
        url = "https://api.peopledatalabs.com/v5/person/enrich"
        msg = "not found"
        raise urllib.error.HTTPError(url, 404, msg, {}, io.BytesIO(b""))

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", _raise_404
    )
    assert provider.enrich(target) == []

    def _raise_401(request, timeout=None):
        url = "https://api.peopledatalabs.com/v5/person/enrich"
        msg = "unauthorized"
        raise urllib.error.HTTPError(url, 401, msg, {}, io.BytesIO(b""))

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen", _raise_401
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    assert "People Data Labs 鉴权失败（HTTP 401）" in excinfo.value.message

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen",
        _Recorder(response="not json"),
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    assert "返回结构不符合预期" in excinfo.value.message

    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen",
        _Recorder(response=json.dumps({"status": 200})),
    )
    assert provider.enrich(target) == []


def test_derive_usernames_from_email_links_and_raw(target):
    chinese = services.create_target(user=target.owner, name="陈岚")
    assert derive_usernames(chinese, "") == []

    assert derive_usernames(target, "") == ["zhou.ming", "zhouming-demo"]
    # 去重后按 邮箱前缀 → GitHub → 领英 slug 顺序
    assert derive_usernames(
        services.create_target(
            user=target.owner,
            name="林嘉",
            email="lin.jia@example.com",
            github_url="https://github.com/linjia-demo/batlife",
            linkedin_url="https://www.linkedin.com/in/lin-jia-88/",
        ),
        "",
    ) == ["lin.jia", "linjia-demo", "lin-jia-88"]
    assert derive_usernames(target, "foo, bar@example.com") == ["foo", "bar"]
    assert derive_usernames(target, "中文名, ok_user") == ["ok_user"]


def _social_candidate(site: str, url: str) -> SocialCandidate:
    return SocialCandidate(
        site=site,
        url=url,
        material_title=f"社交平台·{site}：zhouming",
        material_content=f"候选社交账号线索（待人工核实）\n站点：{site}\n主页链接：{url}",
    )


def test_collect_social_candidates_maps_and_isolates_errors(target):
    calls = []

    def search_fn(username):
        calls.append(username)
        return SocialSearchResult(
            raw_input=username,
            username=username,
            derived_from_email=False,
            candidates=[
                _social_candidate(
                    "LinkedIn", "https://www.linkedin.com/in/zhouming-demo"
                ),
                _social_candidate("GitHub", "https://github.com/zhouming-demo"),
                _social_candidate("X", "https://x.com/zhouming_demo"),
            ],
        )

    result = collect_social_candidates(
        target, raw_usernames="zhouming-demo", search_fn=search_fn
    )
    assert calls == ["zhouming-demo"]
    assert [(c.kind, c.value) for c in result.candidates] == [
        ("linkedin", "https://www.linkedin.com/in/zhouming-demo"),
        ("github", "https://github.com/zhouming-demo"),
        ("social", "https://x.com/zhouming_demo"),
    ]
    assert all(c.provider == "maigret" for c in result.candidates)
    assert all("待人工核实" in c.evidence for c in result.candidates)
    assert result.errors == []


def test_collect_social_candidates_chinese_and_errors(target):
    called = []

    def search_fn(username):
        called.append(username)
        msg = "未找到 Maigret 检索命令（请安装 maigret 或配置 HRP_MAIGRET_BIN）"
        raise SocialSearchError(msg)

    chinese = services.create_target(user=target.owner, name="陈岚")
    result = collect_social_candidates(chinese, raw_usernames="", search_fn=search_fn)
    assert called == []
    assert result.candidates == []
    assert any("英文用户名" in err for err in result.errors)

    result = collect_social_candidates(
        target, raw_usernames="zhouming-demo", search_fn=search_fn
    )
    assert called == ["zhouming-demo"]
    assert result.candidates == []
    assert any(
        "社交检索失败（zhouming-demo）" in err and "未找到 Maigret" in err
        for err in result.errors
    )

    result = collect_social_candidates(
        target, raw_usernames="中文名，ok_user", search_fn=search_fn
    )
    assert any("已忽略不合法的候选用户名" in err for err in result.errors)
    assert called[-1] == "ok_user"

    def empty_search(username):
        return SocialSearchResult(
            raw_input=username,
            username=username,
            derived_from_email=False,
            candidates=[],
        )

    result = collect_social_candidates(
        target, raw_usernames="zhouming-demo", search_fn=empty_search
    )
    assert result.candidates == []
    assert any("未发现公开主页候选" in err for err in result.errors)


def test_collect_social_candidates_sanitizes_unexpected_exception(target):
    def search_fn(username):
        msg = "internal-token=abc123 stack trace detail"
        raise RuntimeError(msg)

    result = collect_social_candidates(
        target, raw_usernames="zhouming-demo", search_fn=search_fn
    )
    assert result.candidates == []
    assert result.errors == ["社交检索失败（zhouming-demo）：请稍后重试"]


def test_contact_provider_status_sanitizes_unexpected_exception(monkeypatch):
    def boom():
        msg = "secret-config-detail"
        raise RuntimeError(msg)

    monkeypatch.setattr(lookup_providers, "get_contact_provider", boom)
    configured, hint = contact_provider_status()
    assert configured is False
    assert hint == "第三方数据服务配置异常，请检查环境变量配置"
    assert "secret-config-detail" not in hint


def test_http_json_provider_truncates_unknown_kind_in_error(monkeypatch, target):
    provider = HttpJsonContactProvider("http://127.0.0.1:9999/enrich")
    payload = json.dumps({"results": [{"kind": "k" * 300, "value": "x"}]})
    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen",
        _Recorder(response=payload),
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    message = excinfo.value.message
    assert f"不支持的候选类型：{'k' * 80}…" in message
    assert "k" * 81 not in message


def test_http_json_provider_caps_candidate_count(monkeypatch, target):
    provider = HttpJsonContactProvider("http://127.0.0.1:9999/enrich")
    results = [{"kind": "email", "value": f"user{i}@example.com"} for i in range(150)]
    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen",
        _Recorder(response=json.dumps({"results": results})),
    )
    items = provider.enrich(target)
    assert len(items) == lookup_providers.MAX_PROVIDER_CANDIDATES
    assert len(items) == 100


def test_http_json_provider_caps_before_parsing_invalid_entries(monkeypatch, target):
    provider = HttpJsonContactProvider("http://127.0.0.1:9999/enrich")
    results = [
        {"kind": "email", "value": f"user{i}@example.com"}
        for i in range(lookup_providers.MAX_PROVIDER_CANDIDATES)
    ]
    results.append({"kind": "bogus", "value": "x"})
    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen",
        _Recorder(response=json.dumps({"results": results})),
    )
    items = provider.enrich(target)
    assert len(items) == lookup_providers.MAX_PROVIDER_CANDIDATES


def test_http_json_provider_sanitizes_control_chars_in_error(monkeypatch, target):
    provider = HttpJsonContactProvider("http://127.0.0.1:9999/enrich")
    payload = json.dumps({"results": [{"kind": "bad\nkind\r\t", "value": "x"}]})
    monkeypatch.setattr(
        "hrp.outreach.lookup_providers.urllib.request.urlopen",
        _Recorder(response=payload),
    )
    with pytest.raises(LookupSourceError) as excinfo:
        provider.enrich(target)
    message = excinfo.value.message
    assert "\n" not in message
    assert "\r" not in message
    assert "\t" not in message
    assert "bad kind" in message


@pytest.mark.parametrize(
    "control",
    [
        "\x85",
        "\x9f",
        "\u2028",
        "\u2029",
        "\u061c",
        "\u200e",
        "\u200f",
        "\u202e",
        "\u2066",
        "\u2069",
    ],
)
def test_short_value_sanitizes_extended_control_characters(control):
    assert lookup_providers._short_value(f"ok{control}value") == "ok value"  # noqa: SLF001


def test_short_value_sanitizes_only_bounded_prefix():
    raw = "a" * 79 + "\u202e" + "b" * 100_000
    cleaned = lookup_providers._short_value(raw)  # noqa: SLF001
    assert cleaned == "a" * 79 + " " + "…"


class _GuardedSequence:
    def __init__(self, items, limit):
        self._items = list(items)
        self._limit = limit
        self.seen = 0

    def __bool__(self):
        return True

    def __iter__(self):
        for index, item in enumerate(self._items):
            if index >= self._limit:
                msg = "iterated past candidate cap"
                raise AssertionError(msg)
            self.seen += 1
            yield item


class _UnusedSequence:
    def __bool__(self):
        return True

    def __iter__(self):
        msg = "should not iterate after candidate cap"
        raise AssertionError(msg)


def test_pdl_provider_stops_collecting_at_candidate_cap(monkeypatch, target):
    emails = _GuardedSequence(
        (f"user{i}@example.com" for i in range(150)),
        limit=lookup_providers.MAX_PROVIDER_CANDIDATES,
    )
    payload = {
        "data": {
            "emails": emails,
            "phone_numbers": _UnusedSequence(),
            "profiles": _UnusedSequence(),
            "linkedin_url": "https://www.linkedin.com/in/late",
        }
    }
    provider = PeopleDataLabsProvider("pdl-secret")
    monkeypatch.setattr(provider, "_request", lambda target: payload)
    items = provider.enrich(target)
    assert len(items) == lookup_providers.MAX_PROVIDER_CANDIDATES
    assert items[-1].value == "user99@example.com"
    assert emails.seen == lookup_providers.MAX_PROVIDER_CANDIDATES


@pytest.mark.parametrize("provider_kind", ["http_json", "pdl"])
def test_contact_providers_bound_oversized_candidate_values(
    monkeypatch, target, provider_kind
):
    long_value = "a" * 1_000
    if provider_kind == "http_json":
        provider = HttpJsonContactProvider("http://127.0.0.1:9999/enrich")
        payload = json.dumps({"results": [{"kind": "email", "value": long_value}]})
        monkeypatch.setattr(
            "hrp.outreach.lookup_providers.urllib.request.urlopen",
            _Recorder(response=payload),
        )
    else:
        provider = PeopleDataLabsProvider("pdl-secret")
        payload = {"data": {"emails": [{"address": long_value}]}}
        monkeypatch.setattr(provider, "_request", lambda target: payload)
    items = provider.enrich(target)
    assert len(items) == 1
    assert items[0].value == long_value[: LOOKUP_VALUE_MAX + 1]
    assert len(items[0].value) == LOOKUP_VALUE_MAX + 1
