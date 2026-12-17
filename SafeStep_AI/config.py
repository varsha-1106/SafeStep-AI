"""Central configuration for SafeStep AI platform."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
DATABASE_DIR = BASE_DIR / "database"
ASSETS_DIR = BASE_DIR / "assets"

# SAFESTEP_DB_PATH lets a demo or browser check run against a scratch copy of the database.
DB_PATH = Path(os.environ.get("SAFESTEP_DB_PATH") or DATA_DIR / "safestep_ai.db")


def database_url() -> str | None:
    """Postgres URL, or None for local SQLite.

    Streamlit exposes top-level secrets as environment variables, so DATABASE_URL can be
    set in the Community Cloud secrets. An explicit SAFESTEP_DB_PATH wins over it.
    """
    if os.environ.get("SAFESTEP_DB_PATH"):
        return None
    return (os.environ.get("DATABASE_URL") or "").strip() or None


SCHEMA_PATH = DATABASE_DIR / "schema.sql"
MODEL_PATH = MODELS_DIR / "random_forest_model.joblib"
MODEL_METADATA_PATH = MODELS_DIR / "model_metadata.json"
SAMPLE_DATA_PATH = DATA_DIR / "sample_sensor_data.csv"
LOGO_PATH = ASSETS_DIR / "logo.png"

APP_NAME = "SafeStep AI"
APP_TITLE = "Adaptive AI-Based Smart Safety Footwear for Early Slip-Risk Detection and Personalized Hazard Warning"
APP_VERSION = "1.0.0-prototype"

# Intended hardware & software sampling defaults
HARDWARE_TARGET_HZ = 50
DEFAULT_SIMULATION_HZ = 20
WINDOW_SIZE_SAMPLES = 25          # 0.5 s at 50 Hz (or 1.25 s at 20 Hz)
WINDOW_STEP_SAMPLES = 10
HISTORY_BUFFER_SIZE = 300

# Sensor normalization & physical limits
FSR_MAX_KPA = 400.0               # Max simulated plantar pressure in kPa (mapped from 12-bit ADC 0-4095)
ACCEL_GRAVITY = 9.81
EPSILON = 1e-6

# Uncertainty & risk decision defaults
DEFAULT_CONFIDENCE_THRESHOLD = 0.70
DEFAULT_RISK_THRESHOLD = 0.60
DEFAULT_CONSECUTIVE_WINDOWS = 3
ALERT_COOLDOWN_SECONDS = 8.0

# Reproducibility
RANDOM_SEED = 42

# Simulation scenarios
SIMULATION_SCENARIOS = [
    "Normal Walking",
    "Unusual Pressure Distribution",
    "Unstable Walking Pattern",
    "Sudden Movement",
    "Irregular Gait Pattern",
]

# Guided demo: loops steady walking -> slip -> recovery. Not a training scenario; every
# sample keeps the label of the gait that produced it. Values are samples per phase
# (a live tick takes 10 samples, so about 7 s each). The slip stays shorter than the 8 s
# alert cooldown, so each one raises a single alert and a single stumble.
DEMO_SCENARIO = "Demo: walk, slip, recover"
DEMO_PHASES = [("Normal Walking", 60), ("Unstable Walking Pattern", 60)]

# AdaptiveFit states (software representation of planned mechanical system)
ADAPTIVE_FIT_STATES = {
    "Small": {
        "length_offset_mm": -6.0,
        "width_offset_mm": -3.0,
        "lock_notch": "Notch A (Compact)",
        "description": "Retracted sliding sole rail for snug lateral and longitudinal support.",
    },
    "Medium": {
        "length_offset_mm": 0.0,
        "width_offset_mm": 0.0,
        "lock_notch": "Notch B (Standard)",
        "description": "Neutral mechanical sole position matching baseline shoe configuration.",
    },
    "Large": {
        "length_offset_mm": 8.0,
        "width_offset_mm": 4.5,
        "lock_notch": "Notch C (Expanded)",
        "description": "Extended sliding sole rail accommodating foot swelling or thicker socks.",
    },
}

# Feature column names (shared consistently across training, calibration, and inference)
BASE_FEATURE_NAMES = [
    "heel_mean",
    "mid_mean",
    "toe_mean",
    "pressure_mean",
    "pressure_std",
    "pressure_max",
    "pressure_rms",
    "heel_to_toe_ratio",
    "heel_share",
    "mid_share",
    "toe_share",
    "cop_shift",
    "accel_mag_mean",
    "accel_mag_std",
    "gyro_mag_mean",
    "gyro_mag_std",
    "jerk_rms",
]

PERSONALIZED_FEATURE_NAMES = [
    "z_pressure_mean",
    "z_pressure_std",
    "z_heel_to_toe_ratio",
    "z_cop_shift",
    "z_accel_mag_mean",
    "z_accel_mag_std",
    "z_gyro_mag_mean",
    "z_jerk_rms",
    "personalized_deviation_index",
]

ALL_FEATURE_NAMES = BASE_FEATURE_NAMES + PERSONALIZED_FEATURE_NAMES
