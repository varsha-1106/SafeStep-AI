"""Module 10: AdaptiveFit Digital Footwear Sizing & Mechanical Adjustment Module."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.adaptive_fit import FIT_PREFERENCES, apply_fit_configuration, recommend_adjustment_state
from utils.helpers import get_active_user, get_database, plot_shoe_schematic

db = get_database()
user = get_active_user()

st.subheader("AdaptiveFit — Personalized Footwear Fit Management", icon=":material/footprint:")
st.info(
    "Engineering Design Note: This module is a software representation of the planned mechanical "
    "sliding-and-locking sole adjustment mechanism. It does not physically expand or actuate hardware.",
    icon=":material/precision_manufacturing:",
)

if not user:
    st.error("No active user profile selected.")
    st.stop()

uid = int(user["user_id"])

col_cfg, col_vis = st.columns([1.0, 1.4], gap="large")

with col_cfg:
    with st.container(border=True):
        st.markdown(f"#### Foot Profile & Mechanical Adjustment — {user['name']}")
        fl_mm = st.number_input(
            "Foot length (mm)", min_value=160.0, max_value=340.0,
            value=float(user["foot_length_mm"]), step=1.0, key="af_length",
        )
        fw_mm = st.number_input(
            "Foot width (mm)", min_value=60.0, max_value=140.0,
            value=float(user["foot_width_mm"]), step=1.0, key="af_width",
        )
        eu_sz = st.number_input(
            "Current shoe size (EU)", min_value=32.0, max_value=50.0,
            value=float(user["shoe_size_eu"]), step=0.5, key="af_eu",
        )
        pref_idx = FIT_PREFERENCES.index(user["fit_preference"]) if user["fit_preference"] in FIT_PREFERENCES else 1
        fit_pref = st.selectbox("Fit preference", FIT_PREFERENCES, index=pref_idx, key="af_pref")

        rec = recommend_adjustment_state(fl_mm, fw_mm, eu_sz, fit_pref)
        st.markdown(f"**Recommended Mechanical Position:** :blue-badge[{rec['recommended_state']}] — `{rec['lock_notch']}`")
        st.caption(rec["rationale"])

        states = list(config.ADAPTIVE_FIT_STATES.keys())
        cur_state = user["fit_state"] if user["fit_state"] in states else "Medium"
        selected_state = st.segmented_control(
            "Select Mechanical Adjustment State",
            options=states,
            default=cur_state,
            key="af_state_select",
        )
        if selected_state is None:
            selected_state = cur_state

        fit_notes = st.text_input("Configuration notes (optional)", placeholder="e.g., Adjusted for thick safety socks")

        if st.button("Apply Fit Configuration", type="primary", icon=":material/save:", width="stretch"):
            try:
                res = apply_fit_configuration(
                    db=db,
                    user_id=uid,
                    foot_length_mm=float(fl_mm),
                    foot_width_mm=float(fw_mm),
                    shoe_size_eu=float(eu_sz),
                    selected_state=selected_state,
                    fit_preference=fit_pref,
                    notes=fit_notes,
                )
                st.success(
                    f"Saved fit configuration: **{res['selected_state']}** ({res['lock_notch']}) | "
                    f"Target cavity: {res['effective_length_mm']} × {res['effective_width_mm']} mm."
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Could not save fit configuration: {exc}")

with col_vis:
    with st.container(border=True):
        st.markdown("#### Planned Mechanical Sole & Rail Schematic")
        st.plotly_chart(
            plot_shoe_schematic(
                selected_state=selected_state,
                recommended_state=rec["recommended_state"],
                foot_length_mm=float(fl_mm),
                foot_width_mm=float(fw_mm),
                height=340,
            ),
            width="stretch",
        )
        spec = config.ADAPTIVE_FIT_STATES[selected_state]
        c_a, c_b, c_c = st.columns(3)
        c_a.metric("Current Stored State", user["fit_state"])
        c_b.metric("Selected Position", selected_state)
        c_c.metric("Length / Width Offset", f"{spec['length_offset_mm']:+.1f} / {spec['width_offset_mm']:+.1f} mm")
        st.caption(spec["description"])

st.subheader("Fit Configuration History", icon=":material/history:")
fit_hist = db.get_fit_history(uid, limit=50)
if fit_hist:
    fh_df = pd.DataFrame(fit_hist)[
        ["record_id", "created_at", "foot_length_mm", "foot_width_mm", "shoe_size_eu", "adjustment_state", "recommended_state", "lock_notch", "notes"]
    ].rename(
        columns={
            "record_id": "Record ID",
            "created_at": "Timestamp",
            "foot_length_mm": "Length (mm)",
            "foot_width_mm": "Width (mm)",
            "shoe_size_eu": "EU Size",
            "adjustment_state": "Configured State",
            "recommended_state": "Recommended",
            "lock_notch": "Lock Notch",
            "notes": "Notes",
        }
    )
    st.dataframe(fh_df, hide_index=True)
else:
    st.caption("No fit configuration records saved yet for this user.")
