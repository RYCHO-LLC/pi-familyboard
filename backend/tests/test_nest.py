import pytest

from app import nest

T = "sdm.devices.traits."
DEVICE = {"name": "enterprises/p/devices/d1", "type": "sdm.devices.types.THERMOSTAT", "traits": {
    T + "Info": {"customName": ""},
    T + "Connectivity": {"status": "ONLINE"},
    T + "Temperature": {"ambientTemperatureCelsius": 20.0},
    T + "Humidity": {"ambientHumidityPercent": 53.0},
    T + "ThermostatMode": {"mode": "HEAT", "availableModes": ["HEAT", "COOL", "HEATCOOL", "OFF"]},
    T + "ThermostatEco": {"mode": "OFF"},
    T + "ThermostatHvac": {"status": "HEATING"},
    T + "ThermostatTemperatureSetpoint": {"heatCelsius": 21.1},
}}


class FakeHttp:
    def __init__(self, device):
        self.device, self.sent = device, []

    def request(self, method, url, timeout, json=None):
        self.sent.append((method, url, json))
        if url.endswith("/devices"):
            body = {"devices": [{"name": "x", "type": "sdm.devices.types.CAMERA"}, self.device]}
        elif url.endswith(":executeCommand"):
            body = {}
        else:
            body = self.device
        return type("R", (), {"status_code": 200, "json": lambda s: body})()


@pytest.fixture
def http(monkeypatch):
    fake = FakeHttp(DEVICE)
    monkeypatch.setenv("NEST_PROJECT_ID", "p")
    monkeypatch.setattr(nest, "_cache", {"at": 0.0, "data": None, "device": None})
    monkeypatch.setattr(nest, "session", lambda: fake)
    return fake


def test_state_in_fahrenheit_and_cached(http):
    assert nest.get_state() == {"name": "Thermostat", "online": True, "inside": 68, "humidity": 53.0, "mode": "heat",
                                "eco": False, "hvac": "heating", "heat": 70, "cool": None}
    n = len(http.sent)
    nest.get_state()
    assert len(http.sent) == n  # cached: Google allows 10 reads a minute


def test_set_target_uses_the_current_mode(http):
    nest.set_target(72)
    cmd = [s for s in http.sent if s[1].endswith(":executeCommand")][0]
    assert cmd[1] == "https://smartdevicemanagement.googleapis.com/v1/enterprises/p/devices/d1:executeCommand"
    assert cmd[2] == {"command": "sdm.devices.commands.ThermostatTemperatureSetpoint.SetHeat", "params": {"heatCelsius": 22.22}}
    with pytest.raises(ValueError):
        nest.set_target(95)


def test_eco_and_off_refuse_a_set_point(http):
    http.device = {**DEVICE, "traits": {**DEVICE["traits"], T + "ThermostatEco": {"mode": "MANUAL_ECO"}}}
    with pytest.raises(nest.NestError, match="Eco"):
        nest.set_target(70)
    http.device = {**DEVICE, "traits": {**DEVICE["traits"], T + "ThermostatMode": {"mode": "OFF"}}}
    nest._cache.update(at=0.0)
    with pytest.raises(nest.NestError, match="Heat or Cool"):
        nest.set_target(70)


def test_set_mode(http):
    nest.set_mode("cool")
    assert http.sent[-2][2] == {"command": "sdm.devices.commands.ThermostatMode.SetMode", "params": {"mode": "COOL"}}
    with pytest.raises(ValueError):
        nest.set_mode("eco")


def test_set_target_explains_a_mode_refusal(http, monkeypatch):
    def refuse(*a, **k):
        raise nest.NestError("sdm.devices.commands.ThermostatTemperatureSetpoint.SetHeat command not allowed in current thermostat mode.")
    monkeypatch.setattr(nest, "_command", refuse)
    with pytest.raises(nest.NestError, match="just changed mode"):
        nest.set_target(72)
