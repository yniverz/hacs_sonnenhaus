"""With a real Sonnenhaus in demo mode: SONNENHAUS_BIN=/path/to/sonnenhaus pytest tests/test_live.py"""

import json
import os
import re
import secrets
import socket
import subprocess
import time
import urllib.request

import pytest
import pytest_socket
from homeassistant import config_entries
from homeassistant.helpers import issue_registry as ir

BIN = os.environ.get("SONNENHAUS_BIN")
pytestmark = pytest.mark.skipif(not BIN, reason="needs SONNENHAUS_BIN")


class Server:
    """Sonnenhaus with invented data, and a person at its page."""

    def __init__(self, folder):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.url = f"http://127.0.0.1:{s.getsockname()[1]}"
        db = str(folder / "a.db")
        link = subprocess.run([BIN, "invite", "-db", db, "-admin"], check=True, capture_output=True, text=True).stdout
        self.process = subprocess.Popen([BIN, "web", "-demo", "-demo-steer", "-demo-at", "2026-06-10T19:30", "-db", db, "-listen", self.url[7:]], stderr=subprocess.DEVNULL)
        self.cookie = ""
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/healthz", timeout=1)
                break
            except OSError:
                time.sleep(0.05)
        self.page("POST", "/link", {"Token": re.search("join=(.*)", link)[1], "Name": "Test", "Password": secrets.token_hex(12)})
        self.key = self.page("POST", "/access", {"name": "Home Assistant"})["key"]

    def page(self, method, path, body=None):
        r = urllib.request.Request(self.url + "/api" + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers={"Cookie": self.cookie})
        with urllib.request.urlopen(r, timeout=5) as a:
            if c := a.headers.get("Set-Cookie"):
                self.cookie = c.split(";")[0]
            return json.loads(a.read() or "null")

    def plan(self, **changes):
        p = self.page("GET", "/automations")
        plan = {k: p[k] for k in ("rev", "next", "automations", "inputs")}
        for a in plan["automations"]:
            a.update(changes)
        self.page("POST", "/automations", plan)

    def status(self):
        p = self.page("GET", "/automations")
        return p["status"]["1"], p["values"], p["given"]


@pytest.fixture
def server(tmp_path, socket_enabled):
    pytest_socket.socket_allow_hosts(["127.0.0.1"], allow_unix_socket=True)
    s = Server(tmp_path)
    yield s
    s.process.terminate()
    s.process.wait(5)


async def test_everything(hass, server):
    page = lambda *x: hass.async_add_executor_job(server.page, *x)
    status = lambda: hass.async_add_executor_job(server.status)
    await page("POST", "/automations", {
        "rev": 0, "next": 0,
        "inputs": [{"key": "car", "name": "Wallbox", "kind": "power", "unit": "W"}, {"key": "cheap", "name": "Cheap", "kind": "switch"}],
        "automations": [{"id": 0, "name": "Cars from the grid", "inverter": "1", "state": "test", "delay": 0, "do": "ac", "at_least": 0, "at_most": 5000, "remote": True,
                         "when": [{"left": {"base": 0, "terms": [{"value": "in.cheap", "factor": 1}]}, "below": False, "right": {"base": 0.5, "terms": []}}],
                         "w": {"base": 0, "terms": [{"value": "house", "factor": 1}, {"value": "in.car", "factor": -1}]}}]})
    hass.states.async_set("sensor.wallbox", "1.2", {"unit_of_measurement": "kW"})
    hass.states.async_set("input_boolean.cheap", "on")

    # add it like a person would
    flow = hass.config_entries.flow
    r = await flow.async_init("sonnenhaus", context={"source": config_entries.SOURCE_USER})
    r = await flow.async_configure(r["flow_id"], {"url": server.url, "api_key": "sh_wrong"})
    assert r["errors"] == {"api_key": "invalid_auth"}
    r = await flow.async_configure(r["flow_id"], {"url": server.url, "api_key": server.key})
    assert r["step_id"] == "values" and [str(k) for k in r["data_schema"].schema] == ["Wallbox (W)", "Cheap"]
    r = await flow.async_configure(r["flow_id"], {"Wallbox (W)": "sensor.wallbox", "Cheap": "input_boolean.cheap"})
    assert r["type"] == "create_entry" and r["title"] == "Sonnenhaus"
    await hass.async_block_till_done()
    entry = r["result"]

    def state(e):
        return hass.states.get(e).state

    live = (await page("GET", "/live"))["now"]
    assert abs(float(state("sensor.sonnenhaus_solar_power")) - live["pv"]) < 50
    assert float(state("sensor.sonnenhaus_battery")) == pytest.approx(live["soc"], abs=0.5)
    assert float(state("sensor.sonnenhaus_solar_energy")) > 1000
    assert float(state("sensor.sonnenhaus_stored_energy")) == pytest.approx(live["battery_kwh"] * live["soc"] / 100, abs=0.2)
    assert float(state("sensor.sonnenhaus_backup_power")) == 0 and abs(float(state("sensor.sonnenhaus_inverter_power")) - live["inverter"]) < 50
    strings = (await page("GET", "/live"))["inverters"][0]["reading"]["mppt"]
    assert [float(state(f"sensor.sonnenhaus_string_{n}_power")) for n in (1, 2, 3)] == pytest.approx([x["w"] for x in strings], abs=20)
    assert state("binary_sensor.sonnenhaus_power_cut") == "off"
    assert state("binary_sensor.sonnenhaus_inverter") == "on" and state("sensor.sonnenhaus_steering") == "auto"

    # the values have arrived, in watts; nobody has switched it on yet
    s, values, given = await status()
    assert values["in.car"] == 1200 and values["in.cheap"] == 1 and not given["car"]["by_hand"]
    assert s["state"] == "switched_off" and state("switch.sonnenhaus_cars_from_the_grid") == "off"

    async def switch(what):
        await hass.services.async_call("switch", what, {"entity_id": "switch.sonnenhaus_cars_from_the_grid"}, blocking=True)
        await hass.async_block_till_done()

    await switch("turn_on")
    s, *_ = await status()
    assert state("switch.sonnenhaus_cars_from_the_grid") == "on" and s["state"] == "wants" and not s.get("acts"), "test mode stays test mode"
    assert s["decision"]["w"] == pytest.approx(live["house"] - 1200, abs=200)

    # a person sets it to work, and Home Assistant shows it
    await hass.async_add_executor_job(lambda: server.plan(state="on"))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state("sensor.sonnenhaus_steering") == "deliver"
    assert hass.states.get("sensor.sonnenhaus_steering").attributes["by"] == "Cars from the grid"

    # changes go out at once
    hass.states.async_set("sensor.wallbox", "2", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await status())[1]["in.car"] == 2000
    # a sensor that fails pauses the automation
    hass.states.async_set("sensor.wallbox", "unavailable")
    await entry.runtime_data.async_refresh()
    s, values, _ = await status()
    assert "in.car" not in values and s["state"] == "missing"

    await switch("turn_off")
    assert (await status())[0]["state"] == "switched_off"
    log = [(x["who"], x["what"], x["detail"]) for x in await page("GET", "/audit")]
    assert ("Home Assistant", "switch", "Cars from the grid: on") in log and ("Home Assistant", "switch", "Cars from the grid: off") in log

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_consumer(hass, server):
    """A consumer is placed on the page while this is connected already."""
    page = lambda *x: hass.async_add_executor_job(server.page, *x)
    flow = hass.config_entries.flow
    r = await flow.async_init("sonnenhaus", context={"source": config_entries.SOURCE_USER})
    r = await flow.async_configure(r["flow_id"], {"url": server.url, "api_key": server.key})
    assert r["type"] == "create_entry", "nothing is wanted yet"
    await hass.async_block_till_done()
    entry = r["result"]
    assert (await page("GET", "/live"))["home"]

    place = {"shape": "wallbox", "at": [2, 1.5, 6], "wall": True}
    await page("POST", "/automations", {"rev": 0, "next": 0, "automations": [], "inputs": [{"key": "car", "name": "Wallbox", "kind": "power", "unit": "W", "consumer": place}]})
    await entry.runtime_data.async_refresh()
    issue = ir.async_get(hass).async_get_issue("sonnenhaus", f"values_{entry.entry_id}")
    assert issue and issue.translation_placeholders["names"] == "Wallbox", "Home Assistant says that there is something to pick"

    hass.states.async_set("sensor.wallbox", "3.6", {"unit_of_measurement": "kW"})
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert [str(k) for k in r["data_schema"].schema] == ["Wallbox (W)"]
    await hass.config_entries.options.async_configure(r["flow_id"], {"Wallbox (W)": "sensor.wallbox"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not ir.async_get(hass).async_get_issue("sonnenhaus", f"values_{entry.entry_id}")
    (c,) = (await page("GET", "/live"))["consumers"]
    assert c == {"key": "car", "name": "Wallbox", "w": 3600, **place}
    hass.states.async_set("sensor.wallbox", "0", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done(wait_background_tasks=True)
    await entry.runtime_data.async_refresh()
    assert (await page("GET", "/live"))["consumers"][0]["w"] == 0 and entry.runtime_data.data["consumers"][0]["w"] == 0
    assert await hass.config_entries.async_unload(entry.entry_id)
