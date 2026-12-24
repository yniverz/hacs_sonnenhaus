"""Whether the inverters answer and report problems."""

from __future__ import annotations

from typing import Any, override

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SonnenhausConfigEntry, SonnenhausCoordinator
from .entity import SonnenhausEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenhausConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add both."""
    async_add_entities([Online(entry.runtime_data), Problem(entry.runtime_data)])


class Online(SonnenhausEntity, BinarySensorEntity):
    """All inverters answer."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "inverter"

    def __init__(self, coordinator: SonnenhausCoordinator) -> None:
        """Only the key is special."""
        super().__init__(coordinator, "inverter")

    @property
    @override
    def is_on(self) -> bool:
        return self.coordinator.data["online"]


class Problem(SonnenhausEntity, BinarySensorEntity):
    """An inverter reports something."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SonnenhausCoordinator) -> None:
        """Only the key is special."""
        super().__init__(coordinator, "problem")

    @property
    @override
    def is_on(self) -> bool:
        return bool(self.coordinator.data["problems"])

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"messages": self.coordinator.data["problems"]}
