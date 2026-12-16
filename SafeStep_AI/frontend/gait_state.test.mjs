import assert from "node:assert/strict";
import { STUMBLE_SECONDS, hapticJitter, stateStyle, stepMotion, stumblePose } from "./gait_state.mjs";

// Status → motion.
assert.equal(stateStyle("NORMAL").speed, 1);
assert.ok(stateStyle("UNCERTAIN").speed < stateStyle("NORMAL").speed, "uncertain slows the walk");
assert.equal(stateStyle("UNCERTAIN").haptic, 1, "uncertain pulses the shoe");
assert.equal(stateStyle("RISK CONFIRMED").haptic, 2);
assert.equal(stateStyle("NORMAL").haptic, 0);
assert.equal(stateStyle("bogus").speed, 0, "unknown status is idle");

// The stumble never becomes a fall, and it ends upright.
let maxLean = 0;
for (let i = 0; i <= 100; i += 1) {
  const p = stumblePose(i / 100);
  maxLean = Math.max(maxLean, p.lean);
  assert.ok(p.dip < 0.1, "hips never drop toward the floor");
}
assert.ok(maxLean > 0.3, "the trip is visible");
assert.ok(maxLean < 0.6, "the lean stays well short of a fall");
const end = stumblePose(1);
assert.ok(end.lean < 1e-6 && end.armsOut < 1e-6 && end.surge < 1e-6, "recovers upright");
assert.ok(stumblePose(0.3).armsOut > 0.6, "arms go out to catch balance");

// Entering RISK CONFIRMED starts one stumble that plays out, then the walker recovers.
let m = stepMotion(null, { status: "NORMAL" }, 0.1);
assert.equal(m.stumble, -1);
m = stepMotion(m, { status: "RISK CONFIRMED", alarm_id: 4 }, 0.05);
assert.ok(m.stumble >= 0, "risk starts a stumble");
for (let t = 0; t < STUMBLE_SECONDS + 0.2; t += 0.05) m = stepMotion(m, { status: "RISK CONFIRMED", alarm_id: 4 }, 0.05);
assert.equal(m.stumble, -1, "stumble finishes while the alert holds");
assert.ok(m.alert > 0.9, "alert stays on while risk is confirmed");
m = stepMotion(m, { status: "RISK CONFIRMED", alarm_id: 5 }, 0.05);
assert.ok(m.stumble >= 0, "a new alarm id replays the catch");
for (let t = 0; t < 3; t += 0.05) m = stepMotion(m, { status: "NORMAL", alarm_id: 5 }, 0.05);
assert.ok(m.alert < 0.05 && Math.abs(m.speed - 1) < 0.05, "back to a normal walk");

assert.equal(hapticJitter(0, 0.1), 0);
assert.ok(Math.abs(hapticJitter(2, 0.0066)) > 0, "alert buzz moves the foot");
console.log("gait state checks passed");

// Entry events and clip-length stumble timing.
let e = stepMotion(null, { status: "NORMAL" }, 0.05);
e = stepMotion(e, { status: "UNCERTAIN" }, 0.05);
assert.equal(e.enteredUncertain, true, "entering UNCERTAIN is flagged once");
e = stepMotion(e, { status: "UNCERTAIN" }, 0.05);
assert.equal(e.enteredUncertain, false, "staying UNCERTAIN does not re-flag");
e = stepMotion(e, { status: "RISK CONFIRMED", alarm_id: 9 }, 0.05, { stumbleSeconds: 1.5 });
assert.equal(e.stumbleStarted, true, "a risk event starts one stumble");
let frames = 0;
while (e.stumble >= 0 && frames < 200) {
  e = stepMotion(e, { status: "RISK CONFIRMED", alarm_id: 9 }, 0.05, { stumbleSeconds: 1.5 });
  assert.equal(e.stumbleStarted, false);
  frames += 1;
}
assert.ok(Math.abs(frames * 0.05 - 1.5) < 0.11, `stumble window follows the clip length (${frames * 0.05}s)`);
console.log("gait state event checks passed");
