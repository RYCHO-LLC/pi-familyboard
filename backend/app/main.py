import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles

from app import cameras, countdowns, nest, db, edit, google_cal, icloud_cal, lists, radar, screen, signal_bot, today, traffic, weather

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"
# Screensaver photos (step 5.4): copy them here on the Pi; empty or missing = the plain black power saver.
PHOTOS = Path(__file__).resolve().parents[1] / "data" / "photos"
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
SYNC_SECONDS = 60
log = logging.getLogger("uvicorn.error")


async def sync_loop():
    """Poll the remote calendars forever. Own connection, so it never shares one with requests."""
    conn = db.connect()
    while True:
        ok = True
        for provider in (google_cal, icloud_cal):  # one failing never stops the other
            try:
                await asyncio.to_thread(provider.sync_all, conn)
            except Exception as e:  # network, server, expired sign-in: log and retry next round
                ok = False
                log.warning("%s sync failed: %s", provider.__name__, e)
        if ok:  # "Updated" on the screen only moves when every calendar came through
            app.state.synced_at = datetime.now().astimezone().isoformat(timespec="seconds")
        await asyncio.sleep(SYNC_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.here()  # apply migrations before the first request
    app.state.synced_at = None
    tasks = [asyncio.create_task(sync_loop()), asyncio.create_task(signal_bot.listen())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="Family Board", lifespan=lifespan)


@app.middleware("http")
async def recheck_pages(request, call_next):
    """After a deploy the kiosk must load the new index.html, not a cached one pointing at the old build.
    The built JS/CSS have the build hash in their names, so they can stay cached."""
    response = await call_next(request)
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/health")
def health():
    members = db.here().execute("SELECT count(*) FROM members").fetchone()[0]
    return {"status": "ok", "members": members}


@app.get("/api/radar")
def radar_frames():
    """Screen 2 radar: home's tile position and the frames (now, then forecast every 15 min for 4 hours)."""
    data = radar.info()
    if data is None:
        raise HTTPException(503, "LATITUDE/LONGITUDE not set")
    return data


@app.get("/api/radar/{layer}/{z}/{x}/{y}.png")
def radar_tile(layer: str, z: int, x: int, y: int):
    png = radar.tile(layer, z, x, y)
    if png is None:
        raise HTTPException(404)
    age = {"base": 30 * 86400, "now": 240}.get(layer, 86400)  # forecast tiles of one run never change
    return Response(png, media_type="image/png", headers={"Cache-Control": f"max-age={age}"})


@app.get("/api/traffic")
def get_traffic():
    """Screen 2 drive times from home, with live traffic (cached 5 minutes)."""
    data = traffic.get_traffic()
    if data is None:
        raise HTTPException(503, "Traffic not set up: GOOGLE_MAPS_API_KEY and TRAFFIC_TRIPS in .env")
    return data


@app.get("/api/cameras")
def list_cameras():
    """Screen 3: the cameras from WYZE_CAMERAS, in screen order."""
    return cameras.cameras()


@app.post("/api/cameras/{cam}/webrtc")
async def camera_webrtc(cam: str, request: Request):
    """Screen 3 live video: the screen's WebRTC offer (SDP) in, the bridge's answer out."""
    offer = (await request.body()).decode()
    try:
        sdp = await asyncio.to_thread(cameras.answer, cam, offer)
    except OSError as e:  # bridge not started, or the camera didn't answer
        log.warning("camera %s: %s", cam, e)
        raise HTTPException(502, "Camera bridge not reachable")
    if sdp is None:
        raise HTTPException(404)
    return Response(sdp, media_type="application/sdp")


class ThermostatChange(BaseModel):
    mode: Literal["heat", "cool", "off"] | None = None
    target: int | None = None  # °F, for the current mode


def _nest(fn, *args):
    if not nest.configured():
        raise HTTPException(503, "Nest not set up: NEST_PROJECT_ID in .env and data/nest_token.json")
    try:
        return fn(*args)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except nest.NestError as e:  # Google said no (Eco on, rate limit, ...): the card shows it
        raise HTTPException(409, str(e))
    except Exception as e:  # network, expired sign-in
        log.warning("nest: %s", type(e).__name__)
        raise HTTPException(502, "Can't reach the Nest right now")


@app.get("/api/thermostat")
def get_thermostat():
    """Screen 2: the Nest's temperature, humidity, mode and set point (°F), cached 30 seconds."""
    return _nest(nest.get_state)


@app.put("/api/thermostat")
def put_thermostat(change: ThermostatChange):
    """Screen 2: change the Nest's mode or its set point (°F)."""
    if change.mode:
        return _nest(nest.set_mode, change.mode)
    if change.target is not None:
        return _nest(nest.set_target, change.target)
    raise HTTPException(422, "Nothing to change")


@app.get("/api/weather")
def get_weather():
    data = weather.get_weather()
    if data is None:
        raise HTTPException(503, "Weather unavailable: set LATITUDE/LONGITUDE in .env, or no connection yet")
    return data


@app.get("/api/events")
def events_in_range(start: date, end: date):
    """Every event occurrence on days start..end-1 (ISO dates), with its member's name and color."""
    if not start < end <= start + timedelta(days=62):
        raise HTTPException(400, "end must be after start, at most 62 days later")
    return today.events_between(db.here(), start, end)


@app.get("/api/synced")
def synced():
    """When every calendar last synced successfully (null until the first round since start)."""
    return {"at": app.state.synced_at}


class EventFields(BaseModel):
    member_id: int
    title: str
    start: str  # "2026-12-05T18:00" (local wall time), or "2026-12-05" for all-day
    end: str  # all-day: the day after the last day
    all_day: bool = False


class EventRef(BaseModel):
    source_id: int
    uid: str
    occurrence: str | None = None  # this date's original start, for one date of a repeating event
    scope: Literal["one", "all"] = "all"  # "one" = just this date, "all" = the whole series


class EventChange(EventFields, EventRef):
    pass


def _edit(do, *args):
    """Run a write; bad requests come back as 422, a remote calendar failing as 502."""
    try:
        do(db.here(), *args)
    except edit.EditError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # Google / iCloud said no, or the network is down
        log.warning("calendar write failed: %s", e)
        raise HTTPException(502, "the calendar service didn't accept the change; try again")
    return {"ok": True}


@app.get("/api/members")
def members():
    """Everyone, with whether the board can add events for them (they have a writable calendar)."""
    rows = db.here().execute(
        """SELECT m.id, m.name, m.color,
                  EXISTS (SELECT 1 FROM calendar_sources s WHERE s.member_id = m.id AND s.writable = 1) AS can_add
           FROM members m ORDER BY m.id"""
    )
    return [{**dict(r), "can_add": bool(r["can_add"])} for r in rows]


@app.post("/api/events", status_code=201)
def create_event(ev: EventFields):
    """New event on the member's default calendar."""
    return _edit(edit.create, ev.member_id, ev.model_dump())


@app.put("/api/events")
def change_event(ev: EventChange):
    """Change an event (or one date / all of a repeating one); moving it to another member is allowed for one-offs."""
    return _edit(edit.update, ev.source_id, ev.uid, ev.occurrence, ev.scope, ev.member_id, ev.model_dump())


@app.post("/api/events/delete")
def delete_event(ref: EventRef):
    """Delete an event, one date of a repeating one, or the whole series."""
    return _edit(edit.delete, ref.source_id, ref.uid, ref.occurrence, ref.scope)


@app.get("/api/today")
def day_by_member(day: date | None = None):
    """Each member (name, color) with one day's events (default today), repeating ones included."""
    return today.events_on(db.here(), day or date.today())


class Backlight(BaseModel):
    on: bool
    dim: bool = False  # night mode: on, but at the night level


@app.post("/api/screen")
def backlight(b: Backlight):
    """Power saver (off while asleep) and night mode (dim while untouched at night); a touch restores full."""
    return {"ok": screen.set_level(0 if not b.on else screen.NIGHT if b.dim else screen.DAY)}


class NewItem(BaseModel):
    text: str


class ItemChange(BaseModel):
    done: bool


def _found(value, what="list"):
    if value is None:
        raise HTTPException(404, f"no such {what}")
    return value


@app.get("/api/lists/{kind}/items")
def list_items(kind: str):
    """A list's items: open ones first, then checked ones."""
    return _found(lists.items(db.here(), kind))


@app.post("/api/lists/{kind}/items", status_code=201)
def add_item(kind: str, item: NewItem):
    """Add an item from the touchscreen."""
    try:
        return _found(lists.add(db.here(), kind, item.text, "screen"))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/lists/items/{item_id}")
def change_item(item_id: int, change: ItemChange):
    """Check or uncheck an item."""
    if not lists.set_done(db.here(), item_id, change.done):
        raise HTTPException(404, "no such item")
    return {"id": item_id, "done": change.done}


@app.delete("/api/lists/items/{item_id}", status_code=204)
def delete_item(item_id: int):
    """Remove one item (swipe left on the screen)."""
    if not lists.delete(db.here(), item_id):
        raise HTTPException(404, "no such item")


@app.post("/api/lists/{kind}/clear-done")
def clear_done(kind: str):
    """Remove checked items."""
    return {"removed": _found(lists.clear_done(db.here(), kind))}


class Countdown(BaseModel):
    title: str
    target: str  # local wall time, "2026-12-25T00:00"


@app.get("/api/countdown")
def get_countdown():
    """The countdown on Screen 2, or null if none has been set."""
    return countdowns.current(db.here())


@app.put("/api/countdown")
def put_countdown(c: Countdown):
    """Set a new countdown from the touchscreen (replaces the old one)."""
    try:
        return countdowns.put(db.here(), c.title, c.target)[0]
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/photos")
def photos():
    """File names for the screensaver, served under /photos/."""
    if not PHOTOS.is_dir():
        return []
    return sorted(p.name for p in PHOTOS.iterdir() if p.suffix.lower() in PHOTO_TYPES and not p.name.startswith("."))


app.mount("/photos", StaticFiles(directory=PHOTOS, check_dir=False), name="photos")
# The built touchscreen UI (frontend/dist). Mounted last so API routes win.
app.mount("/", StaticFiles(directory=FRONTEND, html=True, check_dir=False), name="ui")
