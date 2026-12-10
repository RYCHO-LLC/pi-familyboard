import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import Pager from "./Pager.jsx";
import { addDays, isoDate } from "./layout.js";

const REFRESH_MS = 60 * 1000; // the backend syncs every 1 min; this also moves "finished" along
const MAX_SHOWN = 4; // per person; the rest become "+N more"

// Today's and tomorrow's events per member, refreshed every minute (and across midnight).
function useAgenda() {
  const [days, setDays] = useState([null, null]);
  const [now, setNow] = useState(() => new Date());
  const [synced, setSynced] = useState(null);
  useEffect(() => {
    const load = () => {
      const t = new Date();
      setNow(t);
      const dates = [isoDate(t), addDays(isoDate(t), 1)];
      Promise.all(dates.map((d) => fetch(`/api/today?day=${d}`).then((r) => (r.ok ? r.json() : null))))
        .then(([a, b]) => a && b && setDays([{ date: dates[0], members: a }, { date: dates[1], members: b }]))
        .catch(() => {}); // keep showing the last lists
      fetch("/api/synced")
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => d?.at && setSynced(new Date(d.at)))
        .catch(() => {});
    };
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, []);
  return [days, now, synced];
}

function when(e) {
  if (e.all_day) return "All day";
  return new Date(e.start).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

function DayAgenda({ heading, members, now, quick }) {
  return (
    <div className="dayagenda">
      <div className="agendahead">
        <h2>{heading}</h2>
        {quick}
      </div>
      {(members ?? []).map((m) => {
        const shown = m.events.slice(0, MAX_SHOWN);
        const more = m.events.length - shown.length;
        return (
          <div key={m.name} className="member" style={{ "--color": m.color }}>
            <span className="stripe" />
            <span className="name">{m.name}</span>
            <div className="events">
              <AnimatePresence initial={false}>
                {shown.map((e) => (
                  <motion.div
                    key={e.title + e.start}
                    className="event"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: !e.all_day && new Date(e.end) < now ? 0.4 : 1, y: 0 }} // finished: faded
                    exit={{ opacity: 0 }}
                  >
                    <span className="when">{when(e)}</span>
                    <span className="title">{e.title}</span>
                  </motion.div>
                ))}
              </AnimatePresence>
              {m.events.length === 0 && <span className="empty">{heading === "Today" ? "Nothing today" : "Nothing tomorrow"}</span>}
              {more > 0 && <span className="more">+{more} more</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// The home screen's agenda card. Tap it to open the calendar on the day shown; Week / Month jump
// straight to those views; swipe right-to-left for tomorrow.
export default function Today({ onOpen }) {
  const [[today, tomorrow], now, synced] = useAgenda();
  const [page, setPage] = useState(0);
  const swiped = useRef(false); // a swipe ends in a click; that click must not open the calendar
  const shown = [today, tomorrow][page];
  // Week / Month ride along in each page's header, so nothing slides underneath them.
  const quick = (
    <div className="quick">
      {["week", "month"].map((v) => (
        <button
          key={v}
          className="btn"
          onClick={(e) => {
            e.stopPropagation();
            onOpen(v, isoDate(new Date()));
          }}
        >
          {v[0].toUpperCase() + v.slice(1)}
        </button>
      ))}
      <button
        className="btn add"
        aria-label="New event"
        onClick={(e) => {
          e.stopPropagation();
          onOpen("add", shown?.date ?? isoDate(new Date())); // on the day being shown: today or tomorrow
        }}
      >
        <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
          <path d="M10 3v14M3 10h14" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        </svg>
      </button>
    </div>
  );

  return (
    <div
      className="agendacard"
      onPointerDown={() => (swiped.current = false)}
      onClick={() => !swiped.current && onOpen("day", shown?.date ?? isoDate(new Date()))}
    >
      <Pager
        labels={["Today", "Tomorrow"]}
        onPanStart={() => (swiped.current = true)}
        onChange={setPage}
        pages={[
          <DayAgenda key="today" heading="Today" members={today?.members} now={now} quick={quick} />,
          <DayAgenda key="tomorrow" heading="Tomorrow" members={tomorrow?.members} now={now} quick={quick} />,
        ]}
      />
      {synced && (
        <span className="synced">
          Updated {synced.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })} on{" "}
          {synced.toLocaleDateString("en-US", { month: "2-digit", day: "2-digit" }).replace("/", ".")}
        </span>
      )}
    </div>
  );
}
