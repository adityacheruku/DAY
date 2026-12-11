"""PostgreSQL persistence adapter for auth/account operations."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any, Protocol

from day_backend.application.auth_ports import (
    AccountRecord,
    AuthContentionError,
    AuthDuplicateError,
    AuthNonceRecord,
    AuthNotFoundError,
    AuthPersistenceError,
    AuthUnitOfWork,
    BackupMethodRecord,
    DobCorrectionRequestRecord,
    DobReviewAuditEventRecord,
    OtpChallengeRecord,
    OtpDispatchRecord,
    RecoveryCodeSetRecord,
    ReviewerAccountRecord,
    ReviewerSessionRecord,
    SessionRecord,
)

_SQLSTATE_UNIQUE_VIOLATION = "23505"
_SQLSTATE_LOCK_NOT_AVAILABLE = "55P03"
_SQLSTATE_QUERY_CANCELED = "57014"
_SQLSTATE_DEADLOCK_DETECTED = "40P01"
_SQLSTATE_SERIALIZATION_FAILURE = "40001"

_ACCOUNT_COLS = (
    "account_id, phone_hash, phone_verified_at, display_name, declared_dob, "
    "declaration_accepted_at, onboarding_complete, created_at, updated_at, "
    "age_restricted, age_restricted_at"
)
_OTP_CHALLENGE_COLS = (
    "challenge_id, account_id, phone_hash, purpose, otp_hash, expires_at, "
    "invalidated_at, used_at, attempt_count, nonce, key_version, channel, resend_count, last_sent_at"
)
_DOB_REQ_COLS = (
    "request_id, account_id, requested_dob, reason, status, created_at, "
    "reviewed_by, reviewed_at, outcome_reason, reviewer_note, previous_dob"
)


class PgCursor(Protocol):
    def fetchone(self) -> tuple[Any, ...] | None: ...
    def fetchall(self) -> list[tuple[Any, ...]]: ...


class PgConnection(Protocol):
    def transaction(self) -> Any: ...
    def execute(self, query: str, params: Any = None) -> PgCursor: ...
    def close(self) -> None: ...


def _to_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise AuthPersistenceError("Expected timezone-aware database timestamp")
    return value.astimezone(timezone.utc)


def _map_pg_error(exc: Exception) -> AuthPersistenceError:
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate == _SQLSTATE_UNIQUE_VIOLATION:
        constraint = ""
        try:
            constraint = exc.diag.constraint_name or ""  # type: ignore[attr-defined]
        except Exception:
            pass
        return AuthDuplicateError(constraint, "Unique constraint violation")
    if sqlstate in (
        _SQLSTATE_LOCK_NOT_AVAILABLE,
        _SQLSTATE_QUERY_CANCELED,
        _SQLSTATE_DEADLOCK_DETECTED,
        _SQLSTATE_SERIALIZATION_FAILURE,
    ):
        return AuthContentionError("Database contention")
    return AuthPersistenceError("Storage error")


def _row_to_account(row: tuple[Any, ...]) -> AccountRecord:
    (
        account_id,
        phone_hash,
        phone_verified_at,
        display_name,
        declared_dob,
        declaration_accepted_at,
        onboarding_complete,
        created_at,
        updated_at,
        age_restricted,
        age_restricted_at,
    ) = row
    return AccountRecord(
        account_id=str(account_id),
        phone_hash=str(phone_hash) if phone_hash is not None else None,
        phone_verified_at=_to_utc(phone_verified_at) if phone_verified_at is not None else None,
        display_name=str(display_name) if display_name is not None else None,
        declared_dob=declared_dob,
        declaration_accepted_at=(
            _to_utc(declaration_accepted_at) if declaration_accepted_at is not None else None
        ),
        onboarding_complete=bool(onboarding_complete),
        created_at=_to_utc(created_at),
        updated_at=_to_utc(updated_at),
        age_restricted=bool(age_restricted),
        age_restricted_at=_to_utc(age_restricted_at) if age_restricted_at is not None else None,
    )


def _row_to_session(row: tuple[Any, ...]) -> SessionRecord:
    (
        session_id,
        account_id,
        session_secret_hash,
        session_scope,
        backup_verified,
        created_at,
        expires_at,
        revoked_at,
    ) = row
    return SessionRecord(
        session_id=str(session_id),
        account_id=str(account_id),
        session_secret_hash=str(session_secret_hash),
        session_scope=str(session_scope),
        backup_verified=bool(backup_verified),
        created_at=_to_utc(created_at),
        expires_at=_to_utc(expires_at),
        revoked_at=_to_utc(revoked_at) if revoked_at is not None else None,
    )


def _row_to_otp_challenge(row: tuple[Any, ...]) -> OtpChallengeRecord:
    (
        challenge_id,
        account_id,
        phone_hash,
        purpose,
        otp_hash,
        expires_at,
        invalidated_at,
        used_at,
        attempt_count,
        nonce,
        key_version,
        channel,
        resend_count,
        last_sent_at,
    ) = row
    return OtpChallengeRecord(
        challenge_id=str(challenge_id),
        account_id=str(account_id) if account_id is not None else None,
        phone_hash=str(phone_hash),
        purpose=str(purpose),
        otp_hash=str(otp_hash),
        expires_at=_to_utc(expires_at),
        invalidated_at=_to_utc(invalidated_at) if invalidated_at is not None else None,
        used_at=_to_utc(used_at) if used_at is not None else None,
        attempt_count=int(attempt_count),
        nonce=str(nonce),
        key_version=int(key_version),
        channel=str(channel),
        resend_count=int(resend_count),
        last_sent_at=_to_utc(last_sent_at) if last_sent_at is not None else None,
    )


def _row_to_otp_dispatch(row: tuple[Any, ...]) -> OtpDispatchRecord:
    dispatch_id, challenge_id, channel, send_seq, status, provider_ref, error_code, created_at, updated_at = row
    return OtpDispatchRecord(
        dispatch_id=str(dispatch_id),
        challenge_id=str(challenge_id),
        channel=str(channel),
        send_seq=int(send_seq),
        status=str(status),
        provider_ref=str(provider_ref) if provider_ref is not None else None,
        error_code=str(error_code) if error_code is not None else None,
        created_at=_to_utc(created_at),
        updated_at=_to_utc(updated_at),
    )


def _row_to_dob_correction(row: tuple[Any, ...]) -> DobCorrectionRequestRecord:
    (
        request_id,
        account_id,
        requested_dob,
        reason,
        status,
        created_at,
        reviewed_by,
        reviewed_at,
        outcome_reason,
        reviewer_note,
        previous_dob,
    ) = row
    return DobCorrectionRequestRecord(
        request_id=str(request_id),
        account_id=str(account_id),
        requested_dob=requested_dob,
        reason=str(reason),
        status=str(status),
        created_at=_to_utc(created_at),
        reviewed_by=str(reviewed_by) if reviewed_by is not None else None,
        reviewed_at=_to_utc(reviewed_at) if reviewed_at is not None else None,
        outcome_reason=str(outcome_reason) if outcome_reason is not None else None,
        reviewer_note=str(reviewer_note) if reviewer_note is not None else None,
        previous_dob=previous_dob,
    )


def _row_to_nonce(row: tuple[Any, ...]) -> AuthNonceRecord:
    nonce, account_id, purpose, expires_at, used_at = row
    return AuthNonceRecord(
        nonce=str(nonce),
        account_id=str(account_id) if account_id is not None else None,
        purpose=str(purpose),
        expires_at=_to_utc(expires_at),
        used_at=_to_utc(used_at) if used_at is not None else None,
    )


def _row_to_backup(row: tuple[Any, ...]) -> BackupMethodRecord:
    account_id, method, established_at = row
    return BackupMethodRecord(
        account_id=str(account_id),
        method=str(method),
        established_at=_to_utc(established_at),
    )


def _row_to_recovery_set(row: tuple[Any, ...]) -> RecoveryCodeSetRecord:
    set_id, account_id, acknowledged, superseded_at = row
    return RecoveryCodeSetRecord(
        set_id=str(set_id),
        account_id=str(account_id),
        acknowledged=bool(acknowledged),
        superseded_at=_to_utc(superseded_at) if superseded_at is not None else None,
    )


class PgAuthTransaction:
    """Wraps a live psycopg connection in an isolated PostgreSQL transaction."""

    def __init__(self, conn: PgConnection) -> None:
        self._conn = conn

    def read_clock(self) -> datetime:
        row = self._conn.execute("SELECT clock_timestamp()").fetchone()
        assert row is not None
        return _to_utc(row[0])

    def find_account_by_phone_hash(self, phone_hash: str) -> AccountRecord | None:
        row = self._conn.execute(
            f"SELECT {_ACCOUNT_COLS} FROM accounts WHERE phone_hash = %s",
            (phone_hash,),
        ).fetchone()
        return _row_to_account(row) if row else None

    def find_account_by_id(self, account_id: str) -> AccountRecord | None:
        row = self._conn.execute(
            f"SELECT {_ACCOUNT_COLS} FROM accounts WHERE account_id = %s::uuid",
            (account_id,),
        ).fetchone()
        return _row_to_account(row) if row else None

    def find_account_by_id_for_update(self, account_id: str) -> AccountRecord | None:
        row = self._conn.execute(
            f"SELECT {_ACCOUNT_COLS} FROM accounts WHERE account_id = %s::uuid FOR UPDATE",
            (account_id,),
        ).fetchone()
        return _row_to_account(row) if row else None

    def insert_account(
        self,
        *,
        account_id: str,
        display_name: str,
        declared_dob: date,
        declaration_accepted_at: datetime,
    ) -> AccountRecord:
        row = self._conn.execute(
            "INSERT INTO accounts "
            "(account_id, phone_hash, phone_verified_at, display_name, declared_dob, "
            "declaration_accepted_at, onboarding_complete, created_at, updated_at) "
            "VALUES (%s::uuid, NULL, NULL, %s, %s, %s, false, %s, %s) "
            f"RETURNING {_ACCOUNT_COLS}",
            (
                account_id,
                display_name,
                declared_dob,
                declaration_accepted_at,
                declaration_accepted_at,
                declaration_accepted_at,
            ),
        ).fetchone()
        assert row is not None
        return _row_to_account(row)

    def insert_account_without_profile(
        self, *, account_id: str, created_at: datetime
    ) -> AccountRecord:
        row = self._conn.execute(
            "INSERT INTO accounts "
            "(account_id, phone_hash, phone_verified_at, display_name, declared_dob, "
            "declaration_accepted_at, onboarding_complete, created_at, updated_at) "
            "VALUES (%s::uuid, NULL, NULL, NULL, NULL, NULL, false, %s, %s) "
            f"RETURNING {_ACCOUNT_COLS}",
            (account_id, created_at, created_at),
        ).fetchone()
        if row is None:
            raise AuthPersistenceError("Account insert returned no row")
        return _row_to_account(row)

    def set_account_profile_if_missing(
        self,
        *,
        account_id: str,
        display_name: str,
        declared_dob: date,
        declaration_accepted_at: datetime,
    ) -> AccountRecord | None:
        row = self._conn.execute(
            "UPDATE accounts SET display_name = %s, declared_dob = %s, "
            "declaration_accepted_at = %s, updated_at = %s "
            "WHERE account_id = %s::uuid AND display_name IS NULL "
            f"RETURNING {_ACCOUNT_COLS}",
            (display_name, declared_dob, declaration_accepted_at, declaration_accepted_at, account_id),
        ).fetchone()
        return _row_to_account(row) if row is not None else None

    def set_account_verified_phone(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord:
        row = self._conn.execute(
            "UPDATE accounts SET phone_hash = %s, phone_verified_at = %s, updated_at = %s "
            f"WHERE account_id = %s::uuid RETURNING {_ACCOUNT_COLS}",
            (phone_hash, verified_at, verified_at, account_id),
        ).fetchone()
        if row is None:
            raise AuthNotFoundError("Account not found")
        return _row_to_account(row)

    def set_account_verified_phone_if_unverified(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord | None:
        row = self._conn.execute(
            "UPDATE accounts SET phone_hash = %s, phone_verified_at = %s, updated_at = %s "
            "WHERE account_id = %s::uuid AND phone_hash IS NULL AND phone_verified_at IS NULL "
            f"RETURNING {_ACCOUNT_COLS}",
            (phone_hash, verified_at, verified_at, account_id),
        ).fetchone()
        return _row_to_account(row) if row is not None else None

    def mark_onboarding_complete(self, account_id: str, updated_at: datetime) -> AccountRecord:
        row = self._conn.execute(
            "UPDATE accounts SET onboarding_complete = true, updated_at = %s "
            f"WHERE account_id = %s::uuid RETURNING {_ACCOUNT_COLS}",
            (updated_at, account_id),
        ).fetchone()
        if row is None:
            raise AuthNotFoundError("Account not found")
        return _row_to_account(row)

    def apply_account_dob_and_restriction(
        self,
        *,
        account_id: str,
        declared_dob: date,
        age_restricted: bool,
        age_restricted_at: datetime | None,
        updated_at: datetime,
    ) -> AccountRecord:
        row = self._conn.execute(
            "UPDATE accounts SET declared_dob = %s, age_restricted = %s, "
            "age_restricted_at = %s, updated_at = %s "
            f"WHERE account_id = %s::uuid RETURNING {_ACCOUNT_COLS}",
            (declared_dob, age_restricted, age_restricted_at, updated_at, account_id),
        ).fetchone()
        if row is None:
            raise AuthNotFoundError("Account not found")
        return _row_to_account(row)

    def resolve_upcoming_meetups_for_account(self, account_id: str) -> None:
        # Must be called with accounts row already locked FOR UPDATE; locks plans (id ASC) -> join_requests.
        has_plans = self._conn.execute(
            "SELECT to_regclass('public.plans'), to_regclass('public.join_requests')"
        ).fetchone()
        if not has_plans or has_plans[0] is None or has_plans[1] is None:
            return

        locked_plans = self._conn.execute(
            "SELECT id FROM plans "
            "WHERE status = 'active' AND ("
            "  organizer_id = %s OR id IN ("
            "    SELECT plan_id FROM join_requests "
            "    WHERE requester_id = %s AND status IN ('pending', 'approved')"
            "  )"
            ") "
            "ORDER BY id FOR UPDATE",
            (account_id, account_id),
        ).fetchall()
        if not locked_plans:
            return

        # Re-evaluate DB clock strictly AFTER plan locks are acquired.
        resolved_at = self.read_clock()

        self._conn.execute(
            "UPDATE plans SET status = 'cancelled', "
            "cancelled_at = GREATEST(%s, created_at), "
            "version = version + 1, "
            "updated_at = GREATEST(%s, created_at) "
            "WHERE organizer_id = %s AND status = 'active' AND starts_at > %s",
            (resolved_at, resolved_at, account_id, resolved_at),
        )

        withdrawn_rows = self._conn.execute(
            "UPDATE join_requests jr SET status = 'withdrawn', "
            "withdrawn_at = GREATEST(%s, jr.created_at), "
            "updated_at = GREATEST(%s, jr.created_at) "
            "FROM plans p "
            "WHERE jr.plan_id = p.id AND jr.requester_id = %s "
            "AND jr.status IN ('pending', 'approved') "
            "AND p.status = 'active' AND p.starts_at > %s "
            "RETURNING jr.plan_id",
            (resolved_at, resolved_at, account_id, resolved_at),
        ).fetchall()
        affected_plan_ids = sorted({str(r[0]) for r in withdrawn_rows})
        if affected_plan_ids:
            self._conn.execute(
                "UPDATE plans SET version = version + 1, "
                "updated_at = GREATEST(%s, created_at) "
                "WHERE id = ANY(%s) AND organizer_id <> %s",
                (resolved_at, affected_plan_ids, account_id),
            )

    def delete_account_and_resolve_meetups(self, account_id: str) -> bool:
        # Global lock order: accounts -> plans (id ASC) -> join_requests.
        acc_row = self._conn.execute(
            "SELECT account_id FROM accounts WHERE account_id = %s::uuid FOR UPDATE",
            (account_id,),
        ).fetchone()
        if acc_row is None:
            return False

        self.resolve_upcoming_meetups_for_account(account_id)

        row = self._conn.execute(
            "DELETE FROM accounts WHERE account_id = %s::uuid RETURNING account_id",
            (account_id,),
        ).fetchone()
        return row is not None

    def get_backup_method(self, account_id: str) -> BackupMethodRecord | None:
        row = self._conn.execute(
            "SELECT account_id, method, established_at FROM backup_methods WHERE account_id = %s::uuid",
            (account_id,),
        ).fetchone()
        return _row_to_backup(row) if row else None

    def upsert_backup_method(
        self, *, account_id: str, method: str, established_at: datetime
    ) -> BackupMethodRecord:
        row = self._conn.execute(
            "INSERT INTO backup_methods (account_id, method, established_at) "
            "VALUES (%s::uuid, %s, %s) "
            "ON CONFLICT (account_id) DO UPDATE SET method = EXCLUDED.method, established_at = EXCLUDED.established_at "
            "RETURNING account_id, method, established_at",
            (account_id, method, established_at),
        ).fetchone()
        assert row is not None
        return _row_to_backup(row)

    def find_account_by_google_sub(self, google_sub: str) -> AccountRecord | None:
        prefixed = ", ".join(f"a.{col.strip()}" for col in _ACCOUNT_COLS.split(","))
        row = self._conn.execute(
            f"SELECT {prefixed} "
            "FROM accounts a JOIN google_links g ON a.account_id = g.account_id "
            "WHERE g.google_sub = %s",
            (google_sub,),
        ).fetchone()
        return _row_to_account(row) if row else None

    def insert_google_link(
        self, *, account_id: str, google_sub: str, nonce_used: str, linked_at: datetime
    ) -> None:
        self._conn.execute(
            "INSERT INTO google_links (account_id, google_sub, nonce_used, linked_at) "
            "VALUES (%s::uuid, %s, %s, %s)",
            (account_id, google_sub, nonce_used, linked_at),
        )

    def insert_auth_nonce(
        self, *, nonce: str, account_id: str | None, purpose: str, expires_at: datetime
    ) -> AuthNonceRecord:
        row = self._conn.execute(
            "INSERT INTO auth_nonces (nonce, account_id, purpose, expires_at) "
            "VALUES (%s, %s::uuid, %s, %s) "
            "RETURNING nonce, account_id, purpose, expires_at, used_at",
            (nonce, account_id, purpose, expires_at),
        ).fetchone()
        assert row is not None
        return _row_to_nonce(row)

    def consume_auth_nonce(
        self, *, nonce: str, account_id: str | None, purpose: str, used_at: datetime
    ) -> bool:
        row = self._conn.execute(
            "UPDATE auth_nonces SET used_at = %s "
            "WHERE nonce = %s AND purpose = %s AND used_at IS NULL AND expires_at > %s "
            "AND (account_id IS NOT DISTINCT FROM %s::uuid) "
            "RETURNING nonce",
            (used_at, nonce, purpose, used_at, account_id),
        ).fetchone()
        return row is not None

    def purge_expired_auth_nonces(self, *, cutoff: datetime, limit: int) -> int:
        # SKIP LOCKED: concurrent purgers take disjoint rows, so they never block or deadlock.
        rows = self._conn.execute(
            "DELETE FROM auth_nonces WHERE nonce IN ("
            "SELECT nonce FROM auth_nonces WHERE expires_at < %s "
            "ORDER BY expires_at LIMIT %s FOR UPDATE SKIP LOCKED) RETURNING nonce",
            (cutoff, limit),
        ).fetchall()
        return len(rows)

    def purge_old_nonce_counters(self, *, cutoff: datetime, limit: int) -> int:
        rows = self._conn.execute(
            "DELETE FROM otp_abuse_limits WHERE ctid IN ("
            "SELECT ctid FROM otp_abuse_limits "
            "WHERE scope_kind IN ('nonce_ip', 'nonce_acct', 'nonce_signin') AND window_start < %s "
            "LIMIT %s FOR UPDATE SKIP LOCKED) RETURNING scope_kind",
            (cutoff, limit),
        ).fetchall()
        return len(rows)

    def acquire_otp_binding_lock(
        self, *, phone_hash: str, purpose: str, account_id: str | None
    ) -> None:
        lock_key = f"{purpose}|{phone_hash}|{account_id or ''}"
        self._conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (lock_key,),
        )

    def invalidate_otp_challenges(
        self, *, phone_hash: str, purpose: str, invalidated_at: datetime
    ) -> None:
        self._conn.execute(
            "UPDATE otp_challenges SET invalidated_at = %s "
            "WHERE phone_hash = %s AND purpose = %s AND used_at IS NULL AND invalidated_at IS NULL",
            (invalidated_at, phone_hash, purpose),
        )

    def invalidate_other_account_otp_challenges(
        self, *, account_id: str, purpose: str, keep_phone_hash: str, invalidated_at: datetime
    ) -> None:
        self._conn.execute(
            "UPDATE otp_challenges SET invalidated_at = %s "
            "WHERE account_id = %s::uuid AND purpose = %s AND phone_hash <> %s "
            "AND used_at IS NULL AND invalidated_at IS NULL",
            (invalidated_at, account_id, purpose, keep_phone_hash),
        )

    def invalidate_otp_challenge_by_id(
        self, challenge_id: str, invalidated_at: datetime
    ) -> None:
        self._conn.execute(
            "UPDATE otp_challenges SET invalidated_at = %s "
            "WHERE challenge_id = %s::uuid AND used_at IS NULL AND invalidated_at IS NULL",
            (invalidated_at, challenge_id),
        )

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
        row = self._conn.execute(
            "INSERT INTO otp_challenges "
            "(challenge_id, account_id, phone_hash, purpose, otp_hash, expires_at, nonce, "
            "key_version, channel, resend_count, last_sent_at) "
            "VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s, clock_timestamp())) "
            f"RETURNING {_OTP_CHALLENGE_COLS}",
            (
                challenge_id,
                account_id,
                phone_hash,
                purpose,
                otp_hash,
                expires_at,
                nonce,
                key_version,
                channel,
                resend_count,
                last_sent_at,
            ),
        ).fetchone()
        assert row is not None
        return _row_to_otp_challenge(row)

    def find_latest_otp_challenge(
        self,
        *,
        phone_hash: str,
        purpose: str,
        account_id: str | None = None,
        match_account: bool = False,
    ) -> OtpChallengeRecord | None:
        if match_account:
            row = self._conn.execute(
                f"SELECT {_OTP_CHALLENGE_COLS} "
                "FROM otp_challenges "
                "WHERE phone_hash = %s AND purpose = %s AND account_id IS NOT DISTINCT FROM %s::uuid "
                "AND used_at IS NULL AND invalidated_at IS NULL "
                "ORDER BY created_at DESC LIMIT 1",
                (phone_hash, purpose, account_id),
            ).fetchone()
        else:
            row = self._conn.execute(
                f"SELECT {_OTP_CHALLENGE_COLS} "
                "FROM otp_challenges "
                "WHERE phone_hash = %s AND purpose = %s AND used_at IS NULL AND invalidated_at IS NULL "
                "ORDER BY created_at DESC LIMIT 1",
                (phone_hash, purpose),
            ).fetchone()
        return _row_to_otp_challenge(row) if row else None

    def find_active_otp_challenge_for_update(
        self,
        *,
        phone_hash: str,
        purpose: str,
        account_id: str | None = None,
        match_account: bool = True,
    ) -> OtpChallengeRecord | None:
        if match_account:
            row = self._conn.execute(
                f"SELECT {_OTP_CHALLENGE_COLS} "
                "FROM otp_challenges "
                "WHERE phone_hash = %s AND purpose = %s AND account_id IS NOT DISTINCT FROM %s::uuid "
                "AND used_at IS NULL AND invalidated_at IS NULL "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                (phone_hash, purpose, account_id),
            ).fetchone()
        else:
            row = self._conn.execute(
                f"SELECT {_OTP_CHALLENGE_COLS} "
                "FROM otp_challenges "
                "WHERE phone_hash = %s AND purpose = %s AND used_at IS NULL AND invalidated_at IS NULL "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                (phone_hash, purpose),
            ).fetchone()
        return _row_to_otp_challenge(row) if row else None

    def bump_otp_resend(
        self,
        *,
        challenge_id: str,
        channel: str,
        sent_at: datetime,
        expected_resend_count: int,
    ) -> OtpChallengeRecord | None:
        row = self._conn.execute(
            "UPDATE otp_challenges SET resend_count = resend_count + 1, "
            "channel = %s, last_sent_at = %s "
            "WHERE challenge_id = %s::uuid AND used_at IS NULL AND invalidated_at IS NULL "
            "AND resend_count = %s "
            f"RETURNING {_OTP_CHALLENGE_COLS}",
            (channel, sent_at, challenge_id, expected_resend_count),
        ).fetchone()
        return _row_to_otp_challenge(row) if row else None

    def mark_otp_used(
        self, challenge_id: str, used_at: datetime, *, max_attempts: int | None = None
    ) -> bool:
        if max_attempts is not None:
            row = self._conn.execute(
                "UPDATE otp_challenges SET used_at = %s "
                "WHERE challenge_id = %s::uuid AND used_at IS NULL AND invalidated_at IS NULL "
                "AND expires_at > clock_timestamp() AND expires_at > %s AND attempt_count < %s "
                "RETURNING challenge_id",
                (used_at, challenge_id, used_at, max_attempts),
            ).fetchone()
        else:
            row = self._conn.execute(
                "UPDATE otp_challenges SET used_at = %s "
                "WHERE challenge_id = %s::uuid AND used_at IS NULL AND invalidated_at IS NULL "
                "AND expires_at > clock_timestamp() AND expires_at > %s "
                "RETURNING challenge_id",
                (used_at, challenge_id, used_at),
            ).fetchone()
        return row is not None

    def increment_otp_attempts(self, challenge_id: str) -> int:
        row = self._conn.execute(
            "UPDATE otp_challenges SET attempt_count = attempt_count + 1 "
            "WHERE challenge_id = %s::uuid RETURNING attempt_count",
            (challenge_id,),
        ).fetchone()
        return int(row[0]) if row else 0

    def insert_otp_dispatch(
        self,
        *,
        dispatch_id: str,
        challenge_id: str,
        channel: str,
        send_seq: int,
        status: str,
        created_at: datetime,
    ) -> OtpDispatchRecord:
        row = self._conn.execute(
            "INSERT INTO otp_dispatches "
            "(dispatch_id, challenge_id, channel, send_seq, status, created_at, updated_at) "
            "VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s) "
            "RETURNING dispatch_id, challenge_id, channel, send_seq, status, provider_ref, "
            "error_code, created_at, updated_at",
            (dispatch_id, challenge_id, channel, send_seq, status, created_at, created_at),
        ).fetchone()
        assert row is not None
        return _row_to_otp_dispatch(row)

    def update_otp_dispatch_status(
        self,
        *,
        dispatch_id: str,
        status: str,
        provider_ref: str | None,
        error_code: str | None,
        updated_at: datetime,
    ) -> None:
        self._conn.execute(
            "UPDATE otp_dispatches SET status = %s, provider_ref = %s, error_code = %s, updated_at = %s "
            "WHERE dispatch_id = %s::uuid",
            (status, provider_ref, error_code, updated_at, dispatch_id),
        )

    def has_sent_or_ambiguous_dispatch(self, challenge_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM otp_dispatches "
            "WHERE challenge_id = %s::uuid AND status IN ('sent', 'ambiguous') LIMIT 1",
            (challenge_id,),
        ).fetchone()
        return row is not None

    def insert_recovery_code_set(
        self, *, set_id: str, account_id: str, created_at: datetime
    ) -> RecoveryCodeSetRecord:
        row = self._conn.execute(
            "INSERT INTO recovery_code_sets (set_id, account_id, created_at, acknowledged) "
            "VALUES (%s::uuid, %s::uuid, %s, false) "
            "RETURNING set_id, account_id, acknowledged, superseded_at",
            (set_id, account_id, created_at),
        ).fetchone()
        assert row is not None
        return _row_to_recovery_set(row)

    def supersede_unacknowledged_recovery_sets(
        self, *, account_id: str, superseded_at: datetime
    ) -> None:
        self._conn.execute(
            "UPDATE recovery_code_sets SET superseded_at = %s "
            "WHERE account_id = %s::uuid AND acknowledged = false AND superseded_at IS NULL",
            (superseded_at, account_id),
        )

    def supersede_other_recovery_sets(
        self, *, account_id: str, keep_set_id: str, superseded_at: datetime
    ) -> None:
        self._conn.execute(
            "UPDATE recovery_code_sets SET superseded_at = %s "
            "WHERE account_id = %s::uuid AND set_id <> %s::uuid AND superseded_at IS NULL",
            (superseded_at, account_id, keep_set_id),
        )

    def insert_recovery_code(self, *, code_id: str, set_id: str, code_hash: str) -> None:
        self._conn.execute(
            "INSERT INTO recovery_codes (code_id, set_id, code_hash) VALUES (%s::uuid, %s::uuid, %s)",
            (code_id, set_id, code_hash),
        )

    def find_recovery_set_by_id(
        self, *, account_id: str, set_id: str
    ) -> RecoveryCodeSetRecord | None:
        row = self._conn.execute(
            "SELECT set_id, account_id, acknowledged, superseded_at "
            "FROM recovery_code_sets WHERE account_id = %s::uuid AND set_id = %s::uuid",
            (account_id, set_id),
        ).fetchone()
        return _row_to_recovery_set(row) if row else None

    def find_recovery_set_by_id_for_update(
        self, *, account_id: str, set_id: str
    ) -> RecoveryCodeSetRecord | None:
        row = self._conn.execute(
            "SELECT set_id, account_id, acknowledged, superseded_at "
            "FROM recovery_code_sets WHERE account_id = %s::uuid AND set_id = %s::uuid "
            "FOR UPDATE",
            (account_id, set_id),
        ).fetchone()
        return _row_to_recovery_set(row) if row else None

    def acknowledge_recovery_set(self, set_id: str) -> bool:
        row = self._conn.execute(
            "UPDATE recovery_code_sets SET acknowledged = true "
            "WHERE set_id = %s::uuid AND superseded_at IS NULL RETURNING set_id",
            (set_id,),
        ).fetchone()
        return row is not None

    def find_active_recovery_set(self, account_id: str) -> RecoveryCodeSetRecord | None:
        row = self._conn.execute(
            "SELECT set_id, account_id, acknowledged, superseded_at "
            "FROM recovery_code_sets "
            "WHERE account_id = %s::uuid AND acknowledged = true AND superseded_at IS NULL "
            "ORDER BY created_at DESC LIMIT 1",
            (account_id,),
        ).fetchone()
        return _row_to_recovery_set(row) if row else None

    def consume_recovery_code(
        self, *, set_id: str, code_hash: str, used_at: datetime
    ) -> bool:
        row = self._conn.execute(
            "UPDATE recovery_codes SET used_at = %s "
            "WHERE set_id = %s::uuid AND code_hash = %s AND used_at IS NULL "
            "RETURNING code_id",
            (used_at, set_id, code_hash),
        ).fetchone()
        return row is not None

    def insert_session(
        self,
        *,
        session_id: str,
        account_id: str,
        session_secret_hash: str,
        device_fingerprint_hash: str | None,
        session_scope: str,
        backup_verified: bool,
        expires_at: datetime,
    ) -> SessionRecord:
        row = self._conn.execute(
            "INSERT INTO sessions "
            "(session_id, account_id, session_secret_hash, device_fingerprint_hash, "
            "session_scope, backup_verified, expires_at) "
            "VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s) "
            "RETURNING session_id, account_id, session_secret_hash, session_scope, "
            "backup_verified, created_at, expires_at, revoked_at",
            (
                session_id,
                account_id,
                session_secret_hash,
                device_fingerprint_hash,
                session_scope,
                backup_verified,
                expires_at,
            ),
        ).fetchone()
        assert row is not None
        return _row_to_session(row)

    def find_session(self, session_id: str) -> SessionRecord | None:
        row = self._conn.execute(
            "SELECT session_id, account_id, session_secret_hash, session_scope, "
            "backup_verified, created_at, expires_at, revoked_at "
            "FROM sessions WHERE session_id = %s::uuid",
            (session_id,),
        ).fetchone()
        return _row_to_session(row) if row else None

    def list_active_sessions(self, account_id: str, now: datetime) -> tuple[SessionRecord, ...]:
        rows = self._conn.execute(
            "SELECT session_id, account_id, session_secret_hash, session_scope, "
            "backup_verified, created_at, expires_at, revoked_at "
            "FROM sessions WHERE account_id = %s::uuid AND revoked_at IS NULL AND expires_at > %s "
            "ORDER BY created_at DESC",
            (account_id, now),
        ).fetchall()
        return tuple(_row_to_session(r) for r in rows)

    def revoke_session(self, session_id: str, revoked_at: datetime) -> bool:
        row = self._conn.execute(
            "UPDATE sessions SET revoked_at = %s "
            "WHERE session_id = %s::uuid AND revoked_at IS NULL RETURNING session_id",
            (revoked_at, session_id),
        ).fetchone()
        return row is not None

    def revoke_other_sessions(
        self, *, account_id: str, keep_session_id: str, revoked_at: datetime
    ) -> int:
        rows = self._conn.execute(
            "UPDATE sessions SET revoked_at = %s "
            "WHERE account_id = %s::uuid AND session_id <> %s::uuid AND revoked_at IS NULL "
            "RETURNING session_id",
            (revoked_at, account_id, keep_session_id),
        ).fetchall()
        return len(rows)

    def revoke_sessions_by_scope(
        self,
        *,
        account_id: str,
        session_scope: str,
        keep_session_id: str | None,
        revoked_at: datetime,
    ) -> int:
        if keep_session_id is None:
            rows = self._conn.execute(
                "UPDATE sessions SET revoked_at = %s "
                "WHERE account_id = %s::uuid AND session_scope = %s AND revoked_at IS NULL "
                "RETURNING session_id",
                (revoked_at, account_id, session_scope),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "UPDATE sessions SET revoked_at = %s "
                "WHERE account_id = %s::uuid AND session_scope = %s "
                "AND session_id <> %s::uuid AND revoked_at IS NULL "
                "RETURNING session_id",
                (revoked_at, account_id, session_scope, keep_session_id),
            ).fetchall()
        return len(rows)

    def update_session_access(
        self, *, session_id: str, session_scope: str, backup_verified: bool
    ) -> None:
        self._conn.execute(
            "UPDATE sessions SET session_scope = %s, backup_verified = %s "
            "WHERE session_id = %s::uuid",
            (session_scope, backup_verified, session_id),
        )

    def get_otp_rate_limit_counts(
        self, *, phone_hash: str, window_start: datetime
    ) -> tuple[int, int]:
        row = self._conn.execute(
            "SELECT dispatch_count, attempt_count FROM otp_rate_limits "
            "WHERE phone_hash = %s AND window_start = %s",
            (phone_hash, window_start),
        ).fetchone()
        return (int(row[0]), int(row[1])) if row else (0, 0)

    def increment_otp_dispatch(self, *, phone_hash: str, window_start: datetime) -> int:
        row = self._conn.execute(
            "INSERT INTO otp_rate_limits (phone_hash, window_start, dispatch_count, attempt_count) "
            "VALUES (%s, %s, 1, 0) "
            "ON CONFLICT (phone_hash, window_start) DO UPDATE "
            "SET dispatch_count = otp_rate_limits.dispatch_count + 1 "
            "RETURNING dispatch_count",
            (phone_hash, window_start),
        ).fetchone()
        assert row is not None
        return int(row[0])

    def increment_otp_attempt(self, *, phone_hash: str, window_start: datetime) -> int:
        row = self._conn.execute(
            "INSERT INTO otp_rate_limits (phone_hash, window_start, dispatch_count, attempt_count) "
            "VALUES (%s, %s, 0, 1) "
            "ON CONFLICT (phone_hash, window_start) DO UPDATE "
            "SET attempt_count = otp_rate_limits.attempt_count + 1 "
            "RETURNING attempt_count",
            (phone_hash, window_start),
        ).fetchone()
        assert row is not None
        return int(row[0])

    def increment_abuse_counter(
        self, *, scope_kind: str, scope_key_hash: str, window_start: datetime, kind: str
    ) -> int:
        if kind == "dispatch":
            row = self._conn.execute(
                "INSERT INTO otp_abuse_limits (scope_kind, scope_key_hash, window_start, dispatch_count, attempt_count) "
                "VALUES (%s, %s, %s, 1, 0) "
                "ON CONFLICT (scope_kind, scope_key_hash, window_start) DO UPDATE "
                "SET dispatch_count = otp_abuse_limits.dispatch_count + 1 "
                "RETURNING dispatch_count",
                (scope_kind, scope_key_hash, window_start),
            ).fetchone()
        elif kind == "attempt":
            row = self._conn.execute(
                "INSERT INTO otp_abuse_limits (scope_kind, scope_key_hash, window_start, dispatch_count, attempt_count) "
                "VALUES (%s, %s, %s, 0, 1) "
                "ON CONFLICT (scope_kind, scope_key_hash, window_start) DO UPDATE "
                "SET attempt_count = otp_abuse_limits.attempt_count + 1 "
                "RETURNING attempt_count",
                (scope_kind, scope_key_hash, window_start),
            ).fetchone()
        else:
            raise ValueError("kind must be 'dispatch' or 'attempt'")
        assert row is not None
        return int(row[0])

    def insert_dob_correction_request(
        self,
        *,
        request_id: str,
        account_id: str,
        requested_dob: date,
        reason: str,
        created_at: datetime,
    ) -> DobCorrectionRequestRecord:
        row = self._conn.execute(
            "INSERT INTO dob_correction_requests "
            "(request_id, account_id, requested_dob, reason, created_at, status) "
            "VALUES (%s::uuid, %s::uuid, %s, %s, %s, 'pending') "
            f"RETURNING {_DOB_REQ_COLS}",
            (request_id, account_id, requested_dob, reason, created_at),
        ).fetchone()
        assert row is not None
        return _row_to_dob_correction(row)

    def find_latest_dob_correction_request(
        self, account_id: str
    ) -> DobCorrectionRequestRecord | None:
        row = self._conn.execute(
            f"SELECT {_DOB_REQ_COLS} FROM dob_correction_requests "
            "WHERE account_id = %s::uuid ORDER BY created_at DESC LIMIT 1",
            (account_id,),
        ).fetchone()
        return _row_to_dob_correction(row) if row else None

    def find_dob_correction_request(
        self, request_id: str
    ) -> DobCorrectionRequestRecord | None:
        row = self._conn.execute(
            f"SELECT {_DOB_REQ_COLS} FROM dob_correction_requests WHERE request_id = %s::uuid",
            (request_id,),
        ).fetchone()
        return _row_to_dob_correction(row) if row else None

    def find_dob_correction_request_for_update(
        self, request_id: str
    ) -> DobCorrectionRequestRecord | None:
        row = self._conn.execute(
            f"SELECT {_DOB_REQ_COLS} FROM dob_correction_requests "
            "WHERE request_id = %s::uuid FOR UPDATE",
            (request_id,),
        ).fetchone()
        return _row_to_dob_correction(row) if row else None

    def list_dob_correction_requests(
        self, *, status: str | None = None, limit: int = 50
    ) -> tuple[DobCorrectionRequestRecord, ...]:
        bounded = max(1, min(int(limit), 200))
        if status is not None:
            rows = self._conn.execute(
                f"SELECT {_DOB_REQ_COLS} FROM dob_correction_requests "
                "WHERE status = %s ORDER BY created_at ASC LIMIT %s",
                (status, bounded),
            ).fetchall()
        else:
            rows = self._conn.execute(
                f"SELECT {_DOB_REQ_COLS} FROM dob_correction_requests "
                "ORDER BY created_at ASC LIMIT %s",
                (bounded,),
            ).fetchall()
        return tuple(_row_to_dob_correction(r) for r in rows)

    def decide_dob_correction_request(
        self,
        *,
        request_id: str,
        status: str,
        reviewed_by: str,
        reviewed_at: datetime,
        outcome_reason: str | None,
        reviewer_note: str | None,
        previous_dob: date,
    ) -> DobCorrectionRequestRecord | None:
        row = self._conn.execute(
            "UPDATE dob_correction_requests SET status = %s, reviewed_by = %s::uuid, "
            "reviewed_at = %s, outcome_reason = %s, reviewer_note = %s, previous_dob = NULL, requested_dob = NULL "
            "WHERE request_id = %s::uuid AND status = 'pending' "
            f"RETURNING {_DOB_REQ_COLS}",
            (
                status,
                reviewed_by,
                reviewed_at,
                outcome_reason,
                reviewer_note,
                request_id,
            ),
        ).fetchone()
        return _row_to_dob_correction(row) if row else None

    def purge_closed_dob_review_notes(self, *, cutoff: datetime) -> int:
        rows = self._conn.execute(
            "UPDATE dob_correction_requests "
            "SET reviewer_note = NULL, reason = '[redacted after retention window]' "
            "WHERE status <> 'pending' AND reviewed_at IS NOT NULL AND reviewed_at < %s "
            "AND (reviewer_note IS NOT NULL OR reason <> '[redacted after retention window]') "
            "RETURNING request_id",
            (cutoff,),
        ).fetchall()
        return len(rows)

    def insert_reviewer_account(
        self, *, reviewer_id: str, reviewer_label: str, created_at: datetime
    ) -> ReviewerAccountRecord:
        row = self._conn.execute(
            "INSERT INTO reviewer_accounts (reviewer_id, reviewer_label, active, created_at) "
            "VALUES (%s::uuid, %s, true, %s) "
            "RETURNING reviewer_id, reviewer_label, active, created_at, revoked_at",
            (reviewer_id, reviewer_label, created_at),
        ).fetchone()
        assert row is not None
        return ReviewerAccountRecord(
            reviewer_id=str(row[0]),
            reviewer_label=str(row[1]),
            active=bool(row[2]),
            created_at=_to_utc(row[3]),
            revoked_at=_to_utc(row[4]) if row[4] is not None else None,
        )

    def find_reviewer_account(self, reviewer_id: str) -> ReviewerAccountRecord | None:
        row = self._conn.execute(
            "SELECT reviewer_id, reviewer_label, active, created_at, revoked_at "
            "FROM reviewer_accounts WHERE reviewer_id = %s::uuid",
            (reviewer_id,),
        ).fetchone()
        if row is None:
            return None
        return ReviewerAccountRecord(
            reviewer_id=str(row[0]),
            reviewer_label=str(row[1]),
            active=bool(row[2]),
            created_at=_to_utc(row[3]),
            revoked_at=_to_utc(row[4]) if row[4] is not None else None,
        )

    def revoke_reviewer_account(self, reviewer_id: str, revoked_at: datetime) -> bool:
        row = self._conn.execute(
            "UPDATE reviewer_accounts SET active = false, revoked_at = %s "
            "WHERE reviewer_id = %s::uuid AND active = true RETURNING reviewer_id",
            (revoked_at, reviewer_id),
        ).fetchone()
        self._conn.execute(
            "UPDATE reviewer_sessions SET revoked_at = %s "
            "WHERE reviewer_id = %s::uuid AND revoked_at IS NULL",
            (revoked_at, reviewer_id),
        )
        return row is not None

    def insert_reviewer_session(
        self,
        *,
        session_id: str,
        reviewer_id: str,
        token_hash: str,
        created_at: datetime,
        expires_at: datetime,
    ) -> ReviewerSessionRecord:
        row = self._conn.execute(
            "INSERT INTO reviewer_sessions (session_id, reviewer_id, token_hash, created_at, expires_at) "
            "VALUES (%s::uuid, %s::uuid, %s, %s, %s) "
            "RETURNING session_id, reviewer_id, token_hash, created_at, expires_at, revoked_at",
            (session_id, reviewer_id, token_hash, created_at, expires_at),
        ).fetchone()
        assert row is not None
        return ReviewerSessionRecord(
            session_id=str(row[0]),
            reviewer_id=str(row[1]),
            token_hash=str(row[2]),
            created_at=_to_utc(row[3]),
            expires_at=_to_utc(row[4]),
            revoked_at=_to_utc(row[5]) if row[5] is not None else None,
        )

    def find_reviewer_session_by_token_hash(
        self, token_hash: str
    ) -> ReviewerSessionRecord | None:
        row = self._conn.execute(
            "SELECT session_id, reviewer_id, token_hash, created_at, expires_at, revoked_at "
            "FROM reviewer_sessions WHERE token_hash = %s",
            (token_hash,),
        ).fetchone()
        if row is None:
            return None
        return ReviewerSessionRecord(
            session_id=str(row[0]),
            reviewer_id=str(row[1]),
            token_hash=str(row[2]),
            created_at=_to_utc(row[3]),
            expires_at=_to_utc(row[4]),
            revoked_at=_to_utc(row[5]) if row[5] is not None else None,
        )

    def revoke_reviewer_session(self, session_id: str, revoked_at: datetime) -> bool:
        row = self._conn.execute(
            "UPDATE reviewer_sessions SET revoked_at = %s "
            "WHERE session_id = %s::uuid AND revoked_at IS NULL RETURNING session_id",
            (revoked_at, session_id),
        ).fetchone()
        return row is not None

    def insert_dob_review_audit_event(
        self,
        *,
        event_id: str,
        request_id: str | None,
        reviewer_id: str,
        action: str,
        occurred_at: datetime,
    ) -> DobReviewAuditEventRecord:
        row = self._conn.execute(
            "INSERT INTO dob_review_audit_events (event_id, request_id, reviewer_id, action, occurred_at) "
            "VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s) "
            "RETURNING event_id, request_id, reviewer_id, action, occurred_at",
            (event_id, request_id, reviewer_id, action, occurred_at),
        ).fetchone()
        assert row is not None
        return DobReviewAuditEventRecord(
            event_id=str(row[0]),
            request_id=str(row[1]) if row[1] is not None else None,
            reviewer_id=str(row[2]),
            action=str(row[3]),
            occurred_at=_to_utc(row[4]),
        )

    def list_dob_review_audit_events(
        self, *, request_id: str | None = None, limit: int = 100
    ) -> tuple[DobReviewAuditEventRecord, ...]:
        bounded = max(1, min(int(limit), 500))
        if request_id is not None:
            rows = self._conn.execute(
                "SELECT event_id, request_id, reviewer_id, action, occurred_at "
                "FROM dob_review_audit_events WHERE request_id = %s::uuid "
                "ORDER BY occurred_at DESC LIMIT %s",
                (request_id, bounded),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT event_id, request_id, reviewer_id, action, occurred_at "
                "FROM dob_review_audit_events ORDER BY occurred_at DESC LIMIT %s",
                (bounded,),
            ).fetchall()
        return tuple(
            DobReviewAuditEventRecord(
                event_id=str(r[0]),
                request_id=str(r[1]) if r[1] is not None else None,
                reviewer_id=str(r[2]),
                action=str(r[3]),
                occurred_at=_to_utc(r[4]),
            )
            for r in rows
        )


class PgAuthUnitOfWork(AuthUnitOfWork):
    """PostgreSQL unit-of-work factory for auth persistence."""

    def __init__(self, connect: Callable[[], PgConnection]) -> None:
        self._connect = connect

    @contextmanager
    def write_transaction(self) -> Iterator[PgAuthTransaction]:
        conn = self._connect()
        try:
            with conn.transaction():
                tx = PgAuthTransaction(conn)
                try:
                    yield tx
                except (AuthDuplicateError, AuthContentionError, AuthNotFoundError, AuthPersistenceError):
                    raise
                except Exception as exc:
                    raise _map_pg_error(exc) from exc
        except Exception as exc:
            if not isinstance(
                exc,
                (AuthDuplicateError, AuthContentionError, AuthNotFoundError, AuthPersistenceError),
            ):
                raise _map_pg_error(exc) from exc
            raise
        finally:
            conn.close()
