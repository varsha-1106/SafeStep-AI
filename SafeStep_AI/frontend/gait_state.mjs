/**
 * Pure state logic shared by the shoe view and the walker view.
 *
 * Both views are driven by one simulated state from Streamlit:
 *   status  : "IDLE" | "NORMAL" | "UNCERTAIN" | "RISK CONFIRMED"
 *   alarm_id: changes each time the risk engine raises a new alert
 * Nothing here touches the DOM or Three.js so it can be checked in Node.
 */

export const PALETTE = {
  IDLE: { hex: 0x64748b, css: "#64748b", label: "Idle" },
  NORMAL: { hex: 0x34d399, css: "#34d399", label: "Normal" },
  UNCERTAIN: { hex: 0xfbbf24, css: "#fbbf24", label: "Uncertain" },
  "RISK CONFIRMED": { hex: 0xf87171, css: "#f87171", label: "Risk confirmed" },
};

export function normaliseStatus(status) {
  return Object.prototype.hasOwnProperty.call(PALETTE, status) ? status : "IDLE";
}

/**
 * How each status changes the motion.
 *   speed   : walk-cycle time scale (1 = the clip's natural pace)
 *   haptic  : 0 = shoe quiet, 1 = caution pulse, 2 = alert buzz
 *   ring    : strength of the floor ring at the foot (0..1)
 */
export function stateStyle(status) {
  switch (normaliseStatus(status)) {
    case "NORMAL":
      return { speed: 1.0, haptic: 0, ring: 0.35 };
    case "UNCERTAIN":
      return { speed: 0.62, haptic: 1, ring: 1.0 };
    case "RISK CONFIRMED":
      return { speed: 0.5, haptic: 2, ring: 1.0 };
    default:
      return { speed: 0.0, haptic: 0, ring: 0.0 };
  }
}

/** Ease a value toward a target at `rate` per second (frame-rate independent). */
export function approach(current, target, rate, dt) {
  const k = 1 - Math.exp(-Math.max(0, rate) * Math.max(0, dt));
  return current + (target - current) * k;
}

const smooth = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
const bump = (a, peak, b, x) => (x <= peak ? smooth(a, peak, x) : 1 - smooth(peak, b, x));

export const STUMBLE_SECONDS = 2.4;

/**
 * Stumble-and-catch envelope for progress p in [0, 1].
 * Trip (foot snags, torso pitches forward), catch (quick step, arms out),
 * recover (back upright at a cautious pace). The lean is capped well short of
 * a fall: the character is alerted and recovers.
 *   lean       : forward torso pitch (rad)
 *   armsOut    : shoulder abduction (rad)
 *   armsFwd    : arms reaching forward (rad)
 *   dip        : hips drop (m)
 *   surge      : body shifted forward (m)
 *   headUp     : head counter-rotation (rad)
 *   timeScale  : multiplier on the walk clip speed
 */
export function stumblePose(p) {
  const x = Math.min(1, Math.max(0, Number(p) || 0));
  const lean = 0.5 * bump(0.0, 0.16, 0.75, x);
  const armsOut = 1.05 * bump(0.06, 0.3, 0.85, x);
  const armsFwd = 0.55 * bump(0.04, 0.22, 0.7, x);
  const dip = 0.07 * bump(0.0, 0.18, 0.6, x);
  const surge = 0.12 * bump(0.0, 0.2, 0.9, x);
  const headUp = 0.32 * bump(0.1, 0.3, 0.8, x);
  let timeScale;
  if (x < 0.14) timeScale = 0.15; // foot snags, stride stalls
  else if (x < 0.42) timeScale = 1.7; // quick catch step
  else timeScale = 1.7 + (0.55 - 1.7) * smooth(0.42, 1, x); // settle to caution pace
  return { lean, armsOut, armsFwd, dip, surge, headUp, timeScale };
}

/**
 * Advance the shared motion state by dt seconds.
 * A stumble starts when the status enters RISK CONFIRMED or a new alarm id
 * arrives, and always plays to the end. `opts.stumbleSeconds` lets a view match
 * the stumble window to an authored clip so the animation and the status
 * effects finish together.
 *
 * One-frame events on the returned state:
 *   enteredUncertain : the status just became UNCERTAIN
 *   stumbleStarted   : a new stumble (risk event) just began
 */
export function stepMotion(prev, data, dt, opts = {}) {
  const status = normaliseStatus(data?.status);
  const alarmId = data?.alarm_id ?? null;
  const style = stateStyle(status);
  const seconds = Number(opts.stumbleSeconds) > 0 ? Number(opts.stumbleSeconds) : STUMBLE_SECONDS;
  const state = {
    status,
    alarmId: prev?.alarmId ?? null,
    stumble: prev?.stumble ?? -1,
    speed: prev?.speed ?? style.speed,
    ring: prev?.ring ?? 0,
    alert: prev?.alert ?? 0,
    clock: (prev?.clock ?? 0) + Math.max(0, dt),
    enteredUncertain: status === "UNCERTAIN" && prev?.status !== "UNCERTAIN",
    stumbleStarted: false,
  };
  const enteredRisk = status === "RISK CONFIRMED" && prev?.status !== "RISK CONFIRMED";
  const newAlarm = alarmId !== null && alarmId !== state.alarmId;
  if (newAlarm) state.alarmId = alarmId;
  if ((enteredRisk || (newAlarm && status === "RISK CONFIRMED")) && state.stumble < 0) {
    state.stumble = 0;
    state.stumbleStarted = true;
  } else if (state.stumble >= 0) {
    state.stumble += Math.max(0, dt) / seconds;
    if (state.stumble >= 1) state.stumble = -1;
  }
  state.speed = approach(state.speed, style.speed, 3, dt);
  state.ring = approach(state.ring, style.ring, 4, dt);
  state.alert = approach(state.alert, status === "RISK CONFIRMED" ? 1 : 0, 6, dt);
  return state;
}

/** Vibration offset for the shoe/foot: a fine buzz for haptic 1, stronger for 2. */
export function hapticJitter(haptic, clock) {
  if (!haptic) return 0;
  const amp = haptic === 1 ? 0.004 : 0.009;
  // Pulsed: 0.35 s buzz then rest, like a short motor burst.
  const gate = (clock % 0.9) < 0.35 ? 1 : 0;
  return amp * gate * Math.sin(clock * 2 * Math.PI * 38);
}
