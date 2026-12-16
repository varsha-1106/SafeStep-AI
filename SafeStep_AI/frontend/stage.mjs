/**
 * Shared stage for both 3D views: renderer, studio lighting, floor, HUD overlay,
 * resize handling and a cached GLB loader.
 */
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

export const BACKGROUND = 0x0d0f12;

const gltfCache = new Map();
/**
 * Resolve a model URL against the page. Python sends "app/static/models/x.glb"
 * without a leading slash so it lands under whatever prefix the app is mounted
 * at: "/" locally, "/~/+/" on Streamlit Community Cloud.
 */
export function resolveAssetUrl(url, base = globalThis.document?.baseURI) {
  if (!url || !base) return url;
  try {
    return new URL(url, base).href;
  } catch {
    return url;
  }
}
export function loadGLB(path) {
  const url = resolveAssetUrl(path);
  if (!gltfCache.has(url)) {
    gltfCache.set(
      url,
      new Promise((resolve, reject) => new GLTFLoader().load(url, resolve, undefined, reject)),
    );
  }
  return gltfCache.get(url);
}

/** Canvas-generated floor texture: fine grid that reads as a lab treadmill. */
function gridTexture() {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#15181d";
  ctx.fillRect(0, 0, size, size);
  ctx.strokeStyle = "rgba(255,255,255,0.07)";
  ctx.lineWidth = 2;
  ctx.strokeRect(0, 0, size, size);
  ctx.strokeStyle = "rgba(255,255,255,0.025)";
  ctx.lineWidth = 1;
  for (let i = 1; i < 4; i += 1) {
    const p = (i * size) / 4;
    ctx.beginPath();
    ctx.moveTo(p, 0);
    ctx.lineTo(p, size);
    ctx.moveTo(0, p);
    ctx.lineTo(size, p);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Soft radial glow texture used for rings and pressure spots. */
let glowTex = null;
export function glowTexture() {
  if (glowTex) return glowTex;
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d");
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.35, "rgba(255,255,255,0.55)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  glowTex = new THREE.CanvasTexture(canvas);
  return glowTex;
}

/** A flat ring on the floor (status halo / vibration ring). */
export function makeFloorRing(radius, width) {
  const geo = new THREE.RingGeometry(radius - width, radius, 64);
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const ring = new THREE.Mesh(geo, mat);
  ring.renderOrder = 2;
  return ring;
}

export function makeGlowDisc(size) {
  const geo = new THREE.PlaneGeometry(size, size);
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({
    map: glowTexture(),
    color: 0xffffff,
    transparent: true,
    opacity: 0,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const disc = new THREE.Mesh(geo, mat);
  disc.renderOrder = 3;
  return disc;
}

/**
 * Build the renderer, scene, camera, lights, floor and HUD inside `root`.
 * Returns a stage object; call stage.render() each frame.
 */
export function createStage(root, { floorSize = 14, floorRepeat = 14, fov = 30 } = {}) {
  const canvas = document.createElement("canvas");
  canvas.className = "ss-stage-canvas";
  const hud = document.createElement("div");
  hud.className = "ss-hud";
  root.append(canvas, hud);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(BACKGROUND, 1);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(BACKGROUND);
  scene.fog = new THREE.Fog(BACKGROUND, 6, 13);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.45;
  pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(fov, 1, 0.05, 60);

  // Three-point studio light: warm key with soft shadow, cool fill, rim tinted by status.
  const hemi = new THREE.HemisphereLight(0xdbe4f0, 0x101318, 0.55);
  scene.add(hemi);
  const key = new THREE.DirectionalLight(0xfff4e6, 2.3);
  key.position.set(2.5, 5, 3.5);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.radius = 6;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.02;
  const sc = key.shadow.camera;
  sc.left = -2.5;
  sc.right = 2.5;
  sc.top = 3;
  sc.bottom = -1;
  sc.near = 0.5;
  sc.far = 15;
  scene.add(key);
  scene.add(key.target);
  const fill = new THREE.DirectionalLight(0x9fb7d9, 0.6);
  fill.position.set(-3, 2, 1.5);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0x34d399, 0.0);
  rim.position.set(-1.5, 3, -4);
  scene.add(rim);

  const floorTex = gridTexture();
  floorTex.repeat.set(floorRepeat, floorRepeat);
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(floorSize, floorSize),
    new THREE.MeshStandardMaterial({ map: floorTex, roughness: 0.85, metalness: 0.0 }),
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  floor.name = "floor";
  scene.add(floor);

  const stage = {
    root,
    canvas,
    hud,
    renderer,
    scene,
    camera,
    lights: { hemi, key, fill, rim },
    floor,
    floorTex,
    width: 640,
    height: 420,
  };

  stage.resize = (host) => {
    const bounds = host?.getBoundingClientRect?.() || root.getBoundingClientRect();
    const width = Math.max(Math.round(bounds.width || root.clientWidth || 640), 280);
    const height = Math.max(Math.round(bounds.height || root.clientHeight || 420), 280);
    if (width === stage.width && height === stage.height && stage.sized) return;
    stage.sized = true;
    stage.width = width;
    stage.height = height;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };

  stage.render = () => renderer.render(scene, camera);

  /** Screen position (CSS px inside root) of a world point. */
  const projected = new THREE.Vector3();
  stage.toScreen = (worldPoint) => {
    projected.copy(worldPoint).project(camera);
    return {
      x: (projected.x * 0.5 + 0.5) * stage.width,
      y: (-projected.y * 0.5 + 0.5) * stage.height,
    };
  };

  stage.dispose = () => {
    renderer.dispose();
    scene.traverse((object) => {
      object.geometry?.dispose?.();
      const mats = Array.isArray(object.material) ? object.material : [object.material];
      mats.forEach((m) => {
        if (!m) return;
        Object.values(m).forEach((v) => v?.isTexture && v !== glowTex && v.dispose());
        m.dispose?.();
      });
    });
    scene.environment?.dispose?.();
  };
  return stage;
}

/** Small HUD helpers: one status chip, one haptic indicator, one note line. */
export function buildHud(hud, { title }) {
  hud.innerHTML = `
    <div class="ss-hud-top">
      <div class="ss-chip"><span class="ss-dot"></span><span class="ss-chip-text"></span></div>
      <div class="ss-haptic" aria-label="Haptic motor">
        <span class="ss-haptic-bars"><i></i><i></i><i></i></span>
        <span class="ss-haptic-text">Haptic off</span>
      </div>
    </div>
    <div class="ss-alert" role="status"><span class="ss-alert-icon">!</span><span class="ss-alert-text"></span></div>
    <div class="ss-hud-bottom"><span class="ss-hud-title">${title}</span><span class="ss-hud-note"></span></div>
    <div class="ss-loading">Loading model…</div>`;
  return {
    chip: hud.querySelector(".ss-chip"),
    chipText: hud.querySelector(".ss-chip-text"),
    haptic: hud.querySelector(".ss-haptic"),
    hapticText: hud.querySelector(".ss-haptic-text"),
    alert: hud.querySelector(".ss-alert"),
    alertText: hud.querySelector(".ss-alert-text"),
    note: hud.querySelector(".ss-hud-note"),
    loading: hud.querySelector(".ss-loading"),
  };
}

export function paintHud(ui, { status, palette, haptic, note }) {
  ui.chip.style.setProperty("--c", palette.css);
  ui.chipText.textContent = palette.label;
  ui.haptic.dataset.level = String(haptic);
  ui.hapticText.textContent = haptic === 2 ? "Haptic alert" : haptic === 1 ? "Haptic pulse" : "Haptic off";
  ui.note.textContent = note || "";
  ui.chip.dataset.status = status;
}

export const HUD_CSS = `
:host { display:block; height:100%; }
.ss-view-root { position:relative; width:100%; height:100%; min-height:360px; overflow:hidden;
  background:#0d0f12; border-radius:14px; font-family:Inter, "Segoe UI", system-ui, sans-serif; }
.ss-stage-canvas { position:absolute; inset:0; width:100%; height:100%; display:block; }
.ss-hud { position:absolute; inset:0; pointer-events:none; color:#e5e7eb; }
.ss-hud-top { position:absolute; top:14px; left:14px; right:14px; display:flex; justify-content:space-between; gap:8px; }
.ss-chip, .ss-haptic { display:inline-flex; align-items:center; gap:8px; height:28px; padding:0 12px;
  border-radius:999px; background:rgba(17,19,23,.72); border:1px solid rgba(255,255,255,.08);
  font-size:12px; font-weight:500; letter-spacing:.01em; backdrop-filter:blur(6px); }
.ss-dot { width:8px; height:8px; border-radius:50%; background:var(--c,#64748b); box-shadow:0 0 0 3px color-mix(in srgb, var(--c,#64748b) 25%, transparent); }
.ss-haptic { color:#9ca3af; }
.ss-haptic-bars { display:inline-flex; gap:2px; align-items:center; height:12px; }
.ss-haptic-bars i { display:block; width:3px; height:4px; border-radius:2px; background:#4b5563; }
.ss-haptic[data-level="1"] { color:#fcd34d; border-color:rgba(251,191,36,.35); }
.ss-haptic[data-level="1"] i { background:#fbbf24; animation:ssBar .9s ease-in-out infinite; }
.ss-haptic[data-level="2"] { color:#fca5a5; border-color:rgba(248,113,113,.45); }
.ss-haptic[data-level="2"] i { background:#f87171; animation:ssBar .35s ease-in-out infinite; }
.ss-haptic-bars i:nth-child(2) { animation-delay:.12s !important; }
.ss-haptic-bars i:nth-child(3) { animation-delay:.24s !important; }
@keyframes ssBar { 0%,100% { height:4px; } 40% { height:12px; } }
.ss-alert { position:absolute; left:0; top:0; transform:translate(-50%,-100%); display:flex; align-items:center; gap:8px;
  padding:7px 12px 7px 8px; border-radius:10px; background:#7f1d1d; border:1px solid #f87171; color:#fee2e2;
  font-size:12.5px; font-weight:600; white-space:nowrap; opacity:0; transition:opacity .25s;
  box-shadow:0 8px 24px rgba(248,113,113,.25); }
.ss-alert::after { content:""; position:absolute; left:50%; bottom:-6px; width:10px; height:10px; background:#7f1d1d;
  border-right:1px solid #f87171; border-bottom:1px solid #f87171; transform:translateX(-50%) rotate(45deg); }
.ss-alert.on { opacity:1; animation:ssPulse 1.1s ease-in-out infinite; }
.ss-alert-icon { display:inline-grid; place-items:center; width:18px; height:18px; border-radius:50%; background:#f87171; color:#450a0a; font-weight:800; font-size:12px; }
@keyframes ssPulse { 0%,100% { box-shadow:0 0 0 0 rgba(248,113,113,.45); } 50% { box-shadow:0 0 0 8px rgba(248,113,113,0); } }
.ss-hud-bottom { position:absolute; left:16px; right:16px; bottom:12px; display:flex; justify-content:space-between; gap:12px;
  font-size:12px; color:#9ca3af; }
.ss-hud-title { color:#d1d5db; font-weight:500; }
.ss-loading { position:absolute; inset:0; display:grid; place-items:center; font-size:13px; color:#6b7280; }
.ss-loading.done { display:none; }
.ss-legend { display:inline-flex; align-items:center; gap:6px; }
.ss-legend b { display:inline-block; width:64px; height:6px; border-radius:3px;
  background:linear-gradient(90deg,#1e3a5f,#22d3ee,#fbbf24,#f87171); }
`;
