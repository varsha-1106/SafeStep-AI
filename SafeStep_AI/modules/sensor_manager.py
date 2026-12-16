"""Unified sensor acquisition manager switching cleanly between Simulation and Hardware modes."""

from __future__ import annotations

from collections import deque
from typing import Any

import pandas as pd

import config
from modules.hardware_serial import ESP32SerialClient
from modules.preprocessing import preprocess_window
from modules.sensor_simulator import SensorSimulator


class SensorManager:
    """Maintains circular telemetry buffer and routes Simulation vs Hardware ingestion."""

    def __init__(self, buffer_size: int = config.HISTORY_BUFFER_SIZE) -> None:
        self.simulator = SensorSimulator()
        self.serial_client = ESP32SerialClient()
        self.buffer: deque[dict[str, Any]] = deque(maxlen=buffer_size)
        self.mode: str = "SIMULATION"  # "SIMULATION" or "HARDWARE"
        self.is_monitoring: bool = False
        self.total_observations: int = 0
        self.last_errors: list[str] = []

    def set_mode(self, mode: str) -> None:
        if mode not in ("SIMULATION", "HARDWARE"):
            raise ValueError(f"Invalid mode: {mode}")
        self.mode = mode

    def reset_buffer(self) -> None:
        self.buffer.clear()
        self.simulator.reset()
        self.last_errors.clear()

    def step(self, batch_size: int = 10) -> list[dict[str, Any]]:
        """Acquire the next batch of readings according to the active mode."""
        self.last_errors = []
        if self.mode == "SIMULATION":
            samples = self.simulator.next_batch(count=batch_size)
        else:
            samples, errors = self.serial_client.read_available_packets(max_packets=batch_size)
            self.last_errors = errors

        if samples:
            self.buffer.extend(samples)
            self.total_observations += len(samples)
        return samples

    def get_buffer_df(self, tail_n: int | None = None) -> pd.DataFrame:
        items = list(self.buffer)
        if tail_n is not None and tail_n > 0:
            items = items[-tail_n:]
        return preprocess_window(items)

    def get_latest_sample(self) -> dict[str, Any] | None:
        return self.buffer[-1] if self.buffer else None

    def connection_status_label(self) -> str:
        if self.mode == "SIMULATION":
            return "Simulated Stream Active" if self.is_monitoring else "Simulation Ready (Idle)"
        if self.serial_client.is_connected:
            return f"ESP32 Connected ({self.serial_client.port})"
        return "Hardware Disconnected (No COM Port)"
