import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion } from "motion/react";

// Swipeable pages inside one card (weather: hourly/week; agenda: today/tomorrow).
// Page 0 is the default; a swipe right-to-left brings in the next page. Follows the finger 1:1,
// springs to the nearer page (or the flicked one), rubber-bands past the ends, and drifts back
// to page 0 after `idleMs` untouched. The parent must be position: relative (dots sit at its bottom).

const FLICK = 400; // px/s: a quick flick turns the page even if the drag was short
const STRETCH = 0.18; // past either end the strip moves this fraction of the finger
const pageSpring = { type: "spring", stiffness: 300, damping: 34 };

function rubberBand(pos, min) {
  if (pos > 0) return pos * STRETCH;
  if (pos < min) return min + (pos - min) * STRETCH;
  return pos;
}

export default function Pager({ pages, labels, idleMs = 15 * 1000, onPanStart, onChange }) {
  const reduced = useReducedMotion();
  const [page, setPage] = useState(0);
  const [touchedAt, setTouchedAt] = useState(0);
  const viewport = useRef(null);
  const [width, setWidth] = useState(0);
  const x = useMotionValue(0);
  const panFrom = useRef(0);
  const last = pages.length - 1;

  const go = (p) => {
    setPage(p);
    onChange?.(p);
    if (!reduced) animate(x, -p * width, pageSpring);
  };

  useLayoutEffect(() => {
    const px = viewport.current?.offsetWidth ?? 0;
    setWidth(px);
    x.set(-page * px);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (page === 0) return;
    const id = setTimeout(() => go(0), idleMs);
    return () => clearTimeout(id);
  }, [page, touchedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  const swipe = (e, dx, vx) => {
    if (e.type === "pointercancel") return page; // a cancelled touch (e.g. it became a two-finger screen swipe) turns nothing
    if (dx > width / 3 || vx > FLICK) return Math.max(0, page - 1);
    if (dx < -width / 3 || vx < -FLICK) return Math.min(last, page + 1);
    return page; // not far or fast enough: spring back
  };

  return (
    <>
      <div className="pager" ref={viewport} onPointerDownCapture={() => setTouchedAt(Date.now())}>
        {reduced ? (
          <motion.div className="fade" onPanStart={onPanStart} onPanEnd={(e, info) => go(swipe(e, info.offset.x, info.velocity.x))}>
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={page} className="page" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                {pages[page]}
              </motion.div>
            </AnimatePresence>
          </motion.div>
        ) : (
          <motion.div
            className="track"
            style={{ x, width: `${pages.length * 100}%` }}
            onPanStart={() => {
              onPanStart?.();
              x.stop();
              panFrom.current = x.get();
            }}
            onPan={(e, info) => x.set(rubberBand(panFrom.current + info.offset.x, -last * width))}
            onPanEnd={(e, info) => go(swipe(e, info.offset.x, info.velocity.x))}
          >
            {pages.map((p, i) => (
              <div key={i} className="page" style={{ width: `${100 / pages.length}%` }} aria-hidden={i !== page}>
                {p}
              </div>
            ))}
          </motion.div>
        )}
      </div>
      <div className="dots">
        {labels.map((name, i) => (
          <button
            key={name}
            aria-label={name}
            className={i === page ? "on" : ""}
            onPointerDown={(e) => e.stopPropagation()} // a dot tap is not a hold or a swipe
            onClick={(e) => {
              e.stopPropagation(); // and doesn't open whatever the card opens
              go(i);
            }}
          />
        ))}
      </div>
    </>
  );
}
