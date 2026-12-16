import assert from "node:assert/strict";
import * as THREE from "three";
import { imuTilt, pressureColor, stepOrientation, walkPose } from "./shoe_pose.mjs";
import { poseShoe } from "./shoe_scene.mjs";

const heelStrike = walkPose(0, "Normal Walking");
assert.ok(heelStrike.pitch > 0.4, "heel strike keeps the toe up");
assert.equal(heelStrike.lift, 0);

const midStance = walkPose(0.31, "Normal Walking");
assert.ok(Math.abs(midStance.pitch) < 0.12, `mid stance pitch ${midStance.pitch}`);

const toeOff = walkPose(0.6, "Normal Walking");
assert.ok(toeOff.pitch < -0.4, "toe-off lifts the heel");

const swing = walkPose(0.82, "Normal Walking");
assert.ok(swing.lift > 0.08, "swing lifts the shoe");

const unstable = walkPose(0.125, "Unstable Walking Pattern");
assert.ok(Math.abs(unstable.roll) > 0.1, "unstable walking rolls the shoe");
assert.equal(walkPose(0.125, "Normal Walking").roll, 0);

const sudden = walkPose(0.32, "Sudden Movement");
const calmSame = walkPose(0.32, "Normal Walking");
assert.ok(sudden.pitch > calmSame.pitch + 0.2, "sudden movement adds a pitch hitch");

const flat = imuTilt({ ax: 0, ay: 0, az: 9.81 });
assert.ok(Math.abs(flat.pitch) < 1e-6 && Math.abs(flat.roll) < 1e-6);
const toeAccel = imuTilt({ ax: 3, ay: 0, az: 9.81 });
assert.ok(toeAccel.pitch > 0.2, "positive ax raises the toe");
const rightAccel = imuTilt({ ax: 0, ay: 3, az: 9.81 });
assert.ok(rightAccel.roll > 0.2, "positive ay lifts the right side");

const fromGyro = stepOrientation({ pitch: 0, roll: 0, yaw: 0 }, { ax: 0, ay: 0, az: 9.81, gy: 2, gx: 0, gz: 0 }, 0.05);
assert.ok(fromGyro.pitch > 0, "positive gy raises the toe");

const low = pressureColor(0, false);
assert.ok(low.b > low.r, "unloaded sole is blue");
const high = pressureColor(320, false);
assert.ok(high.r > high.b, "heavy pressure is red");
const alarmColor = pressureColor(10, true);
assert.ok(alarmColor.r > 0.9 && alarmColor.g < 0.4);

// The sneaker rolls on its sole: heel edge at heel strike, toe edge at toe-off.
function markedShoe() {
  const pivot = new THREE.Group();
  const shoe = new THREE.Group();
  const toe = new THREE.Object3D();
  toe.position.set(0, 0, -0.5);
  const heel = new THREE.Object3D();
  heel.position.set(0, 0, 0.5);
  shoe.add(toe, heel);
  pivot.add(shoe);
  return { pivot, shoe, toe, heel };
}
const worldY = (obj) => new THREE.Vector3().setFromMatrixPosition(obj.matrixWorld).y;
const worldZ = (obj) => new THREE.Vector3().setFromMatrixPosition(obj.matrixWorld).z;

const strike = markedShoe();
poseShoe(strike.pivot, strike.shoe, { pitch: 0.5, roll: 0, lift: 0, yaw: 0, slide: 0 });
strike.pivot.updateMatrixWorld(true);
assert.ok(worldY(strike.toe) > worldY(strike.heel) + 0.2, "heel strike lifts the toe");
assert.ok(Math.abs(worldY(strike.heel) - 0) < 0.05, "heel stays on the floor at heel strike");

const push = markedShoe();
poseShoe(push.pivot, push.shoe, { pitch: -0.5, roll: 0, lift: 0, yaw: 0, slide: 0 });
push.pivot.updateMatrixWorld(true);
assert.ok(worldY(push.heel) > worldY(push.toe) + 0.2, "toe-off lifts the heel");
assert.ok(Math.abs(worldY(push.toe)) < 0.05, "toe stays on the floor at toe-off");

const slid = markedShoe();
poseShoe(slid.pivot, slid.shoe, { pitch: -0.2, roll: 0.14, lift: 0, yaw: -0.18, slide: 0.35 });
slid.pivot.updateMatrixWorld(true);
assert.ok(worldZ(slid.toe) < -0.6, "a near-slip slides the shoe toward the toe");
assert.ok(worldZ(slid.toe) < worldZ(slid.heel), "the toe still points forward during the slip");
assert.ok(worldY(slid.toe) > -0.05 && worldY(slid.heel) > -0.05, "the slip keeps the sole above the floor");

console.log("shoe pose checks passed");
