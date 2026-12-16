"""Local user profiles for calibration, fit, and alert history. No sign-in gate."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.adaptive_fit import FIT_PREFERENCES
from utils.helpers import get_active_user, get_database

db = get_database()
users = db.list_users()
active_user = get_active_user()

st.subheader("User profiles", icon=":material/person:")
st.caption("Each profile keeps its own calibration baseline, shoe fit, and alert history on this computer. No password.")

if not users:
    st.info("No profiles yet. Create one to keep calibration and fit separate.")
else:
    with st.container(border=True):
        selected_id = st.selectbox(
            "Active profile",
            options=[u["user_id"] for u in users],
            index=[u["user_id"] for u in users].index(active_user["user_id"]) if active_user else 0,
            format_func=lambda uid: next(
                f"{u['name']} · {u['calibration_status']} · {u['fit_state']}" for u in users if u["user_id"] == uid
            ),
            key="profile_page_user",
        )
        if active_user and selected_id != active_user["user_id"]:
            st.session_state.active_user_id = selected_id
            st.rerun()
        shown = db.get_user(selected_id) or active_user
        if shown:
            st.caption(
                f"{shown['name']} · foot {shown['foot_length_mm']:.0f} × {shown['foot_width_mm']:.0f} mm · "
                f"EU {shown['shoe_size_eu']:.1f} · {shown['calibration_status']} · AdaptiveFit {shown['fit_state']}"
            )

tab_create, tab_edit = st.tabs(["New profile", "Edit profile"])

with tab_create:
    with st.form("create_user_form", clear_on_submit=True):
        new_name = st.text_input("Full name", placeholder="e.g., Rohan Kulkarni")
        c1, c2 = st.columns(2)
        with c1:
            new_age = st.number_input("Age (optional)", min_value=10, max_value=100, value=23, step=1)
            new_len = st.number_input("Foot length (mm)", min_value=160.0, max_value=340.0, value=265.0, step=1.0)
            new_eu = st.number_input("Shoe size (EU)", min_value=32.0, max_value=50.0, value=42.0, step=0.5)
        with c2:
            new_wid = st.number_input("Foot width (mm)", min_value=60.0, max_value=140.0, value=98.0, step=1.0)
            new_fit_state = st.selectbox("Initial AdaptiveFit state", list(config.ADAPTIVE_FIT_STATES.keys()), index=1)
            new_fit_pref = st.selectbox("Fit preference", FIT_PREFERENCES, index=1)
        submitted = st.form_submit_button("Save new profile", type="primary", icon=":material/person_add:")
        if submitted:
            try:
                new_uid = db.create_user(
                    name=new_name,
                    age=int(new_age),
                    foot_length_mm=float(new_len),
                    foot_width_mm=float(new_wid),
                    shoe_size_eu=float(new_eu),
                    fit_state=new_fit_state,
                    fit_preference=new_fit_pref,
                )
                st.session_state.active_user_id = new_uid
                st.success(f"Profile '{new_name}' saved and set as the active profile.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not create profile: {exc}")

with tab_edit:
    if not active_user:
        st.caption("Create a profile before editing.")
    else:
        with st.form("edit_user_form"):
            edit_name = st.text_input("Name", value=active_user["name"])
            c1, c2 = st.columns(2)
            with c1:
                edit_age = st.number_input("Age", min_value=10, max_value=100, value=int(active_user["age"] or 23), step=1)
                edit_len = st.number_input(
                    "Foot length (mm)",
                    min_value=160.0,
                    max_value=340.0,
                    value=float(active_user["foot_length_mm"]),
                    step=1.0,
                )
            with c2:
                edit_wid = st.number_input(
                    "Foot width (mm)",
                    min_value=60.0,
                    max_value=140.0,
                    value=float(active_user["foot_width_mm"]),
                    step=1.0,
                )
                edit_eu = st.number_input(
                    "Shoe size (EU)",
                    min_value=32.0,
                    max_value=50.0,
                    value=float(active_user["shoe_size_eu"]),
                    step=0.5,
                )
            pref_idx = FIT_PREFERENCES.index(active_user["fit_preference"]) if active_user["fit_preference"] in FIT_PREFERENCES else 1
            edit_pref = st.selectbox("Fit preference", FIT_PREFERENCES, index=pref_idx)
            if st.form_submit_button("Save profile changes", type="primary", icon=":material/save:"):
                try:
                    db.update_user(
                        user_id=active_user["user_id"],
                        name=edit_name,
                        age=int(edit_age),
                        foot_length_mm=float(edit_len),
                        foot_width_mm=float(edit_wid),
                        shoe_size_eu=float(edit_eu),
                        fit_preference=edit_pref,
                    )
                    st.success("Profile updated.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Update failed: {exc}")

        with st.expander("Delete this profile", icon=":material/delete:"):
            st.warning(
                f"Deleting '{active_user['name']}' removes that profile's calibration, fit records, and alert log.",
                icon=":material/warning:",
            )
            confirm_del = st.checkbox(
                f"I confirm deleting '{active_user['name']}'",
                key="confirm_delete_user_chk",
            )
            if st.button(
                "Delete profile",
                disabled=not confirm_del or len(users) <= 1,
                icon=":material/delete_forever:",
            ):
                try:
                    db.delete_user(active_user["user_id"])
                    remaining = db.list_users()
                    st.session_state.active_user_id = remaining[0]["user_id"] if remaining else None
                    st.success("Profile deleted.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Delete failed: {exc}")

st.subheader("All profiles")
if users:
    directory = pd.DataFrame(users)[
        ["user_id", "name", "age", "foot_length_mm", "foot_width_mm", "shoe_size_eu", "fit_state", "calibration_status", "created_at"]
    ].rename(
        columns={
            "user_id": "ID",
            "name": "Name",
            "age": "Age",
            "foot_length_mm": "Length (mm)",
            "foot_width_mm": "Width (mm)",
            "shoe_size_eu": "Size (EU)",
            "fit_state": "AdaptiveFit",
            "calibration_status": "Calibration",
            "created_at": "Created",
        }
    )
    st.dataframe(directory, hide_index=True)
