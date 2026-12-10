"""Weather from Open-Meteo (free, no key). Cached so the board asks at most every 15 minutes.

Temperatures stay in Celsius here; the screen converts (it shows °F, and °C while held).
"""
import json
import logging
import os
import time
import urllib.parse
import urllib.request

CACHE_SECONDS = 15 * 60
HOURS_AHEAD = 6
URL = "https://api.open-meteo.com/v1/forecast"

_cache = {"at": 0.0, "data": None}
log = logging.getLogger("uvicorn.error")


def fetch_raw(lat: str, lon: str) -> dict:
    query = urllib.parse.urlencode({
        # Privacy: 2 decimals is about 1 km, plenty for a forecast, and doesn't pinpoint the house.
        "latitude": f"{float(lat):.2f}",
        "longitude": f"{float(lon):.2f}",
        "current": "temperature_2m,weather_code,is_day",
        "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
        "timezone": "auto",
        "forecast_days": 6,  # today + 5 for the weekly page
    })
    with urllib.request.urlopen(f"{URL}?{query}", timeout=10) as resp:
        return json.load(resp)


def days(daily: dict) -> list[dict]:
    """Weekly page rows; empty if the daily part is missing, so only that page shows "unavailable"."""
    try:
        return [
            {
                "date": daily["time"][i],
                "code": daily["weather_code"][i],
                "precip": daily["precipitation_probability_max"][i],
                "low_c": daily["temperature_2m_min"][i],
                "high_c": daily["temperature_2m_max"][i],
            }
            for i in range(len(daily["time"]))
        ]
    except (KeyError, IndexError, TypeError):
        return []


def shape(raw: dict) -> dict:
    """Keep only what the card shows."""
    now = raw["current"]
    hourly = raw["hourly"]
    this_hour = now["time"][:13]  # "2026-12-04T18"
    upcoming = [i for i, t in enumerate(hourly["time"]) if t[:13] > this_hour][:HOURS_AHEAD]
    return {
        "temp_c": now["temperature_2m"],
        "code": now["weather_code"],
        "is_day": bool(now["is_day"]),
        "high_c": raw["daily"]["temperature_2m_max"][0],
        "low_c": raw["daily"]["temperature_2m_min"][0],
        "sunrise": raw["daily"]["sunrise"][0],  # local time, e.g. "2026-12-04T07:12"
        "sunset": raw["daily"]["sunset"][0],
        "days": days(raw["daily"]),
        "hours": [
            {
                "time": hourly["time"][i],
                "temp_c": hourly["temperature_2m"][i],
                "code": hourly["weather_code"][i],
                "precip": hourly["precipitation_probability"][i],
                "is_day": bool(hourly["is_day"][i]),
            }
            for i in upcoming
        ],
    }


def get_weather() -> dict | None:
    """Fresh-enough forecast, or the last good one if Open-Meteo is unreachable. None if never fetched."""
    if _cache["data"] and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["data"]
    lat, lon = os.environ.get("LATITUDE"), os.environ.get("LONGITUDE")
    if not lat or not lon:
        return None
    try:
        _cache["data"] = shape(fetch_raw(lat, lon))
        _cache["at"] = time.time()
    except (OSError, ValueError, KeyError) as e:
        log.warning("weather fetch failed, keeping last forecast: %s", e)  # retry on the next request
    return _cache["data"]
