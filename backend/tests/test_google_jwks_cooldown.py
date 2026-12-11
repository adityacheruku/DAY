"""Issue #24: Google signing-key fetches must be rate limited (first load, expired cache, refresh)."""

from __future__ import annotations

import json
import threading
import time
import urllib.request

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

from day_backend.adapters import auth_providers
from day_backend.adapters.auth_providers import GoogleOAuthConfig, JwksGoogleTokenVerifier
from day_backend.application.auth_ports import (
    GoogleVerificationError,
    GoogleVerificationUnavailableError,
)

CLIENT_ID = "test-client-id.apps.googleusercontent.com"
NONCE = "nonce-abc"


def _jwk(priv, kid: str) -> dict:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return jwk


class _Env:
    """Verifier + counting fetcher + fake clock."""

    def __init__(self) -> None:
        self.priv1 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.priv2 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.now = 1_800_000_000.0
        self.mono: float | None = None  # None -> follows `now`
        self.fetches = 0
        self.fail = False
        self.delay = 0.0
        self.keys = [_jwk(self.priv1, "key-1")]
        self._count_lock = threading.Lock()
        self.verifier = JwksGoogleTokenVerifier(
            GoogleOAuthConfig(allowed_client_ids=(CLIENT_ID,)),
            jwks_fetcher=self._fetch,
            now_provider=lambda: self.now,
            monotonic_provider=lambda: self.now if self.mono is None else self.mono,
        )

    def _fetch(self):
        with self._count_lock:
            self.fetches += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise GoogleVerificationUnavailableError("down")
        return {"keys": list(self.keys)}

    def token(self, priv, kid: str) -> str:
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "google-sub-123",
            "nonce": NONCE,
            "iat": int(self.now),
            "exp": int(self.now) + 300,
        }
        return jwt.encode(claims, priv, algorithm="RS256", headers={"kid": kid})

    def verify(self, priv, kid: str):
        return self.verifier.verify(self.token(priv, kid), expected_nonce=NONCE)


def test_unknown_kids_cause_at_most_one_fetch_and_report_unknown_key() -> None:
    env = _Env()
    env.verify(env.priv1, "key-1")
    assert env.fetches == 1

    # First unknown kid is allowed to refresh once only after cooldown; initial load just happened.
    for i in range(20):
        with pytest.raises(GoogleVerificationError) as exc:
            env.verify(env.priv2, f"random-{i}")
        assert not isinstance(exc.value, GoogleVerificationUnavailableError)
    assert env.fetches == 1


def test_failed_first_fetch_is_not_retried_on_every_request() -> None:
    env = _Env()
    env.fail = True
    for _ in range(20):
        with pytest.raises(GoogleVerificationUnavailableError):
            env.verify(env.priv1, "key-1")
    assert env.fetches == 1

    # After the cooldown one more attempt is allowed; once Google is back, sign-in works.
    env.now += 61
    env.fail = False
    assert env.verify(env.priv1, "key-1").sub == "google-sub-123"
    assert env.fetches == 2


def test_expired_cache_with_failing_google_keeps_old_keys_and_is_rate_limited() -> None:
    env = _Env()
    env.verify(env.priv1, "key-1")
    env.now += 400  # cache TTL (300s) and cooldown (60s) both over
    env.fail = True
    for _ in range(10):
        assert env.verify(env.priv1, "key-1").sub == "google-sub-123"
    assert env.fetches == 2  # initial + one failed refresh attempt

    # Unknown kid while Google is unreachable is "unavailable", never "unknown key".
    with pytest.raises(GoogleVerificationUnavailableError):
        env.verify(env.priv2, "key-2")
    assert env.fetches == 2


def test_rotation_works_once_cooldown_has_passed() -> None:
    env = _Env()
    env.verify(env.priv1, "key-1")
    env.keys = [_jwk(env.priv1, "key-1"), _jwk(env.priv2, "key-2")]

    with pytest.raises(GoogleVerificationError):  # inside cooldown: no refetch
        env.verify(env.priv2, "key-2")
    assert env.fetches == 1

    env.now += 61
    assert env.verify(env.priv2, "key-2").sub == "google-sub-123"
    assert env.fetches == 2


def test_concurrent_unknown_kids_cause_one_fetch_during_cooldown() -> None:
    env = _Env()
    env.verify(env.priv1, "key-1")
    env.now += 61  # a refresh is now allowed, exactly once
    env.delay = 0.05
    workers = 8
    barrier = threading.Barrier(workers)
    results: list[Exception | None] = [None] * workers

    def run(i: int) -> None:
        barrier.wait()
        try:
            env.verify(env.priv2, f"random-{i}")
        except Exception as exc:  # noqa: BLE001
            results[i] = exc

    threads = [threading.Thread(target=run, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert env.fetches == 2  # initial load + exactly one refresh
    assert all(isinstance(r, GoogleVerificationError) for r in results)


def test_cached_keys_are_trusted_for_at_most_one_hour_when_refresh_keeps_failing() -> None:
    env = _Env()
    env.verify(env.priv1, "key-1")
    env.fail = True
    env.now += 3000  # inside the 1 hour limit: old keys still work
    assert env.verify(env.priv1, "key-1").sub == "google-sub-123"

    env.now += 700  # 3700s since the last good fetch: past the limit
    with pytest.raises(GoogleVerificationUnavailableError):
        env.verify(env.priv1, "key-1")


def test_wall_clock_jump_back_does_not_block_refresh() -> None:
    env = _Env()
    env.mono = 1000.0
    env.verify(env.priv1, "key-1")
    env.keys = [_jwk(env.priv1, "key-1"), _jwk(env.priv2, "key-2")]

    env.now -= 86_400  # wall clock set back one day
    env.mono += 61  # real elapsed time
    assert env.verify(env.priv2, "key-2").sub == "google-sub-123"
    assert env.fetches == 2


class _FakeResponse:
    status = 200

    def __init__(self, body: bytes) -> None:
        self._body = body
        self.bytes_served = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def read(self, n: int = -1) -> bytes:
        chunk = self._body if n is None or n < 0 else self._body[:n]
        self.bytes_served += len(chunk)
        return chunk


def _network_verifier(monkeypatch, body: bytes) -> tuple[JwksGoogleTokenVerifier, _FakeResponse]:
    resp = _FakeResponse(body)
    monkeypatch.setattr(auth_providers._JWKS_OPENER, "open", lambda *a, **k: resp)
    verifier = JwksGoogleTokenVerifier(
        GoogleOAuthConfig(allowed_client_ids=(CLIENT_ID,), network_fetch_enabled=True),
    )
    return verifier, resp


def test_oversized_jwks_response_is_rejected_after_bounded_read(monkeypatch) -> None:
    env = _Env()
    limit = GoogleOAuthConfig().max_response_bytes
    verifier, resp = _network_verifier(monkeypatch, b" " * (limit * 50))
    token = jwt.encode(
        {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "s", "nonce": NONCE,
         "iat": int(time.time()), "exp": int(time.time()) + 300},
        env.priv1, algorithm="RS256", headers={"kid": "key-1"},
    )
    with pytest.raises(GoogleVerificationUnavailableError):
        verifier.verify(token, expected_nonce=NONCE)
    assert resp.bytes_served <= limit + 1


def test_normal_sized_jwks_response_is_accepted(monkeypatch) -> None:
    env = _Env()
    body = json.dumps({"keys": [_jwk(env.priv1, "key-1")]}).encode()
    verifier, _ = _network_verifier(monkeypatch, body)
    token = jwt.encode(
        {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "s", "nonce": NONCE,
         "iat": int(time.time()), "exp": int(time.time()) + 300},
        env.priv1, algorithm="RS256", headers={"kid": "key-1"},
    )
    assert verifier.verify(token, expected_nonce=NONCE).sub == "s"


def test_recovery_start_with_bad_google_tokens_causes_bounded_fetches() -> None:
    from day_backend.application.auth_services import AuthReason, AuthService
    from tests.test_auth_blockers import _policy
    from tests.test_auth_onboarding import TEST_PEPPER, _AuthUoW, _MemStore

    env = _Env()
    svc = AuthService(
        _AuthUoW(_MemStore()),
        secret_pepper=TEST_PEPPER,
        policy=_policy(),
        google_verifier=env.verifier,
    )
    for i in range(20):
        result = svc.start_recovery(
            method="google",
            google_id_token=env.token(env.priv2, f"random-{i}"),
            nonce=NONCE,
        )
        assert result.reason == AuthReason.RECOVERY_FAILED
    assert env.fetches == 1

    env.fail = True
    env.now += 7200  # old keys past the 1 hour limit and refresh failing
    result = svc.start_recovery(
        method="google", google_id_token=env.token(env.priv1, "key-1"), nonce=NONCE
    )
    assert result.reason == AuthReason.GOOGLE_UNAVAILABLE
