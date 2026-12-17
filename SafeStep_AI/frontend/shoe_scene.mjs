/**
 * Shoe view: the SafeStep shoe (authored in Blender, see assets/CREDITS.md) rolling
 * through a heel-strike → toe-off cycle, tilted by the simulated IMU. Heel, mid-foot
 * and toe pressure drive the pad_heel / pad_mid / pad_toe glow independently, and the
 * imu mesh anchors the haptic effects. The legacy Poly sneaker still works as a fallback.
 *
 * Shoe frame: toe is -Z, heel is +Z, sole on y = 0 (see shoe_pose.mjs).
 */
import * as THREE from "three";
import { toCreasedNormals } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { padEmission, pressureColor, stepOrientation, strideSeconds, walkPose } from "./shoe_pose.mjs";
import { PALETTE, hapticJitter, stateStyle, stepMotion, stumblePose } from "./gait_state.mjs";
import { buildHud, createStage, loadGLB, makeFloorRing, makeGlowDisc, paintHud } from "./stage.mjs";

const SHOE_LENGTH = 1.0;
const clamp = (v, limit) => Math.max(-limit, Math.min(limit, v));
export const PAD_ZONES = ["heel", "mid", "toe"];
// Where the pads sit on the legacy sneaker (shoe frame), so its floor glow lines up too.
const LEGACY_PAD_Z = { heel: 0.35, mid: 0.03, toe: -0.28 };
const LEGACY_IMU = new THREE.Vector3(0.12, 0.07, 0.33);

/** True for the SafeStep shoe export: it carries the named sensor meshes. */
export function isSafeStepShoe(root) {
  return PAD_ZONES.every((zone) => root.getObjectByName(`pad_${zone}`)) && Boolean(root.getObjectByName("imu"));
}

/**
 * SafeStep shoe: keep the authored transform (1 unit on Z, toe at -Z, sole on y = 0)
 * and the authored materials. The pads and the IMU share one material in the file, so
 * each gets its own runtime copy to glow independently.
 */
export function prepareSafeStepShoe(source) {
  const model = source.clone(true);
  model.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.receiveShadow = true;
  });
  const own = (mesh, label) => {
    mesh.material = mesh.material.clone();
    mesh.material.name = `${mesh.material.name} (${label})`;
    mesh.material.emissive = new THREE.Color(0x000000);
    mesh.material.emissiveIntensity = 0;
    return mesh;
  };
  const pads = Object.fromEntries(PAD_ZONES.map((zone) => [zone, own(model.getObjectByName(`pad_${zone}`), zone)]));
  const imu = own(model.getObjectByName("imu"), "imu");
  const shoe = new THREE.Group();
  shoe.name = "safestep-shoe";
  shoe.add(model);
  shoe.userData = { kind: "safestep", pads, padAnchors: pads, imu, materials: {} };
  return shoe;
}

/** Pick the right preparation for whichever shoe model was loaded. */
export function prepareShoe(source) {
  return isSafeStepShoe(source) ? prepareSafeStepShoe(source) : prepareSneaker(source);
}

/**
 * Keep only the right shoe of the pair, restyle it, and normalise it to the shoe
 * frame: length SHOE_LENGTH along Z with the toe at -Z, sole resting on y = 0.
 */
export function prepareSneaker(source) {
  const model = source.clone(true);
  const drop = [];
  model.traverse((obj) => {
    if (obj.isMesh && /lConv/.test(obj.name)) drop.push(obj);
  });
  drop.forEach((obj) => obj.parent.remove(obj));

  const upper = new THREE.MeshStandardMaterial({ color: 0x343c48, roughness: 0.78, metalness: 0.0 });
  const rubber = new THREE.MeshStandardMaterial({ color: 0xe9e6df, roughness: 0.6, metalness: 0.0 });
  const lace = new THREE.MeshStandardMaterial({ color: 0xf4f4f2, roughness: 0.7 });
  const metal = new THREE.MeshStandardMaterial({ color: 0xb8bec7, roughness: 0.3, metalness: 0.9 });
  model.traverse((obj) => {
    if (!obj.isMesh) return;
    // The source has no normals: build smooth normals that keep hard edges.
    if (!obj.geometry.attributes.normal) obj.geometry = toCreasedNormals(obj.geometry, Math.PI / 5);
    obj.castShadow = true;
    obj.receiveShadow = true;
    if (/rivet/i.test(obj.name)) obj.material = metal;
    else if (/laces/i.test(obj.name)) obj.material = lace;
    else if (/tongue/i.test(obj.name)) obj.material = upper;
    // Source colours: white rubber (Mat.4) vs blue canvas (Mat.3).
    else obj.material = obj.material?.color?.b > 0.9 && obj.material?.color?.r > 0.9 ? rubber : upper;
  });

  // The source pair is modelled with the length along X and the toe at +X.
  // A quarter turn about Y puts the toe at -Z.
  const holder = new THREE.Group();
  holder.add(model);
  holder.rotation.y = Math.PI / 2;
  holder.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(holder);
  const size = box.getSize(new THREE.Vector3());
  const scale = SHOE_LENGTH / Math.max(size.z, 1e-6);
  holder.scale.setScalar(scale);
  holder.updateMatrixWorld(true);
  box.setFromObject(holder);
  const center = box.getCenter(new THREE.Vector3());
  holder.position.set(-center.x, -box.min.y, -center.z);
  const shoe = new THREE.Group();
  shoe.name = "sneaker";
  shoe.add(holder);
  // Invisible anchors stand in for the pads and the IMU on the legacy model.
  const padAnchors = {};
  for (const zone of PAD_ZONES) {
    const anchor = new THREE.Object3D();
    anchor.name = `anchor_${zone}`;
    anchor.position.set(0, 0, LEGACY_PAD_Z[zone]);
    shoe.add(anchor);
    padAnchors[zone] = anchor;
  }
  const imu = new THREE.Object3D();
  imu.name = "anchor_imu";
  imu.position.copy(LEGACY_IMU);
  shoe.add(imu);
  shoe.userData = { kind: "legacy", pads: null, padAnchors, imu, materials: { upper } };
  return shoe;
}

/**
 * Pose the shoe for one frame. The walk pitch pivots on the heel edge at heel
 * strike and on the toe edge at toe-off, so the sole rolls on the floor instead
 * of spinning around its middle.
 */
export function poseShoe(pivot, shoe, { pitch, roll, lift, yaw, slide }) {
  const half = SHOE_LENGTH / 2;
  const edge = pitch >= 0 ? half * 0.92 : -half * 0.92;
  pivot.position.set(0, lift, edge - slide);
  pivot.rotation.set(pitch, yaw, roll, "YXZ");
  shoe.position.set(0, 0, -edge);
}

function footprintSVG() {
  return `
  <svg class="ss-insole" viewBox="0 0 60 140" aria-label="Insole pressure map">
    <path d="M30 4c14 0 22 14 22 34 0 14-4 22-6 32-2 12 4 22 4 38 0 18-10 28-20 28s-20-10-20-28c0-16 6-26 4-38-2-10-6-18-6-32C8 18 16 4 30 4z"
      fill="#171a1f" stroke="rgba(255,255,255,.12)" />
    <circle data-zone="toe" cx="30" cy="30" r="13" />
    <circle data-zone="mid" cx="27" cy="72" r="11" />
    <circle data-zone="heel" cx="30" cy="114" r="13" />
  </svg>
  <div class="ss-insole-labels">Pressure</div>`;
}

export function createShoeView(root, data) {
  const stage = createStage(root, { floorSize: 10, floorRepeat: 20, fov: 28 });
  const ui = buildHud(stage.hud, { title: "Shoe view" });
  const insole = document.createElement("div");
  insole.className = "ss-insole-wrap";
  insole.innerHTML = footprintSVG();
  stage.hud.append(insole);
  const zones = Object.fromEntries(
    [...insole.querySelectorAll("circle[data-zone]")].map((el) => [el.dataset.zone, el]),
  );
  ui.note.innerHTML = "";

  const { scene, lights, camera } = stage;
  // Near-overhead key on the camera side, so the shadow sits under the sole.
  stage.lights.key.position.set(1.4, 5, -0.9);
  stage.lights.key.shadow.camera.left = -1.2;
  stage.lights.key.shadow.camera.right = 1.2;
  stage.lights.key.shadow.camera.top = 1.2;
  stage.lights.key.shadow.camera.bottom = -1.2;
  stage.lights.key.shadow.camera.updateProjectionMatrix();
  scene.fog.near = 3;
  scene.fog.far = 8;

  const halo = makeGlowDisc(1.5);
  halo.position.y = 0.004;
  scene.add(halo);
  // Soft contact shadow that ties the sole to the floor and fades as the shoe lifts.
  const contact = makeGlowDisc(1);
  contact.material.blending = THREE.NormalBlending;
  contact.material.color.set(0x000000);
  contact.scale.set(0.55, 1, 1.15);
  contact.position.y = 0.005;
  scene.add(contact);
  const _sole = new THREE.Vector3();
  const _anchor = new THREE.Vector3();
  // Light spilling onto the floor under each pressure pad (the pads face the floor).
  const spills = Object.fromEntries(
    PAD_ZONES.map((zone) => {
      const disc = makeGlowDisc(0.42);
      disc.position.y = 0.007;
      scene.add(disc);
      return [zone, disc];
    }),
  );
  const rings = [makeFloorRing(0.45, 0.02), makeFloorRing(0.45, 0.014)];
  rings.forEach((r) => scene.add(r));

  const rig = new THREE.Group();
  const pivot = new THREE.Group();
  rig.add(pivot);
  scene.add(rig);

  const view = {
    stage,
    ui,
    data: data || {},
    motion: null,
    shoe: null,
    phase: 0,
    imu: { pitch: 0, roll: 0, yaw: 0 },
    shoeKind: null,
    pads: {},
  };

  loadGLB(String(data?.assets?.shoe || ""))
    .then((gltf) => {
      view.shoe = prepareShoe(gltf.scene);
      view.shoeKind = view.shoe.userData.kind;
      pivot.add(view.shoe);
      ui.loading.classList.add("done");
    })
    .catch((err) => {
      ui.loading.textContent = "Shoe model could not be loaded.";
      console.error("SafeStep shoe:", err);
    });

  const frame = () => {
    const aspect = stage.width / stage.height;
    const d = 3.8 * Math.max(1, 1.25 / aspect);
    const dir = new THREE.Vector3(0.88, 0.3, -0.3).normalize();
    camera.position.copy(dir.multiplyScalar(d)).add(new THREE.Vector3(0, 0.1, 0));
    camera.lookAt(0, 0.3, -0.05);
  };

  view.frame = (dt) => {
    const d = view.data;
    const motion = stepMotion(view.motion, d, dt);
    view.motion = motion;
    const style = stateStyle(motion.status);
    const palette = PALETTE[motion.status];
    const color = new THREE.Color(palette.hex);
    const stumbling = motion.stumble >= 0;
    const s = stumblePose(stumbling ? motion.stumble : 1);
    frame();

    const scenario = d.scenario || "Normal Walking";
    const pace = motion.speed * (stumbling ? s.timeScale : 1);
    view.phase = (view.phase + (dt * pace) / strideSeconds(scenario)) % 1;
    const walking = motion.status !== "IDLE";
    const pose = walking ? walkPose(view.phase, scenario) : { pitch: 0, roll: 0, lift: 0 };
    view.imu = stepOrientation(view.imu, d, dt);
    const imuWeight = walking ? 0.6 : 0;
    // Near-slip: the toe drops and the shoe slides forward, then it is caught.
    const slip = stumbling ? Math.max(0, s.lean / 0.5) : 0;
    const buzz = hapticJitter(style.haptic, motion.clock);
    poseShoe(pivot, view.shoe || new THREE.Object3D(), {
      pitch: clamp(pose.pitch * (1 - slip) - 0.2 * slip + clamp(view.imu.pitch, 0.4) * imuWeight, 0.7),
      roll: clamp(pose.roll + clamp(view.imu.roll, 0.35) * imuWeight + buzz * 4 + 0.14 * slip, 0.5),
      lift: pose.lift * (1 - slip) + Math.abs(buzz) * 0.6,
      yaw: clamp(view.imu.yaw, 0.5) * imuWeight - 0.18 * slip,
      slide: 0.35 * slip,
    });
    rig.position.x = buzz;
    if (view.shoe) {
      // The shoe group's origin is the centre of the sole.
      rig.updateMatrixWorld(true);
      view.shoe.getWorldPosition(_sole);
      contact.position.x = _sole.x;
      contact.position.z = _sole.z;
      contact.material.opacity = 0.7 * Math.max(0.3, 1 - Math.max(0, _sole.y) * 2.5);
    }

    halo.material.color.copy(color);
    halo.material.opacity = 0.14 + 0.14 * motion.ring;

    // The IMU is the hardware anchor: haptic rings centre on it and it pulses with the motor.
    const ud = view.shoe?.userData;
    if (ud?.imu) {
      ud.imu.getWorldPosition(_anchor);
    } else {
      _anchor.set(0, 0, -0.05);
    }
    rings.forEach((ring, i) => {
      const wave = (motion.clock * (style.haptic === 2 ? 2.2 : 1.3) + i * 0.5) % 1;
      ring.position.set(_anchor.x, 0.006, _anchor.z);
      ring.scale.set(0.8 + wave * 0.9, 1, 1.25 * (0.8 + wave * 0.9));
      ring.material.color.copy(color);
      ring.material.opacity = style.haptic ? (1 - wave) * 0.85 * motion.ring : 0;
    });
    if (ud?.kind === "safestep") {
      const pulse = style.haptic ? 0.5 + 0.5 * Math.sin(motion.clock * (style.haptic === 2 ? 18 : 9)) : 0;
      ud.imu.material.emissive.copy(color);
      ud.imu.material.emissiveIntensity = style.haptic ? 0.6 + 1.6 * pulse : 0.15;
    }
    lights.rim.color.copy(color);
    lights.rim.intensity = motion.status === "IDLE" ? 0 : 1.4 + 1.8 * motion.alert;
    if (ud?.materials?.upper) {
      // Legacy sneaker only: the SafeStep shoe keeps its authored materials.
      ud.materials.upper.emissive.copy(color).multiplyScalar(0.12 * motion.alert);
    }

    // Each pressure pad glows on its own, plus a matching spill on the floor beneath it.
    for (const zone of PAD_ZONES) {
      const glow = padEmission(d[zone], walking);
      view.pads[zone] = glow;
      const pad = ud?.pads?.[zone];
      if (pad) {
        pad.material.emissive.setRGB(glow.r, glow.g, glow.b);
        pad.material.emissiveIntensity = glow.intensity;
      }
      const disc = spills[zone];
      const anchor = ud?.padAnchors?.[zone];
      if (anchor) {
        anchor.getWorldPosition(_sole);
        disc.position.x = _sole.x;
        disc.position.z = _sole.z;
        disc.material.color.setRGB(glow.r, glow.g, glow.b);
        disc.material.opacity = walking ? glow.load * 0.9 * Math.max(0, 1 - Math.max(0, _sole.y) * 5) : 0;
      } else {
        disc.material.opacity = 0;
      }
    }

    // Insole map follows the three pressure sensors.
    for (const zone of ["heel", "mid", "toe"]) {
      const kpa = Number(d[zone]) || 0;
      const c = pressureColor(kpa, false);
      const el = zones[zone];
      el.setAttribute("fill", `rgb(${Math.round(c.r * 255)},${Math.round(c.g * 255)},${Math.round(c.b * 255)})`);
      el.setAttribute("fill-opacity", walking ? String(0.25 + Math.min(1, kpa / 260) * 0.75) : "0.15");
    }

    // Alert badge above the shoe.
    if (motion.alert > 0.02) {
      const p = stage.toScreen(new THREE.Vector3(_anchor.x * 0.5, 0.98, _anchor.z * 0.5 - 0.03));
      ui.alert.style.left = `${p.x}px`;
      ui.alert.style.top = `${p.y}px`;
      ui.alertText.textContent = stumbling ? "Near-slip · shoe alert sent" : "Slip risk · shoe alert active";
      ui.alert.classList.add("on");
    } else {
      ui.alert.classList.remove("on");
    }

    const notes = {
      IDLE: "Start the simulation to walk",
      NORMAL: scenario,
      UNCERTAIN: "Shoe vibrates · caution",
      "RISK CONFIRMED": stumbling ? "Slip caught" : "Recovered",
    };
    paintHud(ui, { status: motion.status, palette, haptic: style.haptic, note: d?.paused ? "Paused" : notes[motion.status] });
    stage.render();
  };
  return view;
}

export const SHOE_CSS = `
.ss-insole-wrap { position:absolute; right:16px; bottom:36px; display:flex; flex-direction:column; align-items:center; gap:4px;
  padding:10px 10px 6px; border-radius:12px; background:rgba(17,19,23,.72); border:1px solid rgba(255,255,255,.08); }
.ss-insole { width:44px; height:100px; }
.ss-insole circle { transition: fill .3s, fill-opacity .3s; }
.ss-insole-labels { font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:#8b9098; }
`;
