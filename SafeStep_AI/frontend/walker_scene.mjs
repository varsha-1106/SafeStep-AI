/**
 * Walker view: a rigged character (three.js "Xbot", see assets/CREDITS.md) walking
 * on a treadmill floor, driven by the same simulated status as the shoe view.
 *
 *   NORMAL          natural walk, green halo
 *   UNCERTAIN       slower cautious walk, amber vibration ring at the right foot,
 *                   haptic pulse indicator
 *   RISK CONFIRMED  stumble-and-catch (never a fall), red alert above the head,
 *                   then a cautious recovery walk
 */
import * as THREE from "three";
import * as SkeletonUtils from "three/examples/jsm/utils/SkeletonUtils.js";
import { PALETTE, hapticJitter, stateStyle, stepMotion, stumblePose } from "./gait_state.mjs";
import { buildHud, createStage, loadGLB, makeFloorRing, makeGlowDisc, paintHud } from "./stage.mjs";

const WALK_METRES_PER_SECOND = 1.25; // matches the Xbot walk clip stride
const X_AXIS = new THREE.Vector3(1, 0, 0);
const Z_AXIS = new THREE.Vector3(0, 0, 1);
const _q = new THREE.Quaternion();
const _parentQ = new THREE.Quaternion();
const _v = new THREE.Vector3();

/** Rotate a bone about a world-space axis, on top of whatever the mixer posed. */
function rotateBoneWorld(bone, axis, angle) {
  if (!bone || !angle) return;
  bone.parent.getWorldQuaternion(_parentQ);
  _q.setFromAxisAngle(axis, angle);
  // local' = parent^-1 * R * parent * local
  const delta = _parentQ.clone().invert().multiply(_q).multiply(_parentQ);
  bone.quaternion.premultiply(delta);
  bone.updateMatrixWorld(true);
}

function styleCharacter(model) {
  const body = new THREE.MeshStandardMaterial({ color: 0xc9ced6, roughness: 0.42, metalness: 0.05 });
  const joints = new THREE.MeshStandardMaterial({ color: 0x272c34, roughness: 0.55, metalness: 0.2 });
  model.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.frustumCulled = false;
    obj.material = /joint/i.test(obj.material?.name || obj.name) ? joints : body;
  });
}

function frameCamera(stage) {
  const aspect = stage.width / stage.height;
  // Keep ~2.7 m of height in view (character + alert), widen on narrow panels.
  const distance = 4.9 * Math.max(1, 1.25 / aspect);
  const dir = new THREE.Vector3(0.62, 0.16, 0.77).normalize();
  stage.camera.position.copy(dir.multiplyScalar(distance)).add(new THREE.Vector3(0, 1.05, 0));
  stage.camera.lookAt(0, 1.1, 0);
}

export function createWalker(root, data) {
  const stage = createStage(root, { floorSize: 16, floorRepeat: 16, fov: 30 });
  const ui = buildHud(stage.hud, { title: "Walker view" });
  const { scene, floorTex, lights } = stage;

  const halo = makeGlowDisc(1.6);
  halo.position.y = 0.006;
  scene.add(halo);
  const footRings = [makeFloorRing(0.2, 0.025), makeFloorRing(0.2, 0.018)];
  footRings.forEach((r) => scene.add(r));

  const view = {
    stage,
    ui,
    data: data || {},
    motion: null,
    model: null,
    mixer: null,
    actions: {},
    bones: {},
    root: new THREE.Group(),
    ready: false,
  };
  scene.add(view.root);

  loadGLB(String(data?.assets?.walker || ""))
    .then((gltf) => {
      const model = SkeletonUtils.clone(gltf.scene);
      styleCharacter(model);
      view.root.add(model);
      view.model = model;
      const find = (name) => model.getObjectByName(`mixamorig${name}`);
      ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "RightFoot", "LeftFoot"].forEach(
        (name) => (view.bones[name] = find(name)),
      );
      const mixer = new THREE.AnimationMixer(model);
      const clip = (name) => gltf.animations.find((a) => a.name === name);
      const walk = mixer.clipAction(clip("walk"));
      const idle = mixer.clipAction(clip("idle"));
      // sneak_pose is an additive layer in this file: a cautious, knees-bent posture.
      const sneakClip = clip("sneak_pose").clone();
      THREE.AnimationUtils.makeClipAdditive(sneakClip);
      const sneak = mixer.clipAction(THREE.AnimationUtils.subclip(sneakClip, "caution", 2, 3, 30));
      [walk, idle, sneak].forEach((a) => {
        a.enabled = true;
        a.setEffectiveTimeScale(1);
        a.setEffectiveWeight(0);
        a.play();
      });
      sneak.blendMode = THREE.AdditiveAnimationBlendMode;
      view.mixer = mixer;
      view.actions = { walk, idle, sneak };
      view.ready = true;
      ui.loading.classList.add("done");
    })
    .catch((err) => {
      ui.loading.textContent = "Character model could not be loaded.";
      console.error("SafeStep walker:", err);
    });

  view.frame = (dt) => {
    const motion = stepMotion(view.motion, view.data, dt);
    view.motion = motion;
    const style = stateStyle(motion.status);
    const palette = PALETTE[motion.status];
    const stumbling = motion.stumble >= 0;
    const s = stumblePose(stumbling ? motion.stumble : 1);
    const color = new THREE.Color(palette.hex);

    frameCamera(stage);

    if (view.ready) {
      const { walk, idle, sneak } = view.actions;
      const moving = Math.min(1, motion.speed / 0.25);
      walk.setEffectiveWeight(moving);
      idle.setEffectiveWeight(1 - moving);
      const pace = Math.max(0.2, motion.speed) * (stumbling ? s.timeScale : 1);
      walk.setEffectiveTimeScale(pace);
      const cautious = motion.status === "UNCERTAIN" ? 0.45 : motion.status === "RISK CONFIRMED" ? 0.6 : 0;
      sneak.setEffectiveWeight(view._caution = THREE.MathUtils.lerp(view._caution || 0, cautious, 1 - Math.exp(-3 * dt)));
      view.mixer.update(dt);
      view.model.updateMatrixWorld(true);

      // Stumble-and-catch layered on top of the walk. Lean is capped: no fall.
      const b = view.bones;
      if (stumbling) {
        rotateBoneWorld(b.Hips, X_AXIS, s.lean * 0.35);
        rotateBoneWorld(b.Spine, X_AXIS, s.lean * 0.25);
        rotateBoneWorld(b.Spine1, X_AXIS, s.lean * 0.2);
        rotateBoneWorld(b.Spine2, X_AXIS, s.lean * 0.2);
        rotateBoneWorld(b.Head, X_AXIS, -s.headUp);
        rotateBoneWorld(b.LeftArm, X_AXIS, -s.armsFwd);
        rotateBoneWorld(b.RightArm, X_AXIS, -s.armsFwd);
        rotateBoneWorld(b.LeftArm, Z_AXIS, s.armsOut);
        rotateBoneWorld(b.RightArm, Z_AXIS, -s.armsOut);
        rotateBoneWorld(b.LeftForeArm, Z_AXIS, s.armsOut * 0.35);
        rotateBoneWorld(b.RightForeArm, Z_AXIS, -s.armsOut * 0.35);
      }
      // Shoe motor buzz shows as a fine tremor at the right foot.
      const buzz = hapticJitter(style.haptic, motion.clock);
      if (buzz) rotateBoneWorld(b.RightFoot, Z_AXIS, buzz * 6);

      view.root.position.set(0, -(stumbling ? s.dip : 0), stumbling ? s.surge : 0);

      // Treadmill: the floor moves under the feet at walking pace.
      const metres = WALK_METRES_PER_SECOND * motion.speed * (stumbling ? Math.min(1.2, s.timeScale) : 1) * walk.getEffectiveWeight();
      floorTex.offset.y -= (metres * dt * floorTex.repeat.y) / 16;

      // Rings follow the instrumented (right) foot.
      b.RightFoot.getWorldPosition(_v);
      const t = motion.clock;
      footRings.forEach((ring, i) => {
        const wave = ((t * (style.haptic === 2 ? 2.2 : 1.3) + i * 0.5) % 1);
        ring.position.set(_v.x, 0.008, _v.z + 0.06);
        ring.scale.setScalar(0.7 + wave * 1.1);
        ring.material.color.copy(color);
        ring.material.opacity = style.haptic ? (1 - wave) * 0.9 * motion.ring : 0;
      });
    }

    halo.material.color.copy(color);
    halo.material.opacity = 0.18 + 0.12 * motion.ring;
    halo.position.x = view.root.position.x;
    halo.position.z = view.root.position.z;
    lights.rim.color.copy(color);
    lights.rim.intensity = motion.status === "IDLE" ? 0 : 1.2 + 1.6 * motion.alert;

    // Alert badge above the head.
    if (view.ready && motion.alert > 0.02) {
      view.bones.Head.getWorldPosition(_v);
      _v.y += 0.42;
      const p = stage.toScreen(_v);
      ui.alert.style.left = `${p.x}px`;
      ui.alert.style.top = `${p.y}px`;
      ui.alertText.textContent = stumbling ? "Near-slip · wearer alerted" : "Slip risk · wearer alerted, recovering";
      ui.alert.classList.add("on");
    } else {
      ui.alert.classList.remove("on");
    }

    const notes = {
      IDLE: "Start the simulation to walk",
      NORMAL: "Steady walk",
      UNCERTAIN: "Slowing down · shoe vibrates",
      "RISK CONFIRMED": stumbling ? "Stumble caught" : "Recovered · walking with care",
    };
    paintHud(ui, { status: motion.status, palette, haptic: style.haptic, note: notes[motion.status] });
    stage.render();
  };
  return view;
}
