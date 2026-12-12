import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import Calendar from "./Calendar.jsx";
import Pager from "./Pager.jsx";
import Screens, { HOME, Screen2, Screen3 } from "./Screens.jsx";
import Shopping from "./Shopping.jsx";
import Today from "./Today.jsx";
import Weather from "./Weather.jsx";
import useHold from "./useHold.js";

const spring = { type: "spring", stiffness: 260, damping: 30 };

function useNow() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}

const WORLD = [
  { city: "Seoul", timeZone: "Asia/Seoul" },
  { city: "Pacific", timeZone: "America/Los_Angeles" },
];

// "9:05" + "PM", or "21:05" + "" in 24-hour mode.
function clockParts(now, h24, timeZone) {
  const text = now.toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    hourCycle: h24 ? "h23" : "h12",
    timeZone,
  });
  const [time, ampm = ""] = text.split(" ");
  return [time, ampm];
}

function Clock() {
  const now = useNow();
  // Hidden feature: hold the clock for 24-hour time; let go for 12-hour. Delayed so a swipe never flashes it.
  const [h24, hold, cancelHold] = useHold(200);
  const [time, ampm] = clockParts(now, h24);
  const date = now.toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
  const local = (
    <div className="localtime">
      <div className="time">
        {time}
        <span className="ampm">{ampm}</span>
      </div>
      <div className="date">{date}</div>
    </div>
  );
  const world = (
    <div className="world">
      {WORLD.map(({ city, timeZone }) => {
        const [t, ap] = clockParts(now, h24, timeZone);
        return (
          <div key={city} className="zone">
            <span className="where">
              <b>{city}</b>
              {now.toLocaleDateString("en-US", {
                weekday: "short",
                month: "short",
                day: "numeric",
                timeZone,
              })}
            </span>
            <span className="zt">
              {t}
              <span className="ampm">{ap}</span>
            </span>
          </div>
        );
      })}
    </div>
  );
  return (
    <div className="card clock" {...hold}>
      <div className="paged">
        <Pager
          labels={["Local time", "World time"]}
          onPanStart={cancelHold}
          pages={[local, world]}
        />
      </div>
    </div>
  );
}

// Always on (2026-12-11): no power saver, no night dimming. Each load sets the backlight to full, in case an
// older build left it dark or dimmed.
const backlightOn = () =>
  fetch("/api/screen", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: true }) }).catch(() => {});

const IDLE_MS = 2 * 60 * 1000; // the calendar, Screen 2 and Screen 3 return to the home screen after this long untouched

// Cards rise into place on load: transform + opacity only.
function Rise({ delay = 0, className, children }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: 24 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ ...spring, delay }}
    >
      {children}
    </motion.div>
  );
}

export default function App() {
  const [calendar, setCalendar] = useState(null); // {view, date} while the calendar is open
  useEffect(() => {
    backlightOn();
  }, []);
  const [screen, setScreen] = useState(HOME);
  const [touchedAt, setTouchedAt] = useState(0);
  useEffect(() => {
    if (!calendar && screen === HOME) return;
    const id = setTimeout(() => {
      setCalendar(null);
      setScreen(HOME);
    }, IDLE_MS);
    return () => clearTimeout(id);
  }, [calendar, screen, touchedAt]);

  return (
    <main
      className="board"
      onPointerDownCapture={() => (calendar || screen !== HOME) && setTouchedAt(Date.now())}
    >
      <Screens screen={screen} onScreen={setScreen} enabled={!calendar}>
        <Screen3 active={screen === 0} />
        <div className="cards">
          <Rise className="card today">
            <Today onOpen={(view, date) => setCalendar(view === "add" ? { view: "day", date, add: true } : { view, date })} />
          </Rise>
          <div className="side">
            <Rise delay={0.08}>
              <Clock />
            </Rise>
            <Rise delay={0.16} className="card grow">
              <Weather />
            </Rise>
            <Rise delay={0.24} className="card grow shopcard">
              <Shopping />
            </Rise>
          </div>
        </div>
        <Screen2 active={screen === 2} />
      </Screens>
      <AnimatePresence>
        {calendar && (
          <motion.div
            className="overlay"
            initial={{ opacity: 0, y: 40 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 40 }}
            transition={spring}
          >
            <Calendar
              initialView={calendar.view}
              initialDate={calendar.date}
              initialAdd={calendar.add}
              onHome={() => setCalendar(null)}
            />
          </motion.div>
        )}
      </AnimatePresence>
    </main>
  );
}
