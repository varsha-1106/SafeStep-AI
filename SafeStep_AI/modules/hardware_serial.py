"""ESP32 Serial Communication Preparation Module using PySerial.

Supports future physical hardware integration:
  - ESP32 + 3x FSR pressure sensors + MPU6050 6-axis IMU + MOSFET vibration motor driver.
Never fakes a live hardware connection when no physical COM port is connected.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import serial
import serial.tools.list_ports

from modules.preprocessing import validate_sensor_sample


PROTOCOL_SCHEMA_EXAMPLE = {
    "heel": 120.0,
    "mid": 90.0,
    "toe": 145.0,
    "ax": 0.12,
    "ay": 0.05,
    "az": 9.81,
    "gx": 0.01,
    "gy": 0.02,
    "gz": 0.03,
}


def list_available_ports() -> list[dict[str, str]]:
    """Enumerate available OS serial COM ports without requiring hardware."""
    try:
        ports = serial.tools.list_ports.comports()
        return [
            {
                "device": p.device,
                "description": p.description or "Serial Device",
                "hwid": p.hwid or "",
            }
            for p in ports
        ]
    except Exception:
        return []


def parse_serial_payload(raw_line: str) -> tuple[bool, str, dict[str, Any]]:
    """Parse either JSON or CSV telemetry packet from ESP32 serial stream.

    Supported formats:
      1. JSON: {"heel":120,"mid":90,"toe":145,"ax":0.12,"ay":0.05,"az":9.81,"gx":0.01,"gy":0.02,"gz":0.03}
      2. CSV (9 columns): heel,mid,toe,ax,ay,az,gx,gy,gz
    """
    text = (raw_line or "").strip()
    if not text:
        return False, "Empty serial line.", {}

    payload: dict[str, Any]
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                return False, "JSON payload must be an object.", {}
            payload = dict(parsed)
        except json.JSONDecodeError as exc:
            return False, f"Malformed JSON packet: {exc}", {}
    else:
        parts = [p.strip() for p in text.split(",")]
        if len(parts) != 9:
            return False, f"CSV packet must have 9 values (got {len(parts)}).", {}
        keys = ("heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz")
        payload = dict(zip(keys, parts))

    payload["timestamp"] = datetime.now().isoformat(timespec="milliseconds")
    payload["source_mode"] = "HARDWARE"
    payload["is_simulated"] = False
    payload["scenario"] = "Hardware Stream"
    return validate_sensor_sample(payload)


def format_vibration_command(
    intensity: int = 220,
    duration_ms: int = 400,
    pattern: str = "DOUBLE_PULSE",
) -> str:
    """Build outgoing JSON command for future ESP32 MOSFET vibration-motor driver."""
    clamped_pwm = max(0, min(255, int(intensity)))
    clamped_ms = max(50, min(3000, int(duration_ms)))
    cmd = {
        "cmd": "VIBRATE",
        "pwm": clamped_pwm,
        "duration_ms": clamped_ms,
        "pattern": pattern,
    }
    return json.dumps(cmd)


class ESP32SerialClient:
    """Manages PySerial connection, non-blocking reads, reconnection, and alert TX."""

    def __init__(self, baudrate: int = 115200, timeout: float = 0.2) -> None:
        self.port: str | None = None
        self.baudrate = int(baudrate)
        self.timeout = float(timeout)
        self._serial: serial.Serial | None = None
        self.last_error: str | None = None
        self.packets_received: int = 0
        self.packets_invalid: int = 0

    @property
    def is_connected(self) -> bool:
        return self._serial is not None and bool(self._serial.is_open)

    def connect(self, port: str, baudrate: int | None = None) -> tuple[bool, str]:
        if not port:
            self.last_error = "No COM port selected."
            return False, self.last_error
        self.disconnect()
        if baudrate is not None:
            self.baudrate = int(baudrate)
        try:
            self._serial = serial.Serial(port=port, baudrate=self.baudrate, timeout=self.timeout)
            self.port = port
            self.last_error = None
            return True, f"Connected to {port} at {self.baudrate} baud."
        except serial.SerialException as exc:
            self._serial = None
            self.last_error = f"Serial connection failed on {port}: {exc}"
            return False, self.last_error
        except Exception as exc:
            self._serial = None
            self.last_error = f"Unexpected serial error: {exc}"
            return False, self.last_error

    def disconnect(self) -> None:
        if self._serial is not None:
            try:
                if self._serial.is_open:
                    self._serial.close()
            except Exception:
                pass
        self._serial = None

    def reconnect(self) -> tuple[bool, str]:
        if not self.port:
            return False, "No previous COM port configured for reconnection."
        return self.connect(self.port, self.baudrate)

    def read_available_packets(self, max_packets: int = 25) -> tuple[list[dict[str, Any]], list[str]]:
        """Read and validate queued lines from the ESP32 serial buffer."""
        if not self.is_connected or self._serial is None:
            return [], ["Hardware serial port is not connected."]

        samples: list[dict[str, Any]] = []
        errors: list[str] = []
        try:
            count = 0
            while self._serial.in_waiting > 0 and count < max_packets:
                raw = self._serial.readline().decode("utf-8", errors="replace")
                count += 1
                if not raw.strip():
                    continue
                ok, msg, sample = parse_serial_payload(raw)
                if ok:
                    self.packets_received += 1
                    samples.append(sample)
                else:
                    self.packets_invalid += 1
                    errors.append(msg)
        except serial.SerialException as exc:
            self.last_error = f"Serial read error: {exc}"
            errors.append(self.last_error)
            self.disconnect()
        return samples, errors

    def send_vibration_command(
        self,
        intensity: int = 220,
        duration_ms: int = 400,
        pattern: str = "DOUBLE_PULSE",
    ) -> tuple[bool, str, str]:
        """Transmit formatted vibration command if hardware is connected."""
        payload = format_vibration_command(intensity=intensity, duration_ms=duration_ms, pattern=pattern)
        if not self.is_connected or self._serial is None:
            return False, "Hardware not connected — command prepared for future ESP32 transmission.", payload
        try:
            self._serial.write((payload + "\n").encode("utf-8"))
            self._serial.flush()
            return True, f"Transmitted command to {self.port}.", payload
        except serial.SerialException as exc:
            self.last_error = f"Failed to send command: {exc}"
            return False, self.last_error, payload
