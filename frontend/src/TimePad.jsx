import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { clock, padTime } from "./editor.js";
import { Backspace } from "./Keyboard.jsx";

// Number pad for a start or end time: type 630 + PM for 6:30 PM. Slides up like the keyboard.
const slide = { type: "spring", stiffness: 380, damping: 38 };

export default function TimePad({ open, label, pm: startPm, onDone, onClose }) {
  const reduced = useReducedMotion();
  const [digits, setDigits] = useState("");
  const [pm, setPm] = useState(startPm);
  useEffect(() => {
    if (!open) return;
    setDigits("");
    setPm(startPm); // AM/PM starts as the current time's
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const value = padTime(digits, pm);
  const done = () => {
    if (value !== null) onDone(value);
    onClose();
  };
  const key = (text, onPress, cls = "", content = text) => (
    <button key={text} className={`key ${cls}`} aria-label={text} onClick={onPress}>
      {content}
    </button>
  );
  const digit = (d) => key(d, () => digits.length < 4 && (d !== "0" || digits) && setDigits(digits + d));

  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className="kbshade" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={done}>
          <motion.div
            className="keyboard timepad"
            initial={reduced ? { opacity: 0 } : { y: "100%" }}
            animate={reduced ? { opacity: 1 } : { y: 0 }}
            exit={reduced ? { opacity: 0 } : { y: "100%" }}
            transition={slide}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="kbtop">
              <div className={digits ? "field" : "field hint"}>
                <span className="typed">
                  <span dir="ltr">{digits ? (value === null ? digits : clock(value)) : `${label}: type a time, e.g. 630`}</span>
                </span>
              </div>
            </div>
            <div className="padgrid">
              {/* 1 2 3 AM / 4 5 6 PM / 7 8 9 Done / Clear 0 ⌫ Done */}
              {[..."123"].map(digit)}
              {key("AM", () => setPm(false), pm ? "ampm" : "ampm on")}
              {[..."456"].map(digit)}
              {key("PM", () => setPm(true), pm ? "ampm on" : "ampm")}
              {[..."789"].map(digit)}
              {key("Done", done, "done pad-done")}
              {key("Clear", () => setDigits(""), "pad-fn")}
              {digit("0")}
              {key("Delete", () => setDigits(digits.slice(0, -1)), "pad-fn", <Backspace />)}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
