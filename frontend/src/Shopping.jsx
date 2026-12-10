import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, animate, motion, useMotionValue } from "motion/react";
import Keyboard from "./Keyboard.jsx";

const REFRESH_MS = 30 * 1000; // picks up items added elsewhere (Signal, later)
const URL = "/api/lists/shopping/items";
const REVEAL = 92; // px: how far a row slides to show its Delete button
const FULL = 150; // px: swipe this far to delete straight away, like iOS (columns are ~185 px wide)
const FLICK = 400; // px/s
const snap = { type: "spring", stiffness: 420, damping: 40 };

const send = (url, method, body) =>
  fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });

// One item. Tap to check off; swipe right-to-left to reveal Delete (or swipe all the way to delete).
function ShopRow({ item, open, onOpen, onToggle, onDelete }) {
  const x = useMotionValue(0);
  const from = useRef(0);
  const panned = useRef(false); // a swipe ends in a click; that click must not toggle
  const armed = useRef(false); // Delete was pressed (not swiped onto)

  useEffect(() => {
    if (!open) animate(x, 0, snap); // another row opened, or this one was closed
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <motion.div
      className="shoprow"
      layout="position"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
    >
      {/* Delete acts on finger-up, not click: after a swipe, Chromium on touch can swallow the first tap's click. */}
      <button
        className="shopdelete"
        aria-hidden={!open}
        onPointerDown={() => (armed.current = true)}
        onPointerLeave={() => (armed.current = false)}
        onPointerUp={() => armed.current && onDelete()}
      >
        Delete
      </button>
      <motion.button
        className={item.done ? "shopitem done" : "shopitem"}
        style={{ x }}
        onPointerDown={() => (panned.current = false)}
        onPanStart={() => {
          panned.current = true;
          x.stop();
          from.current = x.get();
        }}
        onPan={(e, info) => x.set(Math.min(0, from.current + info.offset.x))}
        onPanEnd={(e, info) => {
          if (e.type === "pointercancel") return void animate(x, from.current, snap); // cancelled (e.g. a two-finger screen swipe): leave the row
          const to = from.current + info.offset.x;
          if (to < -FULL) return onDelete();
          const reveal = to < -REVEAL / 2 || info.velocity.x < -FLICK;
          const keep = reveal && info.velocity.x < FLICK;
          animate(x, keep ? -REVEAL : 0, snap);
          onOpen(keep);
        }}
        onClick={() => {
          if (panned.current) return;
          if (open) return onOpen(false); // first tap on an open row just closes it
          onToggle();
        }}
      >
        <motion.span className="check" animate={{ opacity: item.done ? 0.45 : 1 }} />
        <motion.span className="text" animate={{ opacity: item.done ? 0.45 : 1 }}>
          {item.text}
        </motion.span>
      </motion.button>
    </motion.div>
  );
}

// Bottom-right card: the shared shopping list. Tap a row to check it off; + Add opens the keyboard.
export default function Shopping() {
  const [items, setItems] = useState(null);
  const [typing, setTyping] = useState(false);
  const [openId, setOpenId] = useState(null); // the row showing its Delete button

  const load = useCallback(
    () =>
      fetch(URL)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => d && setItems(d))
        .catch(() => {}), // keep showing the last list
    [],
  );
  useEffect(() => {
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [load]);

  const toggle = (item) => {
    setItems((all) => all.map((i) => (i.id === item.id ? { ...i, done: !i.done } : i))); // feel instant
    send(`/api/lists/items/${item.id}`, "PATCH", { done: !item.done }).finally(load);
  };
  const add = (text) => send(URL, "POST", { text }).finally(load);
  const remove = (item) => {
    setOpenId(null);
    setItems((all) => all.filter((i) => i.id !== item.id));
    send(`/api/lists/items/${item.id}`, "DELETE").finally(load);
  };
  const clear = () => send("/api/lists/shopping/clear-done", "POST").finally(load);

  const left = items?.filter((i) => !i.done).length ?? 0;
  const anyDone = items?.some((i) => i.done);

  return (
    <div className="shopping">
      <div className="shophead">
        <h2>
          Shopping{items && <span className="count">{left}</span>}
        </h2>
        {anyDone && (
          <button className="btn quiet" onClick={clear}>
            Clear done
          </button>
        )}
        <button className="btn" onClick={() => setTyping(true)}>
          + Add
        </button>
      </div>
      <div className="shoplist">
        {items?.length === 0 && <span className="empty">Nothing to buy</span>}
        <AnimatePresence initial={false}>
          {items?.map((i) => (
            <ShopRow
              key={i.id}
              item={i}
              open={openId === i.id}
              onOpen={(yes) => setOpenId(yes ? i.id : null)}
              onToggle={() => toggle(i)}
              onDelete={() => remove(i)}
            />
          ))}
        </AnimatePresence>
      </div>
      <Keyboard open={typing} onAdd={add} onClose={() => setTyping(false)} />
    </div>
  );
}
