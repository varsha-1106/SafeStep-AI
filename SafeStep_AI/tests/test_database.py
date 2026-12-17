"""Behaviour both database backends must share, plus Postgres specifics."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import config
import database.database as database_module
from database.database import DatabaseManager

READING = dict.fromkeys(("heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz"), 1.23456789012)


def _fill(db: DatabaseManager) -> int:
    uid = db.create_user("O'Brien? 100%", age=None)
    db.insert_sensor_readings_batch(uid, "s", "SIMULATION", "Normal Walking", [READING] * 3)
    db.insert_prediction(uid, "SIMULATION", "Normal Walking", 0, 0.9, 0.1, 0.9, "NORMAL", 0, 0.1, "ok? 5%", 1.0)
    db.insert_alert(uid, "SIMULATION", "HIGH", 91.5, 0.9, "RISK CONFIRMED", READING, "BUZZ")
    db.save_calibration_profile(uid, {"heel": 1.0}, {"heel": 0.1}, 100, 5.0)
    db.insert_training_record("rf", "Synthetic", 10, 3, 0.9, 0.9, 0.9, 0.9, [[1, 0], [0, 1]], {"heel": 1.0})
    return uid


def test_crud_round_trip_and_cascade(open_database) -> None:
    db = open_database()
    uid = _fill(db)
    assert db.get_user(uid)["name"] == "O'Brien? 100%"
    readings = db.get_recent_sensor_readings(uid)
    assert len(readings) == 3 and readings[0]["heel"] == READING["heel"]  # full double precision
    assert db.get_predictions(uid)[0]["explanation"] == "ok? 5%"
    assert db.get_active_calibration(uid)["baseline_mean"] == {"heel": 1.0}
    assert db.get_latest_training_record()["confusion_matrix"] == [[1, 0], [0, 1]]
    assert db.acknowledge_alerts([]) == 0
    assert db.acknowledge_all_alerts(uid) == 1
    db.update_setting("risk_threshold", "61")
    assert open_database().get_settings()["risk_threshold"] == "61"  # a restart keeps settings

    db.delete_user(uid)
    assert db.get_recent_sensor_readings(uid) == [] and db.get_alerts(uid) == []


def test_multi_statement_write_rolls_back(open_database) -> None:
    db = open_database()
    with pytest.raises(RuntimeError):
        with db.connect(atomic=True) as conn:
            conn.execute("UPDATE users SET name = ?", ("changed",))
            raise RuntimeError
    assert all(u["name"] != "changed" for u in db.list_users())


def test_backup_is_a_complete_sqlite_file(open_database, tmp_path) -> None:
    db = open_database()
    _fill(db)
    path = db.export_backup_file(tmp_path / "out" / "backup.db")
    restored = DatabaseManager(db_path=path)
    assert restored.list_users() == db.list_users()
    assert restored.get_alerts() == db.get_alerts()
    assert restored.get_recent_sensor_readings() == db.get_recent_sensor_readings()


def test_concurrent_first_start_seeds_once(postgres_url) -> None:
    with ThreadPoolExecutor(max_workers=6) as pool:
        dbs = list(pool.map(lambda _: DatabaseManager(url=postgres_url), range(6)))
    assert [len(db.list_users()) for db in dbs] == [2] * 6
    for db in dbs:
        db._postgres.close()


def test_postgres_trims_raw_samples_only(postgres_url, monkeypatch) -> None:
    monkeypatch.setattr(database_module, "POSTGRES_MAX_SENSOR_READINGS", 5)
    db = DatabaseManager(url=postgres_url)
    uid = _fill(db)
    db.insert_sensor_readings_batch(uid, "s", "SIMULATION", "Normal Walking", [READING] * 20)
    assert len(db.get_recent_sensor_readings(uid)) == 5
    assert len(db.get_predictions(uid)) == 1
    db._postgres.close()


def test_unreachable_postgres_raises_instead_of_using_sqlite(tmp_path, monkeypatch) -> None:
    pytest.importorskip("psycopg")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "fallback.db")
    monkeypatch.setattr(config, "database_url", lambda: "postgresql://u:p@127.0.0.1:1/db?connect_timeout=2")
    with pytest.raises(Exception, match="connection"):
        DatabaseManager()
    assert not (tmp_path / "fallback.db").exists()


def test_database_url_selection(monkeypatch) -> None:
    monkeypatch.undo()  # use the real function, which the autouse fixture replaces
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("SAFESTEP_DB_PATH", raising=False)
        mp.delenv("DATABASE_URL", raising=False)
        assert config.database_url() is None
        mp.setenv("DATABASE_URL", " postgresql://x ")
        assert config.database_url() == "postgresql://x"
        mp.setenv("SAFESTEP_DB_PATH", "scratch.db")
        assert config.database_url() is None
