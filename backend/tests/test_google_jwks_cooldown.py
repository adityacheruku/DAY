"""Issue #24: Google signing-key fetches must be rate limited (first load, expired cache, refresh)."""

from __future__ import annotations

import json
import threading
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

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
        self.fetches = 0
        self.fail = False
        self.delay = 0.0
        self.keys = [_jwk(self.priv1, "key-1")]
        self._count_lock = threading.Lock()
        self.verifier = JwksGoogleTokenVerifier(
            GoogleOAuthConfig(allowed_client_ids=(CLIENT_ID,)),
            jwks_fetcher=self._fetch,
            now_provider=lambda: self.now,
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
