/**
 * Walker view: a rigged character walking on a treadmill floor, driven by the
 * same simulated status as the shoe view. Works with the SafeStep walker
 * (Xbot rig + authored walk_cautious / alerted / stumble_catch clips) and, as a
 * fallback, with the original three.js Xbot (walk, idle, sneak_pose only).
 *
 *   NORMAL          natural walk, green halo
 *   UNCERTAIN       slower cautious walk, amber vibration ring at the right foot,
 *                   haptic pulse indicator
 *   RISK CONFIRMED  stumble-and-catch (never a fall), red alert above the head,
 *                   then a cautious recovery walk
 */
import * as THREE from "three";
import * as SkeletonUtils from "three/examples/jsm/utils/SkeletonUtils.js";
import { PALETTE, approach, hapticJitter, stateStyle, stepMotion, stumblePose } from "./gait_state.mjs";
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

  // Play counters for automated checks (alerted once per UNCERTAIN entry, one catch per risk event).
  view.stats = { clips: {}, alertedPlays: 0, catchPlays: 0, catchActive: false };
  const weights = { idle: 0, walk: 0, cautious: 0, catch: 0 };

  loadGLB(String(data?.assets?.walker || ""))
    .then((gltf) => {
      const model = SkeletonUtils.clone(gltf.scene);
      styleCharacter(model);
      view.root.add(model);
      view.model = model;
      const find = (name) => model.getObjectByName(`mixamorig${name}`);
      [
        "Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", "HeadTop_End",
        "LeftArm", "RightArm", "LeftForeArm", "RightForeArm",
        "RightFoot", "LeftFoot", "RightToe_End", "LeftToe_End",
      ].forEach((name) => (view.bones[name] = find(name)));

      const mixer = new THREE.AnimationMixer(model);
      const clips = Object.fromEntries(gltf.animations.map((c) => [c.name, c]));
      const loop = (clip) => {
        const action = mixer.clipAction(clip);
        action.enabled = true;
        action.setEffectiveTimeScale(1);
        action.setEffectiveWeight(0);
        action.play();
        return action;
      };
      const once = (clip, clamp) => {
        const action = mixer.clipAction(clip);
        action.setLoop(THREE.LoopOnce, 1);
        action.clampWhenFinished = clamp;
        return action;
      };

      // Legacy clips present in the original Xbot and in the SafeStep walker.
      const actions = { walk: loop(clips.walk), idle: loop(clips.idle) };
      if (clips.sneak_pose) {
        // sneak_pose is an additive layer: a cautious, knees-bent posture (fallback for walk_cautious).
        const sneakClip = clips.sneak_pose.clone();
        THREE.AnimationUtils.makeClipAdditive(sneakClip);
        actions.sneak = loop(THREE.AnimationUtils.subclip(sneakClip, "caution", 2, 3, 30));
        actions.sneak.blendMode = THREE.AdditiveAnimationBlendMode;
      }
      // Optional authored SafeStep clips. Each one falls back to the legacy behaviour when missing.
      if (clips.walk_cautious) actions.cautious = loop(clips.walk_cautious);
      if (clips.alerted) {
        // Neck/head-only reaction, layered on top of the walk. Frame 0 is the additive reference.
        const alerted = clips.alerted.clone();
        THREE.AnimationUtils.makeClipAdditive(alerted, 0);
        actions.alerted = once(alerted, false);
      }
      if (clips.stumble_catch) actions.catch = once(clips.stumble_catch, true);

      view.stats.clips = {
        cautious: Boolean(actions.cautious),
        alerted: Boolean(actions.alerted),
        catch: Boolean(actions.catch),
        sneak: Boolean(actions.sneak),
      };
      view.catchSeconds = actions.catch ? clips.stumble_catch.duration : 0;
      view.mixer = mixer;
      view.actions = actions;
      view.ready = true;
      ui.loading.classList.add("done");
    })
    .catch((err) => {
      ui.loading.textContent = "Character model could not be loaded.";
      console.error("SafeStep walker:", err);
    });

  view.frame = (dt) => {
    // With an authored catch, the stumble window matches the clip so the
    // animation and the status effects finish together.
    const motion = stepMotion(view.motion, view.data, dt, { stumbleSeconds: view.catchSeconds || undefined });
    view.motion = motion;
    const style = stateStyle(motion.status);
    const palette = PALETTE[motion.status];
    const stumbling = motion.stumble >= 0;
    const s = stumblePose(stumbling ? motion.stumble : 1);
    const color = new THREE.Color(palette.hex);

    frameCamera(stage);

    if (view.ready) {
      const act = view.actions;
      const authoredCatch = Boolean(act.catch);
      const proceduralStumble = stumbling && !authoredCatch;

      // One-shots.
      if (motion.enteredUncertain && act.alerted) {
        act.alerted.reset();
        act.alerted.setEffectiveWeight(1);
        act.alerted.play();
        view.stats.alertedPlays += 1;
      }
      if (motion.stumbleStarted && authoredCatch) {
        act.catch.reset();
        act.catch.setEffectiveTimeScale(1);
        act.catch.play();
        view.stats.catchPlays += 1;
        view.stats.catchActive = true;
      }
      if (view.stats.catchActive && (act.catch.paused || act.catch.time >= view.catchSeconds - 1e-3)) {
        view.stats.catchActive = false; // resume the cautious loop
      }

      // Locomotion weights with a short crossfade (~0.15 s).
      const cautiousState = motion.status === "UNCERTAIN" || motion.status === "RISK CONFIRMED";
      const target = { idle: 0, walk: 0, cautious: 0, catch: 0 };
      if (view.stats.catchActive) target.catch = 1;
      else if (motion.status === "IDLE") target.idle = 1;
      else if (cautiousState && act.cautious) target.cautious = 1;
      else target.walk = 1;
      let sum = 0;
      for (const k of Object.keys(weights)) {
        weights[k] = approach(weights[k], target[k], 14, dt);
        sum += weights[k];
      }
      for (const k of Object.keys(weights)) weights[k] /= sum || 1;
      act.idle.setEffectiveWeight(weights.idle);
      act.walk.setEffectiveWeight(weights.walk);
      act.walk.setEffectiveTimeScale(Math.max(0.2, motion.speed) * (proceduralStumble ? s.timeScale : 1));
      if (act.cautious) act.cautious.setEffectiveWeight(weights.cautious);
      if (act.catch) {
        act.catch.setEffectiveWeight(weights.catch);
        if (!view.stats.catchActive && weights.catch < 0.01 && act.catch.isRunning() === false && act.catch.enabled) act.catch.stop();
      }
      if (act.sneak) {
        // Legacy cautious posture only when the authored cautious loop is missing.
        const caution = act.cautious ? 0 : motion.status === "UNCERTAIN" ? 0.45 : motion.status === "RISK CONFIRMED" ? 0.6 : 0;
        view._caution = THREE.MathUtils.lerp(view._caution || 0, caution, 1 - Math.exp(-3 * dt));
        act.sneak.setEffectiveWeight(view._caution);
      }
      view.mixer.update(dt);
      view.model.updateMatrixWorld(true);

      // Procedural stumble-and-catch, only when there is no authored catch. Lean is capped: no fall.
      const b = view.bones;
      if (proceduralStumble) {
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

      // Root dip/surge belong to the procedural stumble; the authored catch moves the body itself.
      view.root.position.set(0, proceduralStumble ? -s.dip : 0, proceduralStumble ? s.surge : 0);

      // Treadmill: the floor moves under the feet at walking pace.
      const pace = view.stats.catchActive ? 0.5 : proceduralStumble ? Math.min(1.2, s.timeScale) : 1;
      const metres = WALK_METRES_PER_SECOND * motion.speed * pace * (1 - weights.idle);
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
    paintHud(ui, { status: motion.status, palette, haptic: style.haptic, note: view.data?.paused ? "Paused" : notes[motion.status] });
    stage.render();
  };
  return view;
}
