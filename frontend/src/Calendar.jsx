import { Fragment, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import EventEditor from "./EventEditor.jsx";
import { addDays, addMonths, isoDate, monthGrid, onDay, viewRange, weekDays, weekRows } from "./layout.js";

const VIEWS = ["day", "week", "month"];
const REFRESH_MS = 60 * 1000;
const SWIPE = 80; // px, or a flick:
const FLICK = 400; // px/s
const PINCH = 1.3; // fingers spread or close by this factor to change view
const MAX_PILLS = 3; // per month cell
const spring = { type: "spring", stiffness: 300, damping: 34 };

const today = () => isoDate(new Date());
const fmt = (iso, opts) => new Date(`${iso}T12:00`).toLocaleDateString("en-US", opts);
const timeLabel = (isoTime) => new Date(isoTime).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

function useEvents(view, date, version) {
  const [first, last] = viewRange(view, date);
  const [events, setEvents] = useState([]);
  useEffect(() => {
    let live = true;
    const load = () =>
      fetch(`/api/events?start=${first}&end=${last}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => live && d && setEvents(d))
        .catch(() => {});
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [first, last, version]);
  return events;
}

function title(view, date) {
  if (view === "day") return fmt(date, { weekday: "long", month: "long", day: "numeric" });
  if (view === "month") return fmt(date, { month: "long", year: "numeric" });
  const days = weekDays(date);
  const [a, b] = [days[0], days[6]];
  const sameMonth = a.slice(0, 7) === b.slice(0, 7);
  return `${fmt(a, { month: "short", day: "numeric" })} – ${fmt(b, sameMonth ? { day: "numeric" } : { month: "short", day: "numeric" })}`;
}

function step(view, date, dir) {
  if (view === "day") return addDays(date, dir);
  if (view === "week") return addDays(date, 7 * dir);
  return addMonths(date, dir);
}

// --- Week view: each day lists its events; a block's height follows its length --------------

const UNIT = 64; // px per hour-block (see dayStack): the least a block gets; long titles make it taller

// "9 – 10:30 AM", or "11 AM – 12 PM" when the halves differ: short enough for a week column.
function span(e) {
  const short = (t) => timeLabel(t).replace(":00", "");
  const [a, ap] = short(e.start).split(" ");
  const end = short(e.end);
  return end.endsWith(ap) ? `${a} – ${end}` : `${short(e.start)} – ${end}`;
}

const hourLabel = (h) => `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;

// Seven columns, but only the hours that have events: each such hour is one row across the week (weekRows),
// so earlier events always sit higher, whatever the day. The rows grow to fit their tallest day.
function WeekGrid({ days, events, onEvent }) {
  const now = new Date();
  const allDay = days.map((d) => events.filter((e) => e.all_day && onDay(e, d)));
  const block = (e) => (
    <div
      key={e.member + e.title + e.start}
      className="block"
      onClick={() => onEvent(e)}
      style={{ "--c": e.color, minHeight: e.units * UNIT, opacity: new Date(e.end) < now ? 0.4 : 1 }} // grows if the title needs more lines
    >
      <span className="bm">{span(e)}</span>
      <span className="bt">{e.title}</span>
    </div>
  );
  return (
    <div className="weekgrid">
      <span className="whead" />
      {days.map((d) => (
        <span key={d} className={d === today() ? "whead dayhead is-today" : "whead dayhead"}>
          {fmt(d, { weekday: "short" })} <b>{Number(d.slice(8))}</b>
        </span>
      ))}
      {allDay.some((c) => c.length > 0) && (
        <>
          <span className="whour">all-day</span>
          {allDay.map((c, i) => (
            <div key={days[i]} className="wcell">
              {c.map((e) => (
                <span key={e.member + e.title + e.start} className="pill solid" style={{ "--c": e.color }} onClick={() => onEvent(e)}>
                  {e.title}
                </span>
              ))}
            </div>
          ))}
        </>
      )}
      {weekRows(events, days).map(({ hour, cells }) => (
        <Fragment key={hour}>
          <span className="whour">{hourLabel(hour)}</span>
          {cells.map((c, i) => (
            <div key={days[i]} className="wcell">
              {c.map(block)}
            </div>
          ))}
        </Fragment>
      ))}
    </div>
  );
}

// --- Day view: just the events, no time grid ---------------------------------------------------

function DayList({ date, events, onEvent }) {
  const now = new Date();
  const mine = events.filter((e) => onDay(e, date));
  if (mine.length === 0) return <div className="daylist empty">Nothing on this day</div>;
  return (
    <div className="daylist">
      {mine.map((e) => (
        <div
          key={e.member + e.title + e.start}
          className="agenda"
          style={{ "--c": e.color, opacity: !e.all_day && new Date(e.end) < now ? 0.4 : 1 }}
          onClick={() => onEvent(e)}
        >
          <span className="stripe" />
          <span className="when">
            {e.all_day ? "All day" : <>{timeLabel(e.start)}<small>{timeLabel(e.end)}</small></>}
          </span>
          <span className="what">
            <span className="at">{e.title}</span>
            <span className="who">{e.member}{e.location ? ` · ${e.location.split("\n")[0]}` : ""}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

// --- Month view ---------------------------------------------------------------------------------

function Month({ date, events, onPick, onEvent }) {
  const month = date.slice(0, 7);
  return (
    <div className="month">
      {weekDays(date).map((d) => (
        <span key={d} className="mhead">{fmt(d, { weekday: "short" })}</span>
      ))}
      {monthGrid(date).map((d) => {
        const mine = events.filter((e) => onDay(e, d));
        const more = mine.length - MAX_PILLS;
        const cls = ["cell", d.slice(0, 7) !== month && "other", d === today() && "is-today"].filter(Boolean).join(" ");
        return (
          <button key={d} className={cls} onClick={() => onPick(d)}>
            <span className="num">{Number(d.slice(8))}</span>
            {mine.slice(0, more > 0 ? MAX_PILLS - 1 : MAX_PILLS).map((e) => (
              <span
                key={e.member + e.title + e.start}
                className={e.all_day ? "pill solid" : "pill"}
                style={{ "--c": e.color }}
                onClick={(ev) => {
                  ev.stopPropagation(); // the pill opens the event, not the day
                  onEvent(e);
                }}
              >
                {e.title}
              </span>
            ))}
            {more > 0 && <span className="more">+{more + 1} more</span>}
          </button>
        );
      })}
    </div>
  );
}

// --- Screen -------------------------------------------------------------------------------------

function usePinch(onPinch) {
  const fingers = useRef(new Map());
  const start = useRef(0);
  const done = useRef(false);
  const spread = () => {
    const [a, b] = [...fingers.current.values()];
    return Math.hypot(a.x - b.x, a.y - b.y);
  };
  const up = (e) => {
    fingers.current.delete(e.pointerId);
    if (fingers.current.size === 0) done.current = false;
  };
  return {
    pinching: () => fingers.current.size > 1 || done.current,
    handlers: {
      onPointerDown: (e) => {
        fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (fingers.current.size === 2) start.current = spread();
      },
      onPointerMove: (e) => {
        if (!fingers.current.has(e.pointerId)) return;
        fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (fingers.current.size !== 2 || done.current || !start.current) return;
        const ratio = spread() / start.current;
        if (ratio > PINCH || ratio < 1 / PINCH) {
          done.current = true; // one view change per pinch
          onPinch(ratio > 1 ? -1 : 1); // spread = zoom in (toward day)
        }
      },
      onPointerUp: up,
      onPointerCancel: up,
    },
  };
}

// initialAdd: opened from the home screen's "+": straight into a new event, and back home when it closes.
export default function Calendar({ initialView = "day", initialDate, initialAdd = false, onHome }) {
  const [view, setView] = useState(initialView);
  const [date, setDate] = useState(initialDate ?? today());
  const [dir, setDir] = useState(0); // which way the content slides
  const [version, setVersion] = useState(0); // bumped after a save: refetch
  const [editing, setEditing] = useState(initialAdd ? { date: initialDate ?? today(), n: 0, home: true } : null); // {event} or {date} while the editor is open
  const events = useEvents(view, date, version);
  const swiped = useRef(false); // a swipe that starts on an event ends in a click; don't open it
  const openEvent = (event) => !swiped.current && setEditing({ event, n: Date.now() });
  const pinch = usePinch((d) => setView((v) => VIEWS[Math.min(2, Math.max(0, VIEWS.indexOf(v) + d))]));

  const go = (d) => {
    setDir(d);
    setDate((x) => step(view, x, d));
  };

  return (
    <div className="calendar">
      <header className="calbar">
        <button className="btn home" aria-label="Home" onClick={onHome}>
          <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 11 12 4l8 7v8.5a.5.5 0 0 1-.5.5H15v-6H9v6H4.5a.5.5 0 0 1-.5-.5z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
          </svg>
        </button>
        <h1>{title(view, date)}</h1>
        <button className="btn" onClick={() => { setDir(date < today() ? 1 : -1); setDate(today()); }}>Today</button>
        <button className="btn primary" onClick={() => setEditing({ date: view === "day" || date.slice(0, 7) !== today().slice(0, 7) ? date : today(), n: Date.now() })}>
          + Event
        </button>
        <div className="seg">
          {VIEWS.map((v) => (
            <button key={v} className={v === view ? "on" : ""} onClick={() => setView(v)}>
              {v[0].toUpperCase() + v.slice(1)}
            </button>
          ))}
        </div>
      </header>
      <motion.div
        className="calbody"
        {...pinch.handlers}
        onPointerDownCapture={() => (swiped.current = false)}
        onPanStart={() => (swiped.current = true)}
        onPanEnd={(e, info) => {
          if (pinch.pinching() || Math.abs(info.offset.y) > Math.abs(info.offset.x)) return; // vertical = scrolling
          if (info.offset.x < -SWIPE || info.velocity.x < -FLICK) go(1);
          else if (info.offset.x > SWIPE || info.velocity.x > FLICK) go(-1);
        }}
      >
        <AnimatePresence initial={false} custom={dir} mode="popLayout">
          <motion.div
            key={view + viewRange(view, date)[0]}
            className="calpage"
            custom={dir}
            variants={{
              enter: (d) => ({ x: d * 80, opacity: 0 }),
              center: { x: 0, opacity: 1 },
              exit: (d) => ({ x: d * -80, opacity: 0 }),
            }}
            initial="enter"
            animate="center"
            exit="exit"
            transition={spring}
          >
            {view === "month" && <Month date={date} events={events} onPick={(d) => { setDate(d); setView("day"); }} onEvent={openEvent} />}
            {view === "week" && <WeekGrid days={weekDays(date)} events={events} onEvent={openEvent} />}
            {view === "day" && <DayList date={date} events={events} onEvent={openEvent} />}
          </motion.div>
        </AnimatePresence>
      </motion.div>
      <AnimatePresence>
        {editing && (
          <EventEditor
            key={editing.n} // each open is a fresh editor, even while the last one is still fading out
            event={editing.event ?? null}
            date={editing.date}
            onClose={() => (editing.home ? onHome() : setEditing(null))}
            onSaved={() => setVersion((v) => v + 1)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
