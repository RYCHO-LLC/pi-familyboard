import { useEffect, useRef, useState } from "react";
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

// Power saver: after 15 min untouched the board fades to black. (The HDMI signal stays on: switching it
// off makes this monitor show "No signal".) The touch that wakes it lands on the black layer, not the board,
// and the board comes back on the home screen, fresh. ?sleep=60 in the URL shortens it, for testing.
const SLEEP_MS =
  (Number(new URLSearchParams(location.search).get("sleep")) || 15 * 60) * 1000;
const WAKE_MS = 300; // the layer keeps swallowing taps this long while it fades out
const FADE_S = 3; // fade to black, then the backlight goes off (over DDC, via the backend)

const backlight = (on, dim = false) =>
  fetch("/api/screen", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on, dim }) }).catch(() => {});

// Night mode: 11 PM to 6 AM, the backlight dims after DIM_MS untouched; a touch brings it back to full.
const DIM_MS = 60 * 1000;
const isNight = (h = new Date().getHours()) => h >= 23 || h < 6;

// Screensaver (step 5.4): in the daytime, if data/photos on the Pi has any, the power saver shows them
// instead of black, one every PHOTO_MS with a crossfade; at 11 PM it goes black and the backlight off as usual.
const PHOTO_MS = 7 * 1000;

function Slideshow({ photos, onNight }) {
  const [i, setI] = useState(0);
  const src = (n) => `/photos/${encodeURIComponent(photos[n % photos.length])}`;
  useEffect(() => {
    new Image().src = src(i + 1); // load the next one ahead, so it fades in whole
    const id = setTimeout(() => (isNight() ? onNight() : setI((i + 1) % photos.length)), PHOTO_MS);
    return () => clearTimeout(id);
  }, [i, photos]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <AnimatePresence initial={false}>
      <motion.img
        key={photos.length > 1 ? i : 0}
        className="photo"
        src={src(i)}
        alt=""
        draggable={false}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 1.2 }}
      />
    </AnimatePresence>
  );
}

function Sleep({ onWake }) {
  const [state, setState] = useState("awake"); // awake | asleep | waking
  const [touchedAt, setTouchedAt] = useState(Date.now());
  const dark = useRef(false); // backlight was turned off, so waking must turn it back on
  const dimmed = useRef(false); // backlight at the night level, so a touch must turn it back up
  const [photos, setPhotos] = useState([]); // the screensaver, while asleep in the daytime
  const goDark = () => {
    dark.current = true;
    dimmed.current = false;
    setPhotos([]);
    backlight(false);
  };
  useEffect(() => {
    if (state !== "asleep") return;
    let id;
    let cancelled = false;
    fetch("/api/photos")
      .then((r) => (r.ok ? r.json() : []))
      .catch(() => [])
      .then((list) => {
        if (cancelled) return;
        if (list.length && !isNight()) setPhotos([...list].sort(() => Math.random() - 0.5));
        else id = setTimeout(goDark, FADE_S * 1000);
      });
    return () => {
      cancelled = true;
      clearTimeout(id);
    };
  }, [state]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const touched = () => {
      setTouchedAt(Date.now());
      if (dimmed.current) backlight(true);
      dimmed.current = false;
    };
    window.addEventListener("pointerdown", touched, true);
    return () => window.removeEventListener("pointerdown", touched, true);
  }, []);
  useEffect(() => {
    if (state !== "awake") return;
    const check = () => {
      if (!dimmed.current && isNight() && Date.now() - touchedAt >= DIM_MS) {
        dimmed.current = true;
        backlight(true, true);
      }
    };
    const id = setInterval(check, 15 * 1000); // also catches 11 PM arriving while untouched
    return () => clearInterval(id);
  }, [state, touchedAt]);
  useEffect(() => {
    if (state !== "awake") return;
    const id = setTimeout(() => setState("asleep"), SLEEP_MS);
    return () => clearTimeout(id);
  }, [state, touchedAt]);
  useEffect(() => {
    if (state !== "waking") return;
    const id = setTimeout(() => setState("awake"), WAKE_MS);
    return () => clearTimeout(id);
  }, [state]);

  const swallow = (e) => {
    e.preventDefault();
    e.stopPropagation();
  };
  return (
    <AnimatePresence>
      {state !== "awake" && (
        <motion.div
          className="sleep"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: FADE_S } }}
          exit={{ opacity: 0, transition: { duration: 0.4 } }}
          onPointerDown={(e) => {
            swallow(e);
            if (state === "asleep") {
              if (dark.current) backlight(true);
              dark.current = false;
              setPhotos([]);
              setState("waking");
              onWake();
            }
          }}
          onClick={swallow}
        >
          {photos.length > 0 && <Slideshow photos={photos} onNight={goDark} />}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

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
  const [woke, setWoke] = useState(0); // bumped on each wake: remounts the cards, so pages, keyboard and data start fresh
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
        <div className="cards" key={woke}>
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
      <Sleep
        onWake={() => {
          setCalendar(null);
          setScreen(HOME);
          setWoke((n) => n + 1);
        }}
      />
    </main>
  );
}
