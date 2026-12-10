"""Rain radar for Screen 2: what's falling now, then the next 4 hours.

- Now: NOAA NEXRAD composite (observed), as map tiles from the Iowa Environmental Mesonet (IEM), free, no key.
- Next 4 hours: NOAA's HRRR model's forecast radar (simulated reflectivity), same tile service, 15-minute steps.
- Base map: OpenStreetMap's standard tiles, free, no key. Their tile policy asks for caching and attribution:
  tiles are kept on disk for good, and the card credits OpenStreetMap. (CARTO's light map now needs a key.)

The kiosk can't reach the internet (step 5.1), so the board's own backend fetches the tiles and serves them.
Base tiles are kept on disk for good; radar tiles in memory (forecast tiles of one model run never change).
"""
import json
import math
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ZOOM = 7  # ~350 miles across the card: storms show up well before they arrive
STEP_MIN = 15
AHEAD_MIN = 4 * 60
IEM = "https://mesonet.agron.iastate.edu"
RUN_JSON = f"{IEM}/data/gis/images/4326/hrrr/refd_0000.json"  # {"model_init_utc": "2026-12-05T23:00:00Z", ...}
OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
UA = {"User-Agent": "FamilyBoard/1.0 (home wall calendar)"}  # generic: nothing about the family
BASE_DIR = Path(__file__).resolve().parents[1] / "data" / "tiles"
NOW_TTL = 4 * 60
MAP_ZOOMS = (8, 12)  # the traffic map's base tiles (step 6.5b)
NEAR_DEG = 1.5  # the NEXRAD mosaic updates every 5 minutes

LAYER = re.compile(r"^(base|now|hrrr-(\d{12})-(\d{4}))$")
_tiles: dict[str, tuple[float, bytes]] = {}  # url -> (fetched at, png)
_run = {"at": 0.0, "init": None}


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read()


def to_tile(lat: float, lon: float, z: int) -> tuple[float, float]:
    """A place as fractional tile coordinates at zoom z (Web Mercator)."""
    n = 2**z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def home() -> tuple[float, float] | None:
    lat, lon = os.environ.get("LATITUDE"), os.environ.get("LONGITUDE")
    return (float(lat), float(lon)) if lat and lon else None


def center() -> tuple[float, float] | None:
    """Home as fractional tile coordinates at ZOOM. From LATITUDE/LONGITUDE in .env."""
    h = home()
    if h is None:
        return None
    x, y = to_tile(*h, ZOOM)
    return round(x, 3), round(y, 3)  # ~200 m: plenty for a dot on a regional map


def near_home(z: int, x: int, y: int) -> bool:
    """A closer-in base tile (the traffic map, zoom 8-12) within about 100 miles of home."""
    h = home()
    if h is None or not MAP_ZOOMS[0] <= z <= MAP_ZOOMS[1]:
        return False
    x0, y0 = to_tile(h[0] + NEAR_DEG, h[1] - NEAR_DEG, z)
    x1, y1 = to_tile(h[0] - NEAR_DEG, h[1] + NEAR_DEG, z)
    return int(x0) <= x <= int(x1) and int(y0) <= y <= int(y1)


def latest_run() -> datetime | None:
    """Start time of the newest HRRR run IEM has; checked at most every 5 minutes, last good kept."""
    if _run["init"] and time.time() - _run["at"] < 300:
        return _run["init"]
    try:
        init = json.loads(_get(RUN_JSON))["model_init_utc"]
        _run["init"] = datetime.strptime(init, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        _run["at"] = time.time()
    except (OSError, ValueError, KeyError):
        pass
    return _run["init"]


def frames(now: datetime, init: datetime | None) -> list[dict]:
    """Now (observed), then forecast frames on the quarter hours up to 4 hours ahead, from the given run."""
    out = [{"id": "now", "time": now.isoformat(), "forecast": False}]
    if init is None:
        return out
    first = now.replace(second=0, microsecond=0) + timedelta(minutes=STEP_MIN - now.minute % STEP_MIN)
    t = first
    while t <= now + timedelta(minutes=AHEAD_MIN):
        minute = int((t - init).total_seconds() // 60)
        if 0 < minute <= 18 * 60:  # hourly HRRR runs reach 18 hours
            out.append({"id": f"hrrr-{init:%Y%m%d%H%M}-{minute:04d}", "time": t.isoformat(), "forecast": True})
        t += timedelta(minutes=STEP_MIN)
    return out


def info() -> dict | None:
    c = center()
    if c is None:
        return None
    now = datetime.now(timezone.utc)
    return {"zoom": ZOOM, "x": c[0], "y": c[1], "frames": frames(now, latest_run())}


def source(layer: str, z: int, x: int, y: int) -> str | None:
    """Upstream URL for one of our tiles, or None if the request isn't one we serve (trust boundary)."""
    m = LAYER.match(layer)
    if not m or not (0 <= x < 2**z and 0 <= y < 2**z):
        return None
    if z != ZOOM and not (layer == "base" and near_home(z, x, y)):
        return None
    if layer == "base":
        return OSM.format(z=z, x=x, y=y)
    if layer == "now":
        return f"{IEM}/cache/tile.py/1.0.0/nexrad-n0q-900913/{z}/{x}/{y}.png"
    return f"{IEM}/cache/tile.py/1.0.0/hrrr::REFD-F{m.group(3)}-{m.group(2)}/{z}/{x}/{y}.png"


def tile(layer: str, z: int, x: int, y: int) -> bytes | None:
    """PNG for the screen, or None if not allowed / not reachable."""
    url = source(layer, z, x, y)
    if url is None:
        return None
    if layer == "base":
        path = BASE_DIR / "base" / str(z) / str(x) / f"{y}.png"
        if path.exists():
            return path.read_bytes()
        try:
            png = _get(url)
        except OSError:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)
        return png
    hit = _tiles.get(url)
    if hit and (layer != "now" or time.time() - hit[0] < NOW_TTL):
        return hit[1]
    try:
        png = _get(url)
    except OSError:
        return hit[1] if hit else None  # offline: last copy beats a hole in the map
    if len(_tiles) > 3000:  # ponytail: drop everything when big (old runs pile up); a few re-fetches is fine
        _tiles.clear()
    _tiles[url] = (time.time(), png)
    return png
