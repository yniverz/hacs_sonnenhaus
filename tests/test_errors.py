"""What happens when something goes wrong, without a real Sonnenhaus."""

from datetime import timedelta

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.sonnenhaus.coordinator import value_of

URL = "http://192.0.2.1:3017"
REMOTE = f"{URL}/api/remote"


def answer(**more):
    return {
        "name": "House", "version": "0.6.0", "api": 1, "online": True, "problems": [],
        "now": {"pv": 1000, "house": 500, "grid": None, "battery": -20, "soc": 55, "battery_kwh": 30},
        "total": {"pv": 100.5, "imported": None, "exported": 3, "charged": 2, "delivered": 1},
        "steering": {"by": "", "do": "auto", "w": 0}, "inputs": [], "automations": [], **more,
    }


CAR = {"key": "car", "name": "Car", "kind": "power", "unit": "W"}
CHEAP = {"id": 3, "name": "Cheap power", "state": "on", "remote": True, "on": False, "acts": False, "status": "switched_off"}


async def start(hass, mock, options=None, **more):
    mock.post(REMOTE, json=answer(**more))
    entry = MockConfigEntry(domain="sonnenhaus", title="House", data={"url": URL, "api_key": "sh_x"}, options={"values": options or {}})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def later(hass, seconds=11):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize(
    ("state", "unit", "kind", "want"),
    [
        ("1.5", "kW", "power", 1500), ("230", "W", "power", 230), ("7", None, "power", 7), ("7", "°C", "power", None), ("7", "kWh", "power", None),
        ("unavailable", "W", "power", None), ("unknown", "W", "power", None), ("nan", "W", "power", None), ("inf", None, "number", None),
        ("31.2", "ct/kWh", "number", 31.2), ("on", None, "switch", 1), ("off", None, "switch", 0), ("unavailable", None, "switch", None), ("1", None, "switch", None),
    ],
)
def test_value_of(state, unit, kind, want):
    s = State("sensor.x", state, {"unit_of_measurement": unit} if unit else {})
    assert value_of(s, kind) == want
    assert value_of(None, kind) is None


@pytest.mark.parametrize(
    ("status", "data", "errors"),
    [(401, {"error": "login"}, {"api_key": "invalid_auth"}), (404, {}, {"base": "cannot_connect"}), (429, {}, {"base": "cannot_connect"}), (200, {"hello": 1}, {"base": "cannot_connect"})],
)
async def test_flow_errors(hass, aioclient_mock, status, data, errors):
    aioclient_mock.post(REMOTE, status=status, json=data)
    r = await hass.config_entries.flow.async_init("sonnenhaus", context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": "nonsense", "api_key": "sh_x"})
    assert r["errors"] == {"url": "url"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": f"{URL}/#/automations", "api_key": " sh_x "})
    assert r["errors"] == errors
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer sh_x"


async def test_same_twice(hass, aioclient_mock):
    await start(hass, aioclient_mock)
    r = await hass.config_entries.flow.async_init("sonnenhaus", context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": f"{URL}/", "api_key": "sh_x"})
    assert r["reason"] == "already_configured"


async def test_missing_numbers_are_unknown_not_zero(hass, aioclient_mock):
    await start(hass, aioclient_mock)
    assert hass.states.get("sensor.house_solar_power").state == "1000"
    assert hass.states.get("sensor.house_grid_power").state == "unknown"
    assert hass.states.get("sensor.house_energy_bought").state == "unknown"


async def test_key_removed(hass, aioclient_mock):
    entry = await start(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.post(REMOTE, status=401, json={"error": "login"})
    await later(hass)
    assert hass.states.get("sensor.house_solar_power").state == "unavailable"
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    calls = aioclient_mock.call_count
    await later(hass, 60)
    assert aioclient_mock.call_count == calls, "must not go on knocking with a wrong key"
    aioclient_mock.clear_requests()
    aioclient_mock.post(REMOTE, json=answer())
    r = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {"api_key": "sh_new"})
    await hass.async_block_till_done()
    assert r["reason"] == "reauth_successful" and entry.data["api_key"] == "sh_new" and entry.state is ConfigEntryState.LOADED


async def test_gone_for_a_while(hass, aioclient_mock):
    await start(hass, aioclient_mock, automations=[CHEAP])
    aioclient_mock.clear_requests()
    aioclient_mock.post(REMOTE, exc=TimeoutError())
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.house_cheap_power"}, blocking=True)
    await later(hass)
    assert hass.states.get("switch.house_cheap_power").state == "unavailable"
    aioclient_mock.clear_requests()
    aioclient_mock.post(REMOTE, json=answer(automations=[CHEAP]))
    await later(hass, 30)
    assert hass.states.get("switch.house_cheap_power").state == "off"


async def test_automations_come_and_go(hass, aioclient_mock):
    await start(hass, aioclient_mock, automations=[CHEAP])
    async def now(list_):
        aioclient_mock.clear_requests()
        aioclient_mock.post(REMOTE, json=answer(automations=list_))
        await later(hass, now.t)
        now.t += 11
    now.t = 11
    await now([CHEAP | {"name": "Night", "on": True}, CHEAP | {"id": 4, "name": "Second"}])
    s = hass.states.get("switch.house_cheap_power")
    assert s.state == "on" and s.name == "House Night", "a new name, but the same entity"
    assert hass.states.get("switch.house_second").state == "off"
    await now([CHEAP | {"state": "off"}, CHEAP | {"id": 4, "remote": False}])
    assert hass.states.get("switch.house_cheap_power").state == "unavailable"
    assert hass.states.get("switch.house_second") is None
    await now([CHEAP, CHEAP | {"id": 4, "name": "Second"}])
    assert hass.states.get("switch.house_second").state == "off"


async def test_asks_for_missing_values(hass, aioclient_mock):
    entry = await start(hass, aioclient_mock, inputs=[CAR])
    issues = ir.async_get(hass).issues
    assert [i for (d, i) in issues if d == "sonnenhaus"] == [f"values_{entry.entry_id}"]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"Car (W)": "sensor.car"})
    await hass.async_block_till_done()
    assert entry.options == {"values": {"car": "sensor.car"}}
    assert not [i for (d, i) in ir.async_get(hass).issues if d == "sonnenhaus"]
    assert aioclient_mock.mock_calls[-1][2]["values"] == {"car": None}, "the entity doesn't exist: say so"


async def test_later_sensors(hass, aioclient_mock):
    """An older Sonnenhaus doesn't send them, and an inverter may not know its backup output."""
    entry = await start(hass, aioclient_mock)
    assert hass.states.get("sensor.house_solar_power").state == "1000"
    assert not [s for s in hass.states.async_entity_ids("sensor") if "string" in s or "backup" in s or "stored" in s or "inverter" in s]

    async def now(strings, stored=10.2, **more):
        aioclient_mock.clear_requests()
        a = answer(strings=strings, stored=stored)
        a["now"].update(more)
        aioclient_mock.post(REMOTE, json=a)
        await later(hass)

    one = [{"inverter": "1", "nr": 1, "w": 1200}, {"inverter": "1", "nr": 2, "w": 0}]
    await now(one, inverter=-20, backup=None)
    state = lambda e: hass.states.get(f"sensor.house_{e}").state
    assert [state(e) for e in ("inverter_power", "stored_energy", "string_1_power", "string_2_power")] == ["-20", "10.2", "1200", "0"]
    assert hass.states.get("sensor.house_backup_power") is None
    assert hass.states.get("binary_sensor.house_power_cut") is None
    await now(one, inverter=0, backup=0, off_grid=False)
    cut = lambda: hass.states.get("binary_sensor.house_power_cut").state
    assert state("backup_power") == "0" and cut() == "off"
    await now(one, inverter=0, backup=1480, off_grid=True)
    assert state("backup_power") == "1480" and cut() == "on"
    # the inverter doesn't answer: no value is not 0, or the end of a power cut would be announced
    await now([{"inverter": "1", "nr": 1, "w": None}], stored=None, inverter=None, backup=None, off_grid=None)
    assert cut() == "unknown"
    assert [state(e) for e in ("backup_power", "inverter_power", "stored_energy", "string_1_power", "string_2_power")] == ["unknown"] * 5
    assert await hass.config_entries.async_unload(entry.entry_id)
