"""Drive times and a traffic map from home for Screen 2 (steps 6.5, 6.5b).

Trips come from TRAFFIC_TRIPS in .env ("Work=<address>;School=<address>", up to 3); home is LATITUDE/LONGITUDE.

- Drive times: Google Routes, live traffic ("Pro" tier, ~5,000 free a month). Asked only while Screen 2 shows,
  cached 5 minutes, at most MAX_PER_DAY a day.
- Route lines colored by traffic speed: the same Google request plus TRAFFIC_ON_POLYLINE, which is the
  "Enterprise" tier (1,000 free a month), so that one runs at most every 30 minutes and LINES_PER_DAY a day;
  in between, the last lines stay on the map and only the times refresh.
- Accidents and closures: TomTom's Traffic Incidents API (2,500 free a month, TOMTOM_API_KEY), one request for
  a box around the routes every 10 minutes, at most INCIDENTS_PER_DAY a day. Only incidents on our routes,
  in our direction of travel, are shown.

The map is worked out here: a zoom that fits home and the routes in the card, and every line, pin and icon as
pixels on the card. The screen just draws them over the base map tiles from /api/radar/base/...
"""
import json
import logging
import math
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime

from app import radar

URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
FIELDS = "routes.duration,routes.staticDuration,routes.description"
LINE_FIELDS = FIELDS + ",routes.polyline.encodedPolyline,routes.travelAdvisory.speedReadingIntervals"
INCIDENTS_URL = "https://api.tomtom.com/traffic/services/5/incidentDetails"
INCIDENT_FIELDS = ("{incidents{type,geometry{type,coordinates},properties{iconCategory,magnitudeOfDelay,"
                   "events{description},from,to,delay,roadNumbers}}}")
CACHE_SECONDS = 5 * 60
LINES_SECONDS = 30 * 60
INCIDENTS_SECONDS = 10 * 60
MAX_TRIPS = 3
MAX_PER_DAY = 150  # Pro requests a day; normal use is 10-30
LINES_PER_DAY = 30  # Enterprise requests a day: ~900 a month, under the 1,000 free
INCIDENTS_PER_DAY = 70  # TomTom requests a day: ~2,100 a month, under the 2,500 free

# TomTom iconCategory -> what we show. Jams (6) are left out: the colored lines already show them.
KINDS = {1: ("accident", "Accident"), 7: ("lane", "Lane closed"), 8: ("closed", "Road closed"),
         9: ("works", "Roadwork"), 14: ("breakdown", "Broken-down vehicle")}
NEAR_M = 150  # an incident this close to a route is on it
W, H = 602, 362  # the card, px
PAD = {"left": 196, "top": 30, "right": 30, "bottom": 64}  # room for the trip pills (left) and the note (bottom)
ZOOMS = range(radar.MAP_ZOOMS[1], radar.MAP_ZOOMS[0] - 1, -1)  # closest first

_cache = {"at": 0.0, "data": None}
# ponytail: budgets are counted in memory, so a backend restart resets them; restarts are rare, and Google's
# console cap backs it up.
_today = {"date": None, "count": 0, "lines": 0, "incidents": 0}
_lines = {"at": 0.0, "by": {}}  # trip name -> [(speed, [(lat, lon), ...]), ...]
_incidents = {"at": 0.0, "raw": None}
log = logging.getLogger("uvicorn.error")


def trips() -> list[tuple[str, str]]:
    """[(name, address)] from TRAFFIC_TRIPS; entries without a name or an address are skipped."""
    out = []
    for part in os.environ.get("TRAFFIC_TRIPS", "").split(";"):
        name, _, address = part.partition("=")
        if name.strip() and address.strip():
            out.append((name.strip(), address.strip()))
    return out[:MAX_TRIPS]


def configured() -> bool:
    return bool(os.environ.get("GOOGLE_MAPS_API_KEY") and os.environ.get("LATITUDE") and os.environ.get("LONGITUDE") and trips())


def fetch(address: str, lines: bool = False) -> dict:
    """Google's answer for home -> address, driving now with traffic; with lines, the route and its speeds too.
    Raises OSError / ValueError on failure."""
    body = {
        "origin": {"location": {"latLng": {"latitude": float(os.environ["LATITUDE"]), "longitude": float(os.environ["LONGITUDE"])}}},
        "destination": {"address": address},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
    }
    if lines:
        body["extraComputations"] = ["TRAFFIC_ON_POLYLINE"]
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json",
        "X-Goog-Api-Key": os.environ["GOOGLE_MAPS_API_KEY"],  # in a header, never in a URL or a log
        "X-Goog-FieldMask": LINE_FIELDS if lines else FIELDS,
    })
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def _seconds(value: str) -> int:
    return int(float(value.rstrip("s")))  # "1234s"


def level(minutes: int, usual: int) -> str:
    """green: about normal; amber: noticeably slower; red: much slower."""
    late = minutes - usual
    if late <= 3 or minutes <= usual * 1.15:
        return "green"
    if minutes <= usual * 1.4:
        return "amber"
    return "red"


def shape(name: str, raw: dict) -> dict:
    route = raw["routes"][0]
    minutes = round(_seconds(route["duration"]) / 60)
    usual = round(_seconds(route.get("staticDuration", route["duration"])) / 60)
    return {"name": name, "minutes": minutes, "usual": usual, "via": route.get("description") or "",
            "level": level(minutes, usual)}


def decode(encoded: str) -> list[tuple[float, float]]:
    """Google's encoded polyline -> [(lat, lon)]."""
    out, i, lat, lon = [], 0, 0, 0
    while i < len(encoded):
        for which in (0, 1):
            shift = result = 0
            while True:
                b = ord(encoded[i]) - 63
                i += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(result >> 1) if result & 1 else result >> 1
            if which == 0:
                lat += d
            else:
                lon += d
        out.append((lat / 1e5, lon / 1e5))
    return out


def segments(route: dict) -> list[tuple[str, list[tuple[float, float]]]]:
    """The route cut into runs of one speed: [("NORMAL" | "SLOW" | "TRAFFIC_JAM", [(lat, lon), ...])]."""
    pts = decode(route["polyline"]["encodedPolyline"])
    out = []
    for iv in route.get("travelAdvisory", {}).get("speedReadingIntervals", []):
        a, b = iv.get("startPolylinePointIndex", 0), iv.get("endPolylinePointIndex", len(pts) - 1)
        if b > a:
            out.append((iv.get("speed", "NORMAL"), pts[a:b + 1]))  # share the end point, so runs join up
    return out or [("NORMAL", pts)]


# --- The map: a zoom and center that fit everything, and positions in card pixels ---

def fit(points: list[tuple[float, float]]) -> dict:
    """{"zoom", "x", "y"}: the closest zoom that fits all points inside the padded card, and the tile-coordinate
    center that puts them in the middle of that padded area."""
    room_w, room_h = W - PAD["left"] - PAD["right"], H - PAD["top"] - PAD["bottom"]
    for z in ZOOMS:
        xs, ys = zip(*(radar.to_tile(lat, lon, z) for lat, lon in points))
        if (max(xs) - min(xs)) * 256 <= room_w and (max(ys) - min(ys)) * 256 <= room_h:
            break
    cx = (max(xs) + min(xs)) / 2 - (PAD["left"] - PAD["right"]) / 2 / 256
    cy = (max(ys) + min(ys)) / 2 - (PAD["top"] - PAD["bottom"]) / 2 / 256
    return {"zoom": z, "x": round(cx, 5), "y": round(cy, 5)}


def to_px(m: dict, lat: float, lon: float) -> tuple[float, float]:
    tx, ty = radar.to_tile(lat, lon, m["zoom"])
    return round((tx - m["x"]) * 256 + W / 2, 1), round((ty - m["y"]) * 256 + H / 2, 1)


def svg_path(m: dict, pts: list[tuple[float, float]]) -> str:
    """'M x y L x y ...' in card pixels, skipping points less than 2 px from the last one kept."""
    out, last = [], None
    for i, (lat, lon) in enumerate(pts):
        x, y = to_px(m, lat, lon)
        if last and i < len(pts) - 1 and abs(x - last[0]) + abs(y - last[1]) < 2:
            continue
        out.append(f"{'L' if out else 'M'}{x} {y}")
        last = (x, y)
    return "".join(out)


# --- Incidents: TomTom, matched to our routes ---

def _xy(lat: float, lon: float, lat0: float) -> tuple[float, float]:
    """Meters on a flat local map around lat0: plenty accurate across one metro area."""
    return lon * 111_320 * math.cos(math.radians(lat0)), lat * 110_540


def _near(p, a, b) -> float:
    """Distance from p to the segment a-b, in meters (all in _xy)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _bearing(a, b) -> float:
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1]))


def on_route(coords: list[tuple[float, float]], route: list[tuple[float, float]], lat0: float):
    """The incident point (lat, lon) that's on this route, or None. coords are the incident's (lat, lon) in its
    direction of travel; a line going the other way (the far side of a divided highway) doesn't count."""
    r = [_xy(*p, lat0) for p in route]
    c = [_xy(*p, lat0) for p in coords]
    if len(r) < 2:
        return None
    for k in sorted({0, len(c) // 2, len(c) - 1}):
        dist, j = min((_near(c[k], r[j], r[j + 1]), j) for j in range(len(r) - 1))
        if dist > NEAR_M:
            continue
        if len(c) > 1:
            turn = abs(_bearing(c[0], c[-1]) - _bearing(r[j], r[j + 1])) % 360
            if min(turn, 360 - turn) > 90:
                return None
        return coords[k]
    return None


def bbox(points: list[tuple[float, float]], margin: float = 0.01) -> tuple[float, float, float, float]:
    lats, lons = zip(*points)
    return min(lons) - margin, min(lats) - margin, max(lons) + margin, max(lats) + margin


def fetch_incidents(box: tuple[float, float, float, float]) -> list[dict]:
    """TomTom's current incidents inside box (minLon, minLat, maxLon, maxLat). Raises OSError / ValueError."""
    query = urllib.parse.urlencode({
        "key": os.environ["TOMTOM_API_KEY"],  # TomTom only takes it in the URL, so the URL is never logged
        "bbox": ",".join(f"{v:.5f}" for v in box),
        "fields": INCIDENT_FIELDS,
        "language": "en-US",
        "timeValidityFilter": "present",
        "categoryFilter": ",".join(str(k) for k in KINDS),
    })
    with urllib.request.urlopen(f"{INCIDENTS_URL}?{query}", timeout=10) as resp:
        return json.load(resp).get("incidents", [])


def describe(props: dict) -> str:
    """"Accident on I-90 near Exit 7"."""
    label = KINDS[props["iconCategory"]][1]
    road = (props.get("roadNumbers") or [""])[0]
    near = props.get("from") or ""
    return label + (f" on {road}" if road else "") + (f" near {near}" if near else "")


def match(raw: list[dict], routes: dict, lat0: float) -> list[dict]:
    """TomTom incidents -> the ones on our routes: [{"kind", "text", "delay" (min), "trips", "at": (lat, lon)}],
    accidents first, then closures, then the rest; longest delay first within each."""
    out = []
    flat = {name: [p for _, seg in segs for p in seg] for name, segs in routes.items()}
    for inc in raw:
        props = inc.get("properties", {})
        if props.get("iconCategory") not in KINDS:
            continue
        geo = inc.get("geometry", {})
        coords = geo.get("coordinates") or []
        coords = [coords] if geo.get("type") == "Point" else coords
        coords = [(lat, lon) for lon, lat in coords]
        if not coords:
            continue
        hits = {name: on_route(coords, pts, lat0) for name, pts in flat.items()}
        hits = {name: at for name, at in hits.items() if at}
        if hits:
            out.append({"kind": KINDS[props["iconCategory"]][0], "text": describe(props),
                        "delay": round((props.get("delay") or 0) / 60), "trips": list(hits), "at": next(iter(hits.values()))})
    order = ["accident", "closed", "lane", "breakdown", "works"]
    return sorted(out, key=lambda i: (order.index(i["kind"]), -i["delay"]))


# --- Putting it together ---

def _budget(kind: str, n: int, cap: int) -> bool:
    """Spend n of today's `kind` requests if that stays within cap."""
    day = datetime.now().date()
    if _today["date"] != day:
        _today.update(date=day, count=0, lines=0, incidents=0)
    if _today[kind] + n > cap:
        return False
    _today[kind] += n
    return True


def _refresh_incidents(points: list[tuple[float, float]]) -> None:
    if not os.environ.get("TOMTOM_API_KEY") or time.time() - _incidents["at"] < INCIDENTS_SECONDS:
        return
    box = bbox(points)
    km2 = (box[2] - box[0]) * 111.32 * math.cos(math.radians(box[1])) * (box[3] - box[1]) * 110.54
    if km2 > 9_500 or not _budget("incidents", 1, INCIDENTS_PER_DAY):  # TomTom's box limit is 10,000 km²
        return
    _incidents["at"] = time.time()
    try:
        _incidents["raw"] = fetch_incidents(box)
    except (OSError, ValueError) as e:
        log.warning("traffic incidents: %s", type(e).__name__)  # not str(e): keep the key-bearing URL out of logs


def _map(out: list[dict]) -> tuple[dict | None, list[dict] | None]:
    """The map and the incidents on it, for trips that have lines; (None, None) before any lines exist."""
    routes = {t["name"]: _lines["by"][t["name"]] for t in out if t["name"] in _lines["by"]}
    if not routes:
        return None, None
    home = radar.home()
    points = [home] + [p for segs in routes.values() for _, seg in segs for p in seg]
    m = fit(points)
    m["home"] = to_px(m, *home)
    for t in out:
        segs = routes.get(t["name"])
        if segs:
            t["lines"] = [{"speed": s, "d": svg_path(m, pts)} for s, pts in segs]
            t["end"] = to_px(m, *segs[-1][1][-1])
    _refresh_incidents(points)
    if _incidents["raw"] is None:
        return m, None
    found = match(_incidents["raw"], routes, home[0])
    for i in found:
        i["x"], i["y"] = to_px(m, *i.pop("at"))
    return m, found


def get_traffic() -> dict | None:
    """{"updated", "trips": [...], "map", "incidents"}, or None if not set up. A trip that fails keeps its last
    answer. "map" is None until route lines exist; "incidents" is None without a TomTom key."""
    if not configured():
        return None
    if _cache["data"] and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["data"]
    n = len(trips())
    lines = time.time() - _lines["at"] >= LINES_SECONDS and _budget("lines", n, LINES_PER_DAY)
    if not lines and not _budget("count", n, MAX_PER_DAY):  # over the day's budget: keep showing the last answer
        return _cache["data"] or {"updated": datetime.now().isoformat(timespec="minutes"),
                                  "trips": [{"name": name, "error": True} for name, _ in trips()], "map": None, "incidents": None}
    if lines:
        _lines["at"] = time.time()
    before = {t["name"]: t for t in (_cache["data"] or {}).get("trips", [])}
    out = []
    for name, address in trips():
        try:
            raw = fetch(address, lines)
            out.append(shape(name, raw))
            if lines:
                _lines["by"][name] = segments(raw["routes"][0])
        except (OSError, ValueError, KeyError, IndexError) as e:  # network, bad key, quota, no route found
            log.warning("traffic %s: %s", name, e)  # the name only: addresses stay out of the logs
            old = {k: v for k, v in before.get(name, {}).items() if k not in ("lines", "end")}
            out.append({**old, "stale": True} if old else {"name": name, "error": True})
    m, incidents = _map(out)
    _cache.update(at=time.time(), data={"updated": datetime.now().isoformat(timespec="minutes"), "trips": out,
                                        "map": m, "incidents": incidents})
    return _cache["data"]
