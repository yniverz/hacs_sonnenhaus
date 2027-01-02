"""The dashboard card: its file, the 3D house and the live values."""

import pytest
from homeassistant.setup import async_setup_component

from .test_errors import URL, answer, later, start

HOUSE = f"{URL}/api/remote/house"


@pytest.fixture(autouse=True)
async def _http(hass):
    """Home Assistant's own web server has to be there first."""
    assert await async_setup_component(hass, "http", {})


async def test_file_and_house(hass, aioclient_mock, hass_client, hass_client_no_auth):
    entry = await start(hass, aioclient_mock)
    person, stranger = await hass_client(), await hass_client_no_auth()
    r = await stranger.get("/sonnenhaus/card.js")
    assert r.status == 200 and "customElements.define" in await r.text()
    path = f"/api/sonnenhaus/house/{entry.entry_id}"
    assert (await stranger.get(path)).status == 401
    aioclient_mock.get(HOUSE, text='{"modules":{}}', headers={"ETag": '"1"'})
    r = await person.get(path)
    assert r.status == 200 and await r.json() == {"modules": {}} and r.headers["ETag"] == '"1"' and "private" in r.headers["Cache-Control"]
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer sh_x"
    # the browser has it already, and so does Home Assistant
    calls = len(aioclient_mock.mock_calls)
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOUSE, status=304)
    assert (await person.get(path, headers={"If-None-Match": '"1"'})).status == 304
    assert aioclient_mock.mock_calls[-1][3]["If-None-Match"] == '"1"' and calls
    r = await person.get(path)
    assert r.status == 200 and await r.json() == {"modules": {}}
    assert (await person.get("/api/sonnenhaus/house/other")).status == 503


@pytest.mark.parametrize(("status", "want"), [(404, 404), (401, 404), (500, 502), (429, 502)])
async def test_no_house(hass, aioclient_mock, hass_client, status, want):
    """An old Sonnenhaus answers with 401 here. That must not look like a wrong key."""
    entry = await start(hass, aioclient_mock)
    aioclient_mock.get(HOUSE, status=status)
    assert (await (await hass_client()).get(f"/api/sonnenhaus/house/{entry.entry_id}")).status == want
    assert not hass.config_entries.flow.async_progress()


async def test_pictures(hass, aioclient_mock, hass_client, hass_client_no_auth):
    """Ready-made pictures are passed on, only pictures, and only to people who are signed in."""
    entry = await start(hass, aioclient_mock)
    person, path = await hass_client(), f"/api/sonnenhaus/stills/{entry.entry_id}"
    assert (await (await hass_client_no_auth()).get(f"{path}/noon.jpg")).status == 401
    aioclient_mock.get(f"{URL}/api/remote/stills/noon.jpg", content=b"abc", headers={"ETag": '"1"', "Content-Type": "text/html"})
    r = await person.get(f"{path}/noon.jpg")
    assert r.status == 200 and await r.read() == b"abc" and r.headers["Content-Type"] == "image/jpeg" and r.headers["ETag"] == '"1"' and "private" in r.headers["Cache-Control"]
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer sh_x"
    calls = len(aioclient_mock.mock_calls)
    for name in ("noon.html", "Noon.jpg", "..%2Fhouse", "a.b.jpg"):
        assert (await person.get(f"{path}/{name}")).status in (400, 404)  # 400: Home Assistant's own filter
    assert len(aioclient_mock.mock_calls) == calls
    assert (await person.get("/api/sonnenhaus/stills/other/noon.jpg")).status == 503
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/api/remote/stills/noon.jpg", status=304)
    r = await person.get(f"{path}/noon.jpg", headers={"If-None-Match": '"1"'})
    assert r.status == 304 and r.headers["ETag"] == '"1"' and aioclient_mock.mock_calls[-1][3]["If-None-Match"] == '"1"'
    for status, want in ((404, 404), (401, 404), (500, 502)):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{URL}/api/remote/stills/noon.jpg", status=status)
        assert (await person.get(f"{path}/noon.jpg")).status == want
    assert not hass.config_entries.flow.async_progress()


async def test_live(hass, aioclient_mock, hass_ws_client):
    entry = await start(hass, aioclient_mock, strings=[{"inverter": "1", "nr": 1, "w": 5}])
    ws = await hass_ws_client(hass)

    async def event():
        return (await ws.receive_json())["event"]

    await ws.send_json({"id": 1, "type": "sonnenhaus/live"})
    assert (await ws.receive_json())["success"]
    e = await event()
    assert e["ok"] and e["entry_id"] == entry.entry_id and e["now"]["pv"] == 1000 and e["strings"][0]["w"] == 5
    assert e["entities"] == {"solar": "sensor.house_solar_power", "house": "sensor.house_house_consumption", "grid": "sensor.house_grid_power", "battery": "sensor.house_battery_power"}
    assert e["consumers"] == []  # older than 0.20
    # it changes, fails and comes back
    for ok, pv in ((True, 2000), (False, 2000), (True, 3000)):
        aioclient_mock.clear_requests()
        a = answer()
        a["now"]["pv"] = pv
        aioclient_mock.post(f"{URL}/api/remote", json=a, status=200 if ok else 500)
        await later(hass)
        e = await event()
        assert e["ok"] is ok and e["now"]["pv"] == pv
    # after a reload it goes on with the new connection
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await event())["ok"]
    await ws.send_json({"id": 2, "type": "sonnenhaus/live", "entry_id": "other"})
    assert (await ws.receive_json())["success"] and await event() == {"ok": False}
    await ws.send_json({"id": 3, "type": "unsubscribe_events", "subscription": 1})
    assert (await ws.receive_json())["success"]


async def test_consumers(hass, aioclient_mock, hass_ws_client):
    """The card draws what was placed in the house, and a tap opens the sensor it was given."""
    car = {"key": "car", "name": "Wallbox", "shape": "wallbox", "at": [1, 1.5, 6], "wall": True, "w": 3600}
    await start(hass, aioclient_mock, {"car": "sensor.wallbox"}, inputs=[{"key": "car", "name": "Wallbox", "kind": "power", "unit": "W", "consumer": {"shape": "wallbox"}}], consumers=[car])
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "sonnenhaus/live"})
    assert (await ws.receive_json())["success"]
    e = (await ws.receive_json())["event"]
    assert e["consumers"] == [car] and e["entities"]["consumer:car"] == "sensor.wallbox" and e["entities"]["house"] == "sensor.house_house_consumption"
