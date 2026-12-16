/**
 * Walk-cycle and IMU pose for the laptop shoe view.
 *
 * Shoe frame (Three.js, y-up, right-handed):
 *   toe is -Z, heel is +Z, right side is +X, sole up is +Y.
 * Positive rotation.x lifts the toe. Positive rotation.z lifts the right side.
 * Sensor frame matches that shoe: +ax is toward the toe, +ay is toward the
 * right side, +az is up when the sole is flat. +gy raises the toe, +gx lifts
 * the right side.
 */

const COLOR_STOPS = [
  [0.231, 0.51, 0.965],
  [0.024, 0.714, 0.831],
  [0.961, 0.62, 0.043],
  [0.937, 0.267, 0.267],
];

export function strideSeconds(scenario) {
  if (scenario === "Unstable Walking Pattern") return 0.9;
  if (scenario === "Sudden Movement") return 1.0;
  if (scenario === "Irregular Gait Pattern") return 1.3;
  if (scenario === "Unusual Pressure Distribution") return 1.12;
  return 1.05;
}

export function walkPose(phase, scenario) {
  let p = ((Number(phase) % 1) + 1) % 1;
  if (scenario === "Irregular Gait Pattern") {
    p = p < 0.75 ? (p / 0.75) * 0.55 : 0.55 + ((p - 0.75) / 0.25) * 0.45;
  }
  const stanceEnd = scenario === "Unusual Pressure Distribution" ? 0.48 : 0.62;
  let pitch;
  let lift;
  if (p < stanceEnd) {
    const along = p / stanceEnd;
    pitch = 0.55 + along * (-1.2);
    lift = 0;
  } else {
    const along = (p - stanceEnd) / (1 - stanceEnd);
    pitch = -0.65 + along * 1.2;
    lift = Math.sin(along * Math.PI) * 0.16;
  }
  let roll = 0;
  if (scenario === "Unstable Walking Pattern") {
    roll += Math.sin(p * Math.PI * 4) * 0.18;
  }
  if (scenario === "Irregular Gait Pattern") {
    roll += Math.sin(p * Math.PI * 2) * 0.1;
  }
  if (scenario === "Sudden Movement") {
    const burst = Math.exp(-((p - 0.32) ** 2) / 0.0015);
    pitch += burst * 0.4;
  }
  return { pitch, roll, lift, z: 0 };
}

export function imuTilt(sample) {
  const ax = Number(sample?.ax) || 0;
  const ay = Number(sample?.ay) || 0;
  const az = Number(sample?.az);
  const up = Math.max(Math.abs(Number.isFinite(az) ? az : 9.81), 0.2);
  return {
    pitch: Math.atan2(ax, up),
    roll: Math.atan2(ay, up),
  };
}

export function stepOrientation(state, sample, dt) {
  const target = imuTilt(sample);
  const step = Math.max(0, Number(dt) || 0);
  const blend = 1 - Math.exp(-step * 4);
  const pitched = (Number(state?.pitch) || 0) + (Number(sample?.gy) || 0) * step;
  const rolled = (Number(state?.roll) || 0) + (Number(sample?.gx) || 0) * step;
  let yaw = (Number(state?.yaw) || 0) + (Number(sample?.gz) || 0) * step;
  yaw *= Math.exp(-step * 2);
  return {
    pitch: pitched + (target.pitch - pitched) * blend,
    roll: rolled + (target.roll - rolled) * blend,
    yaw,
  };
}

export function slipAmount(current, alarm, dt) {
  const step = Math.max(0, Number(dt) || 0);
  const value = Number(current) || 0;
  if (alarm) return Math.min(1, value + step * 0.85);
  return Math.max(0, value - step * 1.3);
}

export function pressureColor(kpa, alarm) {
  if (alarm) return { r: 0.937, g: 0.267, b: 0.267 };
  const t = Math.min(1, Math.max(0, (Number(kpa) || 0) / 320));
  const scaled = t * (COLOR_STOPS.length - 1);
  const index = Math.min(COLOR_STOPS.length - 2, Math.floor(scaled));
  const mix = scaled - index;
  const from = COLOR_STOPS[index];
  const to = COLOR_STOPS[index + 1];
  return {
    r: from[0] + (to[0] - from[0]) * mix,
    g: from[1] + (to[1] - from[1]) * mix,
    b: from[2] + (to[2] - from[2]) * mix,
  };
}

/**
 * Emission for one plantar pressure pad: colour from the pressure scale and an
 * intensity that rises with load. Each pad is driven on its own.
 */
export function padEmission(kpa, walking) {
  const load = Math.min(1, Math.max(0, (Number(kpa) || 0) / 260));
  const c = pressureColor(kpa, false);
  return { r: c.r, g: c.g, b: c.b, load, intensity: walking ? 0.15 + 2.4 * load : 0.05 };
}
