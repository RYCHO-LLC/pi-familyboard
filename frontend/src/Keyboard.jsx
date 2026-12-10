import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { assemble, disassemble } from "es-hangul";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { CATEGORIES, toKeys } from "./emoji.js";

// The board's own on-screen keyboard (the OS one is unreliable in the kiosk).
// List mode (shopping): Add puts the item on the list and clears the field for the next one; Done closes
// (adding what's typed). Single mode (an event title): no Add; Done hands back the text, starting from `initial`.
// English: shift is on at the start of each item and turns off after one letter.
// Korean (two-set layout): keys are single jamo; es-hangul assembles them into syllables, so delete
// takes back one jamo at a time (닭 → 달 → 다), like a phone. Shift gives ㅃㅉㄸㄲㅆㅒㅖ.
// Emoji (step 6.10): the 😀 key swaps the letter rows for an iPhone-style emoji grid; each emoji is one key,
// so delete takes it back whole. Recently used ones come first, remembered on this screen.
// Cursor: tap the text to put the cursor there, or drag along it. Typing and delete work at the cursor; what's
// before it stays as keys (so Korean keeps assembling), what's after it is plain text.

const ROWS = {
  en: ["1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,-"],
  ko: ["1234567890", "ㅂㅈㄷㄱㅅㅛㅕㅑㅐㅔ", "ㅁㄴㅇㄹㅎㅗㅓㅏㅣ'", "ㅋㅌㅊㅍㅠㅜㅡ,-"],
};
const KO_SHIFT = { ㅂ: "ㅃ", ㅈ: "ㅉ", ㄷ: "ㄸ", ㄱ: "ㄲ", ㅅ: "ㅆ", ㅐ: "ㅒ", ㅔ: "ㅖ" };
const shifted = (ch, lang) => (lang === "ko" ? KO_SHIFT[ch] ?? ch : ch.toUpperCase());
const graphemes = (s) => [...new Intl.Segmenter().segment(s)].map((g) => g.segment);
const RECENT_KEY = "board.emojiRecent";
const RECENT_MAX = 32;
const loadRecent = () => {
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY)) ?? [];
  } catch {
    return [];
  }
};

// The iPhone's emoji key: a smiley outline.
const Smiley = () => (
  <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">
    <circle cx="15" cy="15" r="12.5" fill="none" stroke="currentColor" strokeWidth="2.2" />
    <circle cx="10.6" cy="12" r="1.7" fill="currentColor" />
    <circle cx="19.4" cy="12" r="1.7" fill="currentColor" />
    <path d="M9.5 17.5a6.2 6.2 0 0 0 11 0" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
  </svg>
);

// The emoji grid: every category in one sideways-scrolling strip, 4 rows tall, like the iPhone.
function EmojiPanel({ recent: recentNow, onPick, strip }) {
  const scroller = useRef(null);
  const [recent] = useState(recentNow); // as it was when the panel opened, so nothing shifts under the finger
  const [at, setAt] = useState(recent.length ? "recent" : "smileys");
  const jumping = useRef(false); // a tapped category stays lit while the grid glides there
  useEffect(() => {
    const box = scroller.current;
    const stop = () => (jumping.current = false);
    box.addEventListener("scrollend", stop);
    return () => box.removeEventListener("scrollend", stop);
  }, []);
  const sections = [...(recent.length ? [{ id: "recent", name: "Frequently Used", icon: "🕘", emoji: recent }] : []), ...CATEGORIES];
  const jump = (id) => {
    const el = scroller.current?.querySelector(`[data-cat="${id}"]`);
    if (!el) return;
    jumping.current = el.offsetLeft !== scroller.current.scrollLeft; // no glide, no scrollend to wait for
    scroller.current.scrollTo({ left: el.offsetLeft, behavior: "smooth" });
    setAt(id);
  };
  const onScroll = () => {
    if (jumping.current) return;
    const box = scroller.current;
    let current = sections[0].id;
    for (const el of box.querySelectorAll("[data-cat]")) if (el.offsetLeft <= box.scrollLeft + 40) current = el.dataset.cat;
    setAt(current);
  };
  return (
    <>
      <div className="emojis" ref={scroller} onScroll={onScroll} onPointerDown={() => (jumping.current = false)} onWheel={() => (jumping.current = false)}>
        {sections.map((c) => (
          <section key={c.id} data-cat={c.id}>
            <h3>{c.name}</h3>
            <div className="emojigrid">
              {c.emoji.map((e, i) => (
                <button key={`${e}${i}`} className="emoji" onClick={() => onPick(e)}>
                  {e}
                </button>
              ))}
            </div>
          </section>
        ))}
      </div>
      {strip(
        <div className="emojicats">
          {sections.map((c) => (
            <button key={c.id} className={c.id === at ? "on" : ""} aria-label={c.name} onClick={() => jump(c.id)}>
              {c.icon}
            </button>
          ))}
        </div>,
      )}
    </>
  );
}

const slide = { type: "spring", stiffness: 380, damping: 38 };

// The iPhone-style delete key: a left-pointing tag with an x in it.
export const Backspace = () => (
  <svg width="34" height="26" viewBox="0 0 34 26" aria-hidden="true">
    <path d="M11 2h19a2 2 0 0 1 2 2v18a2 2 0 0 1-2 2H11L2 13z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
    <path d="m16 8 10 10m0-10L16 18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
  </svg>
);

export default function Keyboard({ open, onAdd, onClose, single = false, initial = "", placeholder = "Add to shopping list", max = 80 }) {
  const reduced = useReducedMotion();
  const [lang, setLang] = useState("en");
  const [keys, setKeys] = useState([]); // the keys before the cursor, in order
  const [tail, setTail] = useState(""); // the text after the cursor
  const [shift, setShift] = useState(true); // shifted next key
  const [emoji, setEmoji] = useState(false); // the emoji grid is showing
  const [recent, setRecent] = useState(loadRecent);
  const before = keys.length ? assemble(keys) : ""; // assemble throws on an empty list
  const text = before + tail;
  const box = useRef(null);
  const caret = useRef(null);
  const dragging = useRef(false);

  // Cursor to just before grapheme `i` of the text (0 = start).
  const moveCaret = (i) => {
    const all = graphemes(text);
    if (i === graphemes(before).length) return;
    setKeys(toKeys(all.slice(0, i).join(""), disassemble));
    setTail(all.slice(i).join(""));
  };
  // The grapheme boundary nearest a finger at x.
  const placeAt = (x) => {
    const chars = box.current?.querySelectorAll("[data-i]") ?? [];
    let i = chars.length;
    for (const c of chars) {
      const r = c.getBoundingClientRect();
      if (x < r.left + r.width / 2) {
        i = Number(c.dataset.i);
        break;
      }
    }
    moveCaret(i);
  };
  // Long text: keep the cursor in view.
  useLayoutEffect(() => {
    const b = box.current, c = caret.current;
    if (!b || !c) return;
    if (c.offsetLeft < b.scrollLeft + 12) b.scrollLeft = c.offsetLeft - 12;
    else if (c.offsetLeft > b.scrollLeft + b.clientWidth - 12) b.scrollLeft = c.offsetLeft - b.clientWidth + 12;
  });

  useEffect(() => {
    if (open) setEmoji(false); // each time it opens, it opens on letters
  }, [open]);
  useEffect(() => {
    if (!open || !single) return;
    setKeys(toKeys(initial, disassemble)); // editing starts from the current title; delete goes jamo by jamo, emoji whole
    setTail("");
    setShift(!initial);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const type = (ch) => {
    if (text.length >= max) return;
    const k = shift ? shifted(ch, lang) : ch;
    setKeys((ks) => [...ks, k]);
    setShift(false);
  };
  const pickEmoji = (e) => {
    if (text.length + e.length > max) return;
    setKeys((ks) => [...ks, e]);
    setShift(false);
    const next = [e, ...recent.filter((r) => r !== e)].slice(0, RECENT_MAX);
    setRecent(next);
    localStorage.setItem(RECENT_KEY, JSON.stringify(next));
  };
  const add = () => {
    if (text.trim()) onAdd(text.trim());
    setKeys([]);
    setTail("");
    setShift(lang === "en");
  };
  const switchLang = () => {
    const next = lang === "en" ? "ko" : "en";
    setLang(next);
    setShift(next === "en" && !text);
  };
  const done = () => {
    if (single) onAdd(text.trim());
    else add();
    onClose();
  };
  const key = (label, onPress, cls = "", content = label) => (
    <button key={label} className={`key ${cls}`} aria-label={label} onClick={onPress}>
      {content}
    </button>
  );

  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className="kbshade" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={done}>
          <motion.div
            className="keyboard"
            initial={reduced ? { opacity: 0 } : { y: "100%" }}
            animate={reduced ? { opacity: 1 } : { y: 0 }}
            exit={reduced ? { opacity: 0 } : { y: "100%" }}
            transition={slide}
            onClick={(e) => e.stopPropagation()} // taps on the keyboard don't close it
          >
            <div className="kbtop">
              <div
                className={text ? "field" : "field hint"}
                onPointerDown={(e) => {
                  if (!text) return;
                  dragging.current = true;
                  placeAt(e.clientX);
                  try {
                    e.currentTarget.setPointerCapture(e.pointerId); // the drag keeps moving the cursor past the box's edge
                  } catch {} // eslint-disable-line no-empty
                }}
                onPointerMove={(e) => dragging.current && placeAt(e.clientX)}
                onPointerUp={() => (dragging.current = false)}
                onPointerCancel={() => (dragging.current = false)}
              >
                <span className="typed" ref={box}>
                  {!text && <span className="caret" ref={caret} />}
                  {!text && placeholder}
                  {graphemes(before).map((g, i) => (
                    <span key={`b${i}`} data-i={i}>{g}</span>
                  ))}
                  {text && <span className="caret" ref={caret} />}
                  {graphemes(tail).map((g, i, all) => (
                    <span key={`t${all.length - i}`} data-i={graphemes(before).length + i}>{g}</span>
                  ))}
                </span>
              </div>
            </div>
            {emoji ? (
              <EmojiPanel
                recent={recent}
                onPick={pickEmoji}
                strip={(cats) => (
                  <div className="kbrow">
                    {key(lang === "en" ? "ABC" : "한글", () => setEmoji(false), "wide")}
                    {cats}
                    {key("Delete", () => setKeys((ks) => ks.slice(0, -1)), "wide", <Backspace />)}
                    {!single && key("Add", add, "wide strong")}
                    {key("Done", done, "done")}
                  </div>
                )}
              />
            ) : (
              <>
                {ROWS[lang].map((row, r) => (
                  <div key={row} className="kbrow">
                    {r === 3 && key("Shift", () => setShift(!shift), shift ? "wide edge on" : "wide edge")}
                    {[...row].map((ch) => key(shift ? shifted(ch, lang) : ch, () => type(ch)))}
                    {r === 3 && key("Delete", () => setKeys((ks) => ks.slice(0, -1)), "wide edge", <Backspace />)}
                  </div>
                ))}
                <div className="kbrow">
                  {key(lang === "en" ? "한글" : "ABC", switchLang, "wide")}
                  {key("Emoji", () => setEmoji(true), "fn", <Smiley />)}
                  {key(" ", () => before && !before.endsWith(" ") && type(" "), "space")}
                  {!single && key("Add", add, "wide strong")}
                  {key("Done", done, "done")}
                </div>
              </>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
