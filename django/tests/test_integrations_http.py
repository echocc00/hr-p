from __future__ import annotations

from types import SimpleNamespace

import pytest

from hrp.integrations import http as http_limits
from hrp.integrations.http import ResponseTooLargeError
from hrp.integrations.http import read_limited
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import OpenAICompatibleClient
from hrp.leads.search_providers import BochaSearchProvider
from hrp.leads.search_providers import HttpSearchProvider
from hrp.leads.search_providers import SearchError
from hrp.outreach.errors import LookupSourceError
from hrp.outreach.lookup_providers import HttpJsonContactProvider
from hrp.outreach.lookup_providers import PeopleDataLabsProvider


class _BodyResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            data, self._body = self._body, b""
            return data
        data, self._body = self._body[:size], self._body[size:]
        return data


class _OversizedResponse:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size: int = -1) -> bytes:
        count = size if size and size > 0 else 64
        return b"x" * count


def _target() -> SimpleNamespace:
    return SimpleNamespace(
        name="周明",
        company="某量化私募",
        position="量化研究员",
        email="",
        linkedin_url="",
        github_url="",
    )


def test_read_limited_reads_in_chunks_and_returns_full_body():
    assert read_limited(_BodyResponse(b"abcdef"), max_bytes=10) == b"abcdef"


def test_read_limited_accepts_body_exactly_at_limit():
    assert read_limited(_BodyResponse(b"0123456789"), max_bytes=10) == b"0123456789"


def test_read_limited_rejects_body_over_limit_even_if_read_ignores_size():
    class _UnboundedResponse:
        def read(self, _size: int = -1) -> bytes:
            return b"x" * 100

    with pytest.raises(ResponseTooLargeError):
        read_limited(_UnboundedResponse(), max_bytes=10)


def test_default_max_response_bytes_is_5mb():
    assert http_limits.DEFAULT_MAX_RESPONSE_BYTES == 5 * 1024 * 1024


@pytest.mark.parametrize(
    ("call", "error_type"),
    [
        (
            lambda: OpenAICompatibleClient("https://llm.example.com/v1").chat_json(
                "sys", "user"
            ),
            LLMError,
        ),
        (
            lambda: HttpSearchProvider("https://search.example.com/api").search("q"),
            SearchError,
        ),
        (
            lambda: BochaSearchProvider(
                "key", base_url="https://search.example.com/api"
            ).search("q"),
            SearchError,
        ),
        (
            lambda: HttpJsonContactProvider("https://lookup.example.com/enrich").enrich(
                _target()
            ),
            LookupSourceError,
        ),
        (
            lambda: PeopleDataLabsProvider(
                "key", base_url="https://lookup.example.com"
            ).enrich(_target()),
            LookupSourceError,
        ),
    ],
    ids=["llm", "http-search", "bocha", "http-contact", "pdl"],
)
def test_clients_reject_oversized_gateway_response(monkeypatch, call, error_type):
    monkeypatch.setattr(http_limits, "DEFAULT_MAX_RESPONSE_BYTES", 8)
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *args, **kwargs: _OversizedResponse()
    )
    with pytest.raises(error_type) as exc_info:
        call()
    assert "过大" in str(exc_info.value)
