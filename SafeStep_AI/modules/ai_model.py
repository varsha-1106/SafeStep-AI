"""AI/ML inference engine loading the persisted Random Forest model."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

import config
from database.database import DatabaseManager
from models.train_model import train_and_save_model
from modules.calibration import default_calibration
from modules.feature_extraction import extract_window_features


class SlipRiskModel:
    """Wraps the Joblib Random Forest model and computes real-time predictions."""

    def __init__(self, model_path: Path | str = config.MODEL_PATH) -> None:
        self.model_path = Path(model_path)
        self.model: Any = None
        self.metadata: dict[str, Any] = {}
        self.load_error: str | None = None
        self.load()

    @property
    def is_loaded(self) -> bool:
        return self.model is not None

    def load(self) -> bool:
        if not self.model_path.exists():
            self.model = None
            self.metadata = {}
            self.load_error = f"Model artifact not found at {self.model_path}. Please train the model."
            return False
        try:
            bundle = joblib.load(self.model_path)
            self.model = bundle["model"]
            self.metadata = bundle.get("metadata", {})
            self.load_error = None
            return True
        except Exception as exc:
            self.model = None
            self.metadata = {}
            self.load_error = f"Failed to load model artifact: {exc}"
            return False

    def ensure_ready(self, db: DatabaseManager | None = None) -> bool:
        if self.is_loaded:
            return True
        train_and_save_model(db=db)
        return self.load()

    def retrain(
        self,
        db: DatabaseManager | None = None,
        n_estimators: int = 150,
        max_depth: int = 12,
    ) -> dict[str, Any]:
        metadata = train_and_save_model(db=db, n_estimators=n_estimators, max_depth=max_depth)
        self.load()
        return metadata

    def predict_window(
        self,
        window_df: pd.DataFrame,
        calibration: dict[str, Any] | None = None,
        sampling_hz: int = config.DEFAULT_SIMULATION_HZ,
    ) -> dict[str, Any]:
        """Extract features and execute Random Forest inference on a sensor window."""
        if not self.is_loaded:
            raise RuntimeError(self.load_error or "AI model is not loaded.")
        if window_df.empty:
            raise ValueError("Sensor window is empty; cannot run prediction.")

        t0 = time.perf_counter()
        baseline = calibration or default_calibration(int(sampling_hz))
        features = extract_window_features(window_df, calibration=baseline, sampling_hz=sampling_hz)
        X = pd.DataFrame([[features[name] for name in config.ALL_FEATURE_NAMES]], columns=config.ALL_FEATURE_NAMES)

        probs = self.model.predict_proba(X)[0]
        classes = list(self.model.classes_)
        prob_map = {int(c): float(p) for c, p in zip(classes, probs)}
        normal_prob = prob_map.get(0, 0.0)
        risk_prob = prob_map.get(1, 1.0 - normal_prob)
        predicted_class = 1 if risk_prob >= normal_prob else 0
        confidence = max(normal_prob, risk_prob)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        top_contributors = self._explain_contributing_features(features, calibration is not None)

        return {
            "predicted_class": predicted_class,
            "class_label": "Slip-Risk / Abnormal Gait" if predicted_class == 1 else "Normal Walking",
            "normal_prob": round(normal_prob, 4),
            "risk_prob": round(risk_prob, 4),
            "confidence": round(confidence, 4),
            "features": features,
            "deviation_index": features["personalized_deviation_index"],
            "is_calibrated": calibration is not None,
            "top_contributors": top_contributors,
            "processing_time_ms": round(elapsed_ms, 3),
        }

    def _explain_contributing_features(
        self, features: dict[str, float], is_calibrated: bool
    ) -> list[dict[str, Any]]:
        """Rank sensor features contributing to the current gait assessment."""
        importances = self.metadata.get("feature_importances", {})
        contributors: list[dict[str, Any]] = []

        if is_calibrated:
            z_candidates = [
                ("Pressure Mean Z-Score", "z_pressure_mean", features["pressure_mean"], "kPa"),
                ("Pressure Variability Z-Score", "z_pressure_std", features["pressure_std"], "kPa"),
                ("Heel/Toe Balance Z-Score", "z_heel_to_toe_ratio", features["heel_to_toe_ratio"], "ratio"),
                ("CoP Shift Z-Score", "z_cop_shift", features["cop_shift"], "index"),
                ("Acceleration Z-Score", "z_accel_mag_mean", features["accel_mag_mean"], "m/s^2"),
                ("Motion Stability Z-Score", "z_accel_mag_std", features["accel_mag_std"], "m/s^2"),
                ("Gyroscope Z-Score", "z_gyro_mag_mean", features["gyro_mag_mean"], "rad/s"),
                ("Jerk RMS Z-Score", "z_jerk_rms", features["jerk_rms"], "m/s^3"),
            ]
            for label, z_key, raw_val, unit in z_candidates:
                z_val = float(features.get(z_key, 0.0))
                imp = float(importances.get(z_key, 0.05))
                contributors.append(
                    {
                        "feature": label,
                        "key": z_key,
                        "value": round(raw_val, 3),
                        "unit": unit,
                        "z_score": round(z_val, 2),
                        "score": abs(z_val) * (0.5 + imp * 5.0),
                    }
                )
        else:
            raw_candidates = [
                ("Jerk RMS", "jerk_rms", "m/s^3"),
                ("Acceleration Variability", "accel_mag_std", "m/s^2"),
                ("Gyroscope Magnitude", "gyro_mag_mean", "rad/s"),
                ("CoP Longitudinal Shift", "cop_shift", "index"),
                ("Heel-to-Toe Ratio", "heel_to_toe_ratio", "ratio"),
                ("Pressure Variability", "pressure_std", "kPa"),
            ]
            for label, key, unit in raw_candidates:
                val = float(features.get(key, 0.0))
                imp = float(importances.get(key, 0.05))
                contributors.append(
                    {
                        "feature": label,
                        "key": key,
                        "value": round(val, 3),
                        "unit": unit,
                        "z_score": None,
                        "score": imp * (1.0 + min(abs(val), 10.0) * 0.1),
                    }
                )

        contributors.sort(key=lambda d: d["score"], reverse=True)
        return contributors[:4]
