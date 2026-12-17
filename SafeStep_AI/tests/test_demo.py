"""The live demo must reach a slip and recover, and Pause must really stop it."""

from __future__ import annotations

import os

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import config
from modules.ai_model import SlipRiskModel
from modules.risk_engine import RiskDecisionEngine
from modules.sensor_manager import SensorManager


def _statuses(scenario: str, ticks: int, foot_length_mm: float = 265.0) -> list[str]:
    """What the dashboard shows tick by tick for a wearer with no calibration."""
    model, engine, sm = SlipRiskModel(), RiskDecisionEngine(), SensorManager()
    sm.simulator.set_user_gait_profile(1, foot_length_mm)
    sm.simulator.set_scenario(scenario)
    sm.step(config.WINDOW_SIZE_SAMPLES)
    out = []
    for _ in range(ticks):
        sm.step(10)
        window = sm.get_buffer_df().tail(config.WINDOW_SIZE_SAMPLES)
        prediction = model.predict_window(window, calibration=None, sampling_hz=sm.simulator.sampling_hz)
        assert prediction["is_calibrated"] is False
        out.append(engine.evaluate(1, prediction).decision_status)
    return out


def test_guided_demo_walks_slips_and_recovers_repeatedly() -> None:
    seen = _statuses(config.DEMO_SCENARIO, 45)
    order = [s for i, s in enumerate(seen) if i == 0 or s != seen[i - 1]]
    first_risk = seen.index("RISK CONFIRMED")
    assert seen[0] == "NORMAL" and "UNCERTAIN" in seen[:first_risk] and first_risk < 12
    assert "NORMAL" in seen[first_risk:]
    assert order.count("RISK CONFIRMED") >= 2


@pytest.mark.parametrize("foot_length_mm", [235.0, 265.0, 295.0])
def test_uncalibrated_wearer_is_protected_without_false_alarms(foot_length_mm: float) -> None:
    assert set(_statuses("Normal Walking", 40, foot_length_mm)) == {"NORMAL"}
    for scenario in config.SIMULATION_SCENARIOS[1:]:
        assert "RISK CONFIRMED" in _statuses(scenario, 15, foot_length_mm), scenario


def test_pause_stops_the_stream_and_start_resumes(tmp_path, monkeypatch) -> None:
    os.chdir(config.BASE_DIR)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "pause.db")
    st.cache_resource.clear()
    at = AppTest.from_file(str(config.BASE_DIR / "app.py"), default_timeout=20).run()
    sm = at.session_state.sensor_manager
    at.button(key="dash_start").click().run()
    assert sm.is_monitoring and not at.session_state.sim_paused

    at.button(key="dash_stop").click().run()
    count = sm.total_observations
    at.run()
    assert not sm.is_monitoring and at.session_state.sim_paused
    assert sm.total_observations == count

    at.button(key="dash_step").click().run()
    assert not at.session_state.sim_paused and sm.total_observations > count
    assert not at.exception


def test_saved_hardware_mode_without_a_device_does_not_block_the_demo(tmp_path, monkeypatch) -> None:
    """One visitor choosing ESP32 is saved for everyone; new sessions must still run."""
    import utils.helpers as helpers

    os.chdir(config.BASE_DIR)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "hardware.db")
    monkeypatch.setattr(helpers, "list_available_ports", lambda: [{"device": "/dev/ttyS0", "description": "", "hwid": "PNP0501"}])
    st.cache_resource.clear()
    helpers.get_database().update_setting("operating_mode", "HARDWARE")
    at = AppTest.from_file(str(config.BASE_DIR / "app.py"), default_timeout=20).run()
    assert at.session_state.sensor_manager.mode == "SIMULATION"
    at.button(key="dash_start").click().run()
    assert at.session_state.last_decision is not None

    at.session_state.sensor_manager.is_monitoring = False
    at.session_state.sensor_manager.set_mode("HARDWARE")
    at.run()
    assert at.button(key="dash_start").disabled and at.info
    assert not at.exception


def test_updated_model_code_replaces_the_cached_model(monkeypatch) -> None:
    import utils.helpers as helpers

    st.cache_resource.clear()
    old = helpers.get_ai_model()
    assert helpers.get_ai_model() is old

    class Updated(SlipRiskModel):
        pass

    monkeypatch.setattr(helpers, "SlipRiskModel", Updated)
    assert isinstance(helpers.get_ai_model(), Updated)
