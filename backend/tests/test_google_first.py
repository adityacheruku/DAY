"""Issue #61 (D-046): Google-first pilot sign-in, deferred profile, one phone-verification setting."""

from __future__ import annotations

from dataclasses import replace
import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

from day_backend.application.auth_ports import BackupMethodRecord
from day_backend.application.auth_services import (
    AuthOutcome,
    AuthPolicyConfig,
    AuthReason,
    AuthService,
    VerificationStatus,
)
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from dev_slice_server import FakeOtpProvider
from tests.test_auth_onboarding import (
    TEST_AUTH_POLICY,
    TEST_PEPPER,
    _AuthUoW,
    _MeetupUoW,
    _MemStore,
    _TestGoogleVerifier,
)

PILOT = replace(TEST_AUTH_POLICY, phone_verification_required=False)
IP = "198.51.100.7"


def _svc(st: _MemStore, policy: AuthPolicyConfig = PILOT) -> AuthService:
    return AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=policy,
        otp_provider=FakeOtpProvider(),
        google_verifier=_TestGoogleVerifier(),
    )


def _google_signin(svc: AuthService, sub: str = "sub-1", ip: str = IP):
    n = svc.issue_auth_nonce(purpose="google_signin", client_ip=ip)
    assert n.outcome is AuthOutcome.APPLIED, n.reason
    return svc.signin_with_google(id_token=f"ok:{sub}:{n.nonce}", nonce=n.nonce)


def _state(svc: AuthService, token: str):
    res = svc.verify_session_token(token)
    assert res.outcome is AuthOutcome.APPLIED
    return res.actor


# --- Policy setting ---------------------------------------------------------------------


def test_phone_verification_required_defaults_to_true() -> None:
    assert TEST_AUTH_POLICY.phone_verification_required is True


# --- Google nonce -----------------------------------------------------------------------


def test_google_signin_nonce_is_anonymous_and_has_its_own_budget() -> None:
    st = _MemStore()
    svc = _svc(st, replace(PILOT, google_signin_nonce_max_per_ip_window=2))
    for _ in range(2):
        assert svc.issue_auth_nonce(purpose="google_signin", client_ip=IP).outcome is AuthOutcome.APPLIED
    blocked = svc.issue_auth_nonce(purpose="google_signin", client_ip=IP)
    assert blocked.reason is AuthReason.RATE_LIMITED
    assert all(n.account_id is None and n.purpose == "google_signin" for n in st.nonces.values())
    # Recovery nonces keep their own budget untouched.
    assert svc.issue_auth_nonce(purpose="recovery_start", client_ip=IP).outcome is AuthOutcome.APPLIED
    kinds = {k for (k, _, _) in st.abuse_limits}
    assert kinds == {"nonce_signin", "nonce_ip"}


def test_google_signin_nonce_refused_when_phone_verification_required() -> None:
    st = _MemStore()
    res = _svc(st, TEST_AUTH_POLICY).issue_auth_nonce(purpose="google_signin", client_ip=IP)
    assert res.outcome is AuthOutcome.REJECTED
    assert res.reason is AuthReason.GOOGLE_SIGNIN_DISABLED
    assert st.nonces == {} and st.abuse_limits == {}


# --- Google sign-in ---------------------------------------------------------------------


def test_new_google_sub_creates_account_with_no_profile_and_full_session() -> None:
    st = _MemStore()
    svc = _svc(st)
    res = _google_signin(svc)
    assert res.outcome is AuthOutcome.APPLIED
    assert res.new_account is True
    acc = st.accounts[res.account_id]
    assert (acc.display_name, acc.declared_dob, acc.declaration_accepted_at) == (None, None, None)
    assert acc.phone_hash is None and acc.onboarding_complete is True
    assert st.backups[res.account_id].method == "google"
    assert st.google_links["sub-1"][0] == res.account_id

    actor = _state(svc, res.session_token)
    assert actor.verification_status is VerificationStatus.PROFILE_INCOMPLETE
    assert actor.session_scope == "full" and actor.backup_verified is True
    assert actor.display_name is None and actor.declared_age is None
    assert actor.mobile_verified is False


def test_existing_google_link_signs_in_to_same_account() -> None:
    st = _MemStore()
    svc = _svc(st)
    first = _google_signin(svc)
    second = _google_signin(svc)
    assert second.outcome is AuthOutcome.APPLIED
    assert second.new_account is False
    assert second.account_id == first.account_id
    assert second.session_token != first.session_token
    assert len(st.accounts) == 1


def test_google_signin_rejects_bad_token_wrong_nonce_reused_and_other_purpose_nonce() -> None:
    st = _MemStore()
    svc = _svc(st)
    n = svc.issue_auth_nonce(purpose="google_signin", client_ip=IP).nonce
    assert svc.signin_with_google(id_token="bad", nonce=n).reason is AuthReason.GOOGLE_VERIFICATION_FAILED
    assert svc.signin_with_google(id_token="ok:s:other", nonce=n).reason is AuthReason.GOOGLE_VERIFICATION_FAILED
    assert svc.signin_with_google(id_token=f"ok:s:{n}", nonce=n).outcome is AuthOutcome.APPLIED
    replay = svc.signin_with_google(id_token=f"ok:s:{n}", nonce=n)
    assert replay.reason is AuthReason.NONCE_INVALID
    rec = svc.issue_auth_nonce(purpose="recovery_start", client_ip=IP).nonce
    assert svc.signin_with_google(id_token=f"ok:t:{rec}", nonce=rec).reason is AuthReason.NONCE_INVALID
    assert len(st.accounts) == 1


def test_failed_signin_creates_nothing_and_keeps_nonce_usable() -> None:
    st = _MemStore()
    svc = _svc(st)
    n = svc.issue_auth_nonce(purpose="google_signin", client_ip=IP).nonce
    svc.signin_with_google(id_token="bad", nonce=n)
    assert st.accounts == {} and st.sessions == {}
    assert svc.signin_with_google(id_token=f"ok:s:{n}", nonce=n).outcome is AuthOutcome.APPLIED


def test_phone_account_with_google_backup_can_sign_in_while_phone_is_off() -> None:
    st = _MemStore()
    phone_svc = _svc(st, TEST_AUTH_POLICY)
    started = phone_svc.start_onboarding(
        display_name="Meera", declared_dob=date(1996, 3, 3), adult_declaration_accepted=True
    )
    acc_id = started.account_id
    st.accounts[acc_id] = replace(
        st.accounts[acc_id], phone_hash="h" * 40, phone_verified_at=st.now, onboarding_complete=True
    )
    st.google_links["sub-p"] = (acc_id, "n" * 20)
    st.backups[acc_id] = BackupMethodRecord(acc_id, "google", st.now)
    res = _google_signin(_svc(st), "sub-p")
    assert res.outcome is AuthOutcome.APPLIED and res.account_id == acc_id
    actor = _state(_svc(st), res.session_token)
    assert actor.verification_status is VerificationStatus.ELIGIBLE
    assert actor.display_name == "Meera"


def test_google_signin_refused_when_phone_verification_required() -> None:
    st = _MemStore()
    res = _svc(st, TEST_AUTH_POLICY).signin_with_google(id_token="ok:s:" + "n" * 20, nonce="n" * 20)
    assert res.outcome is AuthOutcome.REJECTED
    assert res.reason is AuthReason.GOOGLE_SIGNIN_DISABLED
    assert st.accounts == {}


# --- Profile complete -------------------------------------------------------------------


def _complete(svc: AuthService, signin, **kw):
    args = dict(
        account_id=signin.account_id,
        session_scope="full",
        display_name="Ravi",
        declared_dob=date(1995, 5, 5),
        adult_declaration_accepted=True,
    )
    args.update(kw)
    return svc.complete_profile(**args)


def test_complete_profile_sets_all_three_fields_and_makes_actor_eligible() -> None:
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    res = _complete(svc, signin, display_name="  Ravi  ")
    assert res.outcome is AuthOutcome.APPLIED and res.calculated_age == 31
    acc = st.accounts[signin.account_id]
    assert acc.display_name == "Ravi"
    assert acc.declared_dob == date(1995, 5, 5)
    assert acc.declaration_accepted_at == st.now
    actor = _state(svc, signin.session_token)
    assert actor.verification_status is VerificationStatus.ELIGIBLE
    assert actor.declared_age == 31 and actor.display_name == "Ravi"
    profile = svc.resolve_public_profile(signin.account_id)
    assert (profile.display_name, profile.age) == ("Ravi", 31)


def test_complete_profile_rejections_save_nothing() -> None:
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    cases = [
        (dict(adult_declaration_accepted=False), AuthReason.ADULT_DECLARATION_REQUIRED),
        (dict(display_name="   "), AuthReason.INVALID_DISPLAY_NAME),
        (dict(display_name="x" * 101), AuthReason.INVALID_DISPLAY_NAME),
        (dict(declared_dob=st.now.date() - timedelta(days=365 * 17)), AuthReason.UNDERAGE),
        (dict(declared_dob=st.now.date() + timedelta(days=1)), AuthReason.FUTURE_DOB),
        (dict(session_scope="onboarding"), AuthReason.SESSION_SCOPE_INVALID),
    ]
    for kw, reason in cases:
        res = _complete(svc, signin, **kw)
        assert (res.outcome, res.reason) == (AuthOutcome.REJECTED, reason), kw
    acc = st.accounts[signin.account_id]
    assert (acc.display_name, acc.declared_dob, acc.declaration_accepted_at) == (None, None, None)


def test_complete_profile_twice_is_rejected_and_keeps_first_values() -> None:
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    assert _complete(svc, signin).outcome is AuthOutcome.APPLIED
    again = _complete(svc, signin, display_name="Other", declared_dob=date(1990, 1, 1))
    assert again.reason is AuthReason.PROFILE_ALREADY_COMPLETE
    assert st.accounts[signin.account_id].display_name == "Ravi"


def test_incomplete_profile_has_no_public_profile_and_cannot_request_dob_correction() -> None:
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    profile = svc.resolve_public_profile(signin.account_id)
    assert profile is None or profile.unavailable is True
    res = svc.submit_dob_correction_request(
        account_id=signin.account_id,
        session_scope="full",
        requested_dob=date(1990, 1, 1),
        reason="typo",
    )
    assert res.outcome is AuthOutcome.REJECTED and res.reason is AuthReason.PROFILE_INCOMPLETE
    assert st.dob_corrections == []


# --- The one phone setting --------------------------------------------------------------


def test_phone_off_google_only_account_is_eligible_after_profile() -> None:
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    _complete(svc, signin)
    assert _state(svc, signin.session_token).verification_status is VerificationStatus.ELIGIBLE


def test_phone_on_google_only_account_is_phone_unverified() -> None:
    st = _MemStore()
    signin = _google_signin(_svc(st))
    _complete(_svc(st), signin)
    on = _svc(st, TEST_AUTH_POLICY)
    actor = _state(on, signin.session_token)
    assert actor.verification_status is VerificationStatus.PHONE_UNVERIFIED
    assert actor.mobile_verified is False


def test_phone_off_refuses_every_otp_request_before_any_database_work() -> None:
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    started = _svc(st, TEST_AUTH_POLICY).start_onboarding(
        display_name="Meera", declared_dob=date(1996, 3, 3), adult_declaration_accepted=True
    )
    before = (len(st.otps), dict(st.abuse_limits), dict(st.rate_limits), len(st.otp_dispatches))
    results = [
        svc.request_onboarding_phone_otp(
            account_id=started.account_id, session_scope="onboarding", phone_e164="+919860000001"
        ),
        svc.request_signin_otp(phone_e164="+919860000001", client_ip=IP),
        svc.request_phone_replace_otp(
            account_id=signin.account_id, session_scope="full", new_phone_e164="+919860000002"
        ),
    ]
    for r in results:
        assert r.outcome is AuthOutcome.REJECTED
        assert r.reason is AuthReason.SMS_UNAVAILABLE
    after = (len(st.otps), dict(st.abuse_limits), dict(st.rate_limits), len(st.otp_dispatches))
    assert after == before


# --- HTTP -------------------------------------------------------------------------------


def _client(policy: AuthPolicyConfig = PILOT) -> tuple[TestClient, _MemStore]:
    st = _MemStore()
    app = create_slice_app(
        service=MeetupParticipationService(_MeetupUoW(st)),
        auth_service=_svc(st, policy),
        include_auth_routes=True,
    )
    return TestClient(app), st


def _http_signin(client: TestClient, sub: str = "sub-h") -> dict:
    n = client.post("/auth/v1/signin/google/nonce")
    assert n.status_code == 200, n.text
    nonce = n.json()["nonce"]
    r = client.post("/auth/v1/signin/google", json={"id_token": f"ok:{sub}:{nonce}", "nonce": nonce})
    assert r.status_code == 200, r.text
    return r.json()


def test_http_full_google_first_journey() -> None:
    client, _ = _client()
    body = _http_signin(client)
    assert body["new_account"] is True and body["next_step"] == "profile"
    h = {"Authorization": f"Bearer {body['session_token']}"}

    access = client.get("/slice/v1/me/access", headers=h).json()
    assert access["verification_state"] == "profile_incomplete"
    assert access["access_eligible"] is False
    assert access["display_name"] is None and access["declared_age"] is None

    assert client.get("/slice/v1/meetups", headers=h).status_code == 200
    assert client.get("/slice/v1/meetups/plan-1", headers=h).status_code == 200
    blocked = client.post("/slice/v1/meetups/plan-1/interest", headers=h)
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "profile_incomplete"

    done = client.post(
        "/auth/v1/profile/complete",
        json={"display_name": "Ravi", "declared_dob": "1995-05-05", "adult_declaration_accepted": True},
        headers=h,
    )
    assert done.status_code == 200 and done.json()["calculated_age"] >= 18
    assert client.get("/slice/v1/me/access", headers=h).json()["access_eligible"] is True
    assert client.post("/slice/v1/meetups/plan-1/interest", headers=h).status_code == 201

    again = client.post(
        "/auth/v1/profile/complete",
        json={"display_name": "Z", "declared_dob": "1990-01-01", "adult_declaration_accepted": True},
        headers=h,
    )
    assert again.status_code == 409


def test_http_profile_complete_needs_a_session_and_rejects_underage() -> None:
    client, _ = _client()
    payload = {"display_name": "Ravi", "declared_dob": "1995-05-05", "adult_declaration_accepted": True}
    assert client.post("/auth/v1/profile/complete", json=payload).status_code == 401
    h = {"Authorization": f"Bearer {_http_signin(client)['session_token']}"}
    young = dict(payload, declared_dob=str(date.today() - timedelta(days=365 * 10)))
    assert client.post("/auth/v1/profile/complete", json=young, headers=h).status_code == 403


def test_http_google_endpoints_refuse_when_phone_verification_required() -> None:
    client, _ = _client(TEST_AUTH_POLICY)
    assert client.post("/auth/v1/signin/google/nonce").status_code == 403
    r = client.post("/auth/v1/signin/google", json={"id_token": "ok:s:" + "n" * 20, "nonce": "n" * 20})
    assert r.status_code == 403
    assert r.json()["code"] == "google_signin_disabled"


def test_http_replayed_nonce_is_401() -> None:
    client, _ = _client()
    nonce = client.post("/auth/v1/signin/google/nonce").json()["nonce"]
    body = {"id_token": f"ok:s:{nonce}", "nonce": nonce}
    assert client.post("/auth/v1/signin/google", json=body).status_code == 200
    assert client.post("/auth/v1/signin/google", json=body).status_code == 401


def test_reviewer_reads_and_decisions_skip_a_profile_less_account_without_crashing() -> None:
    """A correction request cannot exist for a profile-less account, but reviewers must stay safe."""
    from day_backend.application.auth_ports import DobCorrectionRequestRecord
    from day_backend.application.review_services import DobReviewService

    REQ_ID = str(uuid.uuid4())
    st = _MemStore()
    svc = _svc(st)
    signin = _google_signin(svc)
    st.dob_corrections.append(
        DobCorrectionRequestRecord(REQ_ID, signin.account_id, date(1990, 1, 1), "typo", "pending", st.now)
    )
    review = DobReviewService(_AuthUoW(st), secret_pepper=TEST_PEPPER, policy=PILOT)
    reviewer = review.provision_reviewer_session(reviewer_label="Lead").reviewer_id

    queue = review.list_queue(reviewer_id=reviewer)
    assert queue.outcome is AuthOutcome.APPLIED and queue.items == ()
    detail = review.get_detail(reviewer_id=reviewer, request_id=REQ_ID)
    assert (detail.outcome, detail.reason) == (AuthOutcome.REJECTED, AuthReason.PROFILE_INCOMPLETE)
    for decision in ("approve", "reject"):
        res = review.decide_request(reviewer_id=reviewer, request_id=REQ_ID, decision=decision)
        assert (res.outcome, res.reason) == (AuthOutcome.REJECTED, AuthReason.PROFILE_INCOMPLETE)
    assert st.dob_corrections[0].status == "pending"
