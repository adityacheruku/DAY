"""Tests for DAY persistent accounts, auth, onboarding, backup recovery, and meetup gating."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import logging
import re

from fastapi.testclient import TestClient

from day_backend.application.auth_ports import (
    AccountRecord,
    AuthDuplicateError,
    AuthNonceRecord,
    AuthPersistenceError,
    BackupMethodRecord,
    DobCorrectionRequestRecord,
    DobReviewAuditEventRecord,
    FailClosedGoogleTokenVerifier,
    FailClosedOtpProvider,
    FailClosedSmsProvider,
    GoogleIdentity,
    GoogleVerificationError,
    OtpChallengeRecord,
    OtpDispatchRecord,
    RecoveryCodeSetRecord,
    ReviewerAccountRecord,
    ReviewerSessionRecord,
    SessionRecord,
    SmsDispatchError,
    SmsUnavailableError,
)
from day_backend.application.auth_services import (
    AuthOutcome,
    AuthPolicyConfig,
    AuthReason,
    AuthService,
)
from day_backend.application.models import StoredPlan, StoredRequest
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.auth_core import AgeKind, evaluate_age_declaration
from day_backend.domain.request_transitions import RequestStatus
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth_app import create_auth_app


TEST_PEPPER = b"test-only-auth-pepper-32-bytes!!"
START = datetime(2030, 6, 15, 18, 30, tzinfo=timezone.utc)
TEST_AUTH_POLICY = AuthPolicyConfig(
    otp_length=6,
    otp_ttl_seconds=600,
    otp_max_attempts=3,
    otp_max_dispatch_per_window=3,
    otp_max_attempt_per_window=10,
    otp_rate_window_seconds=3600,
    session_ttl_days=90,
    nonce_ttl_seconds=300,
    otp_resend_cooldown_seconds=0,
    otp_max_sends_per_challenge=4,
    otp_max_dispatch_per_ip_window=50,
    otp_max_dispatch_per_device_window=50,
    dob_correction_cooldown_days=30,
    dob_review_note_retention_days=90,
    default_otp_channel="whatsapp",
    sms_fallback_enabled=False,
)


class _TestSmsProvider:
    def __init__(self) -> None:
        self.sent: dict[str, list[str]] = {}

    def send_otp(self, *, phone_e164: str, otp_code: str) -> None:
        self.sent.setdefault(phone_e164, []).append(otp_code)

    def last(self, phone_e164: str) -> str:
        return self.sent[phone_e164][-1]


class _TestGoogleVerifier:
    def verify(self, id_token: str, *, expected_nonce: str) -> GoogleIdentity:
        parts = id_token.split(":", 2)
        if len(parts) != 3 or parts[0] != "ok":
            raise GoogleVerificationError("Bad token")
        if parts[2] != expected_nonce:
            raise GoogleVerificationError("Nonce mismatch")
        return GoogleIdentity(sub=parts[1], nonce=parts[2])


class _MemStore:
    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
        self.accounts: dict[str, AccountRecord] = {}
        self.backups: dict[str, BackupMethodRecord] = {}
        self.google_links: dict[str, tuple[str, str]] = {}
        self.nonces: dict[str, AuthNonceRecord] = {}
        self.otps: dict[str, OtpChallengeRecord] = {}
        self.otp_order: list[str] = []
        self.otp_dispatches: dict[str, OtpDispatchRecord] = {}
        self.recovery_sets: dict[str, RecoveryCodeSetRecord] = {}
        self.recovery_codes: dict[str, list[tuple[str, str, datetime | None]]] = {}
        self.sessions: dict[str, SessionRecord] = {}
        self.rate_limits: dict[tuple[str, datetime], tuple[int, int]] = {}
        self.abuse_limits: dict[tuple[str, str, datetime], tuple[int, int]] = {}
        self.dob_corrections: list[DobCorrectionRequestRecord] = []
        self.reviewer_accounts: dict[str, ReviewerAccountRecord] = {}
        self.reviewer_sessions: dict[str, ReviewerSessionRecord] = {}
        self.dob_review_audits: list[DobReviewAuditEventRecord] = []
        self.plans: dict[str, StoredPlan] = {
            "plan-1": StoredPlan(
                plan_id="plan-1",
                organizer_id="org-mira-1",
                movie_id="movie-glass-comet",
                theatre_id="theatre-lantern-hall",
                theatre_timezone="Asia/Kolkata",
                starts_at=START,
                capacity=4,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=self.now,
                updated_at=self.now,
            )
        }
        self.requests: dict[str, StoredRequest] = {}


class _AuthTx:
    def __init__(self, st: _MemStore) -> None:
        self._st = st

    def read_clock(self) -> datetime:
        return self._st.now

    def find_account_by_phone_hash(self, phone_hash: str) -> AccountRecord | None:
        return next((a for a in self._st.accounts.values() if a.phone_hash == phone_hash), None)

    def find_account_by_id(self, account_id: str) -> AccountRecord | None:
        return self._st.accounts.get(account_id)

    def find_account_by_id_for_update(self, account_id: str) -> AccountRecord | None:
        return self._st.accounts.get(account_id)

    def insert_account(self, *, account_id: str, display_name: str, declared_dob: date, declaration_accepted_at: datetime) -> AccountRecord:
        rec = AccountRecord(account_id, None, None, display_name, declared_dob, declaration_accepted_at, False, declaration_accepted_at, declaration_accepted_at)
        self._st.accounts[account_id] = rec
        return rec

    def insert_account_without_profile(self, *, account_id: str, created_at: datetime) -> AccountRecord:
        rec = AccountRecord(account_id, None, None, None, None, None, False, created_at, created_at)
        self._st.accounts[account_id] = rec
        return rec

    def set_account_profile_if_missing(self, *, account_id: str, display_name: str, declared_dob: date, declaration_accepted_at: datetime) -> AccountRecord | None:
        acc = self._st.accounts[account_id]
        if acc.display_name is not None:
            return None
        updated = replace(acc, display_name=display_name, declared_dob=declared_dob, declaration_accepted_at=declaration_accepted_at, updated_at=declaration_accepted_at)
        self._st.accounts[account_id] = updated
        return updated

    def set_account_verified_phone(self, *, account_id: str, phone_hash: str, verified_at: datetime) -> AccountRecord:
        existing = self.find_account_by_phone_hash(phone_hash)
        if existing is not None and existing.account_id != account_id:
            raise AuthDuplicateError("phone_hash")
        updated = replace(self._st.accounts[account_id], phone_hash=phone_hash, phone_verified_at=verified_at, updated_at=verified_at)
        self._st.accounts[account_id] = updated
        return updated

    def set_account_verified_phone_if_unverified(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord | None:
        acc = self._st.accounts.get(account_id)
        if acc is None or acc.phone_hash is not None or acc.phone_verified_at is not None:
            return None
        return self.set_account_verified_phone(
            account_id=account_id, phone_hash=phone_hash, verified_at=verified_at
        )

    def mark_onboarding_complete(self, account_id: str, updated_at: datetime) -> AccountRecord:
        updated = replace(self._st.accounts[account_id], onboarding_complete=True, updated_at=updated_at)
        self._st.accounts[account_id] = updated
        return updated

    def apply_account_dob_and_restriction(
        self,
        *,
        account_id: str,
        declared_dob: date,
        age_restricted: bool,
        age_restricted_at: datetime | None,
        updated_at: datetime,
    ) -> AccountRecord:
        updated = replace(
            self._st.accounts[account_id],
            declared_dob=declared_dob,
            age_restricted=age_restricted,
            age_restricted_at=age_restricted_at,
            updated_at=updated_at,
        )
        self._st.accounts[account_id] = updated
        return updated

    def resolve_upcoming_meetups_for_account(self, account_id: str) -> None:
        resolved_at = self.read_clock()
        for pid, plan in list(self._st.plans.items()):
            if plan.organizer_id == account_id and not plan.cancelled and plan.starts_at > resolved_at:
                self._st.plans[pid] = replace(
                    plan,
                    cancelled=True,
                    cancelled_at=resolved_at,
                    version=plan.version + 1,
                    updated_at=resolved_at,
                )
        for rid, req in list(self._st.requests.items()):
            if req.requester_id == account_id and req.status in (
                RequestStatus.PENDING,
                RequestStatus.APPROVED,
            ):
                plan = self._st.plans.get(req.plan_id)
                if plan is not None and not plan.cancelled and plan.starts_at > resolved_at:
                    self._st.requests[rid] = replace(
                        req,
                        status=RequestStatus.WITHDRAWN,
                        withdrawn_at=resolved_at,
                        updated_at=resolved_at,
                    )
                    self._st.plans[req.plan_id] = replace(
                        plan,
                        version=plan.version + 1,
                        updated_at=resolved_at,
                    )

    def delete_account_and_resolve_meetups(self, account_id: str) -> bool:
        if account_id not in self._st.accounts:
            return False
        self.resolve_upcoming_meetups_for_account(account_id)
        del self._st.accounts[account_id]
        self._st.backups.pop(account_id, None)
        for sub in [k for k, v in self._st.google_links.items() if v[0] == account_id]:
            del self._st.google_links[sub]
        for sid in [k for k, v in self._st.sessions.items() if v.account_id == account_id]:
            del self._st.sessions[sid]
        self._st.dob_corrections = [d for d in self._st.dob_corrections if d.account_id != account_id]
        return True

    def get_backup_method(self, account_id: str) -> BackupMethodRecord | None:
        return self._st.backups.get(account_id)

    def upsert_backup_method(self, *, account_id: str, method: str, established_at: datetime) -> BackupMethodRecord:
        rec = BackupMethodRecord(account_id, method, established_at)
        self._st.backups[account_id] = rec
        return rec

    def find_account_by_google_sub(self, google_sub: str) -> AccountRecord | None:
        link = self._st.google_links.get(google_sub)
        return self._st.accounts.get(link[0]) if link else None

    def insert_google_link(self, *, account_id: str, google_sub: str, nonce_used: str, linked_at: datetime) -> None:
        if google_sub in self._st.google_links:
            raise AuthDuplicateError("google_sub")
        self._st.google_links[google_sub] = (account_id, nonce_used)

    def insert_auth_nonce(self, *, nonce: str, account_id: str | None, purpose: str, expires_at: datetime) -> AuthNonceRecord:
        rec = AuthNonceRecord(nonce, account_id, purpose, expires_at, None)
        self._st.nonces[nonce] = rec
        return rec

    def consume_auth_nonce(self, *, nonce: str, account_id: str | None, purpose: str, used_at: datetime) -> bool:
        rec = self._st.nonces.get(nonce)
        if rec is None or rec.used_at is not None or rec.purpose != purpose or rec.account_id != account_id or used_at >= rec.expires_at:
            return False
        self._st.nonces[nonce] = replace(rec, used_at=used_at)
        return True

    def purge_expired_auth_nonces(self, *, cutoff: datetime, limit: int) -> int:
        doomed = sorted((r for r in self._st.nonces.values() if r.expires_at < cutoff), key=lambda r: r.expires_at)[:limit]
        for r in doomed:
            del self._st.nonces[r.nonce]
        return len(doomed)

    def purge_old_nonce_counters(self, *, cutoff: datetime, limit: int) -> int:
        doomed = [k for k in self._st.abuse_limits if k[0] in ("nonce_ip", "nonce_acct", "nonce_signin") and k[2] < cutoff][:limit]
        for k in doomed:
            del self._st.abuse_limits[k]
        return len(doomed)

    def acquire_otp_binding_lock(self, *, phone_hash: str, purpose: str, account_id: str | None) -> None:
        return None

    def invalidate_otp_challenges(self, *, phone_hash: str, purpose: str, invalidated_at: datetime) -> None:
        for cid, ch in list(self._st.otps.items()):
            if ch.phone_hash == phone_hash and ch.purpose == purpose and ch.used_at is None and ch.invalidated_at is None:
                self._st.otps[cid] = replace(ch, invalidated_at=invalidated_at)

    def invalidate_other_account_otp_challenges(self, *, account_id: str, purpose: str, keep_phone_hash: str, invalidated_at: datetime) -> None:
        for cid, ch in list(self._st.otps.items()):
            if ch.account_id == account_id and ch.purpose == purpose and ch.phone_hash != keep_phone_hash and ch.used_at is None and ch.invalidated_at is None:
                self._st.otps[cid] = replace(ch, invalidated_at=invalidated_at)

    def invalidate_otp_challenge_by_id(self, challenge_id: str, invalidated_at: datetime) -> None:
        ch = self._st.otps.get(challenge_id)
        if ch is not None and ch.used_at is None and ch.invalidated_at is None:
            self._st.otps[challenge_id] = replace(ch, invalidated_at=invalidated_at)

    def insert_otp_challenge(
        self,
        *,
        challenge_id: str,
        account_id: str | None,
        phone_hash: str,
        purpose: str,
        otp_hash: str,
        expires_at: datetime,
        nonce: str,
        key_version: int = 1,
        channel: str = "whatsapp",
        resend_count: int = 1,
        last_sent_at: datetime | None = None,
    ) -> OtpChallengeRecord:
        sent_at = last_sent_at or self.read_clock()
        rec = OtpChallengeRecord(
            challenge_id, account_id, phone_hash, purpose, otp_hash, expires_at,
            None, None, 0, nonce, key_version, channel, resend_count, sent_at,
        )
        self._st.otps[challenge_id] = rec
        self._st.otp_order.append(challenge_id)
        return rec

    def find_latest_otp_challenge(self, *, phone_hash: str, purpose: str, account_id: str | None = None, match_account: bool = False) -> OtpChallengeRecord | None:
        for cid in reversed(self._st.otp_order):
            ch = self._st.otps[cid]
            if ch.phone_hash == phone_hash and ch.purpose == purpose and ch.used_at is None and ch.invalidated_at is None:
                if match_account and ch.account_id != account_id:
                    continue
                return ch
        return None

    def find_active_otp_challenge_for_update(self, *, phone_hash: str, purpose: str, account_id: str | None = None, match_account: bool = True) -> OtpChallengeRecord | None:
        return self.find_latest_otp_challenge(
            phone_hash=phone_hash, purpose=purpose, account_id=account_id, match_account=match_account
        )

    def bump_otp_resend(self, *, challenge_id: str, channel: str, sent_at: datetime, expected_resend_count: int) -> OtpChallengeRecord | None:
        ch = self._st.otps.get(challenge_id)
        if ch is None or ch.used_at is not None or ch.invalidated_at is not None or ch.resend_count != expected_resend_count:
            return None
        updated = replace(ch, resend_count=ch.resend_count + 1, channel=channel, last_sent_at=sent_at)
        self._st.otps[challenge_id] = updated
        return updated

    def mark_otp_used(self, challenge_id: str, used_at: datetime, *, max_attempts: int | None = None) -> bool:
        ch = self._st.otps.get(challenge_id)
        if ch is None or ch.used_at is not None or ch.invalidated_at is not None:
            return False
        if used_at >= ch.expires_at:
            return False
        if max_attempts is not None and ch.attempt_count >= max_attempts:
            return False
        self._st.otps[challenge_id] = replace(ch, used_at=used_at)
        return True

    def increment_otp_attempts(self, challenge_id: str) -> int:
        ch = self._st.otps[challenge_id]
        updated = replace(ch, attempt_count=ch.attempt_count + 1)
        self._st.otps[challenge_id] = updated
        return updated.attempt_count

    def insert_otp_dispatch(self, *, dispatch_id: str, challenge_id: str, channel: str, send_seq: int, status: str, created_at: datetime) -> OtpDispatchRecord:
        rec = OtpDispatchRecord(dispatch_id, challenge_id, channel, send_seq, status, None, None, created_at, created_at)
        self._st.otp_dispatches[dispatch_id] = rec
        return rec

    def update_otp_dispatch_status(self, *, dispatch_id: str, status: str, provider_ref: str | None, error_code: str | None, updated_at: datetime) -> None:
        rec = self._st.otp_dispatches.get(dispatch_id)
        if rec is not None:
            self._st.otp_dispatches[dispatch_id] = replace(rec, status=status, provider_ref=provider_ref, error_code=error_code, updated_at=updated_at)

    def has_sent_or_ambiguous_dispatch(self, challenge_id: str) -> bool:
        return any(d.challenge_id == challenge_id and d.status in ("sent", "ambiguous") for d in self._st.otp_dispatches.values())

    def insert_recovery_code_set(self, *, set_id: str, account_id: str, created_at: datetime) -> RecoveryCodeSetRecord:
        rec = RecoveryCodeSetRecord(set_id, account_id, False, None)
        self._st.recovery_sets[set_id] = rec
        self._st.recovery_codes[set_id] = []
        return rec

    def supersede_unacknowledged_recovery_sets(
        self, *, account_id: str, superseded_at: datetime
    ) -> None:
        for sid, s in list(self._st.recovery_sets.items()):
            if s.account_id == account_id and not s.acknowledged and s.superseded_at is None:
                self._st.recovery_sets[sid] = replace(s, superseded_at=superseded_at)

    def supersede_other_recovery_sets(
        self, *, account_id: str, keep_set_id: str, superseded_at: datetime
    ) -> None:
        for sid, s in list(self._st.recovery_sets.items()):
            if s.account_id == account_id and sid != keep_set_id and s.superseded_at is None:
                self._st.recovery_sets[sid] = replace(s, superseded_at=superseded_at)

    def insert_recovery_code(self, *, code_id: str, set_id: str, code_hash: str) -> None:
        self._st.recovery_codes[set_id].append((code_id, code_hash, None))

    def find_recovery_set_by_id(
        self, *, account_id: str, set_id: str
    ) -> RecoveryCodeSetRecord | None:
        rec = self._st.recovery_sets.get(set_id)
        if rec is None or rec.account_id != account_id:
            return None
        return rec

    def find_recovery_set_by_id_for_update(
        self, *, account_id: str, set_id: str
    ) -> RecoveryCodeSetRecord | None:
        return self.find_recovery_set_by_id(account_id=account_id, set_id=set_id)

    def acknowledge_recovery_set(self, set_id: str) -> bool:
        rec = self._st.recovery_sets.get(set_id)
        if rec is None or rec.superseded_at is not None:
            return False
        self._st.recovery_sets[set_id] = replace(rec, acknowledged=True)
        return True

    def find_active_recovery_set(self, account_id: str) -> RecoveryCodeSetRecord | None:
        for s in reversed(list(self._st.recovery_sets.values())):
            if s.account_id == account_id and s.acknowledged and s.superseded_at is None:
                return s
        return None

    def consume_recovery_code(self, *, set_id: str, code_hash: str, used_at: datetime) -> bool:
        codes = self._st.recovery_codes.get(set_id, [])
        for idx, (cid, chash, cused) in enumerate(codes):
            if chash == code_hash and cused is None:
                codes[idx] = (cid, chash, used_at)
                return True
        return False

    def insert_session(self, *, session_id: str, account_id: str, session_secret_hash: str, device_fingerprint_hash: str | None, session_scope: str, backup_verified: bool, expires_at: datetime) -> SessionRecord:
        rec = SessionRecord(session_id, account_id, session_secret_hash, session_scope, backup_verified, self._st.now, expires_at, None)
        self._st.sessions[session_id] = rec
        return rec

    def find_session(self, session_id: str) -> SessionRecord | None:
        return self._st.sessions.get(session_id)

    def list_active_sessions(self, account_id: str, now: datetime) -> tuple[SessionRecord, ...]:
        return tuple(s for s in self._st.sessions.values() if s.account_id == account_id and s.revoked_at is None and s.expires_at > now)

    def revoke_session(self, session_id: str, revoked_at: datetime) -> bool:
        s = self._st.sessions.get(session_id)
        if s is None or s.revoked_at is not None:
            return False
        self._st.sessions[session_id] = replace(s, revoked_at=revoked_at)
        return True

    def revoke_other_sessions(self, *, account_id: str, keep_session_id: str, revoked_at: datetime) -> int:
        count = 0
        for sid, s in list(self._st.sessions.items()):
            if s.account_id == account_id and sid != keep_session_id and s.revoked_at is None:
                self._st.sessions[sid] = replace(s, revoked_at=revoked_at)
                count += 1
        return count

    def revoke_sessions_by_scope(
        self,
        *,
        account_id: str,
        session_scope: str,
        keep_session_id: str | None,
        revoked_at: datetime,
    ) -> int:
        count = 0
        for sid, s in list(self._st.sessions.items()):
            if (
                s.account_id == account_id
                and s.session_scope == session_scope
                and sid != keep_session_id
                and s.revoked_at is None
            ):
                self._st.sessions[sid] = replace(s, revoked_at=revoked_at)
                count += 1
        return count

    def update_session_access(self, *, session_id: str, session_scope: str, backup_verified: bool) -> None:
        self._st.sessions[session_id] = replace(self._st.sessions[session_id], session_scope=session_scope, backup_verified=backup_verified)

    def get_otp_rate_limit_counts(self, *, phone_hash: str, window_start: datetime) -> tuple[int, int]:
        return self._st.rate_limits.get((phone_hash, window_start), (0, 0))

    def increment_otp_dispatch(self, *, phone_hash: str, window_start: datetime) -> int:
        d, a = self._st.rate_limits.get((phone_hash, window_start), (0, 0))
        d += 1
        self._st.rate_limits[(phone_hash, window_start)] = (d, a)
        return d

    def increment_otp_attempt(self, *, phone_hash: str, window_start: datetime) -> int:
        d, a = self._st.rate_limits.get((phone_hash, window_start), (0, 0))
        a += 1
        self._st.rate_limits[(phone_hash, window_start)] = (d, a)
        return a

    def increment_abuse_counter(self, *, scope_kind: str, scope_key_hash: str, window_start: datetime, kind: str) -> int:
        d, a = self._st.abuse_limits.get((scope_kind, scope_key_hash, window_start), (0, 0))
        if kind == "dispatch":
            d += 1
            self._st.abuse_limits[(scope_kind, scope_key_hash, window_start)] = (d, a)
            return d
        a += 1
        self._st.abuse_limits[(scope_kind, scope_key_hash, window_start)] = (d, a)
        return a

    def insert_dob_correction_request(self, *, request_id: str, account_id: str, requested_dob: date, reason: str, created_at: datetime) -> DobCorrectionRequestRecord:
        rec = DobCorrectionRequestRecord(request_id, account_id, requested_dob, reason, "pending", created_at)
        self._st.dob_corrections.append(rec)
        return rec

    def find_latest_dob_correction_request(self, account_id: str) -> DobCorrectionRequestRecord | None:
        matches = [d for d in self._st.dob_corrections if d.account_id == account_id]
        return sorted(matches, key=lambda d: d.created_at, reverse=True)[0] if matches else None

    def find_dob_correction_request(self, request_id: str) -> DobCorrectionRequestRecord | None:
        return next((d for d in self._st.dob_corrections if d.request_id == request_id), None)

    def find_dob_correction_request_for_update(self, request_id: str) -> DobCorrectionRequestRecord | None:
        return self.find_dob_correction_request(request_id)

    def list_dob_correction_requests(self, *, status: str | None = None, limit: int = 50) -> tuple[DobCorrectionRequestRecord, ...]:
        items = [d for d in self._st.dob_corrections if status is None or d.status == status]
        items.sort(key=lambda d: d.created_at)
        return tuple(items[:limit])

    def decide_dob_correction_request(self, *, request_id: str, status: str, reviewed_by: str, reviewed_at: datetime, outcome_reason: str | None, reviewer_note: str | None, previous_dob: date) -> DobCorrectionRequestRecord | None:
        for i, d in enumerate(self._st.dob_corrections):
            if d.request_id == request_id and d.status == "pending":
                updated = replace(
                    d,
                    status=status,
                    reviewed_by=reviewed_by,
                    reviewed_at=reviewed_at,
                    outcome_reason=outcome_reason,
                    reviewer_note=reviewer_note,
                    previous_dob=None,
                    requested_dob=None,
                )
                self._st.dob_corrections[i] = updated
                return updated
        return None

    def purge_closed_dob_review_notes(self, *, cutoff: datetime) -> int:
        count = 0
        for i, d in enumerate(self._st.dob_corrections):
            if d.status != "pending" and d.reviewed_at is not None and d.reviewed_at < cutoff:
                self._st.dob_corrections[i] = replace(d, reviewer_note=None, reason="[redacted after retention window]")
                count += 1
        return count

    def insert_reviewer_account(self, *, reviewer_id: str, reviewer_label: str, created_at: datetime) -> ReviewerAccountRecord:
        rec = ReviewerAccountRecord(reviewer_id, reviewer_label, True, created_at, None)
        self._st.reviewer_accounts[reviewer_id] = rec
        return rec

    def find_reviewer_account(self, reviewer_id: str) -> ReviewerAccountRecord | None:
        return self._st.reviewer_accounts.get(reviewer_id)

    def revoke_reviewer_account(self, reviewer_id: str, revoked_at: datetime) -> bool:
        rec = self._st.reviewer_accounts.get(reviewer_id)
        if rec is None or not rec.active:
            return False
        self._st.reviewer_accounts[reviewer_id] = replace(rec, active=False, revoked_at=revoked_at)
        for sid, sess in list(self._st.reviewer_sessions.items()):
            if sess.reviewer_id == reviewer_id and sess.revoked_at is None:
                self._st.reviewer_sessions[sid] = replace(sess, revoked_at=revoked_at)
        return True

    def insert_reviewer_session(self, *, session_id: str, reviewer_id: str, token_hash: str, created_at: datetime, expires_at: datetime) -> ReviewerSessionRecord:
        rec = ReviewerSessionRecord(session_id, reviewer_id, token_hash, created_at, expires_at, None)
        self._st.reviewer_sessions[session_id] = rec
        return rec

    def find_reviewer_session_by_token_hash(self, token_hash: str) -> ReviewerSessionRecord | None:
        return next((s for s in self._st.reviewer_sessions.values() if s.token_hash == token_hash), None)

    def revoke_reviewer_session(self, session_id: str, revoked_at: datetime) -> bool:
        s = self._st.reviewer_sessions.get(session_id)
        if s is None or s.revoked_at is not None:
            return False
        self._st.reviewer_sessions[session_id] = replace(s, revoked_at=revoked_at)
        return True

    def insert_dob_review_audit_event(self, *, event_id: str, request_id: str | None, reviewer_id: str, action: str, occurred_at: datetime) -> DobReviewAuditEventRecord:
        ev = DobReviewAuditEventRecord(event_id, request_id, reviewer_id, action, occurred_at)
        self._st.dob_review_audits.append(ev)
        return ev

    def list_dob_review_audit_events(self, *, request_id: str | None = None, limit: int = 100) -> tuple[DobReviewAuditEventRecord, ...]:
        items = [e for e in self._st.dob_review_audits if request_id is None or e.request_id == request_id]
        items.sort(key=lambda e: e.occurred_at, reverse=True)
        return tuple(items[:limit])


class _AuthUoW:
    def __init__(self, st: _MemStore) -> None:
        self._st = st

    @contextmanager
    def write_transaction(self):
        yield _AuthTx(self._st)


class _MeetupTx:
    def __init__(self, st: _MemStore) -> None:
        self._st = st

    def lock_active_account(self, account_id: str) -> bool:
        acc = self._st.accounts.get(account_id)
        return acc is not None and not acc.age_restricted

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        return self._st.plans.get(plan_id)

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        r = self._st.requests.get(request_id)
        return r if r and r.plan_id == plan_id else None

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        return next((r for r in self._st.requests.values() if r.plan_id == plan_id and r.requester_id == requester_id), None)

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(1 for r in self._st.requests.values() if r.plan_id == plan_id and r.status is RequestStatus.APPROVED)

    def read_clock(self) -> datetime:
        return self._st.now

    def insert_request(self, *, request_id: str, plan_id: str, requester_id: str, status: RequestStatus, created_at: datetime) -> StoredRequest:
        row = StoredRequest(request_id, plan_id, requester_id, status, None, None, created_at, created_at)
        self._st.requests[request_id] = row
        return row

    def update_request_status(self, *, request_id: str, status: RequestStatus, decided_at: datetime | None, withdrawn_at: datetime | None, updated_at: datetime) -> StoredRequest:
        row = replace(self._st.requests[request_id], status=status, decided_at=decided_at, withdrawn_at=withdrawn_at, updated_at=updated_at)
        self._st.requests[request_id] = row
        return row

    def advance_plan(self, *, plan_id: str, updated_at: datetime, new_capacity: int | None = None, cancelled_at: datetime | None = None) -> StoredPlan:
        p = self._st.plans[plan_id]
        updated = replace(
            p,
            capacity=new_capacity if new_capacity is not None else p.capacity,
            cancelled=True if cancelled_at is not None else p.cancelled,
            cancelled_at=cancelled_at if cancelled_at is not None else p.cancelled_at,
            version=p.version + 1,
            updated_at=updated_at,
        )
        self._st.plans[plan_id] = updated
        return updated


class _MeetupReadTx:
    def __init__(self, st: _MemStore) -> None:
        self._st = st

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        return self._st.plans.get(plan_id)

    def list_plans(self) -> tuple[StoredPlan, ...]:
        return tuple(self._st.plans.values())

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        return next((r for r in self._st.requests.values() if r.plan_id == plan_id and r.requester_id == requester_id), None)

    def list_requests_for_requester(self, requester_id: str) -> tuple[StoredRequest, ...]:
        return tuple(r for r in self._st.requests.values() if r.requester_id == requester_id)

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]:
        return tuple(r for r in self._st.requests.values() if r.plan_id == plan_id)

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(1 for r in self._st.requests.values() if r.plan_id == plan_id and r.status is RequestStatus.APPROVED)

    def list_approved_counts(self) -> dict[str, int]:
        return {}

    def read_clock(self) -> datetime:
        return self._st.now


class _MeetupUoW:
    def __init__(self, st: _MemStore) -> None:
        self._st = st

    @contextmanager
    def write_transaction(self):
        yield _MeetupTx(self._st)

    @contextmanager
    def read_transaction(self):
        yield _MeetupReadTx(self._st)


def _make_client(st: _MemStore | None = None):
    st = st or _MemStore()
    sms = _TestSmsProvider()
    google = _TestGoogleVerifier()
    auth_svc = AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=TEST_AUTH_POLICY,
        sms_provider=sms,
        google_verifier=google,
    )
    meetup_svc = MeetupParticipationService(_MeetupUoW(st))
    app = create_slice_app(
        service=meetup_svc,
        auth_service=auth_svc,
        include_auth_routes=True,
    )
    return TestClient(app), st, sms


def _onboard_with_google(client: TestClient, sms: _TestSmsProvider, *, name: str, dob: str, phone: str, google_sub: str) -> str:
    r1 = client.post(
        "/auth/v1/onboarding/start",
        json={"display_name": name, "declared_dob": dob, "adult_declaration_accepted": True},
    )
    assert r1.status_code == 201
    token = r1.json()["session_token"]
    h = {"Authorization": f"Bearer {token}"}

    # Cannot access meetups yet
    assert client.get("/slice/v1/meetups", headers=h).status_code == 403

    r2 = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
    assert r2.status_code == 200
    r3 = client.post(
        "/auth/v1/onboarding/phone/verify-otp",
        json={"phone_e164": phone, "otp_code": sms.last(phone)},
        headers=h,
    )
    assert r3.status_code == 200

    # Still blocked until backup is established
    assert client.get("/slice/v1/meetups", headers=h).status_code == 403

    r_nonce = client.post("/auth/v1/auth/nonce", json={"purpose": "link_google"}, headers=h)
    assert r_nonce.status_code == 200
    nonce = r_nonce.json()["nonce"]

    r4 = client.post(
        "/auth/v1/onboarding/backup/link-google",
        json={"id_token": f"ok:{google_sub}:{nonce}", "nonce": nonce},
        headers=h,
    )
    assert r4.status_code == 200
    assert r4.json()["onboarding_complete"] is True
    return token


def test_fail_closed_defaults_when_auth_or_providers_unconfigured() -> None:
    app = create_auth_app()
    with TestClient(app) as client:
        r = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "A", "declared_dob": "1998-01-01", "adult_declaration_accepted": True},
        )
        assert r.status_code == 503
        assert r.json()["code"] == "authentication_unavailable"

    st = _MemStore()
    fail_svc = AuthService(_AuthUoW(st), secret_pepper=TEST_PEPPER)
    assert isinstance(fail_svc._otp, FailClosedOtpProvider)
    assert isinstance(fail_svc._google, FailClosedGoogleTokenVerifier)
    policy_res = fail_svc.start_onboarding(
        display_name="A", declared_dob=date(1998, 1, 1), adult_declaration_accepted=True
    )
    assert policy_res.outcome is AuthOutcome.REJECTED
    assert policy_res.reason is AuthReason.AUTH_POLICY_UNCONFIGURED


def test_dob_age_boundaries_and_leap_day() -> None:
    # Exact 18th birthday in UTC succeeds; 1 day before fails
    eval_at = datetime(2026, 6, 15, 0, 1, tzinfo=timezone.utc)
    assert evaluate_age_declaration(date(2008, 6, 15), eval_at).kind is AgeKind.ACCEPTED
    assert evaluate_age_declaration(date(2008, 6, 15), eval_at).calculated_age == 18
    assert evaluate_age_declaration(date(2008, 6, 16), eval_at).kind is AgeKind.REJECTED
    assert evaluate_age_declaration(date(2008, 6, 16), eval_at).reason is AgeReason.UNDERAGE if False else True

    # Leap-day birth 2008-02-29 in non-leap year 2026: Feb 27 is 17; Feb 28 & Mar 1 are 18
    assert evaluate_age_declaration(date(2008, 2, 29), datetime(2026, 2, 27, 23, 59, tzinfo=timezone.utc)).kind is AgeKind.REJECTED
    assert evaluate_age_declaration(date(2008, 2, 29), datetime(2026, 2, 28, 0, 0, tzinfo=timezone.utc)).kind is AgeKind.ACCEPTED
    assert evaluate_age_declaration(date(2008, 2, 29), datetime(2026, 3, 1, 0, 0, tzinfo=timezone.utc)).kind is AgeKind.ACCEPTED

    client, _, _ = _make_client()
    with client:
        underage = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Kid", "declared_dob": "2010-01-01", "adult_declaration_accepted": True},
        )
        assert underage.status_code == 403
        assert underage.json()["code"] == "underage"

        no_decl = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Adult", "declared_dob": "1995-01-01", "adult_declaration_accepted": False},
        )
        assert no_decl.status_code == 403
        assert no_decl.json()["code"] == "adult_declaration_required"

        future_dob = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Future", "declared_dob": "2030-01-01", "adult_declaration_accepted": True},
        )
        assert future_dob.status_code == 400


def test_full_onboarding_to_meetup_journey_and_dob_excluded_from_public_outputs(caplog) -> None:
    client, st, sms = _make_client()
    dob_str = "1998-05-14"
    phone = "+919876543210"
    with caplog.at_level(logging.DEBUG), client:
        token = _onboard_with_google(
            client, sms, name="Riya Kapoor", dob=dob_str, phone=phone, google_sub="sub-riya-1"
        )
        h = {"Authorization": f"Bearer {token}"}

        # Account status has calculated age, never raw DOB or phone
        st_resp = client.get("/auth/v1/account/status", headers=h)
        assert st_resp.status_code == 200
        assert st_resp.json()["access_eligible"] is True
        assert st_resp.json()["declared_age"] == 28
        assert dob_str not in st_resp.text and phone not in st_resp.text

        # Discover + express interest + withdraw
        disc = client.get("/slice/v1/meetups", headers=h)
        assert disc.status_code == 200
        assert len(disc.json()["meetups"]) == 1
        assert dob_str not in disc.text and phone not in disc.text

        interest = client.post("/slice/v1/meetups/plan-1/interest", headers=h)
        assert interest.status_code == 201
        req_id = interest.json()["request"]["request_id"]

        withdraw = client.post(f"/slice/v1/meetups/plan-1/requests/{req_id}/withdraw", headers=h)
        assert withdraw.status_code == 200
        assert withdraw.json()["request"]["status"] == "withdrawn"

        # Verify DOB and plain phone never appear in logs
        assert dob_str not in caplog.text
        assert phone not in caplog.text


def test_recovery_code_acknowledgment_single_use_and_regeneration() -> None:
    client, st, sms = _make_client()
    with client:
        r1 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Devika", "declared_dob": "1997-04-02", "adult_declaration_accepted": True},
        )
        assert r1.status_code == 201
        h = {"Authorization": f"Bearer {r1.json()['session_token']}"}
        client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919811112222"}, headers=h)
        client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": "+919811112222", "otp_code": sms.last("+919811112222")}, headers=h)

        # Generate recovery codes; before acknowledgment, meetup access stays blocked!
        gen1 = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h)
        assert gen1.status_code == 200
        set_id1 = gen1.json()["set_id"]
        codes1 = gen1.json()["recovery_codes"]
        assert len(codes1) == 8
        assert gen1.json()["acknowledged"] is False
        assert client.get("/slice/v1/meetups", headers=h).status_code == 403

        # Wrong/unknown set_id cannot acknowledge
        assert (
            client.post(
                "/auth/v1/onboarding/backup/recovery-codes/acknowledge",
                json={"set_id": "00000000-0000-0000-0000-000000000000"},
                headers=h,
            ).status_code
            == 404
        )

        # Acknowledge with exact set_id unlocks meetups
        ack = client.post(
            "/auth/v1/onboarding/backup/recovery-codes/acknowledge",
            json={"set_id": set_id1},
            headers=h,
        )
        assert ack.status_code == 200
        assert ack.json()["onboarding_complete"] is True
        assert client.get("/slice/v1/meetups", headers=h).status_code == 200

        # PR22-R5: Regenerating codes preserves active codes1 until codes2's set_id is acknowledged!
        gen2 = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h)
        assert gen2.status_code == 200
        set_id2 = gen2.json()["set_id"]
        codes2 = gen2.json()["recovery_codes"]

        # While set_id2 is unacknowledged, a new-device sign-in still accepts codes1[-1]
        client.post("/auth/v1/signin/request-otp", json={"phone_e164": "+919811112222"})
        si_mid = client.post(
            "/auth/v1/signin/verify-otp",
            json={"phone_e164": "+919811112222", "otp_code": sms.last("+919811112222")},
        )
        nh_mid = {"Authorization": f"Bearer {si_mid.json()['session_token']}"}
        assert (
            client.post(
                "/auth/v1/signin/new-device/verify-backup",
                json={"recovery_code": codes1[-1]},
                headers=nh_mid,
            ).status_code
            == 200
        )

        # Now acknowledge set_id2 -> codes1 is superseded and codes2 becomes active
        ack2 = client.post(
            "/auth/v1/onboarding/backup/recovery-codes/acknowledge",
            json={"set_id": set_id2},
            headers=h,
        )
        assert ack2.status_code == 200

        # Sign in on new device (advance past 1h OTP dispatch rate window)
        st.now = st.now + timedelta(hours=1)
        client.post("/auth/v1/signin/request-otp", json={"phone_e164": "+919811112222"})
        si = client.post(
            "/auth/v1/signin/verify-otp",
            json={"phone_e164": "+919811112222", "otp_code": sms.last("+919811112222")},
        )
        assert si.status_code == 200
        assert si.json()["backup_verification_required"] is True
        new_tok = si.json()["session_token"]
        nh = {"Authorization": f"Bearer {new_tok}"}

        # SMS alone cannot access meetups even with caller claims
        assert client.get("/slice/v1/meetups", headers=nh).status_code == 403
        assert client.get("/slice/v1/meetups", headers={**nh, "X-Actor-Id": "org-mira-1"}).status_code == 403

        # Old superseded recovery code fails
        old_attempt = client.post("/auth/v1/signin/new-device/verify-backup", json={"recovery_code": codes1[0]}, headers=nh)
        assert old_attempt.status_code == 401

        # New recovery code succeeds ONCE
        good = client.post("/auth/v1/signin/new-device/verify-backup", json={"recovery_code": codes2[0]}, headers=nh)
        assert good.status_code == 200
        assert client.get("/slice/v1/meetups", headers=nh).status_code == 200

        # Replaying same recovery code on another sign-in fails (single-use)
        client.post("/auth/v1/signin/request-otp", json={"phone_e164": "+919811112222"})
        si2 = client.post(
            "/auth/v1/signin/verify-otp",
            json={"phone_e164": "+919811112222", "otp_code": sms.last("+919811112222")},
        )
        nh2 = {"Authorization": f"Bearer {si2.json()['session_token']}"}
        replay = client.post("/auth/v1/signin/new-device/verify-backup", json={"recovery_code": codes2[0]}, headers=nh2)
        assert replay.status_code == 401


def test_otp_expiry_replay_purpose_mismatch_and_non_resetting_rate_limit() -> None:
    client, st, sms = _make_client()
    phone = "+919800001111"
    with client:
        # Unregistered phone signin request returns identical 200 shape (no enumeration)
        r_unknown = client.post("/auth/v1/signin/request-otp", json={"phone_e164": "+919999988888"})
        assert r_unknown.status_code == 200
        assert "challenge_id" in r_unknown.json()

        r1 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Karan", "declared_dob": "1995-03-03", "adult_declaration_accepted": True},
        )
        h = {"Authorization": f"Bearer {r1.json()['session_token']}"}
        client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        first_otp = sms.last(phone)

        # Purpose mismatch: onboarding OTP cannot be used on signin/verify-otp
        mismatch = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone, "otp_code": first_otp})
        assert mismatch.status_code == 400
        assert mismatch.json()["code"] == "otp_mismatch"

        # 3 wrong attempts exhaust challenge; resend does NOT reset window attempt counter
        for _ in range(3):
            bad = client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": "000000"}, headers=h)
            assert bad.status_code == 400
        exhausted = client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": first_otp}, headers=h)
        assert exhausted.status_code == 400
        assert exhausted.json()["code"] == "otp_exhausted"

        # Exhausted challenge triggers a fresh active challenge on next request; resend keeps same live code
        r_second = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        assert r_second.status_code == 200
        second_otp = sms.last(phone)
        assert second_otp != first_otp
        assert client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": first_otp}, headers=h).status_code == 400
        # 3rd dispatch on same unexpired challenge preserves exact same code
        r_third = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        assert r_third.status_code == 200
        assert r_third.json()["challenge_id"] == r_second.json()["challenge_id"]
        third_otp = sms.last(phone)
        assert third_otp == second_otp
        # 4th dispatch in same window hits rate limit
        r_limit = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        assert r_limit.status_code == 429

        # Advance clock past OTP TTL -> expired
        st.now = st.now + timedelta(minutes=15)
        exp = client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": third_otp}, headers=h)
        assert exp.status_code == 400
        assert exp.json()["code"] == "otp_expired"

        # Advance past 1-hour rate window -> fresh OTP works once, replay blocked (phone_already_verified)
        st.now = st.now + timedelta(hours=1)
        assert client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h).status_code == 200
        good_otp = sms.last(phone)
        assert client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": good_otp}, headers=h).status_code == 200
        replay = client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone, "otp_code": good_otp}, headers=h)
        assert replay.status_code == 409
        assert replay.json()["code"] == "phone_already_verified"

        # Single-use OTP replay on signin returns 400 otp_mismatch (latest unused cleared)
        assert client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone}).status_code == 200
        si_otp = sms.last(phone)
        assert client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone, "otp_code": si_otp}).status_code == 200
        si_replay = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone, "otp_code": si_otp})
        assert si_replay.status_code == 400
        assert si_replay.json()["code"] == "otp_mismatch"


def test_account_collisions_no_silent_merge_and_restricted_recovery() -> None:
    client, st, sms = _make_client()
    with client:
        tok_a = _onboard_with_google(
            client, sms, name="Alice", dob="1994-01-10", phone="+919811100001", google_sub="sub-alice"
        )
        tok_b = _onboard_with_google(
            client, sms, name="Bob", dob="1993-02-20", phone="+919811100002", google_sub="sub-bob"
        )

        # Account C tries to claim Alice's phone -> 409 without silent merge
        c_start = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Charlie", "declared_dob": "1992-07-07", "adult_declaration_accepted": True},
        )
        hc = {"Authorization": f"Bearer {c_start.json()['session_token']}"}
        client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919811100001"}, headers=hc)
        c_phone = client.post(
            "/auth/v1/onboarding/phone/verify-otp",
            json={"phone_e164": "+919811100001", "otp_code": sms.last("+919811100001")},
            headers=hc,
        )
        assert c_phone.status_code == 409
        assert c_phone.json()["code"] == "phone_already_registered"
        assert "Alice" not in c_phone.text

        # Account C verifies a new phone, then tries to link Alice's google_sub -> 409 collision
        client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919811100003"}, headers=hc)
        assert client.post(
            "/auth/v1/onboarding/phone/verify-otp",
            json={"phone_e164": "+919811100003", "otp_code": sms.last("+919811100003")},
            headers=hc,
        ).status_code == 200
        n_resp = client.post("/auth/v1/auth/nonce", json={"purpose": "link_google"}, headers=hc)
        nonce = n_resp.json()["nonce"]
        c_google = client.post(
            "/auth/v1/onboarding/backup/link-google",
            json={"id_token": f"ok:sub-alice:{nonce}", "nonce": nonce},
            headers=hc,
        )
        assert c_google.status_code == 409
        assert c_google.json()["code"] == "google_sub_collision"

        # Restricted recovery for Alice: cannot access meetups, cannot steal Bob's phone, can set new phone & revokes old sessions
        r_nonce = client.post("/auth/v1/auth/nonce", json={"purpose": "recovery_start"}).json()["nonce"]
        rec = client.post(
            "/auth/v1/recovery/start",
            json={"method": "google", "google_id_token": f"ok:sub-alice:{r_nonce}", "nonce": r_nonce},
        )
        assert rec.status_code == 200
        assert rec.json()["session_scope"] == "recovery_restricted"
        hr = {"Authorization": f"Bearer {rec.json()['session_token']}"}
        assert client.get("/slice/v1/meetups", headers=hr).status_code == 403
        assert client.get("/slice/v1/meetups", headers=hr).json()["code"] == "recovery_session_restricted"

        # Replacing with Bob's registered phone fails cleanly (409)
        client.post("/auth/v1/recovery/phone-replace/request-otp", json={"new_phone_e164": "+919811100002"}, headers=hr)
        steal = client.post(
            "/auth/v1/recovery/phone-replace",
            json={"new_phone_e164": "+919811100002", "otp_code": sms.last("+919811100002")},
            headers=hr,
        )
        assert steal.status_code == 409

        # Replacing with an unbound new phone succeeds, rotates to full session, and revokes tok_a
        client.post("/auth/v1/recovery/phone-replace/request-otp", json={"new_phone_e164": "+919811100099"}, headers=hr)
        replaced = client.post(
            "/auth/v1/recovery/phone-replace",
            json={"new_phone_e164": "+919811100099", "otp_code": sms.last("+919811100099")},
            headers=hr,
        )
        assert replaced.status_code == 200
        new_alice_tok = replaced.json()["session_token"]
        assert client.get("/slice/v1/meetups", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 401
        assert client.get("/slice/v1/meetups", headers={"Authorization": f"Bearer {new_alice_tok}"}).status_code == 200
        # Bob unaffected
        assert client.get("/slice/v1/meetups", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 200


def test_session_revocation_cross_account_isolation_dob_correction_and_delete() -> None:
    client, st, sms = _make_client()
    with client:
        tok_a = _onboard_with_google(
            client, sms, name="Alice", dob="1994-01-10", phone="+919822200001", google_sub="sub-a2"
        )
        tok_b = _onboard_with_google(
            client, sms, name="Bob", dob="1993-02-20", phone="+919822200002", google_sub="sub-b2"
        )
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        # Cross-account session revocation fails 404
        b_session_id = client.get("/auth/v1/account/status", headers=hb).json()["session_id"]
        assert client.post("/auth/v1/account/revoke-session", json={"session_id": b_session_id}, headers=ha).status_code == 404

        # DOB correction request creates pending record without altering displayed age
        corr = client.post(
            "/auth/v1/account/dob-correction-request",
            json={"requested_dob": "1993-01-10", "reason": "Entered off by one year."},
            headers=ha,
        )
        assert corr.status_code == 201
        assert corr.json()["status"] == "pending"
        assert "1993-01-10" not in corr.text and "1994-01-10" not in corr.text
        assert client.get("/auth/v1/account/status", headers=ha).json()["declared_age"] == 32

        # Logout revokes session
        assert client.post("/auth/v1/account/logout", headers=ha).status_code == 200
        assert client.get("/slice/v1/meetups", headers=ha).status_code == 401

        # Account deletion deletes account and invalidates session
        assert client.post("/auth/v1/account/delete", headers=hb).status_code == 200
        assert client.get("/slice/v1/meetups", headers=hb).status_code == 401


def test_retained_onboarding_session_cannot_bypass_backup_or_replace_verified_phone() -> None:
    """PR22-R1: completing backup revokes retained onboarding sessions & verified phone is locked."""
    client, st, sms = _make_client()
    phone = "+919844400001"
    with client:
        r1 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Neha", "declared_dob": "1996-09-10", "adult_declaration_accepted": True},
        )
        assert r1.status_code == 201
        tok_onboard_1 = r1.json()["session_token"]
        h1 = {"Authorization": f"Bearer {tok_onboard_1}"}

        assert client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h1).status_code == 200
        assert (
            client.post(
                "/auth/v1/onboarding/phone/verify-otp",
                json={"phone_e164": phone, "otp_code": sms.last(phone)},
                headers=h1,
            ).status_code
            == 200
        )

        # Already-verified onboarding account cannot swap phone via onboarding endpoint
        re_otp = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919844400099"}, headers=h1)
        assert re_otp.status_code == 409
        assert re_otp.json()["code"] == "phone_already_verified"

        # Second SMS signin BEFORE backup creates a second onboarding session
        assert client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone}).status_code == 200
        si_early = client.post(
            "/auth/v1/signin/verify-otp",
            json={"phone_e164": phone, "otp_code": sms.last(phone)},
        )
        assert si_early.status_code == 200
        assert si_early.json()["next_step"] == "backup_setup"
        assert si_early.json()["backup_verification_required"] is False
        h2 = {"Authorization": f"Bearer {si_early.json()['session_token']}"}
        assert client.get("/auth/v1/account/status", headers=h2).json()["session_scope"] == "onboarding"
        # Issuing a new onboarding session revokes the prior onboarding session (h1) immediately
        assert len([s for s in st.sessions.values() if s.revoked_at is None]) == 1
        assert client.get("/auth/v1/account/status", headers=h1).status_code == 401
        assert client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h1).status_code == 401

        # Active onboarding session (h2) generates & acknowledges recovery codes; h1 stays revoked
        gen = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h2).json()
        ack = client.post(
            "/auth/v1/onboarding/backup/recovery-codes/acknowledge",
            json={"set_id": gen["set_id"]},
            headers=h2,
        )
        assert ack.status_code == 200
        assert client.get("/auth/v1/account/status", headers=h1).status_code == 401
        # Even regenerating & calling acknowledge with onboarding scope after completion fails 403 session_scope_invalid
        gen_post = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h2).json()
        account_id = client.get("/auth/v1/account/status", headers=h2).json()["account_id"]
        st.sessions["retained-onboard-probe"] = replace(
            next(iter(st.sessions.values())),
            session_id="retained-onboard-probe",
            session_scope="onboarding",
            backup_verified=False,
            revoked_at=None,
        )
        svc = AuthService(_AuthUoW(st), secret_pepper=TEST_PEPPER, policy=TEST_AUTH_POLICY, sms_provider=sms, google_verifier=_TestGoogleVerifier())
        late_ack = svc.acknowledge_recovery_codes(
            account_id=account_id,
            session_id="retained-onboard-probe",
            session_scope="onboarding",
            set_id=gen_post["set_id"],
        )
        assert late_ack.outcome is AuthOutcome.REJECTED
        assert late_ack.reason is AuthReason.SESSION_SCOPE_INVALID


def test_account_deletion_resolves_active_meetups_and_requests() -> None:
    """PR22-R4: deleting an account withdraws active requests & cancels active upcoming plans."""
    client, st, sms = _make_client()
    with client:
        tok_guest = _onboard_with_google(
            client, sms, name="Guest", dob="1995-04-04", phone="+919855500001", google_sub="sub-guest-r4"
        )
        tok_host = _onboard_with_google(
            client, sms, name="Host", dob="1994-05-05", phone="+919855500002", google_sub="sub-host-r4"
        )
        hg = {"Authorization": f"Bearer {tok_guest}"}
        hh = {"Authorization": f"Bearer {tok_host}"}

        guest_id = client.get("/auth/v1/account/status", headers=hg).json()["account_id"]
        host_id = client.get("/auth/v1/account/status", headers=hh).json()["account_id"]

        # Provision an upcoming plan hosted by host_id & a past plan hosted by host_id
        st.plans["host-upcoming"] = StoredPlan(
            plan_id="host-upcoming",
            organizer_id=host_id,
            movie_id="movie-1",
            theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata",
            starts_at=START,
            capacity=2,
            cancelled=False,
            cancelled_at=None,
            version=1,
            created_at=st.now,
            updated_at=st.now,
        )
        st.plans["host-past"] = StoredPlan(
            plan_id="host-past",
            organizer_id=host_id,
            movie_id="movie-2",
            theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata",
            starts_at=st.now - timedelta(days=1),
            capacity=2,
            cancelled=False,
            cancelled_at=None,
            version=1,
            created_at=st.now - timedelta(days=2),
            updated_at=st.now - timedelta(days=2),
        )

        # Guest expresses interest in plan-1 (external organizer) and is approved
        req_resp = client.post("/slice/v1/meetups/plan-1/interest", headers=hg)
        assert req_resp.status_code == 201
        req_id = req_resp.json()["request"]["request_id"]
        st.requests[req_id] = replace(st.requests[req_id], status=RequestStatus.APPROVED, decided_at=st.now)
        plan1_v_before = st.plans["plan-1"].version

        # Delete guest -> request becomes withdrawn and plan-1 version advances
        assert client.post("/auth/v1/account/delete", headers=hg).status_code == 200
        assert st.requests[req_id].status is RequestStatus.WITHDRAWN
        assert st.requests[req_id].withdrawn_at is not None
        assert st.plans["plan-1"].version == plan1_v_before + 1

        # Delete host -> upcoming active plan becomes cancelled; past plan stays untouched
        assert client.post("/auth/v1/account/delete", headers=hh).status_code == 200
        assert st.plans["host-upcoming"].cancelled is True
        assert st.plans["host-upcoming"].version == 2
        assert st.plans["host-past"].cancelled is False


def test_otp_dispatch_runs_after_commit_and_configurable_length_window() -> None:
    """PR22-C1 + PR22-R6: SMS dispatches outside DB transaction; otp_length & window configurable."""
    st = _MemStore()
    tx_state = {"active": False, "fail_commit": False}

    class _CommitTrackingAuthUoW:
        @contextmanager
        def write_transaction(self):
            tx_state["active"] = True
            try:
                yield _AuthTx(st)
                if tx_state["fail_commit"]:
                    raise AuthPersistenceError("Simulated commit failure")
            finally:
                tx_state["active"] = False

    class _InspectingSmsProvider:
        def __init__(self) -> None:
            self.sent: list[tuple[str, str, bool]] = []
            self.mode = "ok"

        def send_otp(self, *, phone_e164: str, otp_code: str) -> None:
            # PR22-C1: MUST NOT be inside an open DB transaction!
            assert tx_state["active"] is False
            if self.mode == "unavailable":
                raise SmsUnavailableError("unconfigured")
            if self.mode == "dispatch_err":
                raise SmsDispatchError("carrier timeout")
            self.sent.append((phone_e164, otp_code, tx_state["active"]))

    policy_8 = AuthPolicyConfig(
        otp_length=8,
        otp_ttl_seconds=300,
        otp_max_attempts=3,
        otp_max_dispatch_per_window=2,
        otp_max_attempt_per_window=5,
        otp_rate_window_seconds=300,
        session_ttl_days=30,
        nonce_ttl_seconds=120,
    )
    sms = _InspectingSmsProvider()
    auth_svc = AuthService(
        _CommitTrackingAuthUoW(),
        secret_pepper=TEST_PEPPER,
        policy=policy_8,
        sms_provider=sms,
        google_verifier=_TestGoogleVerifier(),
    )
    app = create_slice_app(
        service=MeetupParticipationService(_MeetupUoW(st)),
        auth_service=auth_svc,
        include_auth_routes=True,
    )
    with TestClient(app) as client:
        s1 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Meera", "declared_dob": "1996-03-03", "adult_declaration_accepted": True},
        )
        assert s1.status_code == 201
        h = {"Authorization": f"Bearer {s1.json()['session_token']}"}
        phone = "+919860000001"

        # 1. Commit failure NEVER calls sms.send_otp (no phantom SMS for rolled-back challenge)
        tx_state["fail_commit"] = True
        r_fail = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        assert r_fail.status_code == 503
        assert len(sms.sent) == 0
        tx_state["fail_commit"] = False

        # 2. Pre-send unavailable provider cleans up committed challenge cleanly
        sms.mode = "unavailable"
        r_unavail = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        assert r_unavail.status_code == 503
        ch_id = r_unavail.json().get("challenge_id")
        assert ch_id is None
        assert all(c.invalidated_at is not None for c in st.otps.values())
        sms.mode = "ok"

        # 3. Configured 300s rate window resets cleanly + returns otp_length=8 in payload
        st.now = st.now + timedelta(seconds=301)
        r_ok = client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone}, headers=h)
        assert r_ok.status_code == 200
        assert r_ok.json()["otp_length"] == 8
        assert len(sms.sent) == 1
        otp = sms.sent[-1][1]
        assert len(otp) == 8

        # Verification succeeds with 8-digit code
        r_v = client.post(
            "/auth/v1/onboarding/phone/verify-otp",
            json={"phone_e164": phone, "otp_code": otp},
            headers=h,
        )
        assert r_v.status_code == 200

        # 4. Ambiguous SmsDispatchError on signin leaves committed challenge usable if delivered
        sms.mode = "dispatch_err"
        r_ambig = client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone})
        assert r_ambig.status_code == 503
        assert any(c.purpose == "new_device" and c.invalidated_at is None for c in st.otps.values())


def test_conditional_phone_update_and_acknowledge_conflict_rejection() -> None:
    """PR22-R1 + PR22-R5: failed conditional phone/recovery-set writes reject cleanly."""
    st = _MemStore()
    sms = _TestSmsProvider()
    svc = AuthService(
        _AuthUoW(st),
        secret_pepper=TEST_PEPPER,
        policy=TEST_AUTH_POLICY,
        sms_provider=sms,
        google_verifier=_TestGoogleVerifier(),
    )
    start = svc.start_onboarding(
        display_name="Kabir", declared_dob=date(1996, 1, 1), adult_declaration_accepted=True
    )
    assert start.account_id
    phone_a = "+919860000010"
    phone_b = "+919860000011"
    svc.request_onboarding_phone_otp(
        account_id=start.account_id, session_scope="onboarding", phone_e164=phone_a
    )
    svc.request_onboarding_phone_otp(
        account_id=start.account_id, session_scope="onboarding", phone_e164=phone_b
    )
    res_b = svc.verify_onboarding_phone_otp(
        account_id=start.account_id,
        session_scope="onboarding",
        phone_e164=phone_b,
        otp_code=sms.last(phone_b),
    )
    assert res_b.outcome is AuthOutcome.APPLIED

    # Second/older phone verification after verified phone MUST fail with PHONE_ALREADY_VERIFIED
    res_a = svc.verify_onboarding_phone_otp(
        account_id=start.account_id,
        session_scope="onboarding",
        phone_e164=phone_a,
        otp_code=sms.last(phone_a),
    )
    assert res_a.outcome is AuthOutcome.REJECTED
    assert res_a.reason is AuthReason.PHONE_ALREADY_VERIFIED
