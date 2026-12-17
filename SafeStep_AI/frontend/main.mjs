/**
 * Streamlit Components v2 entry for the SafeStep 3D views.
 * data.view selects "shoe" or "walker". The animation clock lives in the browser,
 * so a Streamlit refresh only swaps the data and never restarts the walk.
 */
import { createShoeView, SHOE_CSS } from "./shoe_scene.mjs";
import { createWalker } from "./walker_scene.mjs";
import { HUD_CSS } from "./stage.mjs";

const sessions = new Map();

function hostOf(parent) {
  return parent?.host || parent;
}

function createSession(parent, key, kind, data) {
  const root = document.createElement("div");
  root.className = "ss-view-root";
  root.dataset.view = kind;
  const style = document.createElement("style");
  style.textContent = HUD_CSS + SHOE_CSS;
  root.append(style);
  parent.append(root);

  const view = kind === "walker" ? createWalker(root, data) : createShoeView(root, data);
  const session = { key, kind, parent, root, view, raf: 0, last: performance.now(), disposeTimer: 0 };

  const resize = () => view.stage.resize(hostOf(session.parent));
  session.resize = resize;
  session.observer = new ResizeObserver(resize);
  session.observer.observe(hostOf(parent));
  resize();

  const tick = (now) => {
    const dt = Math.min(0.1, Math.max(0, (now - session.last) / 1000));
    session.last = now;
    try {
      view.frame(session.view.data?.paused ? 0 : dt); // Pause freezes the pose, the camera still renders
    } catch (err) {
      console.error("SafeStep view frame:", err);
    }
    session.raf = requestAnimationFrame(tick);
  };
  session.raf = requestAnimationFrame(tick);
  // Expose state for automated browser checks.
  root.__safestep = view;

  session.dispose = () => {
    cancelAnimationFrame(session.raf);
    session.observer?.disconnect();
    view.stage.dispose();
    root.remove();
    sessions.delete(key);
  };
  return session;
}

export default function mount(component) {
  const { data, parentElement } = component;
  const kind = data?.view === "walker" ? "walker" : "shoe";
  const key = `${String(data?.view_id || "view")}:${kind}`;

  // A view of the other kind in this slot is replaced.
  for (const [otherKey, other] of sessions) {
    if (other.parent === parentElement && otherKey !== key) other.dispose();
  }

  let session = sessions.get(key);
  if (session) {
    clearTimeout(session.disposeTimer);
    if (session.root.parentNode !== parentElement) {
      parentElement.append(session.root);
      session.parent = parentElement;
      session.observer.disconnect();
      session.observer.observe(hostOf(parentElement));
    }
  } else {
    session = createSession(parentElement, key, kind, data);
    sessions.set(key, session);
  }
  session.view.data = data || {};
  session.resize();

  // Streamlit may unmount and remount on a rerun; only dispose if we stay unmounted.
  return () => {
    clearTimeout(session.disposeTimer);
    session.disposeTimer = setTimeout(() => {
      if (!session.root.isConnected) session.dispose();
    }, 1500);
  };
}
