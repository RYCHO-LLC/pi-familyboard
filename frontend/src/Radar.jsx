import { useEffect, useState } from "react";
import { label, useWeather } from "./Weather.jsx";

// Screen 2, top right: rain radar over home. "Now" is NOAA's observed radar, then NOAA's HRRR forecast
// every 15 minutes for 4 hours, played as a loop. Tiles come through the board's backend (/api/radar).
// All frames sit stacked and only the showing one is opaque, so playing is opacity changes only.

const TILE = 256;
const W = 602; // the card, in px (a quarter of the screen)
const H = 362;
const FRAME_MS = 600;
const HOLD_MS = { now: 2500, last: 2000 }; // pause on "now" and on the last forecast before looping
const REFRESH_MS = 5 * 60 * 1000;

function useRadar(active) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!active && data) return; // load once at start; refresh only while Screen 2 is showing
    const load = () =>
      fetch("/api/radar")
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => d && setData(d))
        .catch(() => {});
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps
  return data;
}

// The tiles covering the card, each with its position on the card.
export function tilesAround(cx, cy) {
  const left = cx * TILE - W / 2;
  const top = cy * TILE - H / 2;
  const out = [];
  for (let x = Math.floor(left / TILE); x * TILE < left + W; x++)
    for (let y = Math.floor(top / TILE); y * TILE < top + H; y++) out.push({ x, y, left: x * TILE - left, top: y * TILE - top });
  return out;
}

const clock = (iso) => new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

export default function Radar({ active }) {
  const data = useRadar(active);
  const w = useWeather();
  const [i, setI] = useState(0);
  const frames = data?.frames ?? [];

  useEffect(() => {
    if (!active || frames.length < 2) return;
    const last = frames.length - 1;
    const wait = i === 0 ? HOLD_MS.now : i === last ? HOLD_MS.last : FRAME_MS;
    const id = setTimeout(() => setI(i >= last ? 0 : i + 1), wait);
    return () => clearTimeout(id);
  }, [active, i, frames.length]);
  useEffect(() => setI(0), [active, data]); // each visit (and each refresh) starts at "now"

  if (!data) return <div className="radar empty">Radar</div>;
  const tiles = tilesAround(data.x, data.y);
  const src = (layer, t) => `/api/radar/${layer}/${data.zoom}/${t.x}/${t.y}.png`;
  const shown = frames[Math.min(i, frames.length - 1)];
  const nowStamp = encodeURIComponent(frames[0]?.time ?? ""); // new "now" image each refresh

  return (
    <div className="radar">
      {tiles.map((t) => (
        <img key={`b${t.x}-${t.y}`} className="rtile rbase" src={src("base", t)} style={{ left: t.left, top: t.top }} alt="" draggable={false} />
      ))}
      {frames.map((f, n) => (
        <div key={f.id} className="rframe" style={{ opacity: n === i ? 1 : 0 }}>
          {tiles.map((t) => (
            <img
              key={`${t.x}-${t.y}`}
              className="rtile"
              src={src(f.id, t) + (f.id === "now" ? `?t=${nowStamp}` : "")}
              style={{ left: t.left, top: t.top }}
              alt=""
              draggable={false}
            />
          ))}
        </div>
      ))}
      <span className="rhome" />
      <span className="rwhen">
        {shown?.forecast ? <><b>{clock(shown.time)}</b> Forecast</> : <b>Now</b>}
      </span>
      <span className="rbar">
        {frames.map((f, n) => <i key={f.id} className={n === i ? "on" : n === 0 ? "now" : ""} />)}
      </span>
      {w && (
        <span className="rnow">
          <b>{Math.round((w.temp_c * 9) / 5 + 32)}°</b> {label(w.code)}
        </span>
      )}
      <span className="rcredit">Radar: NOAA via IEM · Map © OpenStreetMap contributors</span>
    </div>
  );
}
