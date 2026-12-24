"""Whether the inverters answer and report problems."""

from __future__ import annotations

from typing import Any, override

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SonnenhausConfigEntry, SonnenhausCoordinator
from .entity import SonnenhausEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenhausConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them."""
    coordinator = entry.runtime_data
    async_add_entities([Online(coordinator), Problem(coordinator)])
    known = False

    @callback
    def update() -> None:
        """Sonnenhaus says this since 0.8."""
        nonlocal known
        if not known and coordinator.data["now"].get("off_grid") is not None:
            known = True
            async_add_entities([PowerCut(coordinator)])

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))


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


class PowerCut(SonnenhausEntity, BinarySensorEntity):
    """The grid is down and the inverter supplies the house on its own."""

    _attr_translation_key = "power_cut"

    def __init__(self, coordinator: SonnenhausCoordinator) -> None:
        """Only the key is special."""
        super().__init__(coordinator, "power_cut")

    @property
    @override
    def is_on(self) -> bool | None:
        return self.coordinator.data["now"].get("off_grid")
