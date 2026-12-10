"""The Nest thermostat for Screen 2 (step 6.9), through Google's Smart Device Management API (Device Access).

Its own sign-in token (data/nest_token.json, made on the Mac by `python -m app.google_setup nest`), so the
calendar's token is never touched. NEST_PROJECT_ID in .env is the Device Access project's ID.
Google allows 10 reads and 10 commands a minute (5 a minute per command type), so reads are cached 30 seconds
and the screen waits for the arrows to settle before sending a new set point.
"""
import os
import time
from pathlib import Path

from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

API = "https://smartdevicemanagement.googleapis.com/v1"
SCOPES = ["https://www.googleapis.com/auth/sdm.service"]
T = "sdm.devices.traits."
C = "sdm.devices.commands."
CACHE_SECONDS = 30
LOW_F, HIGH_F = 50, 90  # what the card's dial covers
MODES = {"heat": "HEAT", "cool": "COOL", "off": "OFF"}

_cache = {"at": 0.0, "data": None, "device": None}


class NestError(Exception):
    """Google refused (e.g. Eco is on, wrong mode, rate limited); the message is safe to show."""


def token_path() -> Path:
    return Path(os.environ.get("NEST_TOKEN_FILE", "data/nest_token.json"))


def configured() -> bool:
    return bool(os.environ.get("NEST_PROJECT_ID")) and token_path().exists()


def session() -> AuthorizedSession:
    path = token_path()
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        path.write_text(creds.to_json())
    return AuthorizedSession(creds)


def _call(http, method: str, url: str, **kw) -> dict:
    r = http.request(method, url, timeout=10, **kw)
    if r.status_code >= 400:
        try:
            msg = r.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = f"HTTP {r.status_code}"
        raise NestError(msg)
    return r.json()


def device_name(http) -> str:
    """'enterprises/<project>/devices/<id>' of the first thermostat; looked up once."""
    if not _cache["device"]:
        listed = _call(http, "GET", f"{API}/enterprises/{os.environ['NEST_PROJECT_ID']}/devices")
        stats = [d for d in listed.get("devices", []) if d.get("type") == "sdm.devices.types.THERMOSTAT"]
        if not stats:
            raise NestError("No thermostat on this Google account")
        _cache["device"] = stats[0]["name"]
    return _cache["device"]


def to_f(c: float | None) -> int | None:
    return None if c is None else round(c * 9 / 5 + 32)


def to_c(f: int) -> float:
    return round((f - 32) * 5 / 9, 2)


def shape(dev: dict) -> dict:
    """Google's traits -> what the card shows, in °F."""
    t = dev.get("traits", {})
    mode = t.get(T + "ThermostatMode", {}).get("mode", "OFF")
    sp = t.get(T + "ThermostatTemperatureSetpoint", {})
    return {
        "name": t.get(T + "Info", {}).get("customName") or "Thermostat",
        "online": t.get(T + "Connectivity", {}).get("status") == "ONLINE",
        "inside": to_f(t.get(T + "Temperature", {}).get("ambientTemperatureCelsius")),
        "humidity": t.get(T + "Humidity", {}).get("ambientHumidityPercent"),
        "mode": mode.lower(),  # heat | cool | heatcool | off
        "eco": t.get(T + "ThermostatEco", {}).get("mode") == "MANUAL_ECO",
        "hvac": t.get(T + "ThermostatHvac", {}).get("status", "OFF").lower(),  # heating | cooling | off
        "heat": to_f(sp.get("heatCelsius")),
        "cool": to_f(sp.get("coolCelsius")),
    }


def get_state(fresh: bool = False) -> dict:
    if not fresh and _cache["data"] and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["data"]
    http = session()
    _cache.update(at=time.time(), data=shape(_call(http, "GET", f"{API}/{device_name(http)}")))
    return _cache["data"]


def _command(http, command: str, params: dict) -> None:
    _call(http, "POST", f"{API}/{device_name(http)}:executeCommand", json={"command": C + command, "params": params})


def set_mode(mode: str) -> dict:
    if mode not in MODES:
        raise ValueError("mode must be heat, cool or off")
    http = session()
    _command(http, "ThermostatMode.SetMode", {"mode": MODES[mode]})
    return get_state(fresh=True)


def set_target(f: int) -> dict:
    """The set point for the current mode (heat or cool), in °F."""
    if not LOW_F <= f <= HIGH_F:
        raise ValueError(f"target must be {LOW_F}-{HIGH_F} °F")
    now = get_state()
    if now["eco"]:
        raise NestError("Eco is on: turn it off on the Nest to change the temperature")
    if now["mode"] not in ("heat", "cool"):
        raise NestError("Pick Heat or Cool first")
    http = session()
    kind = "Heat" if now["mode"] == "heat" else "Cool"
    try:
        _command(http, f"ThermostatTemperatureSetpoint.Set{kind}", {f"{kind.lower()}Celsius": to_c(f)})
    except NestError as e:
        if "mode" in str(e):  # the Nest changed mode since our last read (Google's text is long and technical)
            get_state(fresh=True)
            raise NestError("The Nest just changed mode: try again") from e
        raise
    return get_state(fresh=True)
