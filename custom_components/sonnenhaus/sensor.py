"""Live powers, battery level, energy counters and what is being steered."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SonnenhausConfigEntry, SonnenhausCoordinator
from .entity import SonnenhausEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SonnenhausSensorDescription(SensorEntityDescription):
    """Where in the state the value is."""

    value: Callable[[dict[str, Any]], float | str | None]
    more: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _power(key: str, name: str) -> SonnenhausSensorDescription:
    return SonnenhausSensorDescription(
        key=f"{name}_power",
        translation_key=f"{name}_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=0,
        value=lambda s: s["now"][key],
    )


def _energy(key: str, name: str) -> SonnenhausSensorDescription:
    return SonnenhausSensorDescription(
        key=f"{name}_energy",
        translation_key=f"{name}_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda s: s["total"].get(key),
    )


SENSORS = (
    _power("pv", "solar"),
    _power("house", "house"),
    _power("grid", "grid"),
    _power("battery", "battery"),
    SonnenhausSensorDescription(
        key="battery_level",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value=lambda s: s["now"]["soc"],
    ),
    _energy("pv", "solar"),
    _energy("imported", "grid_import"),
    _energy("exported", "grid_export"),
    _energy("charged", "battery_charged"),
    _energy("delivered", "battery_discharged"),
    SonnenhausSensorDescription(
        key="steering",
        translation_key="steering",
        device_class=SensorDeviceClass.ENUM,
        options=["auto", "charge", "discharge", "rest", "deliver", "take"],
        value=lambda s: s["steering"]["do"],
        more=lambda s: {"by": s["steering"]["by"] or None, "power": abs(s["steering"]["w"])},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenhausConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them all; one without a value is shown as unknown."""
    async_add_entities(SonnenhausSensor(entry.runtime_data, d) for d in SENSORS)


class SonnenhausSensor(SonnenhausEntity, SensorEntity):
    """One value."""

    entity_description: SonnenhausSensorDescription

    def __init__(self, coordinator: SonnenhausCoordinator, d: SonnenhausSensorDescription) -> None:
        """Keep the description."""
        super().__init__(coordinator, d.key)
        self.entity_description = d

    @property
    @override
    def native_value(self) -> float | str | None:
        return self.entity_description.value(self.coordinator.data)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        more = self.entity_description.more
        return more(self.coordinator.data) if more else None
