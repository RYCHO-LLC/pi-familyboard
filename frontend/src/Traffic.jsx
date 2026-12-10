import { useEffect, useState } from "react";
import { tilesAround } from "./Radar.jsx";

// Screen 2, top left (steps 6.5, 6.5b): drive times from home with live traffic, on a map of the routes.
// Each route is colored by Google's live speeds; accidents and closures on them come from TomTom. The backend
// works out the map (zoom, and every line and icon in card pixels); this just draws it over the base map.
// Asks only while Screen 2 is showing (live traffic has a monthly free limit); the backend caches 5 minutes.
// Before the first route lines arrive (or if they can't), it shows the plain list of drive times.

const REFRESH_MS = 5 * 60 * 1000;
const NOTE = { green: "Normal", amber: "Slower", red: "Heavy" };
const clock = (iso) => new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

const SPEED = { NORMAL: "#34c759", SLOW: "#ff9500", TRAFFIC_JAM: "#ff3b30" };
const ICON = { accident: "⚠️", closed: "⛔", lane: "🚧", works: "🚧", breakdown: "🚗" };

function late(t) {
  const d = t.minutes - t.usual;
  return d > 0 ? `+${d} min vs usual` : "As usual";
}

export default function Traffic({ active }) {
  const [data, setData] = useState(undefined); // undefined = not asked yet, null = not set up / unreachable
  useEffect(() => {
    if (!active) return;
    const load = () =>
      fetch("/api/traffic")
        .then((r) => (r.ok ? r.json() : null))
        .then(setData)
        .catch(() => setData((d) => d ?? null));
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [active]);

  if (data?.map) return <TrafficMap data={data} />;
  return (
    <div className="card traffic">
      <header>
        <h2>Traffic</h2>
        {data && <span>Updated {clock(data.updated)}</span>}
      </header>
      {data === null && <p className="tnote">Traffic isn't available right now</p>}
      {data?.trips.map((t) =>
        t.error ? (
          <div key={t.name} className="trip">
            <b className="tname">{t.name}</b>
            <span className="tnote">No route right now</span>
          </div>
        ) : (
          <div key={t.name} className={`trip ${t.level}${t.stale ? " stale" : ""}`}>
            <div className="tleft">
              <b className="tname">{t.name}</b>
              <span className="tvia">{t.via && `via ${t.via}`}</span>
            </div>
            <div className="tright">
              <b className="tmin">
                {t.minutes}
                <i>min</i>
              </b>
              <span className="tlate">
                <em />
                {t.level === "green" ? NOTE.green : `${NOTE[t.level]} · ${late(t)}`}
              </span>
            </div>
          </div>
        ),
      )}
    </div>
  );
}

function TrafficMap({ data }) {
  const { map, incidents } = data;
  const routes = data.trips.filter((t) => t.lines);
  const onTrip = (name) => (incidents ?? []).filter((i) => i.trips.includes(name));
  const top = incidents?.[0];
  return (
    <div className="card traffic tmap">
      <div className="radar">
        {tilesAround(map.x, map.y).map((t) => (
          <img key={`${t.x}-${t.y}`} className="rtile rbase" src={`/api/radar/base/${map.zoom}/${t.x}/${t.y}.png`} style={{ left: t.left, top: t.top }} alt="" draggable={false} />
        ))}
        <svg className="troutes" width="602" height="362" aria-hidden="true">
          {routes.map((t) => t.lines.map((l, i) => <path key={`c${t.name}${i}`} d={l.d} className="tcase" />))}
          {routes.map((t) => t.lines.map((l, i) => <path key={`l${t.name}${i}`} d={l.d} className="tline" stroke={SPEED[l.speed] ?? SPEED.NORMAL} />))}
          {routes.map((t) => (
            <g key={`p${t.name}`} transform={`translate(${t.end[0]} ${t.end[1]})`} className="tpin">
              <circle r="13" />
              <text textAnchor="middle" dominantBaseline="central">{[...t.name][0]}</text>
            </g>
          ))}
        </svg>
        <span className="rhome" style={{ left: map.home[0], top: map.home[1] }} />
        {(incidents ?? []).map((i, n) => (
          <span key={n} className={`tinc ${i.kind}`} style={{ left: i.x, top: i.y }}>{ICON[i.kind]}</span>
        ))}
      </div>

      <div className="tpills">
        <span className="tupdated">
          <b>Traffic</b> {clock(data.updated)}
        </span>
        {data.trips.map((t) => {
          const inc = onTrip(t.name);
          const crash = inc.filter((i) => i.kind === "accident").length;
          return t.error ? (
            <div key={t.name} className="tpill">
              <b className="tname">{t.name}</b>
              <span className="tvia">No route right now</span>
            </div>
          ) : (
            <div key={t.name} className={`tpill ${t.level}${t.stale ? " stale" : ""}`}>
              <div className="tpillrow">
                <b className="tname">{t.name}</b>
                <b className="tmin">
                  {t.minutes}
                  <i>min</i>
                </b>
              </div>
              <span className="tlate">
                <em />
                {t.level === "green" ? NOTE.green : `+${t.minutes - t.usual} min`}
                {crash > 0 && <span className="tcount">⚠️ {crash}</span>}
                {inc.length - crash > 0 && <span className="tcount">🚧 {inc.length - crash}</span>}
              </span>
            </div>
          );
        })}
      </div>

      <span className="tfoot">
        {top ? (
          <>
            {ICON[top.kind]} {top.text}
            {top.delay > 0 && ` · +${top.delay} min`}
            {incidents.length > 1 && <i> · {incidents.length - 1} more</i>}
          </>
        ) : incidents ? (
          "No Accidents or Closures on Your Routes"
        ) : null}
      </span>
      <span className="rcredit">Map © OpenStreetMap · Traffic: Google{incidents ? ", TomTom" : ""}</span>
    </div>
  );
}
