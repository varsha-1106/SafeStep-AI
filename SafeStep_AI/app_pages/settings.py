"""Configure the sensor source, serial link, and local storage."""

from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

import config
from modules.hardware_serial import PROTOCOL_SCHEMA_EXAMPLE, list_available_ports, parse_serial_payload
from modules.sensor_manager import SensorManager
from utils.helpers import get_database
from utils.styles import render_page_heading, render_readouts, render_section

db = get_database()
sm: SensorManager = st.session_state.sensor_manager
serial = sm.serial_client

render_page_heading("Device settings")

connection_tab, protocol_tab, storage_tab = st.tabs(["Connection", "Packet tester", "Storage"])

with connection_tab:
    source_col, serial_col = st.columns([1, 1.6], gap="large")
    with source_col:
        render_section("Sensor source")
        mode_choice = st.segmented_control(
            "Source",
            options=["SIMULATION", "HARDWARE"],
            format_func=lambda mode: {"SIMULATION": "Simulator", "HARDWARE": "ESP32"}[mode],
            default=sm.mode,
            key="settings_mode_seg",
            label_visibility="collapsed",
        )
        if mode_choice and mode_choice != sm.mode:
            sm.is_monitoring = False
            sm.set_mode(mode_choice)
            # Saved for every visitor, so only keep ESP32 if this machine can have one.
            if mode_choice == "SIMULATION" or any("USB" in port["hwid"].upper() for port in list_available_ports()):
                db.update_setting("operating_mode", mode_choice)
            st.rerun()
        if sm.mode == "SIMULATION":
            st.caption("Use the simulator to run gait checks without a shoe connected.")
        else:
            st.caption("Connect the ESP32 over USB and select its serial port.")

    with serial_col:
        render_section("Serial connection")
        with st.container(border=True):
            ports = {port["device"]: port["description"] for port in list_available_ports()}
            port_col, baud_col = st.columns([1.5, 1])
            with port_col:
                if ports:
                    selected_port = st.selectbox(
                        "Port", list(ports), format_func=lambda dev: f"{dev} · {ports[dev]}", key="hw_port_select"
                    )
                else:
                    selected_port = st.text_input("Port", value="COM3", key="hw_port_manual")
                    st.caption("Enter the port manually if the device is already plugged in.")
            with baud_col:
                baud = st.selectbox(
                    "Baud rate", [9600, 57600, 115200, 230400, 921600], index=2, key="hw_baud_select"
                )

            with st.container(horizontal=True, gap="small"):
                connected = st.button("Connect Serial", type="primary", icon=":material/cable:")
                disconnected = st.button("Disconnect")
                reconnect = st.button("Reconnect")
            if connected or reconnect:
                ok, message = serial.connect(selected_port, int(baud)) if connected else serial.reconnect()
                if ok:
                    st.success(message)
                else:
                    st.error(message)
            if disconnected:
                serial.disconnect()
                st.toast("Serial port disconnected.")

            render_readouts(
                ("Connection", sm.connection_status_label()),
                ("Valid packets", str(serial.packets_received)),
                ("Rejected packets", str(serial.packets_invalid)),
            )

with protocol_tab:
    input_col, example_col = st.columns([1.25, 1], gap="large")
    with input_col:
        render_section("Validate one packet")
        packet = st.text_area(
            "JSON or nine-column CSV", value=json.dumps(PROTOCOL_SCHEMA_EXAMPLE), key="hw_test_pkt_input"
        )
        if st.button("Validate Serial Packet", type="primary"):
            ok, message, parsed = parse_serial_payload(packet)
            if ok:
                st.success(f"Packet valid ({message}).")
                st.json(parsed)
            else:
                st.error(f"Packet rejected: {message}")
    with example_col:
        render_section("ESP32 sample packet", f"{config.HARDWARE_TARGET_HZ} Hz target")
        st.code(json.dumps(PROTOCOL_SCHEMA_EXAMPLE, indent=2), language="json")

with storage_tab:
    render_section("Local recordings")
    st.session_state.persist_telemetry = st.toggle(
        "Store raw sensor samples", value=st.session_state.persist_telemetry, key="settings_persist_toggle"
    )
    if getattr(db, "is_postgres", False):
        st.caption("Saved to the hosted Postgres database. It keeps the newest 200,000 raw samples and all windows and alerts.")
    else:
        st.caption("Raw samples are saved alongside classified windows and alerts in the local SQLite database.")
    with st.container(horizontal=True, gap="small"):
        st.download_button(
            "Download database backup",
            db.create_backup_bytes,
            file_name=f"safestep_backup_{datetime.now():%Y%m%d_%H%M%S}.db",
            mime="application/octet-stream",
        )
        if config.SAMPLE_DATA_PATH.exists():
            st.download_button(
                "Download sample data",
                config.SAMPLE_DATA_PATH.read_bytes(),
                file_name="sample_sensor_data.csv",
                mime="text/csv",
            )
