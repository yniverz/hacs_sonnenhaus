"""The dashboard card: its file, the 3D house it draws, and live values.

The card itself is only a small frame. What it draws, and the code that draws it, come from Sonnenhaus, so that both always
fit together and no house is part of this integration.
"""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path
import re
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import KEY_HASS, HomeAssistantView, StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.loader import async_get_integration

from .api import SonnenhausError, SonnenhausNoHouse
from .const import DOMAIN, SIGNAL_READY
from .coordinator import SonnenhausConfigEntry

CARD_URL = f"/{DOMAIN}/card.js"
STILL = re.compile(r"[a-z0-9-]{1,40}\.(jpg|png|json)")
TYPES = {"jpg": "image/jpeg", "png": "image/png", "json": "application/json"}
# what opens when somebody taps a number
ENTITIES = {
    "solar": "solar_power",
    "house": "house_power",
    "grid": "grid_power",
    "battery": "battery_power",
}


async def async_setup_card(hass: HomeAssistant) -> None:
    """Serve the card and load it on every page of the frontend."""
    path = Path(__file__).parent / "frontend" / "card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=False)]
    )
    hass.http.register_view(PictureView)
    hass.http.register_view(StillView)
    websocket_api.async_register_command(hass, live)
    if "frontend" in hass.config.components:
        version = (await async_get_integration(hass, DOMAIN)).version
        add_extra_js_url(hass, f"{CARD_URL}?v={version}")


def _entry(hass: HomeAssistant, entry_id: str | None) -> SonnenhausConfigEntry | None:
    """Return the wanted Sonnenhaus, or the first one. Only a connected one has runtime data."""
    return next(
        (
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if entry_id in (None, e.entry_id) and hasattr(e, "runtime_data")
        ),
        None,
    )


class PictureView(HomeAssistantView):
    """The 3D house, for anybody who is signed in to Home Assistant."""

    url = f"/api/{DOMAIN}/house/{{entry_id}}"
    name = f"api:{DOMAIN}:house"

    async def get(self, request: web.Request, entry_id: str) -> web.Response:
        """Pass it on."""
        if (entry := _entry(request.app[KEY_HASS], entry_id)) is None:
            return self.json_message("not connected", HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            tag, body = await entry.runtime_data.picture()
        except SonnenhausNoHouse:
            return self.json_message("no house", HTTPStatus.NOT_FOUND)
        except SonnenhausError as err:
            return self.json_message(str(err), HTTPStatus.BAD_GATEWAY)
        headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
        if tag and request.headers.get("If-None-Match", "").removeprefix("W/") == tag:
            return web.Response(status=HTTPStatus.NOT_MODIFIED, headers=headers)
        answer = web.Response(body=body, content_type="application/json", headers=headers)
        answer.enable_compression()
        return answer


class StillView(HomeAssistantView):
    """Ready-made pictures of the house, for devices that can't draw it."""

    url = f"/api/{DOMAIN}/stills/{{entry_id}}/{{name}}"
    name = f"api:{DOMAIN}:stills"

    async def get(self, request: web.Request, entry_id: str, name: str) -> web.Response:
        """Pass one on. Nothing is kept here, the browser does that."""
        if not (kind := STILL.fullmatch(name)):
            return self.json_message("no such picture", HTTPStatus.NOT_FOUND)
        if (entry := _entry(request.app[KEY_HASS], entry_id)) is None:
            return self.json_message("not connected", HTTPStatus.SERVICE_UNAVAILABLE)
        known = request.headers.get("If-None-Match", "").removeprefix("W/")
        try:
            new = await entry.runtime_data.api.still(name, known or None)
        except SonnenhausNoHouse:
            return self.json_message("no such picture", HTTPStatus.NOT_FOUND)
        except SonnenhausError as err:
            return self.json_message(str(err), HTTPStatus.BAD_GATEWAY)
        headers = {"Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"}
        if new is None:
            return web.Response(status=HTTPStatus.NOT_MODIFIED, headers={**headers, "ETag": known})
        tag, body = new
        return web.Response(body=body, content_type=TYPES[kind[1]], headers={**headers, "ETag": tag})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/live", vol.Optional("entry_id"): str}
)
@callback
def live(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the values now and whenever they change."""
    stop: list[Any] = []

    @callback
    def send() -> None:
        if (entry := _entry(hass, msg.get("entry_id"))) is None:
            connection.send_event(msg["id"], {"ok": False})
            return
        coordinator = entry.runtime_data
        data, registry = coordinator.data, er.async_get(hass)
        connection.send_event(
            msg["id"],
            {
                "ok": coordinator.last_update_success,
                "entry_id": entry.entry_id,
                "now": data["now"],
                "strings": data.get("strings", []),
                "consumers": data.get("consumers", []),  # since 0.20
                "online": data["online"],
                "entities": {
                    k: registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"{entry.entry_id}_{v}")
                    for k, v in ENTITIES.items()
                }
                | {f"consumer:{k}": v for k, v in coordinator.sources.items()},
            },
        )

    @callback
    def attach() -> None:
        """Follow the entry; after a reload it has a new coordinator."""
        while stop:
            stop.pop()()
        if entry := _entry(hass, msg.get("entry_id")):
            stop.append(entry.runtime_data.async_add_listener(send))
        send()

    ready = async_dispatcher_connect(hass, SIGNAL_READY, attach)

    @callback
    def end() -> None:
        ready()
        while stop:
            stop.pop()()

    connection.subscriptions[msg["id"]] = end
    connection.send_result(msg["id"])
    attach()
