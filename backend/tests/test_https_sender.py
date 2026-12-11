"""Issue #26: WhatsApp HTTPS sender only talks to the allow-listed host, boundedly."""

from __future__ import annotations

import io
import urllib.error

import pytest

from day_backend.adapters import https_sender
from day_backend.adapters.https_sender import MAX_RESPONSE_BYTES, post_json_https

GOOD = "https://graph.facebook.com/v21.0/123/messages"


class _Resp(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200) -> None:
        super().__init__(body)
        self.status = status

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *_a: object) -> None:
        self.close()


@pytest.mark.parametrize(
    "url",
    [
        "http://graph.facebook.com/v21.0/1/messages",
        "https://evil.example.com/v21.0/1/messages",
        "https://graph.facebook.com.evil.com/x",
        "https://graph.facebook.com:8443/x",
        "ftp://graph.facebook.com/x",
        "https://user@graph.facebook.com/x",
        "https://user:pw@graph.facebook.com/x",
        "https://graph.facebook.com@evil.example.com/x",
        "https://graph.facebook.com./x",
    ],
)
def test_refuses_non_allowlisted_destinations(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(https_sender._OPENER, "open", lambda *a, **k: pytest.fail("sent"))
    with pytest.raises(ValueError):
        post_json_https(url, {}, {})


def test_returns_status_and_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(https_sender._OPENER, "open", lambda *a, **k: _Resp(b'{"messages":[{"id":"x"}]}'))
    assert post_json_https(GOOD, {}, {}) == (200, {"messages": [{"id": "x"}]})


def test_uses_a_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, float] = {}

    def fake_open(_req: object, timeout: float) -> _Resp:
        seen["timeout"] = timeout
        return _Resp(b"{}")

    monkeypatch.setattr(https_sender._OPENER, "open", fake_open)
    post_json_https(GOOD, {}, {})
    assert 0 < seen["timeout"] <= 10


def test_oversized_success_response_is_a_failure_not_a_success(monkeypatch: pytest.MonkeyPatch) -> None:
    big = b'{"a":"' + b"x" * (MAX_RESPONSE_BYTES + 10) + b'"}'
    monkeypatch.setattr(https_sender._OPENER, "open", lambda *a, **k: _Resp(big))
    with pytest.raises(OSError):
        post_json_https(GOOD, {}, {})


@pytest.mark.parametrize("body", [b"not json", b"[1,2]", b""])
def test_malformed_success_response_is_a_failure(monkeypatch: pytest.MonkeyPatch, body: bytes) -> None:
    monkeypatch.setattr(https_sender._OPENER, "open", lambda *a, **k: _Resp(body))
    with pytest.raises(OSError):
        post_json_https(GOOD, {}, {})


def test_oversized_error_response_keeps_its_status(monkeypatch: pytest.MonkeyPatch) -> None:
    big = b"x" * (MAX_RESPONSE_BYTES + 10)

    def fake_open(*_a: object, **_k: object) -> None:
        raise urllib.error.HTTPError(GOOD, 500, "x", {}, io.BytesIO(big))  # type: ignore[arg-type]

    monkeypatch.setattr(https_sender._OPENER, "open", fake_open)
    assert post_json_https(GOOD, {}, {}) == (500, {})


def test_http_error_status_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_open(*_a: object, **_k: object) -> None:
        raise urllib.error.HTTPError(GOOD, 429, "x", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]

    monkeypatch.setattr(https_sender._OPENER, "open", fake_open)
    assert post_json_https(GOOD, {}, {}) == (429, {})


def test_redirects_are_not_followed() -> None:
    handler = https_sender._NoRedirect()
    assert handler.redirect_request(object(), object(), 302, "Found", {}, "https://evil.example.com") is None
