"""Explicit, transactional Stage 9B migration. Never called during application startup."""

from postgres_driver import Database
from schema import _validate_core_constraints, _overlap_constraint_state

VERSION = "9b_statuses"


def migrate_status(database: Database, *, allow_production: bool = False, backup_verified: bool = False) -> bool:
    """Upgrade a validated Stage 8 schema; return False when already applied."""
    if database.expected_database != database.config.name or database.config.port != 5433:
        raise RuntimeError("Migration requires an explicit database identity and port 5433")
    if database.config.name != "table_reserve_test" and not (allow_production and backup_verified):
        raise RuntimeError("Production migration requires explicit authorization and verified backup")
    with database.transaction() as cursor:
        database.execute(cursor, "SELECT current_database(), inet_server_port()")
        actual_name, actual_port = cursor.fetchone()
        if actual_name != database.config.name or actual_port != 5433:
            raise RuntimeError("Migration connection identity differs from approved target")
        database.execute(cursor, "SELECT pg_advisory_xact_lock(9173009)")
        database.execute(cursor, """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        database.execute(cursor, "SELECT 1 FROM schema_migrations WHERE version = %s", (VERSION,))
        if cursor.fetchone():
            _validate_core_constraints(database, cursor)
            _, valid = _overlap_constraint_state(database, cursor)
            if not valid:
                raise RuntimeError("Invalid migrated overlap constraint")
            return False
        database.execute(cursor, "LOCK TABLE bookings IN ACCESS EXCLUSIVE MODE")
        database.execute(cursor, "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'status'")
        if cursor.fetchone():
            _validate_core_constraints(database, cursor)
            _, valid = _overlap_constraint_state(database, cursor)
            if not valid:
                raise RuntimeError("Unversioned status schema requires manual review")
            database.execute(cursor, "INSERT INTO schema_migrations (version) VALUES (%s)", (VERSION,))
            return False
        database.execute(cursor, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'bookings'::regclass AND conname = 'bookings_no_overlap'")
        row = cursor.fetchone()
        if row is None or "EXCLUDE USING gist" not in row[0] or "tstzrange(start_at, end_at, '[)'" not in row[0]:
            raise RuntimeError("Legacy overlap constraint differs from expected schema")
        database.execute(cursor, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'bookings'::regclass AND conname = 'bookings_exact_unique'")
        row = cursor.fetchone()
        if row is None or row[0] != "UNIQUE (table_id, start_at, end_at)":
            raise RuntimeError("Legacy exact unique constraint differs from expected schema")
        database.execute(cursor, "ALTER TABLE bookings ADD COLUMN status TEXT NOT NULL DEFAULT 'CONFIRMED'")
        database.execute(cursor, "ALTER TABLE bookings ADD CONSTRAINT bookings_status_check CHECK (status IN ('PENDING', 'CONFIRMED', 'SEATED', 'COMPLETED', 'CANCELLED', 'NO_SHOW'))")
        database.execute(cursor, "ALTER TABLE bookings DROP CONSTRAINT bookings_exact_unique")
        database.execute(cursor, "ALTER TABLE bookings DROP CONSTRAINT bookings_no_overlap")
        database.execute(cursor, """ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
            EXCLUDE USING gist (table_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&)
            WHERE (status IN ('PENDING', 'CONFIRMED', 'SEATED'))""")
        _validate_core_constraints(database, cursor)
        _, valid = _overlap_constraint_state(database, cursor)
        if not valid:
            raise RuntimeError("Migrated overlap constraint invalid")
        database.execute(cursor, "INSERT INTO schema_migrations (version) VALUES (%s)", (VERSION,))
        return True
