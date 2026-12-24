"""Address and key first, then an entity for every value Sonnenhaus wants."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

import probatio
from yarl import URL

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import SonnenhausApi, SonnenhausAuthError, SonnenhausError
from .const import CONF_VALUES, DOMAIN
from .coordinator import SonnenhausConfigEntry

KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
CONNECTION = probatio.Schema(
    {
        probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
        probatio.Required(CONF_API_KEY): KEY,
    }
)
DOMAINS = {
    "switch": ["binary_sensor", "input_boolean", "schedule", "switch"],
    "power": ["sensor", "number", "input_number"],
    "number": ["sensor", "number", "input_number", "counter"],
}


def labels(inputs: list[dict[str, Any]]) -> dict[str, str]:
    """Field name -> key. The names come from Sonnenhaus, so they are shown as they are."""
    out: dict[str, str] = {}
    for i in inputs:
        label = f"{i['name']} ({i['unit']})" if i.get("unit") else i["name"]
        out[label if label not in out else f"{label} [{i['key']}]"] = i["key"]
    return out


def values_schema(inputs: list[dict[str, Any]], old: Mapping[str, str]) -> probatio.Schema:
    """One entity picker for each input."""
    kinds = {i["key"]: i["kind"] for i in inputs}
    return probatio.Schema(
        {
            probatio.Optional(
                label, description={"suggested_value": old.get(key)}
            ): EntitySelector(EntitySelectorConfig(domain=DOMAINS.get(kinds[key], ["sensor"])))
            for label, key in labels(inputs).items()
        }
    )


def picked(inputs: list[dict[str, Any]], form: dict[str, Any]) -> dict[str, str]:
    """Turn the filled form into the options."""
    return {key: form[label] for label, key in labels(inputs).items() if form.get(label)}


class SonnenhausConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a Sonnenhaus."""

    VERSION = 1

    def __init__(self) -> None:
        """Filled by the first step."""
        self._data: dict[str, Any] = {}
        self._state: dict[str, Any] = {}

    async def _try(self, data: dict[str, Any]) -> dict[str, str]:
        """Return errors for the form; none: it works."""
        try:
            url = URL(data[CONF_URL].strip())
            if url.scheme not in ("http", "https") or not url.host:
                return {CONF_URL: "url"}
            data[CONF_URL] = str(url.origin())
        except ValueError:
            return {CONF_URL: "url"}
        data[CONF_API_KEY] = data[CONF_API_KEY].strip()
        try:
            self._state = await SonnenhausApi(
                async_get_clientsession(self.hass), data[CONF_URL], data[CONF_API_KEY]
            ).sync()
        except SonnenhausAuthError:
            return {CONF_API_KEY: "invalid_auth"}
        except SonnenhausError:
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for address and key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(user_input)
            if not (errors := await self._try(data)):
                self._async_abort_entries_match({CONF_URL: data[CONF_URL]})
                self._data = data
                return await self.async_step_values()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CONNECTION, user_input),
            errors=errors,
        )

    async def async_step_values(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick the entities, if Sonnenhaus wants any."""
        inputs = self._state["inputs"]
        if inputs and user_input is None:
            return self.async_show_form(step_id="values", data_schema=values_schema(inputs, {}))
        return self.async_create_entry(
            title=self._state["name"],
            data=self._data,
            options={CONF_VALUES: picked(inputs, user_input or {})},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Another address or key."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(user_input)
            if not (errors := await self._try(data)):
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION, user_input or {CONF_URL: entry.data[CONF_URL]}
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The key was removed in Sonnenhaus."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new one."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            if not (errors := await self._try(data)):
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_API_KEY): KEY}),
            errors=errors,
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: SonnenhausConfigEntry) -> SonnenhausOptionsFlow:
        """Pick other entities later."""
        return SonnenhausOptionsFlow()


class SonnenhausOptionsFlow(OptionsFlowWithReload):
    """The entities behind the values."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask Sonnenhaus what it wants right now, not what it wanted when this started."""
        data = self.config_entry.data
        try:
            state = await SonnenhausApi(
                async_get_clientsession(self.hass), data[CONF_URL], data[CONF_API_KEY]
            ).sync()
        except SonnenhausError:
            return self.async_abort(reason="cannot_connect")
        inputs = state["inputs"]
        if not inputs:
            return self.async_abort(reason="no_values")
        if user_input is not None:
            return self.async_create_entry(data={CONF_VALUES: picked(inputs, user_input)})
        return self.async_show_form(
            step_id="init",
            data_schema=values_schema(inputs, self.config_entry.options.get(CONF_VALUES, {})),
        )
