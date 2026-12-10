import { useEffect, useRef, useState } from "react";
import { useWeather } from "./Weather.jsx";

// Screen 2, top left (step 6.9): the Nest thermostat, through the backend and Google's Device Access API.
// The dial follows the Nest app: a ring of ticks, the set point as a bright long tick, the room temperature
// as a small number, and the ticks between them lit while it's heating (orange) or cooling (blue).
// ⌄ ⌃ move the set point on screen at once and send it to the Nest when the taps stop (Google allows only a
// few changes a minute). Reads refresh every 30 seconds while Screen 2 is showing, so a change made by Signal shows soon.

const LOW = 50, HIGH = 90; // the dial's range, °F
const SWEEP = 270; // degrees of ring used; the gap at the bottom holds the buttons
const TICKS = 110;
const SIZE = 300, C = SIZE / 2, R_OUT = 140, R_IN = 122;
const REFRESH_MS = 30 * 1000; // the backend caches 30 s, so this never adds Google reads
const SETTLE_MS = 1500; // send the set point this long after the last tap
const LABEL = { heat: "Heat", cool: "Cool", heatcool: "Heat · Cool", off: "Off" };

const angle = (t) => -SWEEP / 2 + ((t - LOW) / (HIGH - LOW)) * SWEEP; // 0° = straight up
const point = (deg, r) => [C + r * Math.sin((deg * Math.PI) / 180), C - r * Math.cos((deg * Math.PI) / 180)];

// A curved button filling part of the ring's bottom gap, angles a1..a2 (clockwise from straight up).
function Arc({ a1, a2, label, chevron, onPress }) {
  const r1 = 96, r2 = R_OUT + 8;
  const [ox1, oy1] = point(a1, r2), [ox2, oy2] = point(a2, r2), [ix2, iy2] = point(a2, r1), [ix1, iy1] = point(a1, r1);
  const [cx, cy] = point((a1 + a2) / 2, (r1 + r2) / 2);
  return (
    <g className="tharc" role="button" aria-label={label} onClick={onPress}>
      <path d={`M${ox1} ${oy1}A${r2} ${r2} 0 0 1 ${ox2} ${oy2}L${ix2} ${iy2}A${r1} ${r1} 0 0 0 ${ix1} ${iy1}Z`} />
      <path className="thchev" d={chevron} transform={`translate(${cx - 12} ${cy - 7})`} />
    </g>
  );
}

function Dial({ set, inside, heating, onNudge }) {
  const lo = angle(Math.min(set, inside)), hi = angle(Math.max(set, inside));
  return (
    <svg className="thdial" width={SIZE} height={SIZE} viewBox={`0 0 ${SIZE} ${SIZE}`} aria-hidden="true">
      <circle cx={C} cy={C} r={R_OUT + 8} className="thface" />
      {Array.from({ length: TICKS + 1 }, (_, i) => {
        const a = -SWEEP / 2 + (i / TICKS) * SWEEP;
        const lit = heating && a >= lo && a <= hi;
        const [x1, y1] = point(a, R_IN), [x2, y2] = point(a, R_OUT);
        return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className={lit ? "thtick lit" : "thtick"} />;
      })}
      {(() => {
        const [x1, y1] = point(angle(set), R_IN - 14), [x2, y2] = point(angle(set), R_OUT + 2);
        return <line x1={x1} y1={y1} x2={x2} y2={y2} className="thset" />;
      })()}
      {(() => {
        const [x, y] = point(angle(inside), R_IN - 12);
        return (
          <text x={x} y={y} className="thnow" textAnchor="middle" dominantBaseline="central">
            {inside}
          </text>
        );
      })()}
      <Arc a1={182} a2={224} label="Cooler" chevron="M2 2l10 10L22 2" onPress={() => onNudge(-1)} />
      <Arc a1={136} a2={178} label="Warmer" chevron="M2 12L12 2l10 10" onPress={() => onNudge(1)} />
    </svg>
  );
}

function put(change) {
  return fetch("/api/thermostat", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change) }).then(
    async (r) => (r.ok ? r.json() : Promise.reject(new Error((await r.json().catch(() => ({}))).detail ?? "Couldn't change it"))),
  );
}

export default function Thermostat({ active }) {
  const [data, setData] = useState(undefined); // undefined = loading, null = not set up / unreachable
  const [pending, setPending] = useState(null); // a set point tapped in but not sent yet
  const [chosen, setChosen] = useState(null); // a mode just tapped, shown at once while the Nest catches up
  const [note, setNote] = useState("");
  const timer = useRef(null);
  const w = useWeather();

  useEffect(() => {
    if (!active) return;
    const load = () =>
      fetch("/api/thermostat")
        .then((r) => (r.ok ? r.json() : null))
        .then(setData)
        .catch(() => setData((d) => d ?? null));
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [active]);

  useEffect(() => {
    if (!note) return;
    const id = setTimeout(() => setNote(""), 8000);
    return () => clearTimeout(id);
  }, [note]);

  const done = (p) => p.then(setData, (e) => setNote(e.message));
  const mode = chosen ?? data?.mode;
  const target = data && mode === data.mode ? (mode === "cool" ? data.cool : data.heat) : null;
  const set = pending ?? target;
  const nudge = (by) => {
    if (set == null) return setNote(data?.eco ? "Eco is on: turn it off on the Nest" : "Pick Heat or Cool first");
    const next = Math.min(HIGH, Math.max(LOW, set + by));
    setPending(next);
    setNote("");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => done(put({ target: next })).finally(() => setPending(null)), SETTLE_MS);
  };
  const pick = (m) => {
    clearTimeout(timer.current); // a set point still waiting would land in the old mode
    setPending(null);
    setNote("");
    setChosen(m);
    done(put({ mode: m })).finally(() => setChosen(null));
  };

  const heating = mode !== "off" && data?.hvac === "heating";
  const cooling = mode !== "off" && data?.hvac === "cooling";
  const label = !data || mode === "off" ? "Thermostat" : data.eco ? "Eco" : heating ? "Heating to" : cooling ? "Cooling to" : `${LABEL[mode]} set to`;
  const big = !data ? "--" : mode === "off" ? "Off" : data.eco ? "Eco" : set ?? "--";
  const outside = w && Math.round((w.temp_c * 9) / 5 + 32);
  return (
    <div className={`card thermo${heating ? " heating" : cooling ? " cooling" : ""}`}>
      <div className="thring">
        <Dial set={typeof set === "number" ? set : LOW} inside={data?.inside ?? LOW} heating={heating || cooling} onNudge={nudge} />
        <div className="thcenter">
          <span>{label}</span>
          <b>{big}</b>
        </div>
      </div>
      <div className="thside">
        <header>
          <h2>Thermostat</h2>
          {data === null && <em>Not connected</em>}
          {data && !data.online && <em>Nest offline</em>}
        </header>
        <dl>
          <div><dt>Inside</dt><dd>{data?.inside ?? "--"}°</dd></div>
          <div><dt>Humidity</dt><dd>{data?.humidity != null ? `${Math.round(data.humidity)}%` : "--"}</dd></div>
          <div><dt>Outside</dt><dd>{outside ?? "--"}°</dd></div>
        </dl>
        {note && <p className="thnote">{note}</p>}
        <div className="thmodes">
          {["heat", "cool", "off"].map((m) => (
            <button key={m} className={mode === m ? `on ${m}` : ""} disabled={!data} onClick={() => pick(m)}>{LABEL[m]}</button>
          ))}
        </div>
      </div>
    </div>
  );
}
