"""Database initialization and CRUD operations for SafeStep AI (SQLite or Postgres)."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import config


# Raw samples arrive many times a second and hosted storage is limited, so Postgres keeps
# only about this many of the newest ones. Predictions and alerts are never trimmed.
POSTGRES_MAX_SENSOR_READINGS = 200_000

# Parents before children, for copying into a backup.
TABLES = (
    "users",
    "calibration_profiles",
    "foot_measurements",
    "sensor_readings",
    "prediction_history",
    "alert_history",
    "model_training_history",
    "system_settings",
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _insert_id(conn: Any, sql: str, params: Any) -> int:
    """Run an INSERT ... RETURNING <key> AS id. All rows are fetched so SQLite can commit."""
    return int(conn.execute(sql, params).fetchall()[0]["id"])


class DatabaseManager:
    """Thread-safe database manager with schema bootstrap and CRUD methods.

    An explicit db_path always means SQLite. Otherwise DATABASE_URL selects Postgres, and
    without it the app uses the local SQLite file. If the Postgres URL is set but fails,
    the error is raised: falling back to SQLite would silently lose data.
    """

    def __init__(self, db_path: Path | str | None = None, url: str | None = None) -> None:
        if db_path is None and url is None:
            url = config.database_url()
        self.is_postgres = bool(url)
        self._postgres = None
        # Resolve the path at call time so tests can point config.DB_PATH at a temporary file.
        self.db_path = Path(config.DB_PATH if db_path is None else db_path)
        self._init_lock = threading.Lock()
        if url:
            from database.postgres import PostgresBackend

            self._postgres = PostgresBackend(url)
        with self._init_lock:
            self.initialize_database()

    @contextmanager
    def connect(self, atomic: bool = False) -> Iterator[Any]:
        """Yield a connection. Pass atomic=True when several statements must succeed together."""
        if self._postgres is not None:
            with self._postgres.connect(atomic) as conn:
                yield conn
            return
        # The app caches one manager per process, so the file can disappear under it
        # (a redeploy that removes data/, for example). Rebuild it instead of failing.
        # The lock keeps other threads out until the schema and defaults are in place.
        with self._init_lock:
            if not self.db_path.exists():
                self.initialize_database()
        with self._open() as conn:
            yield conn

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize_database(self) -> None:
        schema_sql = config.SCHEMA_PATH.read_text(encoding="utf-8")
        if self._postgres is not None:
            self._postgres.initialize(schema_sql, self._seed_defaults)
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as conn:
            conn.executescript(schema_sql)
            self._seed_defaults(conn)

    def _seed_defaults(self, conn: Any) -> None:
        now = _now_iso()
        default_settings = {
            "operating_mode": "SIMULATION",
            "confidence_threshold": str(config.DEFAULT_CONFIDENCE_THRESHOLD),
            "risk_threshold": str(config.DEFAULT_RISK_THRESHOLD),
            "consecutive_windows": str(config.DEFAULT_CONSECUTIVE_WINDOWS),
            "sampling_hz": str(config.DEFAULT_SIMULATION_HZ),
            "serial_baudrate": "115200",
        }
        for key, val in default_settings.items():
            conn.execute(
                """
                INSERT INTO system_settings (setting_key, setting_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT (setting_key) DO NOTHING
                """,
                (key, val, now),
            )

        existing_users = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        if existing_users == 0:
            demo_users = [
                ("Alex Mercer (Demo)", 24, 270.0, 100.0, 42.5, "Medium", "Balanced Support"),
                ("Priya Nair (Demo)", 22, 245.0, 91.0, 38.5, "Small", "Snug Stability"),
            ]
            for name, age, fl, fw, eu, fit_state, fit_pref in demo_users:
                new_id = _insert_id(
                    conn,
                    """
                    INSERT INTO users (
                        name, age, foot_length_mm, foot_width_mm, shoe_size_eu,
                        fit_state, fit_preference, calibration_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Not Calibrated', ?, ?)
                    RETURNING user_id AS id
                    """,
                    (name, age, fl, fw, eu, fit_state, fit_pref, now, now),
                )
                uid = new_id
                notch = config.ADAPTIVE_FIT_STATES[fit_state]["lock_notch"]
                conn.execute(
                    """
                    INSERT INTO foot_measurements (
                        user_id, foot_length_mm, foot_width_mm, shoe_size_eu,
                        adjustment_state, recommended_state, lock_notch, notes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, fl, fw, eu, fit_state, fit_state, notch, "Initial demo fit profile", now),
                )

    # ------------------------------------------------------------------
    # Users CRUD
    # ------------------------------------------------------------------
    def list_users(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY user_id ASC").fetchall()
            return [dict(r) for r in rows]

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
            return dict(row) if row else None

    def create_user(
        self,
        name: str,
        age: int | None = None,
        foot_length_mm: float = 265.0,
        foot_width_mm: float = 98.0,
        shoe_size_eu: float = 42.0,
        fit_state: str = "Medium",
        fit_preference: str = "Balanced Support",
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("User name cannot be empty.")
        if foot_length_mm <= 100 or foot_width_mm <= 40:
            raise ValueError("Foot dimensions must be realistic positive values in millimetres.")
        if fit_state not in config.ADAPTIVE_FIT_STATES:
            fit_state = "Medium"

        now = _now_iso()
        with self.connect(atomic=True) as conn:
            new_id = _insert_id(
                conn,
                """
                INSERT INTO users (
                    name, age, foot_length_mm, foot_width_mm, shoe_size_eu,
                    fit_state, fit_preference, calibration_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Not Calibrated', ?, ?)
                RETURNING user_id AS id
                """,
                (clean_name, age, float(foot_length_mm), float(foot_width_mm), float(shoe_size_eu), fit_state, fit_preference, now, now),
            )
            uid = new_id
            notch = config.ADAPTIVE_FIT_STATES[fit_state]["lock_notch"]
            conn.execute(
                """
                INSERT INTO foot_measurements (
                    user_id, foot_length_mm, foot_width_mm, shoe_size_eu,
                    adjustment_state, recommended_state, lock_notch, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (uid, float(foot_length_mm), float(foot_width_mm), float(shoe_size_eu), fit_state, fit_state, notch, "Initial profile created", now),
            )
            return uid

    def update_user(
        self,
        user_id: int,
        name: str,
        age: int | None,
        foot_length_mm: float,
        foot_width_mm: float,
        shoe_size_eu: float,
        fit_preference: str,
    ) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("User name cannot be empty.")
        now = _now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET name = ?, age = ?, foot_length_mm = ?, foot_width_mm = ?,
                    shoe_size_eu = ?, fit_preference = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (clean_name, age, float(foot_length_mm), float(foot_width_mm), float(shoe_size_eu), fit_preference, now, int(user_id)),
            )

    def delete_user(self, user_id: int) -> None:
        with self.connect(atomic=True) as conn:
            total = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
            if total <= 1:
                raise ValueError("Cannot delete the last remaining user profile.")
            conn.execute("DELETE FROM users WHERE user_id = ?", (int(user_id),))

    # ------------------------------------------------------------------
    # Calibration profiles
    # ------------------------------------------------------------------
    def save_calibration_profile(
        self,
        user_id: int,
        baseline_mean: dict[str, float],
        baseline_std: dict[str, float],
        sample_count: int,
        duration_sec: float,
    ) -> int:
        now = _now_iso()
        with self.connect(atomic=True) as conn:
            conn.execute("UPDATE calibration_profiles SET is_active = 0 WHERE user_id = ?", (int(user_id),))
            new_id = _insert_id(
                conn,
                """
                INSERT INTO calibration_profiles (
                    user_id, baseline_mean_json, baseline_std_json,
                    sample_count, duration_sec, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?)
                RETURNING calibration_id AS id
                """,
                (
                    int(user_id),
                    json.dumps(baseline_mean),
                    json.dumps(baseline_std),
                    int(sample_count),
                    float(duration_sec),
                    now,
                ),
            )
            conn.execute(
                "UPDATE users SET calibration_status = 'Calibrated', updated_at = ? WHERE user_id = ?",
                (now, int(user_id)),
            )
            return new_id

    def get_active_calibration(self, user_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM calibration_profiles
                WHERE user_id = ? AND is_active = 1
                ORDER BY calibration_id DESC LIMIT 1
                """,
                (int(user_id),),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["baseline_mean"] = json.loads(item["baseline_mean_json"])
            item["baseline_std"] = json.loads(item["baseline_std_json"])
            return item

    def get_calibration_history(self, user_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM calibration_profiles
                WHERE user_id = ?
                ORDER BY calibration_id DESC
                """,
                (int(user_id),),
            ).fetchall()
            results = []
            for r in rows:
                d = dict(r)
                d["baseline_mean"] = json.loads(d["baseline_mean_json"])
                d["baseline_std"] = json.loads(d["baseline_std_json"])
                results.append(d)
            return results

    # ------------------------------------------------------------------
    # AdaptiveFit / Foot measurements
    # ------------------------------------------------------------------
    def record_fit_configuration(
        self,
        user_id: int,
        foot_length_mm: float,
        foot_width_mm: float,
        shoe_size_eu: float,
        adjustment_state: str,
        recommended_state: str,
        lock_notch: str,
        notes: str = "",
    ) -> int:
        now = _now_iso()
        with self.connect(atomic=True) as conn:
            conn.execute(
                """
                UPDATE users
                SET foot_length_mm = ?, foot_width_mm = ?, shoe_size_eu = ?,
                    fit_state = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (float(foot_length_mm), float(foot_width_mm), float(shoe_size_eu), adjustment_state, now, int(user_id)),
            )
            new_id = _insert_id(
                conn,
                """
                INSERT INTO foot_measurements (
                    user_id, foot_length_mm, foot_width_mm, shoe_size_eu,
                    adjustment_state, recommended_state, lock_notch, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING record_id AS id
                """,
                (
                    int(user_id),
                    float(foot_length_mm),
                    float(foot_width_mm),
                    float(shoe_size_eu),
                    adjustment_state,
                    recommended_state,
                    lock_notch,
                    notes,
                    now,
                ),
            )
            return new_id

    def get_fit_history(self, user_id: int, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM foot_measurements
                WHERE user_id = ?
                ORDER BY record_id DESC LIMIT ?
                """,
                (int(user_id), int(limit)),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Sensor readings
    # ------------------------------------------------------------------
    def insert_sensor_readings_batch(
        self,
        user_id: int,
        session_id: str,
        source_mode: str,
        scenario: str,
        readings: list[dict[str, Any]],
    ) -> None:
        if not readings:
            return
        with self.connect(atomic=True) as conn:
            conn.executemany(
                """
                INSERT INTO sensor_readings (
                    user_id, session_id, timestamp, source_mode, scenario,
                    heel, mid, toe, ax, ay, az, gx, gy, gz
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        int(user_id),
                        session_id,
                        str(r.get("timestamp", _now_iso())),
                        source_mode,
                        str(r.get("scenario", scenario)),
                        float(r["heel"]),
                        float(r["mid"]),
                        float(r["toe"]),
                        float(r["ax"]),
                        float(r["ay"]),
                        float(r["az"]),
                        float(r["gx"]),
                        float(r["gy"]),
                        float(r["gz"]),
                    )
                    for r in readings
                ],
            )
            if self.is_postgres:
                conn.execute(
                    "DELETE FROM sensor_readings WHERE reading_id <= (SELECT MAX(reading_id) FROM sensor_readings) - ?",
                    (POSTGRES_MAX_SENSOR_READINGS,),
                )

    def get_recent_sensor_readings(self, user_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    "SELECT * FROM sensor_readings WHERE user_id = ? ORDER BY reading_id DESC LIMIT ?",
                    (int(user_id), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM sensor_readings ORDER BY reading_id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            return [dict(r) for r in reversed(rows)]

    # ------------------------------------------------------------------
    # Prediction history
    # ------------------------------------------------------------------
    def insert_prediction(
        self,
        user_id: int,
        source_mode: str,
        scenario: str,
        predicted_class: int,
        normal_prob: float,
        risk_prob: float,
        confidence: float,
        decision_status: str,
        consecutive_count: int,
        deviation_index: float,
        explanation: str,
        processing_time_ms: float,
        timestamp: str | None = None,
    ) -> int:
        ts = timestamp or _now_iso()
        with self.connect() as conn:
            new_id = _insert_id(
                conn,
                """
                INSERT INTO prediction_history (
                    user_id, timestamp, source_mode, scenario, predicted_class,
                    normal_prob, risk_prob, confidence, decision_status,
                    consecutive_count, deviation_index, explanation, processing_time_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING prediction_id AS id
                """,
                (
                    int(user_id),
                    ts,
                    source_mode,
                    scenario,
                    int(predicted_class),
                    float(normal_prob),
                    float(risk_prob),
                    float(confidence),
                    decision_status,
                    int(consecutive_count),
                    float(deviation_index),
                    explanation,
                    float(processing_time_ms),
                ),
            )
            return new_id

    def get_predictions(self, user_id: int | None = None, limit: int = 500) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT p.*, u.name AS user_name
                    FROM prediction_history p
                    JOIN users u ON u.user_id = p.user_id
                    WHERE p.user_id = ?
                    ORDER BY p.prediction_id DESC LIMIT ?
                    """,
                    (int(user_id), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT p.*, u.name AS user_name
                    FROM prediction_history p
                    JOIN users u ON u.user_id = p.user_id
                    ORDER BY p.prediction_id DESC LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Alert history
    # ------------------------------------------------------------------
    def insert_alert(
        self,
        user_id: int,
        source_mode: str,
        severity: str,
        risk_score: float,
        confidence: float,
        decision_status: str,
        sensor_snapshot: dict[str, float],
        vibration_command: str,
        vibration_duration_ms: int = 400,
        notes: str = "",
        timestamp: str | None = None,
    ) -> int:
        ts = timestamp or _now_iso()
        with self.connect() as conn:
            new_id = _insert_id(
                conn,
                """
                INSERT INTO alert_history (
                    user_id, timestamp, source_mode, severity, risk_score, confidence,
                    decision_status, heel, mid, toe, ax, ay, az, gx, gy, gz,
                    vibration_command, vibration_duration_ms, acknowledged, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                RETURNING alert_id AS id
                """,
                (
                    int(user_id),
                    ts,
                    source_mode,
                    severity,
                    float(risk_score),
                    float(confidence),
                    decision_status,
                    float(sensor_snapshot.get("heel", 0.0)),
                    float(sensor_snapshot.get("mid", 0.0)),
                    float(sensor_snapshot.get("toe", 0.0)),
                    float(sensor_snapshot.get("ax", 0.0)),
                    float(sensor_snapshot.get("ay", 0.0)),
                    float(sensor_snapshot.get("az", 9.81)),
                    float(sensor_snapshot.get("gx", 0.0)),
                    float(sensor_snapshot.get("gy", 0.0)),
                    float(sensor_snapshot.get("gz", 0.0)),
                    vibration_command,
                    int(vibration_duration_ms),
                    notes,
                ),
            )
            return new_id

    def get_alerts(
        self,
        user_id: int | None = None,
        severity: str | None = None,
        acknowledged: int | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT a.*, u.name AS user_name
            FROM alert_history a
            JOIN users u ON u.user_id = a.user_id
            WHERE 1=1
        """
        params: list[Any] = []
        if user_id is not None:
            query += " AND a.user_id = ?"
            params.append(int(user_id))
        if severity and severity != "All":
            query += " AND a.severity = ?"
            params.append(severity)
        if acknowledged is not None:
            query += " AND a.acknowledged = ?"
            params.append(int(acknowledged))
        query += " ORDER BY a.alert_id DESC LIMIT ?"
        params.append(int(limit))

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def acknowledge_alert(self, alert_id: int) -> None:
        self.acknowledge_alerts([alert_id])

    def acknowledge_alerts(self, alert_ids: list[int]) -> int:
        if not alert_ids:
            return 0
        now = _now_iso()
        with self.connect(atomic=True) as conn:
            cur = conn.executemany(
                "UPDATE alert_history SET acknowledged = 1, acknowledged_at = ? WHERE alert_id = ? AND acknowledged = 0",
                [(now, int(alert_id)) for alert_id in alert_ids],
            )
            return int(cur.rowcount)

    def acknowledge_all_alerts(self, user_id: int | None = None) -> int:
        now = _now_iso()
        with self.connect() as conn:
            if user_id is not None:
                cur = conn.execute(
                    "UPDATE alert_history SET acknowledged = 1, acknowledged_at = ? WHERE acknowledged = 0 AND user_id = ?",
                    (now, int(user_id)),
                )
            else:
                cur = conn.execute(
                    "UPDATE alert_history SET acknowledged = 1, acknowledged_at = ? WHERE acknowledged = 0",
                    (now,),
                )
            return int(cur.rowcount)

    # ------------------------------------------------------------------
    # Model training history
    # ------------------------------------------------------------------
    def insert_training_record(
        self,
        model_name: str,
        dataset_type: str,
        n_samples: int,
        n_features: int,
        accuracy: float,
        precision_score: float,
        recall_score: float,
        f1_score: float,
        confusion_matrix: list[list[int]],
        feature_importances: dict[str, float],
        trained_at: str | None = None,
    ) -> int:
        ts = trained_at or _now_iso()
        with self.connect() as conn:
            new_id = _insert_id(
                conn,
                """
                INSERT INTO model_training_history (
                    model_name, dataset_type, n_samples, n_features,
                    accuracy, precision_score, recall_score, f1_score,
                    confusion_matrix_json, feature_importances_json, trained_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING training_id AS id
                """,
                (
                    model_name,
                    dataset_type,
                    int(n_samples),
                    int(n_features),
                    float(accuracy),
                    float(precision_score),
                    float(recall_score),
                    float(f1_score),
                    json.dumps(confusion_matrix),
                    json.dumps(feature_importances),
                    ts,
                ),
            )
            return new_id

    def get_latest_training_record(self) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM model_training_history ORDER BY training_id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["confusion_matrix"] = json.loads(d["confusion_matrix_json"])
            d["feature_importances"] = json.loads(d["feature_importances_json"])
            return d

    def get_training_history(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM model_training_history ORDER BY training_id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["confusion_matrix"] = json.loads(d["confusion_matrix_json"])
                d["feature_importances"] = json.loads(d["feature_importances_json"])
                out.append(d)
            return out

    # ------------------------------------------------------------------
    # Settings & Backup
    # ------------------------------------------------------------------
    def get_settings(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT setting_key, setting_value FROM system_settings").fetchall()
            return {r["setting_key"]: r["setting_value"] for r in rows}

    def update_setting(self, key: str, value: str) -> None:
        now = _now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO system_settings (setting_key, setting_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value, updated_at = excluded.updated_at
                """,
                (key, str(value), now),
            )

    def create_backup_bytes(self) -> bytes:
        """The whole database as a SQLite file, whichever backend is in use."""
        if not self.is_postgres:
            return self.db_path.read_bytes()
        backup = sqlite3.connect(":memory:")
        try:
            backup.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
            with self.connect(atomic=True) as conn:
                for table in TABLES:
                    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                    if rows:
                        columns = list(rows[0])
                        backup.executemany(
                            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                            [tuple(row[c] for c in columns) for row in rows],
                        )
            backup.commit()
            return backup.serialize()
        finally:
            backup.close()

    def export_backup_file(self, target_path: Path | str) -> Path:
        dst = Path(target_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(self.create_backup_bytes())
        return dst
