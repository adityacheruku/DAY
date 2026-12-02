"""Development-only local FastAPI server for connected B01 + Auth onboarding.

Provides:
- Real AuthService wired with DeterministicTestSmsProvider and DevGoogleTokenVerifier
  strictly in dev-only wiring (never in production day_backend defaults).
- Pre-provisioned dev fixture actors / tokens for quick organizer approval or standalone
  meetup testing, alongside full live `/auth/v1/*` onboarding, sign-in, and recovery.
- Supports disposable PostgreSQL (--dsn / --env-dsn) or explicit --in-memory mode.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import uuid

from fastapi import APIRouter
import uvicorn

from day_backend.application.auth_ports import (
    AccountRecord,
    AuthDuplicateError,
    AuthNonceRecord,
    AuthNotFoundError,
    BackupMethodRecord,
    DobCorrectionRequestRecord,
    GoogleIdentity,
    GoogleVerificationError,
    OtpChallengeRecord,
    RecoveryCodeSetRecord,
    SessionRecord,
)
from day_backend.application.auth_services import AuthOutcome, AuthPolicyConfig, AuthService
from day_backend.application.models import StoredPlan, StoredRequest
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.request_transitions import RequestStatus
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import (
    AuthenticatedActor,
    AuthenticationRequiredError,
    SessionAccessBoundary,
    VerificationState,
    parse_bearer_token,
)


class DeterministicTestSmsProvider:
    """Dev-only SMS provider capturing dispatched OTPs in memory for local/emulator test harness."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sent_otps: dict[str, list[str]] = {}

    def send_otp(self, *, phone_e164: str, otp_code: str) -> None:
        with self._lock:
            self.sent_otps.setdefault(phone_e164, []).append(otp_code)

    def latest_otp(self, phone_e164: str) -> str | None:
        with self._lock:
            codes = self.sent_otps.get(phone_e164)
            return codes[-1] if codes else None


class DevGoogleTokenVerifier:
    """Dev-only Google ID token verifier accepting explicit `dev-google:<sub>:<nonce>` tokens."""

    def verify(self, id_token: str, *, expected_nonce: str) -> GoogleIdentity:
        parts = id_token.split(":", 2)
        if len(parts) != 3 or parts[0] != "dev-google" or not parts[1]:
            raise GoogleVerificationError("Invalid dev Google token format.")
        sub, token_nonce = parts[1], parts[2]
        if token_nonce != expected_nonce:
            raise GoogleVerificationError("Google token nonce mismatch.")
        return GoogleIdentity(sub=sub, nonce=token_nonce)


class CompositeDevBoundary:
    """Checks static dev tokens first, then falls back to real persistent AuthService sessions."""

    def __init__(
        self,
        static_actors_by_token: dict[str, AuthenticatedActor],
        auth_service: AuthService,
    ) -> None:
        self._secret = secrets.token_bytes(32)
        self._macs: dict[str, AuthenticatedActor] = {}
        self.tokens_by_actor_id: dict[str, str] = {}
        for token, actor in static_actors_by_token.items():
            digest = hmac.new(self._secret, token.encode("utf-8"), hashlib.sha256).hexdigest()
            self._macs[digest] = actor
            self.tokens_by_actor_id[actor.actor_id] = token
        self._session_boundary = SessionAccessBoundary(auth_service)

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        token = parse_bearer_token(authorization_header)
        digest = hmac.new(self._secret, token.encode("utf-8"), hashlib.sha256).hexdigest()
        for stored_digest, actor in self._macs.items():
            if hmac.compare_digest(digest, stored_digest):
                return actor
        return self._session_boundary.authenticate(authorization_header)


class _DevMemoryState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.plans: dict[str, StoredPlan] = {}
        self.requests: dict[str, StoredRequest] = {}
        self.fail_next_withdraw_commit_uncertain = False
        self.fail_next_persist_commit = True

        # Auth memory tables
        self.accounts: dict[str, AccountRecord] = {}
        self.backups: dict[str, BackupMethodRecord] = {}
        self.google_links: dict[str, tuple[str, str]] = {}  # google_sub -> (account_id, nonce)
        self.nonces: dict[str, AuthNonceRecord] = {}
        self.otp_challenges: dict[str, OtpChallengeRecord] = {}
        self.otp_order: list[str] = []
        self.recovery_sets: dict[str, RecoveryCodeSetRecord] = {}
        self.recovery_codes: dict[str, list[tuple[str, str, datetime | None]]] = {}
        self.sessions: dict[str, SessionRecord] = {}
        self.rate_limits: dict[tuple[str, datetime], tuple[int, int]] = {}
        self.dob_corrections: list[DobCorrectionRequestRecord] = []

    def reset_fixtures(self) -> None:
        now = datetime.now(timezone.utc)
        with self.lock:
            self.plans.clear()
            self.requests.clear()
            self.fail_next_withdraw_commit_uncertain = False
            self.fail_next_persist_commit = True
            self.plans["the-glass-comet"] = StoredPlan(
                plan_id="the-glass-comet",
                organizer_id="org-mira-1",
                movie_id="movie-glass-comet",
                theatre_id="theatre-lantern-hall",
                theatre_timezone="Asia/Kolkata",
                starts_at=now + timedelta(days=5),
                capacity=8,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
            self.plans["silent-atlas"] = StoredPlan(
                plan_id="silent-atlas",
                organizer_id="org-arjun-1",
                movie_id="movie-silent-atlas",
                theatre_id="theatre-meridian",
                theatre_timezone="Asia/Kolkata",
                starts_at=now + timedelta(days=7),
                capacity=6,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
            self.plans["paper-harbour"] = StoredPlan(
                plan_id="paper-harbour",
                organizer_id="org-kavya-1",
                movie_id="movie-paper-harbour",
                theatre_id="theatre-old-cinema",
                theatre_timezone="Asia/Kolkata",
                starts_at=now + timedelta(days=9),
                capacity=1,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )


class _DevMemoryWriteTx:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state
        self._plans = dict(state.plans)
        self._requests = dict(state.requests)
        self._wrote = False

    def lock_active_account(self, account_id: str) -> bool:
        return account_id in self._state.accounts

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        return self._plans.get(plan_id)

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        req = self._requests.get(request_id)
        if req is None or req.plan_id != plan_id:
            return None
        return req

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(
            1
            for req in self._requests.values()
            if req.plan_id == plan_id and req.status is RequestStatus.APPROVED
        )

    def read_clock(self) -> datetime:
        return datetime.now(timezone.utc)

    def insert_request(self, *, request_id: str, plan_id: str, requester_id: str, status: RequestStatus, created_at: datetime) -> StoredRequest:
        self._wrote = True
        row = StoredRequest(request_id, plan_id, requester_id, status, None, None, created_at, created_at)
        self._requests[request_id] = row
        return row

    def update_request_status(self, *, request_id: str, status: RequestStatus, decided_at: datetime | None, withdrawn_at: datetime | None, updated_at: datetime) -> StoredRequest:
        self._wrote = True
        row = replace(self._requests[request_id], status=status, decided_at=decided_at, withdrawn_at=withdrawn_at, updated_at=updated_at)
        self._requests[request_id] = row
        return row

    def advance_plan(self, *, plan_id: str, updated_at: datetime, new_capacity: int | None = None, cancelled_at: datetime | None = None) -> StoredPlan:
        self._wrote = True
        plan = self._plans[plan_id]
        updated = replace(
            plan,
            capacity=new_capacity if new_capacity is not None else plan.capacity,
            cancelled=True if cancelled_at is not None else plan.cancelled,
            cancelled_at=cancelled_at if cancelled_at is not None else plan.cancelled_at,
            version=plan.version + 1,
            updated_at=updated_at,
        )
        self._plans[plan_id] = updated
        return updated

    def commit(self) -> None:
        from day_backend.application.ports import CommitUncertainError

        if self._wrote and self._state.fail_next_withdraw_commit_uncertain:
            persist = self._state.fail_next_persist_commit
            self._state.fail_next_withdraw_commit_uncertain = False
            self._state.fail_next_persist_commit = True
            if persist:
                self._state.plans = self._plans
                self._state.requests = self._requests
            raise CommitUncertainError("Simulated lost commit acknowledgment")
        self._state.plans = self._plans
        self._state.requests = self._requests


class _DevMemoryReadTx:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        return self._state.plans.get(plan_id)

    def list_plans(self) -> tuple[StoredPlan, ...]:
        return tuple(sorted(self._state.plans.values(), key=lambda p: (p.starts_at, p.plan_id)))

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._state.requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def list_requests_for_requester(self, requester_id: str) -> tuple[StoredRequest, ...]:
        rows = [r for r in self._state.requests.values() if r.requester_id == requester_id]
        rows.sort(key=lambda r: (r.created_at, r.request_id), reverse=True)
        return tuple(rows)

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]:
        rows = [r for r in self._state.requests.values() if r.plan_id == plan_id]
        rows.sort(key=lambda r: (r.created_at, r.request_id))
        return tuple(rows)

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(1 for req in self._state.requests.values() if req.plan_id == plan_id and req.status is RequestStatus.APPROVED)

    def list_approved_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for req in self._state.requests.values():
            if req.status is RequestStatus.APPROVED:
                counts[req.plan_id] = counts.get(req.plan_id, 0) + 1
        return counts

    def read_clock(self) -> datetime:
        return datetime.now(timezone.utc)


class _DevMemoryUoW:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state

    @contextmanager
    def write_transaction(self):
        with self._state.lock:
            tx = _DevMemoryWriteTx(self._state)
            yield tx
            tx.commit()

    @contextmanager
    def read_transaction(self):
        with self._state.lock:
            yield _DevMemoryReadTx(self._state)


class _DevMemoryAuthTx:
    def __init__(self, st: _DevMemoryState) -> None:
        self._st = st

    def read_clock(self) -> datetime:
        return datetime.now(timezone.utc)

    def find_account_by_phone_hash(self, phone_hash: str) -> AccountRecord | None:
        for acc in self._st.accounts.values():
            if acc.phone_hash == phone_hash:
                return acc
        return None

    def find_account_by_id(self, account_id: str) -> AccountRecord | None:
        return self._st.accounts.get(account_id)

    def find_account_by_id_for_update(self, account_id: str) -> AccountRecord | None:
        return self._st.accounts.get(account_id)

    def insert_account(self, *, account_id: str, display_name: str, declared_dob: date, declaration_accepted_at: datetime) -> AccountRecord:
        rec = AccountRecord(account_id, None, None, display_name, declared_dob, declaration_accepted_at, False, declaration_accepted_at, declaration_accepted_at)
        self._st.accounts[account_id] = rec
        return rec

    def set_account_verified_phone(self, *, account_id: str, phone_hash: str, verified_at: datetime) -> AccountRecord:
        existing = self.find_account_by_phone_hash(phone_hash)
        if existing is not None and existing.account_id != account_id:
            raise AuthDuplicateError("phone_hash")
        acc = self._st.accounts[account_id]
        updated = replace(acc, phone_hash=phone_hash, phone_verified_at=verified_at, updated_at=verified_at)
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
        acc = self._st.accounts[account_id]
        updated = replace(acc, onboarding_complete=True, updated_at=updated_at)
        self._st.accounts[account_id] = updated
        return updated

    def delete_account_and_resolve_meetups(self, account_id: str) -> bool:
        if account_id not in self._st.accounts:
            return False
        deleted_at = self.read_clock()
        for pid, plan in list(self._st.plans.items()):
            if plan.organizer_id == account_id and not plan.cancelled and plan.starts_at > deleted_at:
                self._st.plans[pid] = replace(
                    plan,
                    cancelled=True,
                    cancelled_at=deleted_at,
                    version=plan.version + 1,
                    updated_at=deleted_at,
                )
        for rid, req in list(self._st.requests.items()):
            if req.requester_id == account_id and req.status in (
                RequestStatus.PENDING,
                RequestStatus.APPROVED,
            ):
                plan = self._st.plans.get(req.plan_id)
                if plan is not None and not plan.cancelled and plan.starts_at > deleted_at:
                    self._st.requests[rid] = replace(
                        req,
                        status=RequestStatus.WITHDRAWN,
                        withdrawn_at=deleted_at,
                        updated_at=deleted_at,
                    )
                    self._st.plans[req.plan_id] = replace(
                        plan,
                        version=plan.version + 1,
                        updated_at=deleted_at,
                    )
        del self._st.accounts[account_id]
        self._st.backups.pop(account_id, None)
        for sub in [k for k, v in self._st.google_links.items() if v[0] == account_id]:
            del self._st.google_links[sub]
        for sid in [k for k, v in self._st.sessions.items() if v.account_id == account_id]:
            del self._st.sessions[sid]
        return True

    def get_backup_method(self, account_id: str) -> BackupMethodRecord | None:
        return self._st.backups.get(account_id)

    def upsert_backup_method(self, *, account_id: str, method: str, established_at: datetime) -> BackupMethodRecord:
        rec = BackupMethodRecord(account_id, method, established_at)
        self._st.backups[account_id] = rec
        return rec

    def find_account_by_google_sub(self, google_sub: str) -> AccountRecord | None:
        entry = self._st.google_links.get(google_sub)
        return self._st.accounts.get(entry[0]) if entry else None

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

    def invalidate_otp_challenges(self, *, phone_hash: str, purpose: str, invalidated_at: datetime) -> None:
        for cid, ch in list(self._st.otp_challenges.items()):
            if ch.phone_hash == phone_hash and ch.purpose == purpose and ch.used_at is None and ch.invalidated_at is None:
                self._st.otp_challenges[cid] = replace(ch, invalidated_at=invalidated_at)

    def invalidate_otp_challenge_by_id(self, challenge_id: str, invalidated_at: datetime) -> None:
        ch = self._st.otp_challenges.get(challenge_id)
        if ch is not None and ch.used_at is None and ch.invalidated_at is None:
            self._st.otp_challenges[challenge_id] = replace(ch, invalidated_at=invalidated_at)

    def insert_otp_challenge(self, *, challenge_id: str, account_id: str | None, phone_hash: str, purpose: str, otp_hash: str, expires_at: datetime, nonce: str) -> OtpChallengeRecord:
        rec = OtpChallengeRecord(challenge_id, account_id, phone_hash, purpose, otp_hash, expires_at, None, None, 0, nonce)
        self._st.otp_challenges[challenge_id] = rec
        self._st.otp_order.append(challenge_id)
        return rec

    def find_latest_otp_challenge(self, *, phone_hash: str, purpose: str) -> OtpChallengeRecord | None:
        for cid in reversed(self._st.otp_order):
            ch = self._st.otp_challenges[cid]
            if ch.phone_hash == phone_hash and ch.purpose == purpose and ch.used_at is None and ch.invalidated_at is None:
                return ch
        return None

    def mark_otp_used(self, challenge_id: str, used_at: datetime) -> bool:
        ch = self._st.otp_challenges.get(challenge_id)
        if ch is None or ch.used_at is not None or ch.invalidated_at is not None:
            return False
        self._st.otp_challenges[challenge_id] = replace(ch, used_at=used_at)
        return True

    def increment_otp_attempts(self, challenge_id: str) -> int:
        ch = self._st.otp_challenges[challenge_id]
        updated = replace(ch, attempt_count=ch.attempt_count + 1)
        self._st.otp_challenges[challenge_id] = updated
        return updated.attempt_count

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
        now = self.read_clock()
        rec = SessionRecord(session_id, account_id, session_secret_hash, session_scope, backup_verified, now, expires_at, None)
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
        s = self._st.sessions[session_id]
        self._st.sessions[session_id] = replace(s, session_scope=session_scope, backup_verified=backup_verified)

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

    def insert_dob_correction_request(self, *, request_id: str, account_id: str, requested_dob: date, reason: str, created_at: datetime) -> DobCorrectionRequestRecord:
        rec = DobCorrectionRequestRecord(request_id, account_id, requested_dob, reason, "pending", created_at)
        self._st.dob_corrections.append(rec)
        return rec


class _DevMemoryAuthUoW:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state

    @contextmanager
    def write_transaction(self):
        with self._state.lock:
            yield _DevMemoryAuthTx(self._state)


def build_dev_actors() -> dict[str, AuthenticatedActor]:
    return {
        f"dev-guest-{secrets.token_hex(12)}": AuthenticatedActor(
            actor_id="guest-demo-1",
            display_name="Aarav Mehta",
            declared_age=28,
            mobile_verified=True,
            adult_declaration_accepted=True,
            verification_state=VerificationState.ELIGIBLE,
        ),
        f"dev-org-{secrets.token_hex(12)}": AuthenticatedActor(
            actor_id="org-mira-1",
            display_name="Mira Sol",
            declared_age=31,
            mobile_verified=True,
            adult_declaration_accepted=True,
            verification_state=VerificationState.ELIGIBLE,
        ),
        f"dev-org2-{secrets.token_hex(12)}": AuthenticatedActor(
            actor_id="org-arjun-1",
            display_name="Arjun Sen",
            declared_age=29,
            mobile_verified=True,
            adult_declaration_accepted=True,
            verification_state=VerificationState.ELIGIBLE,
        ),
    }


DEV_AUTH_POLICY = AuthPolicyConfig(
    otp_length=6,
    otp_ttl_seconds=600,
    otp_max_attempts=3,
    otp_max_dispatch_per_window=3,
    otp_max_attempt_per_window=10,
    otp_rate_window_seconds=3600,
    session_ttl_days=90,
    nonce_ttl_seconds=300,
)


def _build_dev_app(*, dsn: str | None, in_memory: bool, session_file: Path | None):
    actors = build_dev_actors()
    dev_router = APIRouter(prefix="/dev-only", tags=["dev-only-fixture"])
    sms_provider = DeterministicTestSmsProvider()
    google_verifier = DevGoogleTokenVerifier()
    dev_pepper = os.environ.get(
        "DAY_DEV_AUTH_PEPPER", "dev-only-local-test-pepper-not-for-prod"
    ).encode("utf-8")

    if in_memory:
        mem_state = _DevMemoryState()
        mem_state.reset_fixtures()
        service = MeetupParticipationService(_DevMemoryUoW(mem_state))
        auth_service = AuthService(
            _DevMemoryAuthUoW(mem_state),
            secret_pepper=dev_pepper,
            policy=DEV_AUTH_POLICY,
            sms_provider=sms_provider,
            google_verifier=google_verifier,
        )

        @dev_router.post("/fixtures/reset")
        def reset_dev_fixtures() -> dict[str, str]:
            mem_state.reset_fixtures()
            return {"mode": "DEV_ONLY_IN_MEMORY", "status": "reset"}

        @dev_router.post("/fixtures/fail-next-commit-uncertain")
        def fail_next_commit_uncertain(persist: bool = True) -> dict[str, str]:
            with mem_state.lock:
                mem_state.fail_next_withdraw_commit_uncertain = True
                mem_state.fail_next_persist_commit = persist
            return {"status": "armed", "persist": str(persist).lower()}
    else:
        assert dsn is not None
        import psycopg
        from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
        from day_backend.adapters.postgres.migrations import apply_migrations
        from day_backend.adapters.postgres.repository import (
            PostgresMeetupUnitOfWork,
            provision_fixture_plan,
        )

        def connect() -> psycopg.Connection:
            return psycopg.connect(dsn, connect_timeout=3, options="-c statement_timeout=3000")

        with connect() as mig_conn:
            apply_migrations(mig_conn)
            with mig_conn.transaction():
                now = mig_conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
                existing = mig_conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
            if existing == 0:
                for pid, org, mov, th, cap, days in (
                    ("the-glass-comet", "org-mira-1", "movie-glass-comet", "theatre-lantern-hall", 8, 5),
                    ("silent-atlas", "org-arjun-1", "movie-silent-atlas", "theatre-meridian", 6, 7),
                    ("paper-harbour", "org-kavya-1", "movie-paper-harbour", "theatre-old-cinema", 1, 9),
                ):
                    provision_fixture_plan(
                        mig_conn,
                        plan_id=pid,
                        organizer_id=org,
                        movie_id=mov,
                        theatre_id=th,
                        theatre_timezone="Asia/Kolkata",
                        starts_at=now + timedelta(days=days),
                        capacity=cap,
                    )
        service = MeetupParticipationService(PostgresMeetupUnitOfWork(connect))
        auth_service = AuthService(
            PgAuthUnitOfWork(connect),
            secret_pepper=dev_pepper,
            policy=DEV_AUTH_POLICY,
            sms_provider=sms_provider,
            google_verifier=google_verifier,
        )

    @dev_router.get("/auth/latest-otp")
    def read_dev_latest_otp(phone_e164: str) -> dict[str, str | None]:
        return {"otp_code": sms_provider.latest_otp(phone_e164)}

    auth = CompositeDevBoundary(actors, auth_service)

    if session_file is not None:
        session_file.parent.mkdir(parents=True, exist_ok=True)
        session_file.write_text(
            json.dumps(
                {
                    "mode": "DEV_ONLY_IN_MEMORY" if in_memory else "POSTGRES",
                    "tokens": auth.tokens_by_actor_id,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    return create_slice_app(
        service=service,
        access_boundary=auth,
        auth_service=auth_service,
        include_auth_routes=True,
        dev_fixture_router=dev_router,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run local dev-only B01 + Auth connected-slice server.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dsn", help="Disposable PostgreSQL DSN.")
    mode.add_argument("--env-dsn", help="Env var holding disposable PostgreSQL DSN.")
    mode.add_argument(
        "--in-memory",
        action="store_true",
        help="Explicit DEV_ONLY_IN_MEMORY mode for UI/HTTP dev when PostgreSQL is unavailable.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--session-file", type=Path, default=None)
    args = parser.parse_args(argv)

    dsn = args.dsn
    if args.env_dsn:
        dsn = os.environ.get(args.env_dsn, "").strip()
        if not dsn:
            raise SystemExit(f"Env var {args.env_dsn!r} is empty or unset.")

    app = _build_dev_app(dsn=dsn, in_memory=args.in_memory, session_file=args.session_file)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
