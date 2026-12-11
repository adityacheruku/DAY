"""Production-ready (fail-closed by default) external auth provider adapters.

- `JwksGoogleTokenVerifier`: maintained PyJWT/cryptography RS256/ES256 verification
  with issuer, configured audience, expiry, JWKS key rotation, and constant-time nonce checks.
  Never merges accounts by email or logs token contents/PII.
- `MetaWhatsAppCloudOtpProvider`: disabled-by-default WhatsApp Cloud API authentication template
  adapter; fails closed unless explicitly enabled and configured.
- `TrustedProxyConfig` / `extract_client_ip`: bypass-resistant IP resolution ignoring spoofed
  `X-Forwarded-For` headers unless the direct peer is an explicitly trusted proxy CIDR.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import hmac
import ipaddress
import json
import threading
import time
from typing import Any
import urllib.error
import urllib.request

import jwt

from day_backend.application.auth_ports import (
    GoogleIdentity,
    GoogleTokenVerifier,
    GoogleVerificationError,
    GoogleVerificationUnavailableError,
    OtpDeliveryReceipt,
    OtpDispatchAmbiguousError,
    OtpDispatchRejectedError,
    OtpProvider,
    OtpRateLimitedError,
    OtpUnavailableError,
)


@dataclass(frozen=True)
class TrustedProxyConfig:
    """Explicitly configured reverse-proxy CIDR allowlist; empty ignores forwarded headers."""

    trusted_proxy_cidrs: tuple[str, ...] = ()

    def parsed_networks(
        self,
    ) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        return tuple(
            ipaddress.ip_network(cidr.strip(), strict=False)
            for cidr in self.trusted_proxy_cidrs
            if cidr.strip()
        )


def _parse_ip(raw: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("[") and "]" in cleaned:
        cleaned = cleaned[1 : cleaned.index("]")]
    elif cleaned.count(":") == 1 and "." in cleaned:
        cleaned = cleaned.split(":", 1)[0]
    try:
        return ipaddress.ip_address(cleaned)
    except ValueError:
        return None


def extract_client_ip(
    remote_host: str | None,
    x_forwarded_for: str | None,
    config: TrustedProxyConfig | None = None,
) -> str | None:
    """Resolve client IP without trusting spoofable X-Forwarded-For from untrusted peers."""
    if not remote_host or not remote_host.strip():
        return None
    peer = _parse_ip(remote_host)
    if peer is None:
        # Non-IP peer (e.g. Unix socket or test ASGI transport): still never trust X-Forwarded-For.
        return f"peer:{remote_host.strip()}"
    networks = config.parsed_networks() if config is not None else ()
    if not networks or not any(peer in net for net in networks):
        return str(peer)

    if not x_forwarded_for:
        return str(peer)

    # Walk right-to-left: strip hops added by trusted proxies until first untrusted client IP.
    hops = [part.strip() for part in x_forwarded_for.split(",") if part.strip()]
    for hop in reversed(hops):
        hop_ip = _parse_ip(hop)
        if hop_ip is None:
            return str(peer)
        if any(hop_ip in net for net in networks):
            continue
        return str(hop_ip)
    return str(peer)


class _RefuseRedirect(urllib.request.HTTPRedirectHandler):
    """The key URL is fixed; a redirect would move the request to an unreviewed destination."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


_JWKS_OPENER = urllib.request.build_opener(_RefuseRedirect)


@dataclass(frozen=True)
class GoogleOAuthConfig:
    """Configuration for maintained-library Google ID-token verification."""

    allowed_client_ids: tuple[str, ...] = ()
    issuers: tuple[str, ...] = ("https://accounts.google.com", "accounts.google.com")
    jwks_uri: str = "https://www.googleapis.com/oauth2/v3/certs"
    cache_ttl_seconds: int = 300
    min_fetch_interval_seconds: int = 60
    max_stale_seconds: int = 3600
    max_response_bytes: int = 65536
    clock_skew_seconds: int = 30
    network_fetch_enabled: bool = False


class JwksGoogleTokenVerifier(GoogleTokenVerifier):
    """Maintained PyJWT + cryptography Google ID-token verifier with key-rotation support.

    Fails closed (`GoogleVerificationUnavailableError`) unless non-empty
    `allowed_client_ids` AND either an injected `jwks_fetcher` or explicit
    `network_fetch_enabled=True` are provided.
    """

    _ALLOWED_ALGS = ("RS256", "ES256")

    def __init__(
        self,
        config: GoogleOAuthConfig | None = None,
        *,
        jwks_fetcher: Callable[[], Mapping[str, Any]] | None = None,
        now_provider: Callable[[], float] | None = None,
        monotonic_provider: Callable[[], float] | None = None,
    ) -> None:
        self._config = config or GoogleOAuthConfig()
        self._jwks_fetcher = jwks_fetcher
        self._custom_now = now_provider is not None
        self._now = now_provider or time.time
        # Cache age and fetch cooldown use a monotonic clock so wall-clock changes cannot
        # stall or trigger refreshes. An injected `now_provider` alone also drives it (tests).
        self._mono = monotonic_provider or now_provider or time.monotonic
        self._lock = threading.Lock()
        self._keys_by_kid: dict[str, Any] = {}
        self._cached_at: float = 0.0
        self._last_fetch_at: float | None = None
        self._last_fetch_failed = False

    def _is_configured(self) -> bool:
        if not any(cid.strip() for cid in self._config.allowed_client_ids):
            return False
        return self._jwks_fetcher is not None or self._config.network_fetch_enabled

    def _fetch_jwks(self) -> Mapping[str, Any]:
        if self._jwks_fetcher is not None:
            return self._jwks_fetcher()
        if not self._config.network_fetch_enabled:
            raise GoogleVerificationUnavailableError(
                "Google JWKS network fetch is disabled and no JWKS provider is configured."
            )
        req = urllib.request.Request(
            self._config.jwks_uri,
            headers={"Accept": "application/json"},
            method="GET",
        )
        try:
            with _JWKS_OPENER.open(req, timeout=5.0) as resp:
                if resp.status != 200:
                    raise GoogleVerificationUnavailableError("Failed to fetch Google signing keys.")
                limit = max(1, self._config.max_response_bytes)
                raw = resp.read(limit + 1)
                if len(raw) > limit:
                    raise GoogleVerificationUnavailableError("Google signing-key response too large.")
                data = json.loads(raw.decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            raise GoogleVerificationUnavailableError("Unable to retrieve Google signing keys.") from exc
        if not isinstance(data, Mapping):
            raise GoogleVerificationUnavailableError("Invalid Google JWKS payload.")
        return data

    def _load_keys_locked(self, *, force_refresh: bool) -> dict[str, Any]:
        now = self._mono()
        if (
            not force_refresh
            and self._keys_by_kid
            and (now - self._cached_at) < max(1, self._config.cache_ttl_seconds)
        ):
            return self._keys_by_kid

        # Old keys are only trusted for `max_stale_seconds` after the last good fetch.
        usable = (
            self._keys_by_kid
            if self._keys_by_kid and (now - self._cached_at) <= self._config.max_stale_seconds
            else {}
        )

        # Single gate for every network fetch (first load, expired cache, forced refresh):
        # the token's `kid` is attacker-controlled, so fetches must not scale with requests.
        if (
            self._last_fetch_at is not None
            and (now - self._last_fetch_at) < max(1, self._config.min_fetch_interval_seconds)
        ):
            return usable
        self._last_fetch_at = now

        try:
            parsed = self._fetch_and_parse_keys()
        except GoogleVerificationUnavailableError:
            self._last_fetch_failed = True
            if usable:
                return usable  # keep serving recently fetched keys
            raise
        self._last_fetch_failed = False
        self._keys_by_kid = parsed
        self._cached_at = now
        return parsed

    def _fetch_and_parse_keys(self) -> dict[str, Any]:
        jwks = self._fetch_jwks()
        raw_keys = jwks.get("keys")
        if not isinstance(raw_keys, list):
            raise GoogleVerificationUnavailableError("Google JWKS response contained no key list.")

        parsed: dict[str, Any] = {}
        for item in raw_keys:
            if not isinstance(item, Mapping):
                continue
            kid = item.get("kid")
            if not isinstance(kid, str) or not kid.strip():
                continue
            try:
                jwk = jwt.PyJWK.from_dict(dict(item))
                parsed[kid] = jwk.key
            except jwt.PyJWKError:
                continue

        if not parsed:
            raise GoogleVerificationUnavailableError("Google JWKS response contained no usable keys.")
        return parsed

    def _resolve_signing_key(self, kid: str) -> Any | None:
        unavailable = "Google signing keys are currently unavailable."
        with self._lock:
            keys = self._load_keys_locked(force_refresh=False)
            if not keys:
                raise GoogleVerificationUnavailableError(unavailable)
            key = keys.get(kid)
            if key is not None:
                return key
            # Key rotation support: unknown `kid` may trigger one refresh, rate limited above.
            refreshed = self._load_keys_locked(force_refresh=True)
            key = refreshed.get(kid)
            if key is None and self._last_fetch_failed:
                raise GoogleVerificationUnavailableError(unavailable)
            return key

    def verify(self, id_token: str, *, expected_nonce: str) -> GoogleIdentity:
        if not self._is_configured():
            raise GoogleVerificationUnavailableError(
                "Google Sign-In verification is not configured for this environment."
            )
        token = id_token.strip()
        if not token or not expected_nonce.strip():
            raise GoogleVerificationError("Missing Google ID token or nonce.")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise GoogleVerificationError("Malformed Google ID token header.") from None

        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in self._ALLOWED_ALGS or not isinstance(kid, str) or not kid.strip():
            raise GoogleVerificationError("Unsupported Google ID token algorithm or key ID.")

        signing_key = self._resolve_signing_key(kid)
        if signing_key is None:
            raise GoogleVerificationError("Unknown Google signing key.")

        audiences = [cid.strip() for cid in self._config.allowed_client_ids if cid.strip()]
        try:
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=list(self._ALLOWED_ALGS),
                audience=audiences,
                issuer=list(self._config.issuers),
                leeway=self._config.clock_skew_seconds,
                options={
                    "require": ["exp", "iat", "iss", "aud", "sub"],
                    "verify_signature": True,
                    "verify_exp": not self._custom_now,
                    "verify_nbf": not self._custom_now,
                    "verify_iat": False,
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
        except jwt.PyJWTError:
            raise GoogleVerificationError("Google ID token validation failed.") from None

        now = self._now()
        exp = claims.get("exp")
        if not isinstance(exp, (int, float)) or float(exp) + self._config.clock_skew_seconds < now:
            raise GoogleVerificationError("Google ID token expired.")
        nbf = claims.get("nbf")
        if nbf is not None and (not isinstance(nbf, (int, float)) or float(nbf) - self._config.clock_skew_seconds > now):
            raise GoogleVerificationError("Google ID token not yet valid.")

        token_nonce = claims.get("nonce")
        if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, expected_nonce):
            raise GoogleVerificationError("Google ID token nonce mismatch.")

        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub.strip() or len(sub) > 256:
            raise GoogleVerificationError("Google ID token subject missing or invalid.")

        return GoogleIdentity(sub=sub.strip(), nonce=token_nonce)


@dataclass(frozen=True)
class WhatsAppCloudConfig:
    """Explicit WhatsApp Business Cloud API adapter config (disabled by default)."""

    enabled: bool = False
    phone_number_id: str = ""
    template_name: str = ""
    language_code: str = "en"
    access_token: str = field(default="", repr=False)
    api_base_url: str = "https://graph.facebook.com/v21.0"
    sms_fallback_enabled: bool = False


class MetaWhatsAppCloudOtpProvider(OtpProvider):
    """WhatsApp-first Meta Cloud API adapter (fails closed when disabled or unconfigured)."""

    def __init__(
        self,
        config: WhatsAppCloudConfig | None = None,
        *,
        http_sender: Callable[[str, Mapping[str, str], Mapping[str, Any]], tuple[int, Mapping[str, Any]]] | None = None,
    ) -> None:
        self._config = config or WhatsAppCloudConfig()
        self._http_sender = http_sender

    def send_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        channel: str,
        challenge_id: str,
        send_seq: int,
    ) -> OtpDeliveryReceipt:
        if channel != "whatsapp":
            raise OtpUnavailableError(f"Channel '{channel}' is not enabled in this environment.")
        cfg = self._config
        if (
            not cfg.enabled
            or not cfg.phone_number_id.strip()
            or not cfg.template_name.strip()
            or not cfg.access_token.strip()
        ):
            raise OtpUnavailableError("Live WhatsApp OTP provider is not configured or disabled.")

        if self._http_sender is None:
            raise OtpUnavailableError(
                "Live external WhatsApp network transport is disabled unless an explicit transport is wired."
            )

        url = f"{cfg.api_base_url.rstrip('/')}/{cfg.phone_number_id.strip()}/messages"
        headers = {
            "Authorization": f"Bearer {cfg.access_token.strip()}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": phone_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": cfg.template_name.strip(),
                "language": {"code": cfg.language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": otp_code}],
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": otp_code}],
                    },
                ],
            },
        }
        try:
            status_code, body = self._http_sender(url, headers, payload)
        except TimeoutError as exc:
            raise OtpDispatchAmbiguousError("WhatsApp provider timed out.") from exc
        except OSError as exc:
            raise OtpDispatchAmbiguousError("WhatsApp provider network result uncertain.") from exc

        if 200 <= status_code < 300:
            messages = body.get("messages") if isinstance(body, Mapping) else None
            ref: str | None = None
            if isinstance(messages, list) and messages and isinstance(messages[0], Mapping):
                raw_id = messages[0].get("id")
                if isinstance(raw_id, str) and raw_id.strip():
                    ref = raw_id.strip()
            return OtpDeliveryReceipt(channel="whatsapp", provider_ref=ref)
        if status_code == 429:
            raise OtpRateLimitedError("WhatsApp provider rate-limited request.")
        if 400 <= status_code < 500:
            raise OtpDispatchRejectedError("WhatsApp provider rejected OTP request.")
        raise OtpDispatchAmbiguousError("WhatsApp provider returned transient server failure.")
