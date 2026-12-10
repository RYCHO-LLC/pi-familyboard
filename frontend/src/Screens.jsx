import { useEffect, useRef, useState } from "react";
import { animate, motion, useMotionValue } from "motion/react";
import Camera from "./Camera.jsx";
import Countdown from "./Countdown.jsx";
import Radar from "./Radar.jsx";
import Thermostat from "./Thermostat.jsx";
import Traffic from "./Traffic.jsx";

// Three screens side by side: [Screen 3, Home, Screen 2]. Home (index 1) is in the middle.
// A two-finger swipe right-to-left moves one screen right (toward Screen 2); left-to-right moves left.
// One finger is left alone, so the cards' own swipes keep working. The arrow keys do the same (maintenance keyboard, Mac).
//
// The listeners sit on window in the capture phase, ahead of everything else. When a second finger lands, the
// first finger's touch is cancelled (so a card that started to follow it springs back and a hold lets go), and
// every move, lift and click of that gesture stays here.

const W = 1280;
// Tuned on the Pi (6.2): raise TURN/FLICK if it still turns too easily.
const TURN = W / 3; // px of travel that turns the screen…
const FLICK = 1.5; // …or a flick this fast (px/ms), in the same direction as the travel
const FLICK_MIN = 160; // px: a flick still needs this much travel, so the scraps of a fast lift-off can't turn a second screen
const FLICK_WINDOW = 100; // ms of finger movement the flick speed is measured over (ignores the wobble as fingers lift)
const LOCK = 12; // px before we decide sideways (ours) or up/down (scrolling)
const STRETCH = 0.18; // past the first or last screen the strip moves this fraction of the fingers
const slide = { duration: 0.6, ease: [0.25, 0.1, 0.25, 1] }; // an even glide, the same length however hard the flick

export const HOME = 1;

export default function Screens({ screen, onScreen, enabled, children }) {
  const x = useMotionValue(-screen * W);
  const at = useRef(screen);
  at.current = screen;

  useEffect(() => {
    animate(x, -screen * W, slide);
  }, [screen]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!enabled) return;
    const fingers = new Map(); // pointerId -> {x, y, target}
    let g = null; // the two-finger gesture: {start, from, lock, trail: recent midpoints}
    let swallowClicksUntil = 0;
    let cancel = null; // our own pointercancel for the first finger: let it through to the cards
    const mid = () => {
      const [a, b] = [...fingers.values()];
      return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, t: performance.now() };
    };
    const go = (s) => onScreen(Math.max(0, Math.min(children.length - 1, s)));

    const down = (e) => {
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY, target: e.target });
      if (fingers.size === 2 && !g) {
        e.stopPropagation();
        const [first] = fingers;
        // isPrimary: Motion ignores a cancel from a non-primary pointer. The cards' onPanEnd sees type "pointercancel" and turns nothing.
        cancel = new PointerEvent("pointercancel", { pointerId: first[0], pointerType: e.pointerType, isPrimary: true, clientX: first[1].x, clientY: first[1].y, bubbles: true });
        first[1].target.dispatchEvent(cancel);
        x.stop();
        const m = mid();
        g = { start: m, from: x.get(), lock: null, trail: [m] };
      } else if (g) e.stopPropagation();
    };
    const move = (e) => {
      const f = fingers.get(e.pointerId);
      if (!f) return;
      f.x = e.clientX;
      f.y = e.clientY;
      if (!g) return;
      e.stopPropagation();
      if (fingers.size < 2 || g.lock === "y") return;
      const m = mid();
      const dx = m.x - g.start.x;
      if (!g.lock && Math.hypot(dx, m.y - g.start.y) > LOCK) g.lock = Math.abs(dx) > Math.abs(m.y - g.start.y) ? "x" : "y";
      if (g.lock !== "x") return;
      const min = -(children.length - 1) * W;
      let pos = g.from + dx;
      if (pos > 0) pos *= STRETCH;
      else if (pos < min) pos = min + (pos - min) * STRETCH;
      x.set(pos);
      g.trail.push(m);
      while (g.trail.length > 2 && m.t - g.trail[0].t > FLICK_WINDOW) g.trail.shift();
    };
    const up = (e) => {
      if (e === cancel) return;
      if (!fingers.delete(e.pointerId) || !g) return;
      e.stopPropagation();
      if (g.lock !== "done") {
        if (g.lock === "x") {
          const [first, last] = [g.trail[0], g.trail[g.trail.length - 1]];
          const dx = last.x - g.start.x;
          const v = (last.x - first.x) / Math.max(1, last.t - first.t);
          const flick = Math.abs(v) > FLICK && Math.sign(v) === Math.sign(dx) && Math.abs(dx) > FLICK_MIN;
          if (Math.abs(dx) > TURN || flick) go(at.current + (dx < 0 ? 1 : -1));
          else animate(x, -at.current * W, slide);
        } else animate(x, -at.current * W, slide);
        g.lock = "done"; // lifting the second finger ends it; the rest just wait for all fingers up
      }
      if (fingers.size === 0) {
        g = null;
        swallowClicksUntil = performance.now() + 400;
      }
    };
    const click = (e) => {
      if (g || performance.now() < swallowClicksUntil) {
        e.stopPropagation();
        e.preventDefault();
      }
    };
    const key = (e) => {
      if (e.key === "ArrowRight") go(at.current + 1);
      if (e.key === "ArrowLeft") go(at.current - 1);
    };
    const opts = { capture: true };
    window.addEventListener("pointerdown", down, opts);
    window.addEventListener("pointermove", move, opts);
    window.addEventListener("pointerup", up, opts);
    window.addEventListener("pointercancel", up, opts);
    window.addEventListener("click", click, opts);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", down, opts);
      window.removeEventListener("pointermove", move, opts);
      window.removeEventListener("pointerup", up, opts);
      window.removeEventListener("pointercancel", up, opts);
      window.removeEventListener("click", click, opts);
      window.removeEventListener("keydown", key);
      if (g) animate(x, -at.current * W, slide);
    };
  }, [enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <motion.div className="screens" style={{ x }}>
      {children.map((child, i) => (
        <div key={i} className="screen" aria-hidden={i !== screen}>
          {child}
        </div>
      ))}
    </motion.div>
  );
}

// active: Screen 2 is the one showing, so its animations run.
export function Screen2({ active }) {
  return (
    <div className="quad">
      <Thermostat active={active} />
      <div className="card radarcard">
        <Radar active={active} />
      </div>
      <Traffic active={active} />
      <Countdown />
    </div>
  );
}

// active: Screen 3 is the one showing, so the cameras stream. Cameras come from WYZE_CAMERAS, in order.
export function Screen3({ active }) {
  const [cams, setCams] = useState([]);
  useEffect(() => {
    if (!active) return; // asked each visit, so a camera list changed in .env shows up without a reload
    fetch("/api/cameras")
      .then((r) => (r.ok ? r.json() : []))
      .then(setCams)
      .catch(() => {});
  }, [active]);
  return (
    <div className="quad">
      {[0, 1, 2, 3].map((n) =>
        cams[n] ? (
          <Camera key={cams[n].id} cam={cams[n]} active={active} delay={n * 250} />
        ) : (
          <div key={n} className="card soon">
            <h2>Camera {n + 1}</h2>
            <span>Add a name to WYZE_CAMERAS in .env</span>
          </div>
        ),
      )}
    </div>
  );
}
