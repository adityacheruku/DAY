import socket

import psycopg
import pytest


def test_postgres_connection_and_exact_version(pg_connection: psycopg.Connection) -> None:
    with pg_connection.transaction():
        result = pg_connection.execute(
            "SELECT current_setting('server_version_num')::integer, 1"
        ).fetchone()

    assert result == (170012, 1)


def test_commit_survives_the_next_transaction(pg_connection: psycopg.Connection) -> None:
    with pg_connection.transaction():
        pg_connection.execute(
            "CREATE TEMPORARY TABLE b09_rows "
            "(id integer PRIMARY KEY, value text NOT NULL) ON COMMIT PRESERVE ROWS"
        )
        pg_connection.execute(
            "INSERT INTO b09_rows (id, value) VALUES (%s, %s)", (1, "committed")
        )

    with pg_connection.transaction():
        rows = pg_connection.execute("SELECT id, value FROM b09_rows ORDER BY id").fetchall()

    assert rows == [(1, "committed")]


def test_rollback_preserves_only_committed_rows(pg_connection: psycopg.Connection) -> None:
    with pg_connection.transaction():
        pg_connection.execute(
            "CREATE TEMPORARY TABLE b09_rows "
            "(id integer PRIMARY KEY, value text NOT NULL) ON COMMIT PRESERVE ROWS"
        )
        pg_connection.execute(
            "INSERT INTO b09_rows (id, value) VALUES (%s, %s)", (1, "committed")
        )

    with pytest.raises(RuntimeError, match="deliberate transaction rollback"):
        with pg_connection.transaction():
            pg_connection.execute(
                "INSERT INTO b09_rows (id, value) VALUES (%s, %s)", (2, "rolled back")
            )
            raise RuntimeError("deliberate transaction rollback")

    with pg_connection.transaction():
        rows = pg_connection.execute("SELECT id, value FROM b09_rows ORDER BY id").fetchall()

    assert rows == [(1, "committed")]


def test_fresh_connections_isolate_temporary_tables(postgres_server) -> None:
    with postgres_server.connect() as first, postgres_server.connect() as second:
        with first.transaction():
            first.execute(
                "CREATE TEMPORARY TABLE b09_session_rows (value text NOT NULL) "
                "ON COMMIT PRESERVE ROWS"
            )
            first.execute("INSERT INTO b09_session_rows VALUES (%s)", ("first",))

        with second.transaction():
            assert second.execute(
                "SELECT to_regclass('pg_temp.b09_session_rows')"
            ).fetchone() == (None,)
            second.execute(
                "CREATE TEMPORARY TABLE b09_session_rows (value text NOT NULL) "
                "ON COMMIT PRESERVE ROWS"
            )
            second.execute("INSERT INTO b09_session_rows VALUES (%s)", ("second",))

        with first.transaction():
            assert first.execute("SELECT value FROM b09_session_rows").fetchall() == [
                ("first",)
            ]
        with second.transaction():
            assert second.execute("SELECT value FROM b09_session_rows").fetchall() == [
                ("second",)
            ]

    with postgres_server.connect() as fresh:
        with fresh.transaction():
            assert fresh.execute(
                "SELECT to_regclass('pg_temp.b09_session_rows')"
            ).fetchone() == (None,)


def test_unavailable_postgres_fails_with_connection_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PGSERVICE", raising=False)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reserved_port:
        reserved_port.bind(("127.0.0.1", 0))
        port = reserved_port.getsockname()[1]

        with pytest.raises(
            psycopg.OperationalError, match="(?i)connection refused"
        ) as error:
            with psycopg.connect(
                host="127.0.0.1",
                hostaddr="127.0.0.1",
                port=port,
                user="synthetic_unavailable",
                password="synthetic_unavailable",
                dbname="postgres",
                connect_timeout=1,
                sslmode="disable",
            ):
                pytest.fail("A bound, non-listening socket must not accept PostgreSQL")

        assert "127.0.0.1" in str(error.value)
        assert f"port {port}" in str(error.value)
