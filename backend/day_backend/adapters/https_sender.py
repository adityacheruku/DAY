"""Bounded HTTPS JSON sender for the WhatsApp Cloud API adapter.

Only HTTPS to an allow-listed host, a short timeout, no redirects and a response size cap.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

ALLOWED_HOSTS = frozenset({"graph.facebook.com"})
TIMEOUT_SECONDS = 10.0
MAX_RESPONSE_BYTES = 65536


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def post_json_https(
    url: str, headers: Mapping[str, str], payload: Mapping[str, Any]
) -> tuple[int, Mapping[str, Any]]:
    """POST JSON and return ``(status, body)``. Network failures raise ``OSError``/``TimeoutError``."""
    parts = urllib.parse.urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.hostname not in ALLOWED_HOSTS
        or parts.port not in (None, 443)
        or "@" in parts.netloc
    ):
        raise ValueError("Refusing to send to a non-allow-listed destination.")
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=dict(headers),
        method="POST",
    )
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as resp:
            status, raw = resp.status, resp.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(MAX_RESPONSE_BYTES + 1)
    ok = 200 <= status < 300
    if len(raw) > MAX_RESPONSE_BYTES:
        if ok:
            raise OSError("Oversized success response; delivery result is unknown.")
        return status, {}
    try:
        body = json.loads(raw.decode("utf-8"))
    except ValueError:
        body = None
    if not isinstance(body, Mapping):
        if ok:
            raise OSError("Malformed success response; delivery result is unknown.")
        return status, {}
    return status, body
