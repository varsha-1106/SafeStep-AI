"""Streamlit AppTest UI verification across all SafeStep AI pages (Tests 1, 2, 4, 5, 8-15)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config


def test_app_startup_and_all_pages_render(tmp_path: Path, monkeypatch) -> None:
    os.chdir(ROOT_DIR)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "ui_render_test.db")
    st.cache_resource.clear()

    # TEST 1: Startup on Login & User Access
    at = AppTest.from_file(str(ROOT_DIR / "app.py"), default_timeout=15).run()
    assert not at.exception

    # Enter as Demo User
    at.button(key="demo_btn_1").click().run()
    assert not at.exception
    assert at.session_state["logged_in"] is True

    # Navigate across every single page and verify zero uncaught exceptions
    page_paths = [
        "app_pages/dashboard.py",
        "app_pages/live_monitoring.py",
        "app_pages/calibration.py",
        "app_pages/ai_detection.py",
        "app_pages/adaptive_fit.py",
        "app_pages/alert_history.py",
        "app_pages/analytics.py",
        "app_pages/settings.py",
        "app_pages/user_profiles.py",
    ]
    for p in page_paths:
        at.switch_page(p).run()
        assert not at.exception, f"Exception on page {p}: {at.exception}"


def test_ui_interactive_workflows(tmp_path: Path, monkeypatch) -> None:
    os.chdir(ROOT_DIR)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "ui_workflow_test.db")
    st.cache_resource.clear()

    at = AppTest.from_file(str(ROOT_DIR / "app.py"), default_timeout=15).run()
    at.button(key="demo_btn_1").click().run()
    assert not at.exception

    # TEST 3 & 4: Dashboard Step Window + charts
    at.switch_page("app_pages/dashboard.py").run()
    at.button(key="dash_step").click().run()
    assert not at.exception

    # TEST 4: Live monitoring page step
    at.switch_page("app_pages/live_monitoring.py").run()
    at.button(key="live_start_btn").click().run()
    assert not at.exception
    at.button(key="live_stop_btn").click().run()
    assert not at.exception

    # TEST 5: Calibration workflow
    at.switch_page("app_pages/calibration.py").run()
    cal_btns = [b for b in at.button if "Calibration" in b.label or "Baseline" in b.label]
    assert cal_btns
    cal_btns[0].click().run()
    assert not at.exception

    # TEST 8, 9, 10, 11, 12: AI Detection normal, ambiguous, and 3x confirmed risk
    at.switch_page("app_pages/ai_detection.py").run()
    test_norm = [b for b in at.button if "Test Normal Window" in b.label][0]
    test_norm.click().run()
    assert not at.exception
    assert at.session_state["last_decision"].decision_status == "NORMAL"

    test_amb = [b for b in at.button if "Test Ambiguous Window" in b.label][0]
    test_amb.click().run()
    assert not at.exception
    assert at.session_state["last_decision"].decision_status == "UNCERTAIN"

    confirm_btn = [b for b in at.button if "Confirm Risk" in b.label][0]
    confirm_btn.click().run()
    assert not at.exception
    assert at.session_state["last_decision"].decision_status == "RISK CONFIRMED"
    assert at.session_state["last_alert_event"] is not None

    # TEST 13 & 14: Alert History page renders saved alerts & export buttons
    at.switch_page("app_pages/alert_history.py").run()
    assert not at.exception
    assert len(at.dataframe) >= 1

    # TEST 15: AdaptiveFit apply configuration
    at.switch_page("app_pages/adaptive_fit.py").run()
    apply_btn = [b for b in at.button if "Apply Fit Configuration" in b.label][0]
    apply_btn.click().run()
    assert not at.exception
