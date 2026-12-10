import { useEffect, useState } from "react";
import Pager from "./Pager.jsx";
import useHold from "./useHold.js";
import { weekRows } from "./week.js";

// Static Meteocons (MIT, see icons/LICENSE-meteocons). Animated versions are step 3.4.
const ICONS = import.meta.glob("./icons/*.svg", { eager: true, query: "?url", import: "default" });
const src = (name) => ICONS[`./icons/${name}.svg`];

// WMO weather code + day/night -> icon name.
function icon(code, isDay) {
  const dn = isDay ? "day" : "night";
  if (code === 0) return `clear-${dn}`;
  if (code <= 2) return `partly-cloudy-${dn}`;
  if (code === 3) return `overcast-${dn}`;
  if (code <= 48) return `fog-${dn}`;
  if (code <= 57) return "drizzle";
  if (code <= 67) return "rain";
  if (code <= 77) return "snow";
  if (code <= 82) return `partly-cloudy-${dn}-rain`;
  if (code <= 86) return `partly-cloudy-${dn}-snow`;
  return `thunderstorms-${dn}-rain`;
}

const SHOW_PRECIP_AT = 20; // % chance; below this the icon alone says enough

// WMO weather codes (Open-Meteo) -> short label.
export function label(code) {
  if (code === 0) return "Clear";
  if (code === 1) return "Mostly clear";
  if (code === 2) return "Partly cloudy";
  if (code === 3) return "Cloudy";
  if (code <= 48) return "Fog";
  if (code <= 57) return "Drizzle";
  if (code <= 67) return "Rain";
  if (code <= 77) return "Snow";
  if (code <= 82) return "Showers";
  if (code <= 86) return "Snow showers";
  return "Thunderstorm";
}

const REFRESH_MS = 5 * 60 * 1000; // backend caches 15 min, so this is cheap

export function useWeather() {
  const [data, setData] = useState(null);
  useEffect(() => {
    const load = () =>
      fetch("/api/weather")
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => d && setData(d))
        .catch(() => {}); // keep the last forecast on screen
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, []);
  return data;
}

function clockLabel(iso) {
  return `${Number(iso.slice(11, 13)) % 12 || 12}:${iso.slice(14, 16)}`; // sunrise/sunset: AM/PM is obvious
}

function hourLabel(iso) {
  const h = Number(iso.slice(11, 13));
  return (
    <>
      {h % 12 || 12}
      <small>{h < 12 ? "AM" : "PM"}</small>
    </>
  );
}

function HourlyPage({ w, t, unit }) {
  return (
    <div className="hourly">
      <div className="now">
        <span className="temp">
          {t(w.temp_c)}°<span className="unit">{unit}</span>
        </span>
        <span className="cond">
          {label(w.code)}
          <br />
          H {t(w.high_c)}° · L {t(w.low_c)}°
        </span>
        <span className="sun">
          <span><img src={src("sunrise")} alt="Sunrise" />{clockLabel(w.sunrise)}</span>
          <span><img src={src("sunset")} alt="Sunset" />{clockLabel(w.sunset)}</span>
        </span>
      </div>
      <div className="hours">
        {[{ time: "Now", temp_c: w.temp_c, code: w.code, is_day: w.is_day }, ...w.hours.slice(0, 5)].map((h) => (
          <div key={h.time} className="hour">
            <span className="h">{h.time === "Now" ? "Now" : hourLabel(h.time)}</span>
            <img src={src(icon(h.code, h.is_day))} alt={label(h.code)} />
            <span className="precip">{h.precip >= SHOW_PRECIP_AT ? `${h.precip}%` : ""}</span>
            <span className="ht">{t(h.temp_c)}°</span>
          </div>
        ))}
      </div>
    </div>
  );
}

const pct = (x) => `${x * 100}%`;

function WeekPage({ w, t }) {
  const rows = weekRows(w.days ?? [], w.temp_c);
  if (rows.length === 0) return <div className="week empty">Forecast unavailable</div>;
  return (
    <div className="week">
      {rows.map((d) => (
        <div key={d.date} className="day">
          <span className="dname">{d.label}</span>
          <img src={src(icon(d.code, true))} alt={label(d.code)} />
          <span className="precip">{d.precip >= SHOW_PRECIP_AT ? `${d.precip}%` : ""}</span>
          <span className="lo">{t(d.low_c)}°</span>
          <span className="bar">
            {/* The gradient spans the whole week's scale; each segment shows its slice of it. */}
            <span
              className="range"
              style={{
                left: pct(d.left),
                width: pct(d.width),
                backgroundSize: `${100 / Math.max(d.width, 0.01)}% 100%`,
                backgroundPosition: d.width < 1 ? pct(d.left / (1 - d.width)) : "0",
              }}
            />
            {d.dot !== null && <span className="dot" style={{ left: pct(d.dot) }} />}
          </span>
          <span className="hi">{t(d.high_c)}°</span>
        </div>
      ))}
    </div>
  );
}

export default function Weather() {
  const w = useWeather();
  // Hidden feature: hold the card to see Celsius; let go for Fahrenheit. Delayed so a swipe never flashes °C.
  const [celsius, hold, cancelHold] = useHold(200);
  const t = (c) => Math.round(celsius ? c : (c * 9) / 5 + 32);

  if (!w) return <div className="weather empty">Weather</div>;

  return (
    <div className="weather" {...hold}>
      <Pager
        labels={["Hourly", "This week"]}
        onPanStart={cancelHold}
        pages={[<HourlyPage key="hourly" w={w} t={t} unit={celsius ? "C" : "F"} />, <WeekPage key="week" w={w} t={t} />]}
      />
    </div>
  );
}
