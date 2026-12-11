"""Comprehensive tests for DAY auth blockers: same-challenge OTP, rotation, proxy budgets,
WhatsApp-first channel, restricted DOB review & under-18 transitions, and PyJWT Google verification.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
import logging

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from day_backend.adapters.auth_providers import (
    GoogleOAuthConfig,
    JwksGoogleTokenVerifier,
    MetaWhatsAppCloudOtpProvider,
    TrustedProxyConfig,
    WhatsAppCloudConfig,
    extract_client_ip,
)
from day_backend.application.auth_ports import (
    GoogleVerificationError,
    GoogleVerificationUnavailableError,
    OtpUnavailableError,
)
from day_backend.application.auth_services import (
    AuthOutcome,
    AuthPolicyConfig,
    AuthReason,
    AuthService,
)
from day_backend.application.models import StoredPlan
from day_backend.application.review_services import DobReviewService
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.auth_core import derive_otp_code, hash_phone_e164
from day_backend.domain.request_transitions import RequestStatus
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import SessionAccessBoundary
from day_backend.transport.auth_app import create_auth_app
from day_backend.transport.review_app import create_review_app, create_review_router
from dev_slice_server import FakeOtpProvider
from tests.test_auth_onboarding import (
    START,
    TEST_PEPPER,
    _AuthUoW,
    _MeetupUoW,
    _MemStore,
    _TestGoogleVerifier,
)


def _policy(**overrides) -> AuthPolicyConfig:
    params = dict(
        otp_length=6,
        otp_ttl_seconds=600,
        otp_max_attempts=3,
        otp_max_dispatch_per_window=5,
        otp_max_attempt_per_window=12,
        otp_rate_window_seconds=3600,
        session_ttl_days=90,
        nonce_ttl_seconds=300,
        otp_resend_cooldown_seconds=45,
        otp_max_sends_per_challenge=3,
        otp_max_dispatch_per_ip_window=4,
        otp_max_dispatch_per_device_window=4,
        dob_correction_cooldown_days=30,
        dob_review_note_retention_days=90,
        default_otp_channel="whatsapp",
        sms_fallback_enabled=False,
    )
    params.update(overrides)
    return AuthPolicyConfig(**params)


def _onboard_full(client: TestClient, otp: FakeOtpProvider, *, name: str, dob: str, phone: str, sub: str) -> str:
    r1 = client.post(
        "/auth/v1/onboarding/start",
        json={"display_name": name, "declared_dob": dob, "adult_declaration_accepted": True},
    )
    assert r1.status_code == 201
    h = {"Authorization": f"Bearer {r1.json()['session_token']}"}
    assert client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h).status_code == 200
    code = otp.latest_otp(phone)
    assert code is not None
    assert client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": code}, headers=h).status_code == 200
    nonce = client.post("/auth/v1/auth/nonce", json={"purpose": "link_google"}, headers=h).json()["nonce"]
    assert client.post(
        "/auth/v1/onboarding/backup/link-google",
        json={"id_token": f"ok:{sub}:{nonce}", "nonce": nonce},
        headers=h,
    ).status_code == 200
    return r1.json()["session_token"]


def test_otp_derivation_domain_separation_and_production_dev_isolation() -> None:
    key1 = b"k1-32-bytes-secret-material-!!!!"
    c1 = derive_otp_code(
        key=key1, key_version=1, challenge_id="ch-1", nonce="n1",
        phone_hash="h1", purpose="ab", account_id="c", otp_length=6,
    )
    c2 = derive_otp_code(
        key=key1, key_version=1, challenge_id="ch-1", nonce="n1",
        phone_hash="h1", purpose="a", account_id="bc", otp_length=6,
    )
    assert c1 != c2
    assert len(c1) == 6 and c1.isdigit()

    # Production routers must never expose /dev-only routes
    prod_auth = create_auth_app()
    prod_slice = create_slice_app()
    prod_review = create_review_app()
    for app in (prod_auth, prod_slice, prod_review):
        paths = [getattr(r, "path", "") for r in app.routes]
        assert not any(p.startswith("/dev-only") for p in paths)

    # Meta WhatsApp Cloud adapter fails closed when disabled
    disabled_meta = MetaWhatsAppCloudOtpProvider(WhatsAppCloudConfig(enabled=False))
    try:
        disabled_meta.send_otp(
            phone_e164="+919800000001", otp_code="123456", channel="whatsapp", challenge_id="ch-1", send_seq=1
        )
        raise AssertionError("Expected OtpUnavailableError")
    except OtpUnavailableError:
        pass


def test_same_challenge_delayed_reordered_resend_cooldown_budget_and_rotation(caplog) -> None:
    st = _MemStore()
    otp = FakeOtpProvider()
    k1 = b"otp-key-version-1-secret-material!"
    k2 = b"otp-key-version-2-secret-material!"
    svc = AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=_policy(
            otp_max_sends_per_challenge=3,
            otp_resend_cooldown_seconds=45,
            otp_max_dispatch_per_ip_window=10,
            otp_max_dispatch_per_window=10,
        ),
        otp_provider=otp,
        google_verifier=_TestGoogleVerifier(),
        otp_hmac_keys={1: k1, 2: k2},
        active_otp_key_version=1,
    )
    app = create_slice_app(
        service=MeetupParticipationService(_MeetupUoW(st)),
        auth_service=svc,
        include_auth_routes=True,
        trusted_proxy_config=TrustedProxyConfig(("10.0.0.0/8",)),
    )
    phone = "+919877700001"
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        tok = _onboard_full(client, otp, name="Zoya", dob="1998-04-12", phone=phone, sub="sub-zoya")
        assert tok

        # SMS channel rejected when sms_fallback_enabled=False
        st.now += timedelta(minutes=2)
        sms_try = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone, "channel": "sms"})
        assert sms_try.status_code == 400
        assert sms_try.json()["code"] == "channel_unsupported"

        # 1. Initial WhatsApp challenge issued (hold delayed delivery #1)
        otp.hold_delayed = True
        r1 = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert r1.status_code == 200
        ch_id = r1.json()["challenge_id"]
        assert r1.json()["channel"] == "whatsapp"

        # 2. Immediate resend before 45s cooldown -> 429 otp_cooldown
        cd = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert cd.status_code == 429
        assert cd.json()["code"] == "otp_cooldown"

        # 3. Rotate active key v1 -> v2 while live v1 challenge exists, advance past cooldown -> same challenge & SAME code!
        svc._active_key_version = 2
        st.now += timedelta(seconds=50)
        r2 = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert r2.status_code == 200
        assert r2.json()["challenge_id"] == ch_id

        # 4. Deliver delayed messages OUT OF ORDER (message #2 then message #1)
        otp.hold_delayed = False
        delivered = otp.flush_delayed(reverse_order=True)
        assert len(delivered) == 2
        assert delivered[0]["otp_code"] == delivered[1]["otp_code"]
        code_v1 = str(delivered[1]["otp_code"])

        # 5. Ambiguous provider failure on send #3 keeps live challenge intact; per-challenge send budget blocks #4
        st.now += timedelta(seconds=50)
        otp.failure_queue.append("ambiguous")
        r3_ambig = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert r3_ambig.status_code == 503
        st.now += timedelta(seconds=50)
        r4_cap = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert r4_cap.status_code == 429
        assert r4_cap.json()["code"] == "rate_limited"

        # 6. Wrong attempt followed by resend cannot happen (at cap); earlier wrong code count persists -> valid delayed msg #1 STILL verifies!
        bad = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone, "otp_code": "000000"})
        assert bad.status_code == 400
        good = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone, "otp_code": code_v1})
        assert good.status_code == 200

        # Next challenge after full verification uses active_otp_key_version = 2
        st.now += timedelta(hours=2)
        r_v2 = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert r_v2.status_code == 200
        v2_ch = st.otps[r_v2.json()["challenge_id"]]
        assert v2_ch.key_version == 2

        # Never leak phone numbers or OTP codes in logs
        assert phone not in caplog.text
        assert code_v1 not in caplog.text


def test_account_isolation_ip_device_abuse_and_proxy_bypass_resistance() -> None:
    assert extract_client_ip("198.51.100.9", "1.2.3.4", TrustedProxyConfig(("10.0.0.0/8",))) == "198.51.100.9"
    assert extract_client_ip("10.1.2.3", "203.0.113.5, 10.9.9.9", TrustedProxyConfig(("10.0.0.0/8",))) == "203.0.113.5"

    st = _MemStore()
    otp = FakeOtpProvider()
    svc = AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=_policy(
            otp_resend_cooldown_seconds=0,
            otp_max_dispatch_per_window=10,
            otp_max_dispatch_per_ip_window=2,
            otp_max_dispatch_per_device_window=2,
        ),
        otp_provider=otp,
        google_verifier=_TestGoogleVerifier(),
    )
    app = create_auth_app(
        auth_service=svc,
        trusted_proxy_config=TrustedProxyConfig(),  # No trusted proxy -> ignore X-Forwarded-For!
    )
    with TestClient(app) as client:
        a = client.post("/auth/v1/onboarding/start", json={"display_name": "A", "declared_dob": "1995-01-01", "adult_declaration_accepted": True}).json()
        b = client.post("/auth/v1/onboarding/start", json={"display_name": "B", "declared_dob": "1995-01-01", "adult_declaration_accepted": True}).json()
        ha = {"Authorization": f"Bearer {a['session_token']}"}
        hb = {"Authorization": f"Bearer {b['session_token']}"}
        shared_phone = "+919877700002"

        # Account A requests OTP for shared_phone
        r_a = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": shared_phone}, headers=ha)
        assert r_a.status_code == 200
        code_a = otp.latest_otp(shared_phone)

        # Attacker Account B cannot redeem Account A's challenge/code!
        r_b_hijack = client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": shared_phone, "otp_code": code_a}, headers=hb)
        assert r_b_hijack.status_code == 400
        assert r_b_hijack.json()["code"] == "otp_mismatch"

        # Account B requesting same phone gets a DISTINCT challenge_id
        r_b = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": shared_phone}, headers=hb)
        assert r_b.status_code == 200
        assert r_b.json()["challenge_id"] != r_a.json()["challenge_id"]

        # 3rd dispatch from same untrusted peer (even with spoofed X-Forwarded-For) hits IP budget (2/window)
        r_spoof = client.post(
            "/auth/v1/onboarding/phone/request-otp",
            json={"phone_e164": shared_phone},
            headers={**hb, "X-Forwarded-For": "203.0.113.88"},
        )
        assert r_spoof.status_code == 429
        assert r_spoof.json()["code"] == "rate_limited"

        # Deterministic failure on first send invalidates challenge cleanly
        st.now += timedelta(hours=2)
        c = client.post("/auth/v1/onboarding/start", json={"display_name": "C", "declared_dob": "1995-01-01", "adult_declaration_accepted": True}).json()
        hc = {"Authorization": f"Bearer {c['session_token']}"}
        otp.failure_queue.append("rejected")
        fail1 = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919877700003"}, headers=hc)
        assert fail1.status_code == 503
        c_ch = [ch for ch in st.otps.values() if ch.account_id == c["account_id"]]
        assert len(c_ch) == 1 and c_ch[0].invalidated_at is not None


def test_restricted_dob_review_30day_limit_upward_block_and_under18_meetup_cleanup(caplog) -> None:
    st = _MemStore(now=datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc))
    otp = FakeOtpProvider()
    policy = _policy()
    auth_svc = AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=policy,
        otp_provider=otp,
        google_verifier=_TestGoogleVerifier(),
    )
    review_svc = DobReviewService(_AuthUoW(st), secret_pepper=TEST_PEPPER, policy=policy)
    meetup_svc = MeetupParticipationService(_MeetupUoW(st))

    app = create_slice_app(
        service=meetup_svc,
        access_boundary=SessionAccessBoundary(auth_svc),
        auth_service=auth_svc,
        include_auth_routes=True,
    )
    app.include_router(create_review_router(review_service=review_svc))

    rev_sess = review_svc.provision_reviewer_session(reviewer_label="Compliance Lead")
    hr = {"Authorization": f"Bearer {rev_sess.bearer_token}"}

    # Fail closed standalone unconfigured review app
    with TestClient(create_review_app()) as unconf_rev:
        assert unconf_rev.get("/review/v1/dob-corrections", headers=hr).status_code == 503

    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        tok_guest = _onboard_full(
            client, otp, name="Tanvi", dob="2008-01-01", phone="+919888800001", sub="sub-tanvi"
        )
        tok_host = _onboard_full(
            client, otp, name="Rohan", dob="1994-05-05", phone="+919888800002", sub="sub-rohan"
        )
        hg = {"Authorization": f"Bearer {tok_guest}"}
        hh = {"Authorization": f"Bearer {tok_host}"}

        guest_id = client.get("/auth/v1/account/status", headers=hg).json()["account_id"]
        host_id = client.get("/auth/v1/account/status", headers=hh).json()["account_id"]

        # Customer session CANNOT access review queue (401 reviewer auth required)
        assert client.get("/review/v1/dob-corrections", headers=hg).status_code == 401
        assert client.get("/review/v1/dob-corrections").status_code == 401

        # Create upcoming meetup hosted by guest AND participant approved request on host's plan
        st.plans["host-plan"] = StoredPlan(
            plan_id="host-plan", organizer_id=host_id, movie_id="movie-1", theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata", starts_at=START, capacity=3, cancelled=False,
            cancelled_at=None, version=1, created_at=st.now, updated_at=st.now,
        )
        st.plans["guest-hosted"] = StoredPlan(
            plan_id="guest-hosted", organizer_id=guest_id, movie_id="movie-1", theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata", starts_at=START, capacity=3, cancelled=False,
            cancelled_at=None, version=1, created_at=st.now, updated_at=st.now,
        )
        interest = client.post("/slice/v1/meetups/host-plan/interest", headers=hg)
        assert interest.status_code == 201
        req_id = interest.json()["request"]["request_id"]
        assert client.post(f"/slice/v1/organizer/meetups/host-plan/requests/{req_id}/approve", headers=hh).status_code == 200
        assert client.get("/slice/v1/meetups/host-plan", headers=hh).json()["meetup"]["approved_count"] == 1

        # Guest submits DOB correction to actual under-18 birth date 2010-08-20
        corr1 = client.post(
            "/auth/v1/account/dob-correction-request",
            json={"requested_dob": "2010-08-20", "reason": "Entered birth year wrong by two years."},
            headers=hg,
        )
        assert corr1.status_code == 201
        corr1_id = corr1.json()["request_id"]

        # Second request within 30 days rejected 429
        corr_dup = client.post(
            "/auth/v1/account/dob-correction-request",
            json={"requested_dob": "2009-01-01", "reason": "Retry"},
            headers=hg,
        )
        assert corr_dup.status_code == 429
        assert corr_dup.json()["code"] == "dob_correction_rate_limited"

        # While pending, age stays 18 and meetup access stays intact
        st_pending = client.get("/auth/v1/account/status", headers=hg).json()
        assert st_pending["declared_age"] == 18
        assert st_pending["latest_dob_correction"]["status"] == "pending"

        # Authorized reviewer views queue & detail -> writes audit events
        q = client.get("/review/v1/dob-corrections", headers=hr)
        assert q.status_code == 200 and len(q.json()["items"]) == 1
        d = client.get(f"/review/v1/dob-corrections/{corr1_id}", headers=hr)
        assert d.status_code == 200 and d.json()["requested_dob"] == "2010-08-20"

        # Reviewer approves under-18 correction
        dec = client.post(
            f"/review/v1/dob-corrections/{corr1_id}/decide",
            json={"decision": "approve", "reviewer_note": "Confirmed correction."},
            headers=hr,
        )
        assert dec.status_code == 200
        assert dec.json()["status"] == "approved"
        assert dec.json()["account_age_restricted"] is True
        assert dec.json()["requested_dob"] is None
        persisted = next(d for d in st.dob_corrections if d.request_id == corr1_id)
        assert persisted.requested_dob is None and persisted.previous_dob is None

        # Meetup access revoked (403 age_restricted); upcoming hosted plan cancelled; approved request withdrawn & seat released; host sees Unavailable
        assert client.get("/slice/v1/meetups", headers=hg).status_code == 403
        assert client.get("/slice/v1/meetups", headers=hg).json()["code"] == "age_restricted"
        assert st.plans["guest-hosted"].cancelled is True
        host_view = client.get("/slice/v1/organizer/meetups/host-plan/requests", headers=hh)
        assert host_view.status_code == 200
        h_body = host_view.json()
        assert h_body["approved_count"] == 0
        assert h_body["available_seats"] == 3
        assert h_body["requests"][0]["status"] == "withdrawn"
        assert h_body["requests"][0]["requester_name"] == "Unavailable"
        assert h_body["requests"][0]["requester_age"] is None
        assert "2010-08-20" not in host_view.text and "Tanvi" not in host_view.text and "under" not in host_view.text.lower()

        # Guest keeps non-meetup access to status + correction + delete
        owner_st = client.get("/auth/v1/account/status", headers=hg).json()
        assert owner_st["verification_state"] == "age_restricted"
        assert owner_st["access_eligible"] is False
        assert owner_st["latest_dob_correction"]["status"] == "approved"

        # After 31 days, prior 8h reviewer session is expired (401); fresh reviewer session sees upward block
        st.now += timedelta(days=31)
        up = client.post(
            "/auth/v1/account/dob-correction-request",
            json={"requested_dob": "2000-01-01", "reason": "Try turning 18+"},
            headers=hg,
        )
        assert up.status_code == 201
        up_id = up.json()["request_id"]
        assert client.post(
            f"/review/v1/dob-corrections/{up_id}/decide",
            json={"decision": "approve"},
            headers=hr,
        ).status_code == 401
        rev_sess2 = review_svc.provision_reviewer_session(reviewer_label="Compliance Lead Day31")
        hr2 = {"Authorization": f"Bearer {rev_sess2.bearer_token}"}
        bad_approve = client.post(
            f"/review/v1/dob-corrections/{up_id}/decide",
            json={"decision": "approve"},
            headers=hr2,
        )
        assert bad_approve.status_code == 200
        assert bad_approve.json()["status"] == "rejected"
        assert bad_approve.json()["outcome_reason"] == "upward_age_correction_blocked"
        assert client.get("/auth/v1/account/status", headers=hg).json()["latest_dob_correction"]["status"] == "rejected"

        # Audit events recorded queue_viewed, detail_viewed, approved, rejected with zero PII/DOB in logs
        audits = client.get("/review/v1/audit-events", headers=hr2).json()["events"]
        actions = [e["action"] for e in audits]
        assert "queue_viewed" in actions and "detail_viewed" in actions and "approved" in actions and "rejected" in actions
        assert "2010-08-20" not in caplog.text
        assert "2008-01-01" not in caplog.text
        assert "Entered birth year wrong" not in caplog.text

        # Note retention pruning works without deleting active account
        st.now += timedelta(days=100)
        assert review_svc.purge_expired_review_notes() == 2

        # Revoking reviewer immediately blocks subsequent access
        assert review_svc.revoke_reviewer(rev_sess2.reviewer_id) is True
        assert client.get("/review/v1/dob-corrections", headers=hr2).status_code == 401


def test_jwks_google_verifier_signature_rotation_expiry_issuer_audience_nonce() -> None:
    priv1 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv2 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk1 = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(priv1.public_key()))
    jwk1["kid"] = "key-1"
    jwk1["use"] = "sig"
    jwk1["alg"] = "RS256"
    jwk2 = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(priv2.public_key()))
    jwk2["kid"] = "key-2"
    jwk2["use"] = "sig"
    jwk2["alg"] = "RS256"

    current_time = [1_800_000_000.0]
    active_jwks = [{"keys": [jwk1]}]

    # Fails closed without configured audience
    unconfigured = JwksGoogleTokenVerifier(GoogleOAuthConfig())
    try:
        unconfigured.verify("x.y.z", expected_nonce="n1")
        raise AssertionError("Expected unavailable")
    except GoogleVerificationUnavailableError:
        pass

    verifier = JwksGoogleTokenVerifier(
        GoogleOAuthConfig(allowed_client_ids=("test-client-id.apps.googleusercontent.com",)),
        jwks_fetcher=lambda: active_jwks[0],
        now_provider=lambda: current_time[0],
    )

    def _sign(priv, kid: str, **claims) -> str:
        base = {
            "iss": "https://accounts.google.com",
            "aud": "test-client-id.apps.googleusercontent.com",
            "sub": "google-sub-123",
            "nonce": "nonce-abc",
            "iat": int(current_time[0]),
            "exp": int(current_time[0]) + 300,
        }
        base.update(claims)
        return jwt.encode(base, priv, algorithm="RS256", headers={"kid": kid})

    # Valid RS256 token succeeds
    ident = verifier.verify(_sign(priv1, "key-1"), expected_nonce="nonce-abc")
    assert ident.sub == "google-sub-123"

    # Key rotation: introduce key-2 in JWKS and sign with priv2 -> automatic JWKS refresh verifies seamlessly!
    active_jwks[0] = {"keys": [jwk1, jwk2]}
    current_time[0] += 61  # refetches are rate limited to one per 60s (issue #24)
    ident2 = verifier.verify(_sign(priv2, "key-2", nonce="nonce-xyz"), expected_nonce="nonce-xyz")
    assert ident2.sub == "google-sub-123"

    # Invalid paths: bad nonce, wrong aud, wrong iss, expired exp, tampered signature
    bad_tokens = [
        (_sign(priv2, "key-2", nonce="wrong-nonce"), "nonce-xyz"),
        (_sign(priv2, "key-2", aud="other-client"), "nonce-abc"),
        (_sign(priv2, "key-2", iss="https://evil.example.com"), "nonce-abc"),
        (_sign(priv2, "key-2", exp=int(current_time[0]) - 120), "nonce-abc"),
        (_sign(priv1, "key-2"), "nonce-abc"),  # kid key-2 verified with priv2, signed by priv1!
    ]
    for tok, expected_n in bad_tokens:
        try:
            verifier.verify(tok, expected_nonce=expected_n)
            raise AssertionError("Expected GoogleVerificationError")
        except GoogleVerificationError:
            pass
