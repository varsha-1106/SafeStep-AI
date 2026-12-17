"""Shared fixtures. Set SAFESTEP_TEST_DATABASE_URL to also run the database tests on Postgres."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config
from database.database import DatabaseManager

TEST_URL = os.environ.get("SAFESTEP_TEST_DATABASE_URL")


@pytest.fixture(autouse=True)
def _never_use_the_configured_database(monkeypatch):
    """Tests must not write to whatever DATABASE_URL or secrets.toml points at."""
    monkeypatch.setattr(config, "database_url", lambda: None)


@pytest.fixture
def postgres_url():
    """A URL bound to a throwaway schema, dropped afterwards."""
    if not TEST_URL:
        pytest.skip("SAFESTEP_TEST_DATABASE_URL is not set")
    import psycopg
    from psycopg.conninfo import make_conninfo

    schema = f"safestep_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    yield make_conninfo(TEST_URL, options=f"-csearch_path={schema}")
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture(params=["sqlite", "postgres"])
def open_database(request, tmp_path):
    """Call it to open the test database; call it again to simulate an app restart."""
    if request.param == "sqlite":
        yield lambda: DatabaseManager(db_path=tmp_path / "test_safestep.db")
        return
    url = request.getfixturevalue("postgres_url")
    opened = []

    def _open():
        opened.append(DatabaseManager(url=url))
        return opened[-1]

    yield _open
    for db in opened:
        db._postgres.close()
