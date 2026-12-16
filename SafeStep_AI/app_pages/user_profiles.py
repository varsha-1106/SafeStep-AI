"""Module 1 & 9: Login / Demo Access and User Profile Management."""

from __future__ import annotations

import streamlit as st

import config
from modules.adaptive_fit import FIT_PREFERENCES
from utils.helpers import get_active_user, get_database

db = get_database()
users = db.list_users()
active_user = get_active_user()

st.subheader("User Access & Profile Management", icon=":material/badge:")
st.caption(
    "Local demo profile selector and calibration identity manager. "
    "Note: This offline prototype stores local user profiles in SQLite without cryptographic authentication."
)

col_brand, col_access = st.columns([1.15, 1.35], gap="large")

with col_brand:
    with st.container(border=True):
        if config.LOGO_PATH.exists():
            st.image(str(config.LOGO_PATH), width=92)
        st.markdown(f"### {config.APP_NAME}")
        st.markdown(f"**{config.APP_TITLE}**")
        st.write(
            "Each user maintains an isolated walking baseline (μ, σ), foot dimension profile, "
            "AdaptiveFit mechanical state, and historical alert log in SQLite."
        )
        st.info(
            "Software Prototype Notice: Physical FSR pressure sensors and ESP32 hardware are "
            "simulated until a physical COM port is connected in Hardware Mode.",
            icon=":material/info:",
        )

with col_access:
    tab_login, tab_create, tab_manage = st.tabs(
        ["Sign In / Demo Access", "Create Profile", "Edit / Delete Profile"]
    )

    with tab_login:
        st.markdown("#### Quick Demo Access")
        demo_cols = st.columns(min(2, max(1, len(users))))
        for i, u in enumerate(users[:2]):
            with demo_cols[i % len(demo_cols)]:
                with st.container(border=True):
                    st.markdown(f"**{u['name']}**")
                    st.caption(
                        f"Foot: {u['foot_length_mm']:.0f} × {u['foot_width_mm']:.0f} mm | "
                        f"EU {u['shoe_size_eu']:.1f} | {u['calibration_status']}"
                    )
                    if st.button(
                        "Enter as Demo User",
                        key=f"demo_btn_{u['user_id']}",
                        type="primary",
                        icon=":material/login:",
                        width="stretch",
                    ):
                        st.session_state.active_user_id = u["user_id"]
                        st.session_state.logged_in = True
                        st.toast(f"Signed in as {u['name']}", icon=":material/check_circle:")
                        st.rerun()

        st.markdown("#### Select Existing Profile")
        if users:
            selected_login_id = st.selectbox(
                "Choose user profile",
                options=[u["user_id"] for u in users],
                index=[u["user_id"] for u in users].index(active_user["user_id"]) if active_user else 0,
                format_func=lambda uid: next(
                    f"{x['name']} (ID #{x['user_id']} — {x['calibration_status']})"
                    for x in users
                    if x["user_id"] == uid
                ),
                key="login_profile_select",
            )
            if st.button("Activate Selected Profile", icon=":material/person_check:", width="stretch"):
                st.session_state.active_user_id = selected_login_id
                st.session_state.logged_in = True
                chosen = db.get_user(selected_login_id)
                st.success(f"Activated profile: {chosen['name'] if chosen else selected_login_id}")
                st.rerun()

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

            submitted = st.form_submit_button("Save New Profile", type="primary", icon=":material/person_add:")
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
                    st.session_state.logged_in = True
                    st.success(f"Profile '{new_name}' created (User ID #{new_uid}) and activated.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not create profile: {exc}")

    with tab_manage:
        if active_user:
            with st.form("edit_user_form"):
                edit_name = st.text_input("Name", value=active_user["name"])
                c1, c2 = st.columns(2)
                with c1:
                    edit_age = st.number_input(
                        "Age", min_value=10, max_value=100, value=int(active_user["age"] or 23), step=1
                    )
                    edit_len = st.number_input(
                        "Foot length (mm)", min_value=160.0, max_value=340.0,
                        value=float(active_user["foot_length_mm"]), step=1.0,
                    )
                with c2:
                    edit_wid = st.number_input(
                        "Foot width (mm)", min_value=60.0, max_value=140.0,
                        value=float(active_user["foot_width_mm"]), step=1.0,
                    )
                    edit_eu = st.number_input(
                        "Shoe size (EU)", min_value=32.0, max_value=50.0,
                        value=float(active_user["shoe_size_eu"]), step=0.5,
                    )
                pref_idx = FIT_PREFERENCES.index(active_user["fit_preference"]) if active_user["fit_preference"] in FIT_PREFERENCES else 1
                edit_pref = st.selectbox("Fit preference", FIT_PREFERENCES, index=pref_idx)

                if st.form_submit_button("Save Profile Changes", type="primary", icon=":material/save:"):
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
                        st.success("Profile updated in SQLite.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Update failed: {exc}")

            with st.expander("Delete Selected Profile", icon=":material/delete:"):
                st.warning(
                    f"Deleting '{active_user['name']}' permanently removes their calibration baselines, "
                    "fit records, and alert logs.",
                    icon=":material/warning:",
                )
                confirm_del = st.checkbox(
                    f"I confirm deleting profile '{active_user['name']}' (ID #{active_user['user_id']})",
                    key="confirm_delete_user_chk",
                )
                if st.button(
                    "Delete Profile",
                    type="secondary",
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

st.subheader("Registered User Directory", icon=":material/groups:")
if users:
    import pandas as pd
    dir_df = pd.DataFrame(users)[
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
    st.dataframe(dir_df, hide_index=True)
