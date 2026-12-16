"""Modules 13 & 14: ESP32 Hardware Serial Integration, System Settings & Database Backup."""

from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

import config
from modules.hardware_serial import PROTOCOL_SCHEMA_EXAMPLE, list_available_ports, parse_serial_payload
from modules.sensor_manager import SensorManager
from utils.helpers import get_database

db = get_database()
sm: SensorManager = st.session_state.sensor_manager
settings = db.get_settings()

st.subheader("ESP32 Hardware Integration & System Settings", icon=":material/settings:")

col_mode, col_hw = st.columns([1.0, 1.3], gap="large")

with col_mode:
    with st.container(border=True):
        st.markdown("#### Operating Mode Selection")
        mode_choice = st.segmented_control(
            "Telemetry Source Mode",
            options=["SIMULATION", "HARDWARE"],
            default=sm.mode,
            key="settings_mode_seg",
        )
        if mode_choice and mode_choice != sm.mode:
            sm.is_monitoring = False
            sm.set_mode(mode_choice)
            db.update_setting("operating_mode", mode_choice)
            st.success(f"Switched operating mode to **{mode_choice} MODE**.")
            st.rerun()

        if sm.mode == "SIMULATION":
            st.info(
                "Simulation Mode is active. The full AI, calibration, risk decision, and alert "
                "pipeline operates offline without requiring a physical COM port.",
                icon=":material/memory:",
            )
        else:
            st.warning(
                "Hardware Mode expects a live ESP32 streaming 9-channel FSR + MPU6050 packets over USB Serial.",
                icon=":material/usb:",
            )

        st.markdown("#### Persistence & Storage")
        persist_raw = st.toggle(
            "Persist raw sensor telemetry batches to SQLite",
            value=st.session_state.persist_telemetry,
            key="settings_persist_toggle",
        )
        st.session_state.persist_telemetry = persist_raw

        st.download_button(
            label="Download SQLite Database Backup (.db)",
            data=db.create_backup_bytes(),
            file_name=f"safestep_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
            mime="application/octet-stream",
            icon=":material/backup:",
            width="stretch",
        )
        if config.SAMPLE_DATA_PATH.exists():
            st.download_button(
                label="Download Synthetic Sample Dataset (.csv)",
                data=config.SAMPLE_DATA_PATH.read_bytes(),
                file_name="sample_sensor_data.csv",
                mime="text/csv",
                icon=":material/table_view:",
                width="stretch",
            )

with col_hw:
    with st.container(border=True):
        st.markdown("#### ESP32 PySerial Port Configuration")
        ports = list_available_ports()
        port_options = [p["device"] for p in ports] if ports else []

        c_p1, c_p2 = st.columns([1.4, 1.0])
        with c_p1:
            if port_options:
                selected_port = st.selectbox(
                    "Detected Serial COM Ports",
                    options=port_options,
                    format_func=lambda dev: next(f"{p['device']} — {p['description']}" for p in ports if p["device"] == dev),
                    key="hw_port_select",
                )
            else:
                selected_port = st.text_input(
                    "COM Port (No physical ports detected)",
                    value="COM3",
                    key="hw_port_manual",
                )
        with c_p2:
            baud = st.selectbox("Baud Rate", [9600, 57600, 115200, 230400, 921600], index=2, key="hw_baud_select")

        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("Connect Serial", type="primary", icon=":material/cable:", width="stretch"):
                ok, msg = sm.serial_client.connect(selected_port, int(baud))
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with b2:
            if st.button("Disconnect", icon=":material/link_off:", width="stretch"):
                sm.serial_client.disconnect()
                st.info("Serial port disconnected.")
        with b3:
            if st.button("Reconnect", icon=":material/refresh:", width="stretch"):
                ok, msg = sm.serial_client.reconnect()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        st.caption(
            f"Port Status: **{sm.connection_status_label()}** | "
            f"Valid Packets: {sm.serial_client.packets_received} | Invalid: {sm.serial_client.packets_invalid}"
        )

    with st.container(border=True):
        st.markdown("#### ESP32 Serial Protocol & Packet Parser Tester")
        st.caption("Expected JSON packet structure from ESP32 (50 Hz target):")
        st.code(json.dumps(PROTOCOL_SCHEMA_EXAMPLE, indent=2), language="json")

        test_pkt = st.text_input(
            "Test incoming serial line (JSON or 9-column CSV)",
            value=json.dumps(PROTOCOL_SCHEMA_EXAMPLE),
            key="hw_test_pkt_input",
        )
        if st.button("Validate Serial Packet", icon=":material/check_circle:"):
            ok, msg, parsed = parse_serial_payload(test_pkt)
            if ok:
                st.success(f"Packet valid ({msg}):")
                st.json(parsed)
            else:
                st.error(f"Packet rejected: {msg}")
