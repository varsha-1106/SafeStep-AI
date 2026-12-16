"""Manage the wearers stored in this installation."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

import config
from modules.adaptive_fit import FIT_PREFERENCES
from utils.helpers import get_active_user, get_database
from utils.styles import render_page_heading, render_readouts, render_section


def profile_fields(profile: dict[str, Any] | None = None) -> dict[str, Any]:
    saved = profile or {}
    name = st.text_input("Name", value=saved.get("name", ""))
    preference = saved.get("fit_preference")
    pref_index = FIT_PREFERENCES.index(preference) if preference in FIT_PREFERENCES else 1
    left, right = st.columns(2)
    with left:
        length = st.number_input("Foot length (mm)", 160.0, 340.0, float(saved.get("foot_length_mm", 265.0)), 1.0)
        size = st.number_input("Shoe size (EU)", 32.0, 50.0, float(saved.get("shoe_size_eu", 42.0)), 0.5)
        age = st.number_input("Age", 10, 100, int(saved.get("age") or 23), 1)
    with right:
        width = st.number_input("Foot width (mm)", 60.0, 140.0, float(saved.get("foot_width_mm", 98.0)), 1.0)
        fit = st.selectbox("Fit preference", FIT_PREFERENCES, index=pref_index)
    return {
        "name": name,
        "age": age,
        "foot_length_mm": length,
        "foot_width_mm": width,
        "shoe_size_eu": size,
        "fit_preference": fit,
    }


db = get_database()
users = db.list_users()
active = get_active_user()

render_page_heading("Wearer profiles", "Profiles, calibration and fit records are stored on this computer.")


def select_profile() -> None:
    st.session_state.active_user_id = st.session_state.profile_page_user


directory, editor = st.columns([1.35, 1], gap="large")
with directory:
    render_section("Directory", f"{len(users)} profiles")
    if users:
        names = {u["user_id"]: u["name"] for u in users}
        st.session_state.profile_page_user = active["user_id"] if active else next(iter(names))
        st.selectbox(
            "Active wearer", list(names), format_func=names.get, key="profile_page_user",
            on_change=select_profile,
        )
        st.dataframe(
            pd.DataFrame([
                {
                    "Wearer": u["name"], "Calibration": u["calibration_status"], "Fit": u["fit_state"],
                    "EU size": u["shoe_size_eu"], "Age": u["age"], "Length (mm)": u["foot_length_mm"],
                    "Width (mm)": u["foot_width_mm"], "Created": u["created_at"], "ID": u["user_id"],
                }
                for u in users
            ]),
            hide_index=True,
            column_config={"EU size": st.column_config.NumberColumn(format="%.1f")},
            width="stretch",
        )

    with st.expander("Add a profile", expanded=not users):
        with st.form("create_user_form", clear_on_submit=True, border=False):
            fields = profile_fields()
            fit_state = st.selectbox("Starting fit", list(config.ADAPTIVE_FIT_STATES), index=1)
            if st.form_submit_button("Save new profile", type="primary"):
                try:
                    st.session_state.active_user_id = db.create_user(**fields, fit_state=fit_state)
                    st.toast("Profile created.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not create profile: {exc}")

with editor:
    if active:
        uid = active["user_id"]
        render_section(active["name"], "Active profile")
        render_readouts(("Baseline", active["calibration_status"]), ("Sole position", active["fit_state"]))
        with st.form(f"edit_user_form_{uid}"):
            fields = profile_fields(active)
            if st.form_submit_button("Save profile changes", type="primary"):
                try:
                    db.update_user(user_id=uid, **fields)
                    st.toast("Profile updated.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not save changes: {exc}")
        with st.expander("Delete this profile"):
            st.caption("Deleting a profile also removes its saved calibration, fit and alert records.")
            confirmed = st.checkbox(f"Delete {active['name']} and their records", key=f"confirm_delete_{uid}")
            if st.button("Delete profile", disabled=not confirmed or len(users) <= 1):
                try:
                    db.delete_user(uid)
                    remaining = db.list_users()
                    st.session_state.active_user_id = remaining[0]["user_id"] if remaining else None
                    st.toast("Profile deleted.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not delete profile: {exc}")
