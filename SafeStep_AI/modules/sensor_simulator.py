"""Realistic plantar pressure (3x FSR) and 6-axis IMU (MPU6050) sensor simulator."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np

import config


class SensorSimulator:
    """Generates internally consistent, scenario-driven gait telemetry.

    Units:
      - heel, mid, toe: simulated plantar pressure in kPa (0 - 400 kPa)
      - ax, ay, az: linear acceleration in m/s^2 (gravity ~9.81 m/s^2 on az)
      - gx, gy, gz: angular velocity in rad/s
    """

    def __init__(self, seed: int = config.RANDOM_SEED, sampling_hz: int = config.DEFAULT_SIMULATION_HZ) -> None:
        self.rng = np.random.default_rng(seed)
        self.sampling_hz = max(5, int(sampling_hz))
        self.step_index = 0
        self.scenario = "Normal Walking"
        self.user_scale = 1.0  # slight user-specific gait amplitude factor
        self.user_cadence = 1.0
        # Offline replay of one generated walk. Default generation is unchanged.
        self.replay_enabled = False
        self._recording: list[dict[str, Any]] = []
        self._replay_pos = 0
        self._replay_key: tuple[Any, ...] | None = None
        self._demo_pos = 0

    def set_scenario(self, scenario: str) -> None:
        if scenario != config.DEMO_SCENARIO and scenario not in config.SIMULATION_SCENARIOS:
            raise ValueError(f"Unsupported simulation scenario: {scenario}")
        if scenario != self.scenario:
            self._demo_pos = 0
        self.scenario = scenario

    def set_sampling_hz(self, hz: int) -> None:
        self.sampling_hz = max(5, min(100, int(hz)))

    def set_user_gait_profile(self, user_id: int, foot_length_mm: float = 265.0) -> None:
        """Give each user subtle realistic biomechanical differences (cadence & load)."""
        self.user_scale = float(np.clip(foot_length_mm / 265.0, 0.82, 1.18))
        self.user_cadence = 0.94 + ((int(user_id) % 5) * 0.03)

    def set_replay(self, enabled: bool) -> None:
        """Loop one recorded simulated walk for the current scenario. Stays on this laptop."""
        enabled = bool(enabled)
        if enabled != self.replay_enabled:
            self._recording = []
            self._replay_pos = 0
            self._replay_key = None
        self.replay_enabled = enabled

    def _demo_gait(self, count: int) -> str:
        """Gait for the next batch of the guided demo, then advance the loop."""
        pos = self._demo_pos % sum(length for _, length in config.DEMO_PHASES)
        self._demo_pos += count
        for gait, length in config.DEMO_PHASES:
            if pos < length:
                return gait
            pos -= length
        return config.DEMO_PHASES[0][0]

    def reset(self) -> None:
        self.step_index = 0
        self._demo_pos = 0
        self._recording = []
        self._replay_pos = 0
        self._replay_key = None

    def _generate_sample_at(self, idx: int, timestamp: datetime, scenario: str) -> dict[str, Any]:
        dt = 1.0 / self.sampling_hz
        t = idx * dt * self.user_cadence
        # Gait cycle ~1.05 s
        cycle_freq = 2.0 * np.pi / 1.05
        phase = (t * cycle_freq) % (2.0 * np.pi)

        # Stance phase occupies ~60% of gait cycle (0 to 1.2*pi)
        # Heel strike -> Mid-foot roll -> Toe push-off
        heel_wave = np.exp(-((phase - 0.55) ** 2) / 0.18)
        mid_wave = np.exp(-((phase - 1.55) ** 2) / 0.25)
        toe_wave = np.exp(-((phase - 2.60) ** 2) / 0.20)

        base_heel = 195.0 * heel_wave * self.user_scale
        base_mid = 140.0 * mid_wave * self.user_scale
        base_toe = 210.0 * toe_wave * self.user_scale

        # Normal walking baseline IMU
        ax = 1.1 * np.sin(phase) + 0.35 * np.cos(2 * phase)
        ay = 0.55 * np.cos(phase)
        az = config.ACCEL_GRAVITY + 1.8 * np.sin(2 * phase + 0.3)
        gx = 0.25 * np.cos(phase)
        gy = 0.85 * np.sin(phase)
        gz = 0.18 * np.sin(2 * phase)

        noise_p = 4.5
        noise_a = 0.18
        noise_g = 0.05

        if scenario == "Normal Walking":
            pass

        elif scenario == "Unusual Pressure Distribution":
            # Slip-risk pattern: heel slip / forefoot unloading or heavy lateral-toe overload
            base_heel *= 0.38
            base_mid *= 0.65
            base_toe = (base_toe * 1.45) + 45.0 * (0.5 + 0.5 * np.sin(phase * 1.5))
            ax += 0.9 * np.sin(2.5 * phase)
            ay += 1.4 * np.cos(1.8 * phase)
            az += 1.2 * np.sin(3.0 * phase)
            gx += 0.45 * np.sin(2.0 * phase)
            gy += 0.65 * np.cos(2.0 * phase)
            noise_p = 9.0

        elif scenario == "Unstable Walking Pattern":
            # High step-to-step variance, wobble, micro-slips
            wobble = np.sin(t * 9.5) * 0.45 + np.cos(t * 14.2) * 0.30
            base_heel *= max(0.2, 1.0 + 0.55 * wobble)
            base_mid *= max(0.2, 1.0 - 0.40 * wobble)
            base_toe *= max(0.2, 1.0 + 0.50 * np.sin(t * 7.0))
            ax += 2.6 * np.sin(t * 8.5)
            ay += 2.8 * np.cos(t * 7.2)
            az += 3.1 * np.sin(t * 11.0)
            gx += 1.55 * np.sin(t * 8.0)
            gy += 1.35 * np.cos(t * 9.3)
            gz += 1.15 * np.sin(t * 6.5)
            noise_p = 14.0
            noise_a = 0.55
            noise_g = 0.18

        elif scenario == "Sudden Movement":
            # Sharp transient slip/lunge spikes every ~1.2 seconds
            burst = np.exp(-(((t % 1.2) - 0.35) ** 2) / 0.012)
            base_heel = base_heel * (1.0 - 0.6 * burst) + 150.0 * burst * (idx % 2)
            base_toe = base_toe + 135.0 * burst
            ax += 6.5 * burst * np.sign(np.sin(t * 12.0) + 0.01)
            ay += 5.2 * burst
            az += 7.8 * burst
            gx += 3.2 * burst
            gy += 2.8 * burst
            gz += 2.4 * burst
            noise_p = 11.0
            noise_a = 0.45
            noise_g = 0.14

        elif scenario == "Irregular Gait Pattern":
            # Asymmetric cadence, dragging mid-foot, erratic braking/acceleration
            asym = 0.5 + 0.5 * np.sin(t * 2.1)
            base_heel = 95.0 * asym + 85.0 * np.abs(np.sin(phase * 1.35))
            base_mid = 165.0 * (0.4 + 0.6 * np.cos(phase * 0.85) ** 2)
            base_toe = 120.0 * (0.3 + 0.7 * np.sin(phase * 1.7 + 0.8) ** 2)
            ax += 2.1 * np.sin(phase * 2.3) + 1.2 * np.cos(t * 5.7)
            ay += 1.9 * np.sin(t * 4.9)
            az += 2.4 * np.cos(t * 6.8)
            gx += 1.1 * np.sin(t * 5.2)
            gy += 1.4 * np.cos(t * 4.4)
            gz += 0.9 * np.sin(t * 6.1)
            noise_p = 12.0
            noise_a = 0.42
            noise_g = 0.12

        heel = float(np.clip(base_heel + self.rng.normal(0.0, noise_p), 0.0, config.FSR_MAX_KPA))
        mid = float(np.clip(base_mid + self.rng.normal(0.0, noise_p), 0.0, config.FSR_MAX_KPA))
        toe = float(np.clip(base_toe + self.rng.normal(0.0, noise_p), 0.0, config.FSR_MAX_KPA))

        ax_v = float(ax + self.rng.normal(0.0, noise_a))
        ay_v = float(ay + self.rng.normal(0.0, noise_a))
        az_v = float(az + self.rng.normal(0.0, noise_a))
        gx_v = float(gx + self.rng.normal(0.0, noise_g))
        gy_v = float(gy + self.rng.normal(0.0, noise_g))
        gz_v = float(gz + self.rng.normal(0.0, noise_g))

        return {
            "timestamp": timestamp.isoformat(timespec="milliseconds"),
            "source_mode": "SIMULATION",
            "is_simulated": True,
            "scenario": scenario,
            "heel": round(heel, 2),
            "mid": round(mid, 2),
            "toe": round(toe, 2),
            "ax": round(ax_v, 4),
            "ay": round(ay_v, 4),
            "az": round(az_v, 4),
            "gx": round(gx_v, 4),
            "gy": round(gy_v, 4),
            "gz": round(gz_v, 4),
        }

    def _replay_key_for(self, scenario: str) -> tuple[Any, ...]:
        return (scenario, int(self.sampling_hz), round(self.user_cadence, 3), round(self.user_scale, 3))

    def _record_walk(self, scenario: str) -> None:
        """Generate one fixed 8-second walk with a private RNG, then restore live generation state."""
        count = max(int(self.sampling_hz) * 8, 40)
        saved_rng = self.rng
        saved_index = self.step_index
        self.rng = np.random.default_rng(config.RANDOM_SEED)
        self.step_index = 0
        start = datetime.now()
        recorded: list[dict[str, Any]] = []
        for index in range(count):
            recorded.append(self._generate_sample_at(index, start, scenario))
            self.step_index += 1
        self.rng = saved_rng
        self.step_index = saved_index
        self._recording = recorded
        self._replay_pos = 0
        self._replay_key = self._replay_key_for(scenario)

    def _replay_batch(self, count: int, scenario: str) -> list[dict[str, Any]]:
        key = self._replay_key_for(scenario)
        if not self._recording or self._replay_key != key:
            self._record_walk(scenario)
        dt_ms = 1000.0 / self.sampling_hz
        now = datetime.now()
        start_time = now - timedelta(milliseconds=dt_ms * max(0, count - 1))
        batch: list[dict[str, Any]] = []
        for index in range(count):
            source = self._recording[self._replay_pos % len(self._recording)]
            sample = dict(source)
            sample["timestamp"] = (start_time + timedelta(milliseconds=dt_ms * index)).isoformat(timespec="milliseconds")
            sample["scenario"] = scenario
            batch.append(sample)
            self._replay_pos += 1
        return batch

    def next_batch(self, count: int = 10, scenario: str | None = None) -> list[dict[str, Any]]:
        active_scenario = scenario or self.scenario
        if active_scenario == config.DEMO_SCENARIO:
            active_scenario = self._demo_gait(count)
        if active_scenario not in config.SIMULATION_SCENARIOS:
            active_scenario = "Normal Walking"
        if self.replay_enabled:
            return self._replay_batch(count, active_scenario)
        dt_ms = 1000.0 / self.sampling_hz
        now = datetime.now()
        start_time = now - timedelta(milliseconds=dt_ms * max(0, count - 1))
        batch: list[dict[str, Any]] = []
        for i in range(count):
            ts = start_time + timedelta(milliseconds=dt_ms * i)
            batch.append(self._generate_sample_at(self.step_index, ts, active_scenario))
            self.step_index += 1
        return batch
