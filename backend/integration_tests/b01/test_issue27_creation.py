"""Issue #27: create-meetup on real PostgreSQL, including simultaneous requests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import time
import uuid

import psycopg
import pytest

from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import (
    PostgresMeetupUnitOfWork,
    provision_fixture_plan,
)
from day_backend.application.creation import (
    CreateMeetupOutcome as Outcome,
    CreateMeetupReason as Reason,
    MeetupCreationService,
)
from day_backend.application.models import MutationOutcome
from day_backend.application.services import MeetupParticipationService

KOLKATA = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def migrated(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


@pytest.fixture
def pair(migrated):
    """A fresh catalog pair of movies at one theatre."""
    tag = uuid.uuid4().hex[:8]
    movies, theatre = (f"m1-{tag}", f"m2-{tag}"), f"t-{tag}"
    with migrated.connect() as conn, conn.transaction():
        for movie in movies:
            conn.execute("INSERT INTO catalog_movies (movie_id, title) VALUES (%s, 'F')", (movie,))
        conn.execute("INSERT INTO catalog_theatres (theatre_id, name) VALUES (%s, 'H')", (theatre,))
    return movies, theatre


def _account(server, *, age_restricted: bool = False) -> str:
    with server.connect() as conn, conn.transaction():
        row = conn.execute(
            "INSERT INTO accounts (display_name, declared_dob, declaration_accepted_at, age_restricted, age_restricted_at) "
            "VALUES ('Ravi', '1995-01-01', clock_timestamp(), %s, CASE WHEN %s THEN clock_timestamp() END) RETURNING account_id",
            (age_restricted, age_restricted),
        ).fetchone()
    return str(row[0])


def _service(server, connect=None, **uow) -> MeetupCreationService:
    return MeetupCreationService(
        PostgresMeetupUnitOfWork(
            connect or server.connect, lock_timeout_ms=5000, statement_timeout_ms=5000, **uow
        )
    )


def _start(days: float = 2) -> str:
    instant = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)
    return instant.astimezone(KOLKATA).isoformat()


def _args(actor: str, pair, **changes):
    movies, theatre = pair
    args = {
        "plan_id": str(uuid.uuid4()),
        "actor_id": actor,
        "movie_id": movies[0],
        "theatre_id": theatre,
        "starts_at": _start(),
        "capacity": 4,
        "require_active_account": True,
    }
    args.update(changes)
    return args


def _plans(server, organizer: str) -> list[tuple]:
    with server.connect() as conn, conn.transaction():
        return conn.execute(
            "SELECT id, status, theatre_timezone, capacity, version, starts_at, created_at, updated_at "
            "FROM plans WHERE organizer_id = %s",
            (organizer,),
        ).fetchall()


def _wait_for_lock_waiters(server, expected: int) -> None:
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        with server.connect() as conn, conn.transaction():
            waiting = conn.execute(
                "SELECT COUNT(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'"
            ).fetchone()[0]
        if waiting >= expected:
            return
        time.sleep(0.02)
    pytest.fail(f"Expected {expected} lock waiters")


def _race_behind_account_lock(server, account_id: str, *calls):
    """Start every call while a shared lock holds the account row, then release.

    A creator that only takes a shared lock would not wait here, so this fails on it.
    """
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        with server.connect() as holder:
            with holder.transaction():
                holder.execute(
                    "SELECT 1 FROM accounts WHERE account_id = %s::uuid FOR SHARE", (account_id,)
                )
                futures = []
                for number, call in enumerate(calls, start=1):
                    futures.append(pool.submit(call))
                    _wait_for_lock_waiters(server, number)
        return [future.result(timeout=10) for future in futures]


def test_theatre_timezone_defaults_and_rejects_blank(migrated, pair) -> None:
    with migrated.connect() as conn:
        with conn.transaction():
            value = conn.execute(
                "SELECT timezone FROM catalog_theatres WHERE theatre_id = %s", (pair[1],)
            ).fetchone()[0]
        assert value == "Asia/Kolkata"
        for bad in ("", " Asia/Kolkata", "x" * 65, None):
            with pytest.raises(psycopg.errors.IntegrityError), conn.transaction():
                conn.execute(
                    "UPDATE catalog_theatres SET timezone = %s WHERE theatre_id = %s", (bad, pair[1])
                )


@pytest.mark.parametrize("table, column, index", [("catalog_movies", "movie_id", 0), ("catalog_theatres", "theatre_id", 1)])
def test_archived_catalog_entry_cannot_be_used(migrated, pair, table, column, index) -> None:
    organizer = _account(migrated)
    key = pair[0][0] if index == 0 else pair[1]
    with migrated.connect() as conn, conn.transaction():
        conn.execute(f"UPDATE {table} SET active = false WHERE {column} = %s", (key,))
    result = _service(migrated).create_meetup(**_args(organizer, pair))
    assert result.reason is Reason.UNKNOWN_CATALOG_ENTRY
    assert _plans(migrated, organizer) == []


def test_created_meetup_is_stored_and_works_with_list_detail_and_join(migrated, pair) -> None:
    organizer = _account(migrated)
    args = _args(organizer, pair)
    result = _service(migrated).create_meetup(**args)
    assert result.outcome is Outcome.CREATED

    [(plan_id, status, zone, capacity, version, starts_at, created_at, updated_at)] = _plans(migrated, organizer)
    assert (plan_id, status, zone, capacity, version) == (args["plan_id"], "active", "Asia/Kolkata", 4, 1)
    assert starts_at == datetime.fromisoformat(args["starts_at"])
    assert created_at == updated_at

    meetups = MeetupParticipationService(PostgresMeetupUnitOfWork(migrated.connect))
    guest = _account(migrated)
    listed = meetups.list_meetups_for_actor(actor_id=guest)
    assert plan_id in str(listed)
    assert plan_id in str(meetups.get_meetup_detail_for_actor(plan_id=plan_id, actor_id=guest))
    joined = meetups.create_interest(plan_id=plan_id, actor_id=guest, require_active_account=True)
    assert joined.outcome is MutationOutcome.APPLIED


def test_parallel_retries_of_one_request_make_one_meetup(migrated, pair) -> None:
    organizer = _account(migrated)
    args = _args(organizer, pair)
    service = _service(migrated)
    results = _race_behind_account_lock(
        migrated, organizer, *[lambda: service.create_meetup(**args)] * 2
    )
    assert sorted(r.outcome.value for r in results) == ["created", "replayed"]
    assert len(_plans(migrated, organizer)) == 1


def test_two_accounts_racing_for_one_plan_id_get_one_meetup_and_one_conflict(migrated, pair) -> None:
    first, second = _account(migrated), _account(migrated)
    plan_id = str(uuid.uuid4())
    service = _service(migrated)
    with ThreadPoolExecutor(max_workers=1) as pool:
        other: list = []

        def start_second_while_first_is_uncommitted() -> None:
            other.append(pool.submit(service.create_meetup, **_args(second, pair, plan_id=plan_id)))
            _wait_for_lock_waiters(migrated, 1)

        winner = _service(migrated, after_request_write=start_second_while_first_is_uncommitted)
        assert winner.create_meetup(**_args(first, pair, plan_id=plan_id)).outcome is Outcome.CREATED
        loser = other[0].result(timeout=10)
    assert (loser.outcome, loser.reason) == (Outcome.REJECTED, Reason.PLAN_ID_CONFLICT)
    assert _plans(migrated, second) == []


def test_parallel_creates_with_four_active_allow_exactly_one(migrated, pair) -> None:
    organizer = _account(migrated)
    service = _service(migrated)
    for day in range(1, 5):
        made = service.create_meetup(**_args(organizer, pair, starts_at=_start(day)))
        assert made.outcome is Outcome.CREATED
    results = _race_behind_account_lock(
        migrated,
        organizer,
        lambda: service.create_meetup(**_args(organizer, pair, starts_at=_start(10))),
        lambda: service.create_meetup(**_args(organizer, pair, starts_at=_start(11))),
    )
    assert sorted(r.outcome.value for r in results) == ["created", "rejected"]
    assert {r.reason for r in results} == {None, Reason.ORGANIZER_LIMIT_REACHED}
    assert len(_plans(migrated, organizer)) == 5


def test_cancelled_and_past_meetups_neither_count_nor_warn(migrated, pair) -> None:
    organizer = _account(migrated)
    movies, theatre = pair
    now = datetime.now(timezone.utc).replace(microsecond=0)
    start = now + timedelta(hours=1)
    # Both are at the same movie and theatre, inside the 3-hour "similar" window.
    with migrated.connect() as conn:
        for starts_at in (now - timedelta(hours=1), start):
            provision_fixture_plan(
                conn,
                plan_id=str(uuid.uuid4()),
                organizer_id=organizer,
                movie_id=movies[0],
                theatre_id=theatre,
                theatre_timezone="Asia/Kolkata",
                starts_at=starts_at,
                capacity=4,
            )
        with conn.transaction():
            conn.execute(
                "UPDATE plans SET status = 'cancelled', cancelled_at = clock_timestamp() "
                "WHERE organizer_id = %s AND starts_at = %s",
                (organizer, start),
            )
    service = _service(migrated)
    for day in range(1, 5):
        made = service.create_meetup(**_args(organizer, pair, starts_at=_start(day)))
        assert made.outcome is Outcome.CREATED

    fifth = service.create_meetup(
        **_args(organizer, pair, starts_at=start.astimezone(KOLKATA).isoformat())
    )
    assert fifth.outcome is Outcome.CREATED


def test_parallel_similar_creates_warn_the_second(migrated, pair) -> None:
    organizer = _account(migrated)
    service = _service(migrated)
    starts_at = _start()
    results = _race_behind_account_lock(
        migrated,
        organizer,
        *[lambda: service.create_meetup(**_args(organizer, pair, starts_at=starts_at))] * 2,
    )
    assert {r.reason for r in results} == {None, Reason.SIMILAR_MEETUP_EXISTS}
    assert len(_plans(migrated, organizer)) == 1


def test_create_racing_account_deletion_leaves_no_active_orphan(migrated, pair) -> None:
    for delete_first in (True, False):
        organizer = _account(migrated)

        def delete() -> bool:
            with PgAuthUnitOfWork(migrated.connect).write_transaction() as tx:
                return tx.delete_account_and_resolve_meetups(organizer)

        def create():
            return _service(migrated).create_meetup(**_args(organizer, pair))

        calls = (delete, create) if delete_first else (create, delete)
        results = dict(zip(calls, _race_behind_account_lock(migrated, organizer, *calls)))
        assert results[delete] is True
        # Lock waiters are served in the order they queued.
        if delete_first:
            assert results[create].reason is Reason.INACCESSIBLE
            assert _plans(migrated, organizer) == []
        else:
            assert results[create].outcome is Outcome.CREATED
            assert [row[1] for row in _plans(migrated, organizer)] == ["cancelled"]


def test_age_restricted_account_cannot_create(migrated, pair) -> None:
    organizer = _account(migrated, age_restricted=True)
    result = _service(migrated).create_meetup(**_args(organizer, pair))
    assert result.reason is Reason.INACCESSIBLE
    assert _plans(migrated, organizer) == []


def test_failure_before_commit_leaves_no_row(migrated, pair) -> None:
    organizer = _account(migrated)

    reached: list = []

    def boom() -> None:
        reached.append(True)
        raise RuntimeError("injected")

    result = _service(migrated, after_request_write=boom).create_meetup(**_args(organizer, pair))
    assert reached == [True]  # the row had been written before the failure
    assert result.outcome is Outcome.CONTENTION
    assert _plans(migrated, organizer) == []


def test_lost_commit_reply_is_uncertain_and_the_retry_replays(migrated, pair) -> None:
    organizer = _account(migrated)

    class LostAck:
        def __init__(self) -> None:
            self._inner = migrated.connect()

        @contextmanager
        def transaction(self):
            with self._inner.transaction():
                yield
            raise psycopg.OperationalError("connection lost during COMMIT")

        def execute(self, *args):
            return self._inner.execute(*args)

        def close(self) -> None:
            self._inner.close()

    args = _args(organizer, pair)
    assert _service(migrated, connect=LostAck).create_meetup(**args).outcome is Outcome.UNKNOWN
    assert _service(migrated).create_meetup(**args).outcome is Outcome.REPLAYED
    assert len(_plans(migrated, organizer)) == 1
