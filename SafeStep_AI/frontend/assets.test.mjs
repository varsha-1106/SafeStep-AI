// Loads the shipped GLBs with the real three.js loader and checks the viewer's
// assumptions about them: SafeStep shoe frame and sensors, legacy fallbacks, clip names.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { PAD_ZONES, isSafeStepShoe, prepareShoe } from "./shoe_scene.mjs";

const models = new URL("../static/models/", import.meta.url);
const load = (name) => {
  const bytes = readFileSync(new URL(name, models));
  const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  return new Promise((resolve, reject) => new GLTFLoader().parse(buffer, "", resolve, reject));
};
const worldZ = (obj) => new THREE.Vector3().setFromMatrixPosition(obj.matrixWorld).z;

// SafeStep shoe: authored frame kept, pads and IMU on their own materials.
const safestep = await load("safestep_shoe.glb");
assert.ok(isSafeStepShoe(safestep.scene));
const shoe = prepareShoe(safestep.scene);
shoe.updateMatrixWorld(true);
assert.equal(shoe.userData.kind, "safestep");
const box = new THREE.Box3().setFromObject(shoe);
const size = box.getSize(new THREE.Vector3());
assert.ok(Math.abs(size.z - 1) < 0.05, `shoe is ~1 unit long on Z (${size.z.toFixed(3)})`);
assert.ok(Math.abs(box.min.y) < 0.01, `sole rests on y=0 (${box.min.y.toFixed(4)})`);
const { pads, imu } = shoe.userData;
assert.ok(worldZ(pads.toe) < worldZ(pads.mid) && worldZ(pads.mid) < worldZ(pads.heel), "toe pad toward -Z");
const mats = new Set([...PAD_ZONES.map((z) => pads[z].material), imu.material]);
assert.equal(mats.size, 4, "each pad and the IMU have their own runtime material");
const shared = safestep.scene.getObjectByName("pad_heel").material;
pads.heel.material.emissiveIntensity = 2;
assert.equal(shared.emissiveIntensity === 2, false, "runtime materials do not touch the cached source");
assert.equal(pads.mid.material.emissiveIntensity, 0, "pads glow independently");
const knit = shoe.getObjectByName("Knit_upper_and_padded_collar") || shoe.getObjectByProperty("name", "Knit upper and padded collar");
assert.ok(knit, "authored upper is present");

// Legacy sneaker still prepares, with anchors standing in for pads and IMU.
const sneaker = await load("sneaker.glb");
assert.equal(isSafeStepShoe(sneaker.scene), false);
const legacy = prepareShoe(sneaker.scene);
assert.equal(legacy.userData.kind, "legacy");
assert.ok(PAD_ZONES.every((z) => legacy.userData.padAnchors[z]) && legacy.userData.imu);

// Walkers: SafeStep adds three clips on top of the original Xbot set.
const clipNames = (gltf) => new Set(gltf.animations.map((c) => c.name));
const xbot = clipNames(await load("xbot.glb"));
const walker = await load("safestep_walker.glb");
const named = clipNames(walker);
for (const name of ["walk", "idle", "sneak_pose"]) {
  assert.ok(xbot.has(name) && named.has(name), `${name} in both walkers`);
}
for (const name of ["walk_cautious", "alerted", "stumble_catch"]) assert.ok(named.has(name), `${name} in SafeStep walker`);
assert.ok(!xbot.has("stumble_catch"), "original Xbot exercises the fallback path");
assert.ok(walker.scene.getObjectByName("mixamorigRightFoot"), "right foot bone resolves");
const alerted = walker.animations.find((c) => c.name === "alerted");
assert.ok(alerted.tracks.every((t) => /mixamorig(Neck|Head)\./.test(t.name)), "alerted is neck/head only");

// Floor contact: no toe joint may sink further than the source walk does (~4 mm).
function lowestToe(gltf, clip) {
  const mixer = new THREE.AnimationMixer(gltf.scene);
  const action = mixer.clipAction(clip).play();
  const toes = ["LeftToe_End", "RightToe_End", "LeftToeBase", "RightToeBase"].map((n) => gltf.scene.getObjectByName("mixamorig" + n));
  const v = new THREE.Vector3();
  let low = Infinity;
  for (let t = 0; t <= clip.duration + 1e-6; t += 1 / 120) {
    action.time = t;
    mixer.update(0);
    gltf.scene.updateMatrixWorld(true);
    for (const toe of toes) low = Math.min(low, toe.getWorldPosition(v).y);
  }
  mixer.stopAllAction();
  return low;
}
for (const name of ["walk", "walk_cautious", "stumble_catch"]) {
  const low = lowestToe(walker, walker.animations.find((c) => c.name === name));
  assert.ok(low > -0.005, `${name} keeps toe joints above the floor (lowest ${(low * 100).toFixed(2)} cm)`);
}
console.log("asset checks passed");

// Model URLs resolve under the page's mount point (local "/" and Community Cloud "/~/+/").
const { resolveAssetUrl } = await import("./stage.mjs");
const rel = "app/static/models/safestep_walker.glb";
assert.equal(resolveAssetUrl(rel, "http://localhost:8501/"), "http://localhost:8501/app/static/models/safestep_walker.glb");
assert.equal(resolveAssetUrl(rel, "http://localhost:8501/live_sensors"), "http://localhost:8501/app/static/models/safestep_walker.glb");
assert.equal(resolveAssetUrl(rel, "https://x.streamlit.app/~/+/"), "https://x.streamlit.app/~/+/app/static/models/safestep_walker.glb");
assert.equal(resolveAssetUrl(rel, "https://x.streamlit.app/~/+/live_sensors"), "https://x.streamlit.app/~/+/app/static/models/safestep_walker.glb");
assert.equal(resolveAssetUrl("/base/app/static/models/a.glb", "https://h/base/page"), "https://h/base/app/static/models/a.glb");
console.log("asset url checks passed");
