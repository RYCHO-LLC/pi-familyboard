import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import Keyboard from "./Keyboard.jsx";
import TimePad from "./TimePad.jsx";
import { addDays, addMonths, isoDate, monthGrid, weekDays } from "./layout.js";
import { blank, clock, fromEvent, moveEnd, moveStart, toFields } from "./editor.js";

const spring = { type: "spring", stiffness: 380, damping: 36 };
const fmt = (iso, opts) => new Date(`${iso}T12:00`).toLocaleDateString("en-US", opts);

const send = (url, method, body) =>
  fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(async (r) => {
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "Couldn't save; try again");
  });

function useMembers() {
  const [members, setMembers] = useState([]);
  useEffect(() => {
    fetch("/api/members")
      .then((r) => (r.ok ? r.json() : []))
      .then(setMembers)
      .catch(() => {});
  }, []);
  return members;
}

// [−1h] [−30] 6:00 PM [+30] [+1h]; tap the time to type it on the number pad
export function TimeRow({ label, value, onMove, onType }) {
  return (
    <div className="erow">
      <span className="elabel">{label}</span>
      <div className="stepper">
        <button className="btn" onClick={() => onMove(-60)}>−1h</button>
        <button className="btn" onClick={() => onMove(-30)}>−30</button>
        <button className="evalue timebtn" onClick={onType}>{clock(value)}</button>
        <button className="btn" onClick={() => onMove(30)}>+30</button>
        <button className="btn" onClick={() => onMove(60)}>+1h</button>
      </div>
    </div>
  );
}

export function DatePicker({ day, onPick }) {
  const [month, setMonth] = useState(day);
  const shown = month.slice(0, 7);
  return (
    <div className="picker">
      <div className="pickhead">
        <button className="btn" onClick={() => setMonth(addMonths(month, -1))}>‹</button>
        <b>{fmt(month, { month: "long", year: "numeric" })}</b>
        <button className="btn" onClick={() => setMonth(addMonths(month, 1))}>›</button>
      </div>
      <div className="pickgrid">
        {weekDays(month).map((d) => (
          <span key={d} className="pickdow">{fmt(d, { weekday: "narrow" })}</span>
        ))}
        {monthGrid(month).map((d) => (
          <button
            key={d}
            className={["pickday", d.slice(0, 7) !== shown && "other", d === day && "on", d === isoDate(new Date()) && "is-today"].filter(Boolean).join(" ")}
            onClick={() => onPick(d)}
          >
            {Number(d.slice(8))}
          </button>
        ))}
      </div>
    </div>
  );
}

// Add or change one event. `event` is a row from /api/events (null = new event on `date`).
// Saves to the remote calendar through the backend; repeating events ask "this one or all".
export default function EventEditor({ event, date, onClose, onSaved }) {
  const members = useMembers();
  const [f, setF] = useState(() => (event ? fromEvent(event) : blank(date)));
  const [memberId, setMemberId] = useState(event?.member_id ?? null);
  const [typing, setTyping] = useState(!event); // a new event starts with the keyboard up
  const [picking, setPicking] = useState(false);
  const [pad, setPad] = useState(null); // "start" | "end" while the number pad is up
  const [ask, setAsk] = useState(null); // "save" | "delete" while asking which dates / confirming
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const readOnly = event && !event.writable;
  const recurring = event?.recurring;
  const canMove = !event || (!readOnly && !recurring); // one-offs may move to someone else
  const choices = members.filter((m) => (canMove ? m.can_add : m.id === event.member_id));
  useEffect(() => {
    if (memberId === null && members.length) setMemberId((members.find((m) => m.can_add) ?? members[0]).id);
  }, [members]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = (request) => {
    setBusy(true);
    setError("");
    request
      .then(() => {
        onSaved();
        onClose();
      })
      .catch((e) => setError(e.message))
      .finally(() => {
        setBusy(false);
        setAsk(null);
      });
  };
  const ref = event && { source_id: event.source_id, uid: event.uid, occurrence: event.occurrence };
  const save = (scope = "all") => {
    if (!f.title.trim()) return setError("Add a title first");
    const body = { member_id: memberId, title: f.title, ...toFields(f) };
    run(event ? send("/api/events", "PUT", { ...body, ...ref, scope }) : send("/api/events", "POST", body));
  };
  const remove = (scope = "all") => run(send("/api/events/delete", "POST", { ...ref, scope }));

  return (
    <motion.div className="eshade" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      <motion.div className="editor" initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 40, opacity: 0 }} transition={spring}>
        <header className="ehead">
          <button className="btn cancel" onClick={onClose}>Cancel</button>
          <h2>{readOnly ? "Event" : event ? "Edit event" : "New Event"}</h2>
          {readOnly ? (
            <span className="ronly">Read-only calendar</span>
          ) : (
            <button className="btn primary" disabled={busy} onClick={() => (recurring ? setAsk("save") : save())}>
              {busy ? "Saving…" : "Save"}
            </button>
          )}
        </header>

        <button className={f.title ? "etitle" : "etitle hint"} disabled={readOnly} onClick={() => setTyping(true)}>
          {f.title || "Title"}
        </button>

        <div className="erow">
          <span className="elabel">Who</span>
          <div className="who">
            {choices.map((m) => (
              <button
                key={m.id}
                className={m.id === memberId ? "chip on" : "chip"}
                style={{ "--c": m.color }}
                disabled={readOnly || !canMove}
                onClick={() => setMemberId(m.id)}
              >
                {m.name}
              </button>
            ))}
          </div>
        </div>

        <div className="erow">
          <span className="elabel">All day</span>
          <button
            className={f.allDay ? "switch on" : "switch"}
            disabled={readOnly || recurring}
            onClick={() => setF({ ...f, allDay: !f.allDay })}
            aria-label="All day"
          >
            <span />
          </button>
        </div>

        <div className="erow">
          <span className="elabel">Date</span>
          <div className="stepper">
            <button className="btn" disabled={readOnly} onClick={() => setF({ ...f, day: addDays(f.day, -1) })}>‹</button>
            <button className="evalue datebtn" disabled={readOnly} onClick={() => setPicking(!picking)}>
              {fmt(f.day, { weekday: "short", month: "short", day: "numeric", year: "numeric" })}
            </button>
            <button className="btn" disabled={readOnly} onClick={() => setF({ ...f, day: addDays(f.day, 1) })}>›</button>
          </div>
        </div>
        {picking && (
          <DatePicker
            day={f.day}
            onPick={(d) => {
              setF({ ...f, day: d });
              setPicking(false);
            }}
          />
        )}

        {!picking &&
          (f.allDay ? (
            <div className="erow">
              <span className="elabel">Days</span>
              <div className="stepper">
                <button className="btn" disabled={readOnly || f.days <= 1} onClick={() => setF({ ...f, days: f.days - 1 })}>−</button>
                <span className="evalue">{f.days === 1 ? "1 day" : `${f.days} days`}</span>
                <button className="btn" disabled={readOnly} onClick={() => setF({ ...f, days: f.days + 1 })}>+</button>
              </div>
            </div>
          ) : (
            <fieldset className="times" disabled={readOnly}>
              <TimeRow label="Starts" value={f.start} onMove={(by) => setF(moveStart(f, by))} onType={() => setPad("start")} />
              <TimeRow label="Ends" value={f.end} onMove={(by) => setF(moveEnd(f, by))} onType={() => setPad("end")} />
            </fieldset>
          ))}

        {error && <p className="eerror">{error}</p>}
        {event && !readOnly && (
          <button className="btn danger" disabled={busy} onClick={() => setAsk("delete")}>
            Delete event
          </button>
        )}

        <AnimatePresence>
          {ask && (
            <motion.div className="eask" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }}>
              <p>{ask === "delete" ? (recurring ? "Delete which dates?" : "Delete this event?") : "Save for which dates?"}</p>
              {recurring ? (
                <>
                  <button className="btn" disabled={busy} onClick={() => (ask === "delete" ? remove("one") : save("one"))}>This event only</button>
                  <button className={ask === "delete" ? "btn danger" : "btn primary"} disabled={busy} onClick={() => (ask === "delete" ? remove("all") : save("all"))}>
                    All events
                  </button>
                </>
              ) : (
                <button className="btn danger" disabled={busy} onClick={() => remove()}>Delete</button>
              )}
              <button className="btn quiet" onClick={() => setAsk(null)}>Cancel</button>
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>

      <TimePad
        open={pad !== null}
        label={pad === "end" ? "Ends" : "Starts"}
        pm={(pad === "end" ? f.end : f.start) % (24 * 60) >= 12 * 60}
        onDone={(m) =>
          setF((x) =>
            pad === "start"
              ? moveStart(x, m - x.start) // the end moves along, keeping the length
              : { ...x, end: m > x.start ? m : m + 24 * 60 }, // an end before the start is the next day
          )
        }
        onClose={() => setPad(null)}
      />
      <Keyboard
        open={typing}
        single
        max={200}
        initial={f.title}
        placeholder="Event title"
        onAdd={(title) => setF((x) => ({ ...x, title }))}
        onClose={() => setTyping(false)}
      />
    </motion.div>
  );
}
