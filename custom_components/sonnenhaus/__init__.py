"""Sonnenhaus: solar values, inputs for its automations, and switches for them."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .card import async_setup_card
from .const import DOMAIN, SIGNAL_READY
from .coordinator import SonnenhausConfigEntry, SonnenhausCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Offer the dashboard card."""
    await async_setup_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SonnenhausConfigEntry) -> bool:
    """Connect to one Sonnenhaus."""
    coordinator = SonnenhausCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.follow()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_dispatcher_send(hass, SIGNAL_READY)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SonnenhausConfigEntry) -> bool:
    """Nothing has to be said to Sonnenhaus: values expire there by themselves."""
    ir.async_delete_issue(hass, DOMAIN, f"values_{entry.entry_id}")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
