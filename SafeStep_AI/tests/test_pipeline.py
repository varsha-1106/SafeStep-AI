"""Unit & integration tests for SafeStep AI backend pipeline (Tests 2, 3, 5-16)."""

from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config
from database.database import DatabaseManager
from models.train_model import train_and_save_model
from modules.adaptive_fit import apply_fit_configuration
from modules.ai_model import SlipRiskModel
from modules.alert_system import AlertManager
from modules.calibration import run_simulated_calibration
from modules.hardware_serial import parse_serial_payload
from modules.preprocessing import preprocess_window
from modules.report_generator import alerts_to_csv_bytes
from modules.gait_analysis import analyse_gait
from modules.risk_engine import RiskDecisionEngine, explain_alarm_outcome
from modules.sensor_simulator import SensorSimulator


def test_end_to_end_pipeline_and_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "test_safestep.db"
    model_file = tmp_path / "rf_test.joblib"

    # TEST 2: Database bootstrap + Create user profile
    db = DatabaseManager(db_path=db_file)
    uid1 = db.create_user("Test User One", age=25, foot_length_mm=275.0, foot_width_mm=102.0, shoe_size_eu=43.0)
    uid2 = db.create_user("Test User Two", age=22, foot_length_mm=240.0, foot_width_mm=89.0, shoe_size_eu=37.5)
    u1 = db.get_user(uid1)
    u2 = db.get_user(uid2)
    assert u1 is not None and u2 is not None
    assert u1["name"] == "Test User One"

    # TEST 3: Normal walking simulation
    sim = SensorSimulator(seed=42, sampling_hz=20)
    sim.set_user_gait_profile(uid1, u1["foot_length_mm"])
    normal_batch = sim.next_batch(count=config.WINDOW_SIZE_SAMPLES, scenario="Normal Walking")
    normal_df = preprocess_window(normal_batch)
    assert len(normal_df) == config.WINDOW_SIZE_SAMPLES
    assert (normal_df["is_simulated"] == True).all()

    # TEST 5 & 6: Adaptive calibration + profile isolation + reload
    cal1 = run_simulated_calibration(db, u1, duration_sec=4.0, sampling_hz=20)
    cal2 = run_simulated_calibration(db, u2, duration_sec=4.0, sampling_hz=20)
    assert cal1["baseline_mean"]["pressure_mean"] != cal2["baseline_mean"]["pressure_mean"]

    reloaded_cal1 = db.get_active_calibration(uid1)
    assert reloaded_cal1 is not None
    assert reloaded_cal1["baseline_mean"]["pressure_mean"] == cal1["baseline_mean"]["pressure_mean"]

    # TEST 7: Train Random Forest model (save to temp or load trained)
    orig_model_path = config.MODEL_PATH
    try:
        config.MODEL_PATH = model_file
        meta = train_and_save_model(db=db, n_estimators=60, max_depth=10, seed=42)
        assert meta["accuracy"] >= 0.90
        model = SlipRiskModel(model_path=model_file)
        assert model.is_loaded
    finally:
        config.MODEL_PATH = orig_model_path

    # TEST 8: Normal walking prediction
    pred_normal = model.predict_window(normal_df, calibration=reloaded_cal1, sampling_hz=20)
    assert pred_normal["predicted_class"] == 0
    engine = RiskDecisionEngine(confidence_threshold=0.70, risk_threshold=0.60, required_consecutive=3)
    dec_normal = engine.evaluate(uid1, pred_normal)
    assert dec_normal.decision_status == "NORMAL"
    assert dec_normal.indicator_color == "GREEN"

    # TEST 10: Uncertain prediction handling (low confidence)
    ambiguous_pred = {
        "predicted_class": 1,
        "normal_prob": 0.44,
        "risk_prob": 0.56,
        "confidence": 0.56,
        "deviation_index": 1.2,
    }
    dec_uncertain = engine.evaluate(uid1, ambiguous_pred)
    assert dec_uncertain.decision_status == "UNCERTAIN"
    assert dec_uncertain.indicator_color == "AMBER"
    assert dec_uncertain.should_trigger_alert is False
    uncertain_reason = explain_alarm_outcome(
        dec_uncertain,
        alarm_raised=False,
        cooldown_remaining=0.0,
        confidence_threshold=0.70,
        risk_threshold=0.60,
        cooldown_seconds=8.0,
    )
    assert uncertain_reason.startswith("No alarm.")
    assert "70%" in uncertain_reason
    assert "UNCERTAIN" in uncertain_reason

    gait_sim = SensorSimulator(seed=42, sampling_hz=20)
    gait_sim.set_user_gait_profile(uid1, u1["foot_length_mm"])
    normal_long = preprocess_window(gait_sim.next_batch(count=160, scenario="Normal Walking"))
    normal_gait = analyse_gait(normal_long.tail(config.WINDOW_SIZE_SAMPLES), sampling_hz=20, history_df=normal_long)
    assert normal_gait["dominant_phase"] in (
        "Initial Contact",
        "Foot Flat",
        "Mid-Stance",
        "Heel Lift",
        "Toe Off",
        "Swing",
    )
    assert "Gait phase" in normal_gait["sentence"]
    assert "Centre of pressure" in normal_gait["sentence"]
    assert normal_gait["cadence_per_min"] is not None
    noted_reason = explain_alarm_outcome(
        dec_normal,
        alarm_raised=False,
        cooldown_remaining=0.0,
        confidence_threshold=0.70,
        risk_threshold=0.60,
        cooldown_seconds=8.0,
        gait_note=normal_gait["sentence"],
    )
    assert noted_reason.startswith("No alarm.")
    assert "Gait phase" in noted_reason
    assert "Centre of pressure" in noted_reason

    unusual_long = preprocess_window(gait_sim.next_batch(count=160, scenario="Unusual Pressure Distribution"))
    unusual_gait = analyse_gait(unusual_long, sampling_hz=20)
    assert unusual_gait["cop_direction"] == "toward the toe"
    assert unusual_gait["dominant_phase"] in ("Toe Off", "Heel Lift")
    assert "shifted toward the toe" in unusual_gait["sentence"]

    replay = SensorSimulator(seed=7, sampling_hz=20)
    replay.set_replay(True)
    recorded = replay.next_batch(count=160, scenario="Normal Walking")
    looped = replay.next_batch(count=5, scenario="Normal Walking")
    for key in ("heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz"):
        assert looped[0][key] == recorded[0][key]
    replay.set_replay(False)
    live = replay.next_batch(count=5, scenario="Normal Walking")
    assert any(live[index][key] != looped[index][key] for index in range(5) for key in ("heel", "mid", "toe"))

    # TEST 9, 11, 12, 13: Abnormal gait -> consecutive risk confirmation -> alert event -> SQLite retrieval
    alert_mgr = AlertManager(db=db, cooldown_seconds=0.0)
    decisions = []
    latest_snapshot = {}
    for _ in range(3):
        ab_batch = sim.next_batch(count=config.WINDOW_SIZE_SAMPLES, scenario="Unstable Walking Pattern")
        ab_df = preprocess_window(ab_batch)
        latest_snapshot = ab_df.iloc[-1].to_dict()
        p_ab = model.predict_window(ab_df, calibration=reloaded_cal1, sampling_hz=20)
        assert p_ab["predicted_class"] == 1
        d_ab = engine.evaluate(uid1, p_ab)
        decisions.append(d_ab)

    assert decisions[0].decision_status == "UNCERTAIN"
    assert decisions[1].decision_status == "UNCERTAIN"
    assert decisions[2].decision_status == "RISK CONFIRMED"
    assert decisions[2].indicator_color == "RED"
    assert decisions[2].should_trigger_alert is True
    waiting_reason = explain_alarm_outcome(
        decisions[0],
        alarm_raised=False,
        cooldown_remaining=0.0,
        confidence_threshold=0.70,
        risk_threshold=0.60,
        cooldown_seconds=8.0,
    )
    assert "1 of 3" in waiting_reason
    assert waiting_reason.startswith("No alarm.")
    raised_reason = explain_alarm_outcome(
        decisions[2],
        alarm_raised=True,
        cooldown_remaining=0.0,
        confidence_threshold=0.70,
        risk_threshold=0.60,
        cooldown_seconds=8.0,
    )
    assert raised_reason.startswith("Alarm raised.")
    assert "3 of 3" in raised_reason
    held_reason = explain_alarm_outcome(
        decisions[2],
        alarm_raised=False,
        cooldown_remaining=5.0,
        confidence_threshold=0.70,
        risk_threshold=0.60,
        cooldown_seconds=8.0,
    )
    assert held_reason.startswith("No new alarm.")
    assert "8 second cooldown" in held_reason

    alert_ev = alert_mgr.trigger_alert_if_confirmed(
        user_id=uid1,
        source_mode="SIMULATION",
        decision=decisions[2],
        sensor_snapshot=latest_snapshot,
        bypass_cooldown=True,
    )
    assert alert_ev is not None
    alerts = db.get_alerts(user_id=uid1)
    assert len(alerts) == 1
    assert alerts[0]["severity"] in ("HIGH", "CRITICAL")

    # TEST 14: Export CSV data
    csv_bytes = alerts_to_csv_bytes(alerts)
    csv_text = csv_bytes.decode("utf-8")
    assert "alert_id" in csv_text and "RISK CONFIRMED" in csv_text

    # Acknowledging one group does not acknowledge another wearer's alerts.
    other_alert = alert_mgr.trigger_alert_if_confirmed(
        user_id=uid2,
        source_mode="SIMULATION",
        decision=decisions[2],
        sensor_snapshot=latest_snapshot,
        bypass_cooldown=True,
    )
    assert other_alert is not None
    assert db.acknowledge_alerts([alert_ev["alert_id"]]) == 1
    assert db.acknowledge_alerts([alert_ev["alert_id"]]) == 0
    assert db.get_alerts(user_id=uid1, acknowledged=0) == []
    assert db.get_alerts(user_id=uid2, acknowledged=0)[0]["alert_id"] == other_alert["alert_id"]

    # TEST 15: AdaptiveFit configuration
    fit_res = apply_fit_configuration(
        db=db,
        user_id=uid1,
        foot_length_mm=278.0,
        foot_width_mm=105.0,
        shoe_size_eu=43.0,
        selected_state="Large",
        fit_preference="Relaxed Comfort",
        notes="Unit test expanded fit",
    )
    assert fit_res["selected_state"] == "Large"
    fit_hist = db.get_fit_history(uid1)
    assert fit_hist[0]["adjustment_state"] == "Large"

    # TEST 16: Restart / Re-open SQLite DB and verify persistence
    db_restarted = DatabaseManager(db_path=db_file)
    assert db_restarted.get_user(uid1)["fit_state"] == "Large"
    assert db_restarted.get_user(uid1)["calibration_status"] == "Calibrated"
    assert len(db_restarted.get_alerts(user_id=uid1)) == 1


def test_serial_protocol_parser() -> None:
    good_json = json.dumps(
        {"heel": 120, "mid": 90, "toe": 145, "ax": 0.12, "ay": 0.05, "az": 9.81, "gx": 0.01, "gy": 0.02, "gz": 0.03}
    )
    ok, _, parsed = parse_serial_payload(good_json)
    assert ok and parsed["heel"] == 120.0 and parsed["source_mode"] == "HARDWARE"

    ok_csv, _, parsed_csv = parse_serial_payload("110,85,130,0.1,0.2,9.8,0.01,0.02,0.03")
    assert ok_csv and parsed_csv["toe"] == 130.0

    ok_bad, msg, _ = parse_serial_payload("{bad json")
    assert not ok_bad and "Malformed" in msg


def test_database_recovers_when_its_folder_is_removed(tmp_path: Path) -> None:
    """A redeploy can delete data/ while the app keeps its cached manager."""
    db = DatabaseManager(db_path=tmp_path / "data" / "app.db")
    shutil.rmtree(tmp_path / "data")

    with ThreadPoolExecutor(max_workers=8) as pool:
        users = list(pool.map(lambda _: db.list_users(), range(16)))

    assert all(len(rows) == 2 for rows in users)
    assert db.get_settings()["operating_mode"] == "SIMULATION"
