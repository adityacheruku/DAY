"""PostgreSQL persistence adapter and explicit migration runner."""

from day_backend.adapters.postgres.migrations import (
    DEFAULT_MIGRATIONS_DIR,
    MigrationChecksumMismatchError,
    MigrationError,
    MigrationReport,
    apply_migrations,
)
from day_backend.adapters.postgres.repository import (
    PgConnection,
    PostgresMeetupUnitOfWork,
    provision_fixture_plan,
)

__all__ = [
    "DEFAULT_MIGRATIONS_DIR",
    "MigrationChecksumMismatchError",
    "MigrationError",
    "MigrationReport",
    "PgConnection",
    "PostgresMeetupUnitOfWork",
    "apply_migrations",
    "provision_fixture_plan",
]
