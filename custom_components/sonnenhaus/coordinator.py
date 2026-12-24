"""Exchanges everything with Sonnenhaus every few seconds."""

from __future__ import annotations

import math
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_API_KEY,
    CONF_URL,
    STATE_OFF,
    STATE_ON,
    UnitOfPower,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.unit_conversion import PowerConverter

from .api import SonnenhausApi, SonnenhausAuthError, SonnenhausError
from .const import CONF_VALUES, DOMAIN, INTERVAL, LOGGER

type SonnenhausConfigEntry = ConfigEntry[SonnenhausCoordinator]


def value_of(state: State | None, kind: str) -> float | None:
    """Turn an entity's state into a number. None: there is no usable value, and Sonnenhaus should know."""
    if state is None:
        return None
    if kind == "switch":
        return {STATE_ON: 1.0, STATE_OFF: 0.0}.get(state.state)
    try:
        number = float(state.state)
    except ValueError:
        return None  # unavailable, unknown or a text
    if not math.isfinite(number):
        return None
    if kind == "power":
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit not in PowerConverter.VALID_UNITS:
            return number if unit is None else None
        number = PowerConverter.convert(number, unit, UnitOfPower.WATT)
    return number


class SonnenhausCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """One exchange for all entities."""

    config_entry: SonnenhausConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SonnenhausConfigEntry) -> None:
        """Set it up; the first exchange comes with the first refresh."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=INTERVAL,
            always_update=False,
            # a sensor that changes ten times a second mustn't cause ten calls
            request_refresh_debouncer=Debouncer(hass, LOGGER, cooldown=2, immediate=True),
        )
        self.api = SonnenhausApi(
            async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
        )
        self.sources: dict[str, str] = dict(entry.options.get(CONF_VALUES, {}))
        self._kinds: dict[str, str] = {}
        self._picture: tuple[str, bytes] | None = None

    async def picture(self) -> tuple[str, bytes]:
        """Return the 3D house for the card, and ask every time whether there is a newer one."""
        new = await self.api.picture(self._picture[0] if self._picture else None)
        if new:
            self._picture = new
        assert self._picture  # without one, no tag was sent, so there is a new one
        return self._picture

    def values(self) -> dict[str, float | None]:
        """Return what Sonnenhaus wants to know, from the entities picked for it."""
        return {
            key: value_of(self.hass.states.get(entity), self._kinds[key])
            for key, entity in self.sources.items()
            if key in self._kinds
        }

    @override
    async def _async_update_data(self) -> dict[str, Any]:
        first = not self._kinds
        data = await self._sync(self.values())
        if first and self._kinds and self.sources:
            data = await self._sync(self.values())  # only now it is known what kind of values they are
        return data

    async def _sync(
        self, values: dict[str, float | None], switches: dict[int, bool] | None = None
    ) -> dict[str, Any]:
        try:
            data = await self.api.sync(values, switches)
        except SonnenhausAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SonnenhausError as err:
            raise UpdateFailed(str(err)) from err
        self._kinds = {i["key"]: i["kind"] for i in data["inputs"]}
        self._check_sources(data["inputs"])
        return data

    async def switch(self, automation: int, on: bool) -> None:
        """Switch an automation and show the result at once."""
        self.async_set_updated_data(await self._sync(self.values(), {automation: on}))

    def _check_sources(self, inputs: list[dict[str, Any]]) -> None:
        """Say so if Sonnenhaus waits for a value nobody has picked an entity for."""
        issue = f"values_{self.config_entry.entry_id}"
        missing = [i["name"] for i in inputs if i["key"] not in self.sources]
        if not missing:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="values_missing",
            translation_placeholders={"names": ", ".join(missing), "title": self.config_entry.title},
        )

    @callback
    def follow(self) -> None:
        """Pass on changes at once, not only every few seconds."""

        @callback
        def changed(event: Event[EventStateChangedData]) -> None:
            old, new = event.data["old_state"], event.data["new_state"]
            if old is not None and new is not None and old.state == new.state:
                return
            self.config_entry.async_create_background_task(
                self.hass, self.async_request_refresh(), "sonnenhaus value changed"
            )

        if self.sources:
            self.config_entry.async_on_unload(
                async_track_state_change_event(self.hass, set(self.sources.values()), changed)
            )
