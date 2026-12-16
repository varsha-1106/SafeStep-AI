-- SafeStep AI SQLite Database Schema
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    age INTEGER,
    foot_length_mm REAL NOT NULL DEFAULT 265.0,
    foot_width_mm REAL NOT NULL DEFAULT 98.0,
    shoe_size_eu REAL NOT NULL DEFAULT 42.0,
    fit_state TEXT NOT NULL DEFAULT 'Medium',
    fit_preference TEXT NOT NULL DEFAULT 'Balanced Support',
    calibration_status TEXT NOT NULL DEFAULT 'Not Calibrated',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calibration_profiles (
    calibration_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    baseline_mean_json TEXT NOT NULL,
    baseline_std_json TEXT NOT NULL,
    sample_count INTEGER NOT NULL,
    duration_sec REAL NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS foot_measurements (
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    foot_length_mm REAL NOT NULL,
    foot_width_mm REAL NOT NULL,
    shoe_size_eu REAL NOT NULL,
    adjustment_state TEXT NOT NULL,
    recommended_state TEXT NOT NULL,
    lock_notch TEXT NOT NULL,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    session_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    source_mode TEXT NOT NULL,
    scenario TEXT NOT NULL,
    heel REAL NOT NULL,
    mid REAL NOT NULL,
    toe REAL NOT NULL,
    ax REAL NOT NULL,
    ay REAL NOT NULL,
    az REAL NOT NULL,
    gx REAL NOT NULL,
    gy REAL NOT NULL,
    gz REAL NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS prediction_history (
    prediction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    source_mode TEXT NOT NULL,
    scenario TEXT NOT NULL,
    predicted_class INTEGER NOT NULL,
    normal_prob REAL NOT NULL,
    risk_prob REAL NOT NULL,
    confidence REAL NOT NULL,
    decision_status TEXT NOT NULL,
    consecutive_count INTEGER NOT NULL DEFAULT 0,
    deviation_index REAL NOT NULL DEFAULT 0.0,
    explanation TEXT NOT NULL,
    processing_time_ms REAL NOT NULL DEFAULT 0.0,
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS alert_history (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    source_mode TEXT NOT NULL,
    severity TEXT NOT NULL,
    risk_score REAL NOT NULL,
    confidence REAL NOT NULL,
    decision_status TEXT NOT NULL,
    heel REAL NOT NULL,
    mid REAL NOT NULL,
    toe REAL NOT NULL,
    ax REAL NOT NULL,
    ay REAL NOT NULL,
    az REAL NOT NULL,
    gx REAL NOT NULL,
    gy REAL NOT NULL,
    gz REAL NOT NULL,
    vibration_command TEXT NOT NULL,
    vibration_duration_ms INTEGER NOT NULL DEFAULT 400,
    acknowledged INTEGER NOT NULL DEFAULT 0,
    acknowledged_at TEXT,
    notes TEXT DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS model_training_history (
    training_id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_name TEXT NOT NULL,
    dataset_type TEXT NOT NULL,
    n_samples INTEGER NOT NULL,
    n_features INTEGER NOT NULL,
    accuracy REAL NOT NULL,
    precision_score REAL NOT NULL,
    recall_score REAL NOT NULL,
    f1_score REAL NOT NULL,
    confusion_matrix_json TEXT NOT NULL,
    feature_importances_json TEXT NOT NULL,
    trained_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS system_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sensor_readings_user_ts ON sensor_readings (user_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_predictions_user_ts ON prediction_history (user_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_user_ts ON alert_history (user_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_calibration_user ON calibration_profiles (user_id, is_active);
