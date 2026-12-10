import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import Keyboard from "./Keyboard.jsx";
import TimePad from "./TimePad.jsx";
import { DatePicker, TimeRow } from "./EventEditor.jsx";
import { addDays, isoDate, timeLeft } from "./layout.js";

// Screen 2, bottom right (step 6.4): one countdown. Tap the card to set a new one, typed in or picked
// from the calendar. At zero it says "… has arrived!" until a new one is set (on the screen or by Signal).

const REFRESH_MS = 60 * 1000; // ticks the minutes, and picks up a countdown set by Signal
const AHEAD_DAYS = 60; // "From calendar" lists this far ahead
const spring = { type: "spring", stiffness: 380, damping: 36 };
const pad = (n) => String(n).padStart(2, "0");
const fmt = (iso, opts) => new Date(iso).toLocaleString("en-US", opts);

function useCountdown() {
  const [data, setData] = useState(undefined); // undefined = loading, null = none set
  const load = () =>
    fetch("/api/countdown")
      .then((r) => (r.ok ? r.json() : undefined))
      .then((d) => d !== undefined && setData(d))
      .catch(() => {});
  useEffect(() => {
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, []);
  return [data, load];
}

function useNow() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 15 * 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}

// "2026-12-25T00:00" for an event from /api/events: all-day = midnight that day, else its local start.
function eventTarget(e) {
  if (e.all_day) return `${e.start.slice(0, 10)}T00:00`;
  const d = new Date(e.start);
  return `${isoDate(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function Sheet({ current, onClose, onSaved }) {
  const start = current && timeLeft(current.target).arrived ? null : current; // an arrived one starts a fresh form
  const [title, setTitle] = useState(start?.title ?? "");
  const [day, setDay] = useState(start?.target.slice(0, 10) ?? addDays(isoDate(new Date()), 7));
  const [time, setTime] = useState(start ? Number(start.target.slice(11, 13)) * 60 + Number(start.target.slice(14, 16)) : 0);
  const [tab, setTab] = useState("type");
  const [typing, setTyping] = useState(false);
  const [picking, setPicking] = useState(false);
  const [timing, setTiming] = useState(false);
  const [events, setEvents] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (tab !== "calendar" || events) return;
    const today = isoDate(new Date());
    fetch(`/api/events?start=${today}&end=${addDays(today, AHEAD_DAYS)}`)
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => setEvents(list.filter((e) => new Date(eventTarget(e)) > new Date()).sort((a, b) => (eventTarget(a) < eventTarget(b) ? -1 : 1))))
      .catch(() => setEvents([]));
  }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps

  const target = `${day}T${pad(Math.floor(time / 60))}:${pad(time % 60)}`;
  const save = () => {
    if (!title.trim()) return setError("Add a title first");
    if (new Date(target) <= new Date()) return setError("Pick a date and time in the future");
    setBusy(true);
    fetch("/api/countdown", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title, target }) })
      .then((r) => {
        if (!r.ok) throw new Error("Couldn't save; try again");
        onSaved();
        onClose();
      })
      .catch((e) => setError(e.message))
      .finally(() => setBusy(false));
  };
  const pick = (e) => {
    const t = eventTarget(e);
    setTitle(e.title);
    setDay(t.slice(0, 10));
    setTime(Number(t.slice(11, 13)) * 60 + Number(t.slice(14, 16)));
    setTab("type");
    setError("");
  };

  return createPortal(
    <motion.div className="eshade cdshade" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      <motion.div className="editor" initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 40, opacity: 0 }} transition={spring}>
        <header className="ehead">
          <button className="btn cancel" onClick={onClose}>Cancel</button>
          <h2>Countdown</h2>
          <button className="btn primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save"}</button>
        </header>

        <div className="cdtabs">
          <button className={tab === "type" ? "chip on" : "chip"} onClick={() => setTab("type")}>Type It</button>
          <button className={tab === "calendar" ? "chip on" : "chip"} onClick={() => setTab("calendar")}>From Calendar</button>
        </div>

        {tab === "type" ? (
          <>
            <button className={title ? "etitle" : "etitle hint"} onClick={() => setTyping(true)}>{title || "Title"}</button>
            <div className="erow">
              <span className="elabel">Date</span>
              <div className="stepper">
                <button className="btn" onClick={() => setDay(addDays(day, -1))}>‹</button>
                <button className="evalue datebtn" onClick={() => setPicking(!picking)}>
                  {fmt(`${day}T12:00`, { weekday: "short", month: "short", day: "numeric", year: "numeric" })}
                </button>
                <button className="btn" onClick={() => setDay(addDays(day, 1))}>›</button>
              </div>
            </div>
            {picking ? (
              <DatePicker day={day} onPick={(d) => { setDay(d); setPicking(false); }} />
            ) : (
              <TimeRow label="Time" value={time} onMove={(by) => setTime((time + by + 1440) % 1440)} onType={() => setTiming(true)} />
            )}
          </>
        ) : (
          <div className="cdevents">
            {events === null && <p className="cdnote">Loading…</p>}
            {events?.length === 0 && <p className="cdnote">Nothing on the calendar in the next {AHEAD_DAYS} days</p>}
            {events?.map((e, i) => (
              <button key={i} className="cdevent" onClick={() => pick(e)}>
                <i style={{ background: e.color }} />
                <span className="cdwhen">
                  {fmt(e.all_day ? `${e.start.slice(0, 10)}T12:00` : e.start, { weekday: "short", month: "short", day: "numeric" })}
                  {!e.all_day && ` · ${fmt(e.start, { hour: "numeric", minute: "2-digit" })}`}
                </span>
                <b>{e.title}</b>
              </button>
            ))}
          </div>
        )}

        {error && <p className="eerror">{error}</p>}
      </motion.div>

      <TimePad open={timing} label="Time" pm={time >= 12 * 60} onDone={setTime} onClose={() => setTiming(false)} />
      <Keyboard open={typing} single max={80} initial={title} placeholder="Countdown title" onAdd={setTitle} onClose={() => setTyping(false)} />
    </motion.div>,
    document.body,
  );
}

export default function Countdown() {
  const [data, reload] = useCountdown();
  const now = useNow();
  const [open, setOpen] = useState(false);
  const left = data && timeLeft(data.target, now);

  return (
    <>
      <button className={left?.arrived ? "card countdown arrived" : "card countdown"} onClick={() => setOpen(true)}>
        {data === null && (
          <>
            <h2>Countdown</h2>
            <span className="cdempty">Tap to set one</span>
          </>
        )}
        {data && (
          <>
            <div className="cdhead">
              <h2>{data.title}</h2>
              <span className="cdwhen">
                {fmt(data.target, { weekday: "short", month: "short", day: "numeric" })}
                {data.target.slice(11) !== "00:00" && ` · ${fmt(data.target, { hour: "numeric", minute: "2-digit" })}`}
              </span>
            </div>
            {left.arrived ? (
              <b className="cdarrived">Has Arrived!</b>
            ) : left.days !== undefined ? (
              <span className="cdbig">
                <b>{left.days}</b>
                <i>{left.days === 1 ? "day" : "days"}</i>
              </span>
            ) : (
              <span className="cdbig two">
                <b>{left.hours}</b>
                <i>{left.hours === 1 ? "hour" : "hours"}</i>
                <b>{left.minutes}</b>
                <i>{left.minutes === 1 ? "minute" : "minutes"}</i>
              </span>
            )}
          </>
        )}
      </button>
      <AnimatePresence>{open && <Sheet current={data} onClose={() => setOpen(false)} onSaved={reload} />}</AnimatePresence>
    </>
  );
}
