"""Issue #25: per-IP / per-account nonce budgets and bounded cleanup of auth_nonces."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from fastapi.testclient import TestClient
import pytest

from day_backend.adapters.auth_providers import TrustedProxyConfig
from day_backend.application.auth_ports import AuthNonceRecord
from day_backend.application.auth_services import (
    AuthOutcome,
    AuthPolicyConfig,
    AuthReason,
    AuthService,
    nonce_policy_overrides_from_env,
)
from day_backend.domain.auth_core import hmac_digest
from day_backend.transport.auth_app import create_auth_app
from dev_slice_server import FakeOtpProvider
from tests.test_auth_onboarding import (
    TEST_AUTH_POLICY,
    TEST_PEPPER,
    _AuthUoW,
    _MemStore,
    _TestGoogleVerifier,
)

IP_LIMIT = 3
ACCT_LIMIT = 2
WINDOW = 3600
BATCH = 200
GRACE = 3600
NONCE_SCOPES = ("nonce_ip", "nonce_acct")


def _policy(**overrides) -> AuthPolicyConfig:
    params = dict(
        nonce_max_per_ip_window=IP_LIMIT,
        nonce_max_per_account_window=ACCT_LIMIT,
        nonce_rate_window_seconds=WINDOW,
        nonce_purge_batch=BATCH,
        nonce_purge_grace_seconds=GRACE,
    )
    params.update(overrides)
    return replace(TEST_AUTH_POLICY, **params)


def _service(st: _MemStore, **overrides) -> AuthService:
    return AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=_policy(**overrides),
        otp_provider=FakeOtpProvider(),
        google_verifier=_TestGoogleVerifier(),
    )


def _seed_expired(st: _MemStore, count: int, *, prefix: str = "old", used: bool = False) -> None:
    for i in range(count):
        n = f"{prefix}-{i:06d}-padding-padding"
        st.nonces[n] = AuthNonceRecord(
            n,
            None,
            "recovery_start",
            st.now - timedelta(seconds=GRACE + 10 + i),
            st.now if used else None,
        )


def _recovery(svc: AuthService, ip: str | None):
    return svc.issue_auth_nonce(purpose="recovery_start", client_ip=ip)


# --- Budget ---------------------------------------------------------------------------


def test_recovery_nonce_budget_per_ip_blocks_after_limit_and_stores_no_extra_row() -> None:
    st = _MemStore()
    svc = _service(st)
    for _ in range(IP_LIMIT):
        assert _recovery(svc, "198.51.100.1").outcome is AuthOutcome.APPLIED
    blocked = _recovery(svc, "198.51.100.1")
    assert blocked.outcome is AuthOutcome.REJECTED
    assert blocked.reason is AuthReason.RATE_LIMITED
    assert blocked.nonce is None
    assert len(st.nonces) == IP_LIMIT  # rejected call stored nothing

    # Another IP is unaffected.
    assert _recovery(svc, "198.51.100.2").outcome is AuthOutcome.APPLIED


def test_rejected_call_keeps_counting_so_hammering_does_not_reset() -> None:
    st = _MemStore()
    svc = _service(st)
    for _ in range(IP_LIMIT + 5):
        _recovery(svc, "198.51.100.1")
    counts = [d for (kind, _, _), (d, _) in st.abuse_limits.items() if kind == "nonce_ip"]
    assert counts == [IP_LIMIT + 5]


def test_budget_resets_in_next_window() -> None:
    st = _MemStore()
    svc = _service(st)
    for _ in range(IP_LIMIT):
        _recovery(svc, "198.51.100.1")
    assert _recovery(svc, "198.51.100.1").reason is AuthReason.RATE_LIMITED
    st.now += timedelta(seconds=WINDOW)
    assert _recovery(svc, "198.51.100.1").outcome is AuthOutcome.APPLIED


def test_unknown_ip_uses_one_shared_bucket_and_does_not_touch_real_ip_bucket() -> None:
    st = _MemStore()
    svc = _service(st)
    for _ in range(IP_LIMIT):
        assert _recovery(svc, None).outcome is AuthOutcome.APPLIED
    assert _recovery(svc, None).reason is AuthReason.RATE_LIMITED
    assert _recovery(svc, "").reason is AuthReason.RATE_LIMITED  # blank counts as unknown
    assert _recovery(svc, "198.51.100.1").outcome is AuthOutcome.APPLIED


def test_ipv6_addresses_in_same_64_share_a_bucket_and_mapped_ipv4_matches_ipv4() -> None:
    st = _MemStore()
    svc = _service(st)
    for i in range(IP_LIMIT):
        assert _recovery(svc, f"2001:db8:1:2::{i + 1}").outcome is AuthOutcome.APPLIED
    assert _recovery(svc, "2001:db8:1:2:ffff::9").reason is AuthReason.RATE_LIMITED
    assert _recovery(svc, "2001:db8:1:3::1").outcome is AuthOutcome.APPLIED  # different /64
    for _ in range(IP_LIMIT):
        assert _recovery(svc, "::ffff:198.51.100.5").outcome is AuthOutcome.APPLIED
    assert _recovery(svc, "198.51.100.5").reason is AuthReason.RATE_LIMITED


def test_nonce_budget_does_not_spend_otp_ip_budget() -> None:
    st = _MemStore()
    svc = _service(st)
    for _ in range(IP_LIMIT):
        _recovery(svc, "198.51.100.1")
    assert not any(kind == "ip" for (kind, _, _) in st.abuse_limits)


def test_authenticated_purposes_are_budgeted_per_account_not_per_ip() -> None:
    st = _MemStore()
    svc = _service(st)
    for _ in range(ACCT_LIMIT):
        assert svc.issue_auth_nonce(purpose="link_google", account_id="acct-a").outcome is AuthOutcome.APPLIED
    blocked = svc.issue_auth_nonce(purpose="new_device_backup", account_id="acct-a")
    assert blocked.reason is AuthReason.RATE_LIMITED
    assert svc.issue_auth_nonce(purpose="link_google", account_id="acct-b").outcome is AuthOutcome.APPLIED
    # Recovery bucket for any IP is untouched by account traffic.
    assert _recovery(svc, "198.51.100.1").outcome is AuthOutcome.APPLIED


def test_counter_keys_do_not_contain_raw_ip_or_account_id() -> None:
    st = _MemStore()
    svc = _service(st)
    _recovery(svc, "198.51.100.1")
    svc.issue_auth_nonce(purpose="link_google", account_id="acct-a")
    keys = {k for (_, k, _) in st.abuse_limits}
    assert all("198.51.100.1" not in k and "acct-a" not in k for k in keys)
    assert hmac_digest(TEST_PEPPER, "nonce-ip", "198.51.100.1") in keys


def test_invalid_purpose_and_missing_account_still_rejected_before_counting() -> None:
    st = _MemStore()
    svc = _service(st)
    assert svc.issue_auth_nonce(purpose="bogus", client_ip="198.51.100.1").reason is AuthReason.INVALID_INPUT
    assert svc.issue_auth_nonce(purpose="link_google").reason is AuthReason.SESSION_SCOPE_INVALID
    assert st.abuse_limits == {}


# --- Expiry and normal use ------------------------------------------------------------


def test_normal_recovery_nonce_is_consumable_once_and_not_after_expiry() -> None:
    st = _MemStore()
    svc = _service(st)
    res = _recovery(svc, "198.51.100.1")
    tx = _AuthUoW(st)
    with tx.write_transaction() as t:
        assert t.consume_auth_nonce(nonce=res.nonce, account_id=None, purpose="recovery_start", used_at=st.now)
        assert not t.consume_auth_nonce(nonce=res.nonce, account_id=None, purpose="recovery_start", used_at=st.now)

    res2 = _recovery(svc, "198.51.100.1")
    st.now += timedelta(seconds=TEST_AUTH_POLICY.nonce_ttl_seconds)
    with tx.write_transaction() as t:
        assert not t.consume_auth_nonce(nonce=res2.nonce, account_id=None, purpose="recovery_start", used_at=st.now)


# --- Cleanup --------------------------------------------------------------------------


def test_purge_is_bounded_per_call_and_repeated_calls_drain_backlog() -> None:
    st = _MemStore()
    _seed_expired(st, 450)
    svc = _service(st, nonce_max_per_ip_window=1000)
    remaining = []
    for _ in range(4):
        _recovery(svc, "198.51.100.1")
        remaining.append(sum(1 for n in st.nonces if n.startswith("old-")))
    assert remaining == [250, 50, 0, 0]


def test_purge_removes_used_and_unused_but_keeps_live_and_in_grace_rows() -> None:
    st = _MemStore()
    _seed_expired(st, 3, prefix="unused")
    _seed_expired(st, 3, prefix="used", used=True)
    st.nonces["grace-row-0000000000"] = AuthNonceRecord(
        "grace-row-0000000000", None, "recovery_start", st.now - timedelta(seconds=GRACE - 5), None
    )
    st.nonces["live-row-00000000000"] = AuthNonceRecord(
        "live-row-00000000000", None, "recovery_start", st.now + timedelta(seconds=100), None
    )
    svc = _service(st)
    res = _recovery(svc, "198.51.100.1")
    assert set(st.nonces) == {"grace-row-0000000000", "live-row-00000000000", res.nonce}


def test_rejected_call_does_not_purge() -> None:
    st = _MemStore()
    svc = _service(st, nonce_max_per_ip_window=1)
    _recovery(svc, "198.51.100.1")
    _seed_expired(st, 5)
    assert _recovery(svc, "198.51.100.1").reason is AuthReason.RATE_LIMITED
    assert sum(1 for n in st.nonces if n.startswith("old-")) == 5


def test_purge_old_nonce_counters_keeps_current_and_previous_window_and_other_scopes() -> None:
    st = _MemStore()
    svc = _service(st)
    _recovery(svc, "198.51.100.1")  # creates current-window counter
    current = next(w for (kind, _, w) in st.abuse_limits if kind == "nonce_ip")
    previous = current - timedelta(seconds=WINDOW)
    old = current - timedelta(seconds=2 * WINDOW)
    key = "k" * 64
    for scope in NONCE_SCOPES:
        st.abuse_limits[(scope, key, previous)] = (1, 0)
        st.abuse_limits[(scope, key, old)] = (1, 0)
    st.abuse_limits[("ip", key, old)] = (1, 0)  # OTP counter: never touched here
    _recovery(svc, "198.51.100.1")
    assert (("nonce_ip", key, old)) not in st.abuse_limits
    assert (("nonce_acct", key, old)) not in st.abuse_limits
    assert (("nonce_ip", key, previous)) in st.abuse_limits
    assert (("nonce_acct", key, previous)) in st.abuse_limits
    assert (("ip", key, old)) in st.abuse_limits


# --- HTTP route -----------------------------------------------------------------------


def test_route_returns_429_envelope_and_ignores_spoofed_forwarded_for_from_untrusted_peer() -> None:
    st = _MemStore()
    app = create_auth_app(auth_service=_service(st), trusted_proxy_config=TrustedProxyConfig())
    with TestClient(app) as client:
        for i in range(IP_LIMIT):
            r = client.post(
                "/auth/v1/auth/nonce",
                json={"purpose": "recovery_start"},
                headers={"X-Forwarded-For": f"203.0.113.{i + 1}"},  # rotating spoof must not help
            )
            assert r.status_code == 200
        blocked = client.post(
            "/auth/v1/auth/nonce",
            json={"purpose": "recovery_start"},
            headers={"X-Forwarded-For": "203.0.113.200"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "rate_limited"
        assert "nonce" not in blocked.json()


def test_route_authenticated_purpose_requires_login_and_is_limited_per_account() -> None:
    st = _MemStore()
    app = create_auth_app(auth_service=_service(st), trusted_proxy_config=TrustedProxyConfig())
    with TestClient(app) as client:
        assert client.post("/auth/v1/auth/nonce", json={"purpose": "link_google"}).status_code == 401
        a = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "A", "declared_dob": "1995-01-01", "adult_declaration_accepted": True},
        ).json()
        h = {"Authorization": f"Bearer {a['session_token']}"}
        for _ in range(ACCT_LIMIT):
            assert client.post("/auth/v1/auth/nonce", json={"purpose": "link_google"}, headers=h).status_code == 200
        assert client.post("/auth/v1/auth/nonce", json={"purpose": "link_google"}, headers=h).status_code == 429


# --- Policy and env config ------------------------------------------------------------


@pytest.mark.parametrize(
    "field,value",
    [
        ("nonce_max_per_ip_window", 0),
        ("nonce_max_per_account_window", 0),
        ("nonce_rate_window_seconds", 59),
        ("nonce_purge_batch", 0),
        ("nonce_purge_batch", 1001),
        ("nonce_purge_grace_seconds", -1),
    ],
)
def test_policy_rejects_out_of_range_nonce_settings(field: str, value: int) -> None:
    with pytest.raises(ValueError):
        _policy(**{field: value})


def test_policy_defaults_match_approved_pilot_values() -> None:
    p = replace(TEST_AUTH_POLICY)
    assert (p.nonce_max_per_ip_window, p.nonce_rate_window_seconds) == (10, 3600)
    assert (p.nonce_purge_batch, p.nonce_purge_grace_seconds) == (200, 3600)


def test_env_overrides_parse_validate_and_ignore_unset() -> None:
    assert nonce_policy_overrides_from_env({}) == {}
    got = nonce_policy_overrides_from_env(
        {"DAY_NONCE_MAX_PER_IP_WINDOW": "25", "DAY_NONCE_PURGE_BATCH": "50", "UNRELATED": "x"}
    )
    assert got == {"nonce_max_per_ip_window": 25, "nonce_purge_batch": 50}
    assert replace(TEST_AUTH_POLICY, **got).nonce_max_per_ip_window == 25
    for bad in ("abc", "", "-3", "1.5"):
        with pytest.raises(ValueError):
            nonce_policy_overrides_from_env({"DAY_NONCE_MAX_PER_IP_WINDOW": bad})
