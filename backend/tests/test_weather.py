import pytest

from app import weather

RAW = {
    "current": {"time": "2026-12-04T18:15", "temperature_2m": 11.5, "weather_code": 3, "is_day": 0},
    "hourly": {
        "time": [f"2026-12-04T{h:02d}:00" for h in range(17, 24)] + ["2026-12-05T00:00", "2026-12-05T01:00"],
        "temperature_2m": [12, 11.5, 11, 10, 9, 8, 7, 6, 5],
        "weather_code": [3, 3, 2, 1, 0, 0, 0, 45, 61],
        "precipitation_probability": [0, 5, 10, 20, 90, 70, 40, 40, 40],
        "is_day": [1, 0, 0, 0, 0, 0, 0, 0, 0],
    },
    "daily": {
        "time": ["2026-12-04", "2026-12-05"],
        "weather_code": [3, 61],
        "precipitation_probability_max": [10, 80],
        "temperature_2m_max": [15.6, 17.4],
        "temperature_2m_min": [6.6, 7.1],
        "sunrise": ["2026-12-04T07:12", "2026-12-05T07:13"],
        "sunset": ["2026-12-04T16:46", "2026-12-05T16:46"],
    },
}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(weather, "_cache", {"at": 0.0, "data": None})
    monkeypatch.setenv("LATITUDE", "40.71")
    monkeypatch.setenv("LONGITUDE", "-74.01")


def test_shape_takes_next_six_hours_after_now():
    w = weather.shape(RAW)
    assert (w["temp_c"], w["code"], w["high_c"], w["low_c"]) == (11.5, 3, 15.6, 6.6)
    assert [h["time"][11:13] for h in w["hours"]] == ["19", "20", "21", "22", "23", "00"]
    assert [h["precip"] for h in w["hours"]] == [10, 20, 90, 70, 40, 40]
    assert (w["is_day"], w["sunrise"], w["sunset"]) == (False, "2026-12-04T07:12", "2026-12-04T16:46")


def test_days_for_weekly_page():
    assert weather.shape(RAW)["days"] == [
        {"date": "2026-12-04", "code": 3, "precip": 10, "low_c": 6.6, "high_c": 15.6},
        {"date": "2026-12-05", "code": 61, "precip": 80, "low_c": 7.1, "high_c": 17.4},
    ]
    no_codes = {**RAW, "daily": {k: v for k, v in RAW["daily"].items() if k != "weather_code"}}
    w = weather.shape(no_codes)
    assert w["days"] == [] and len(w["hours"]) == 6  # hourly page unaffected


def test_cached_then_stale_on_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(weather, "fetch_raw", lambda lat, lon: calls.append(1) or RAW)
    first = weather.get_weather()
    assert weather.get_weather() is first and len(calls) == 1  # cached

    weather._cache["at"] = 0  # expire
    def offline(lat, lon):
        raise OSError("no network")
    monkeypatch.setattr(weather, "fetch_raw", offline)
    assert weather.get_weather() == first  # last good forecast still shown


def test_no_location_means_none(monkeypatch):
    monkeypatch.delenv("LATITUDE")
    assert weather.get_weather() is None
