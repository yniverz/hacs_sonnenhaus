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
from homeassistant.core import HomeAssistant, callback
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
        value=lambda s: s["now"].get(key),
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


# Not every inverter knows these, and Sonnenhaus sends them since 0.8. They appear with their first value.
LATER = (
    _power("inverter", "inverter"),
    _power("backup", "backup"),
    SonnenhausSensorDescription(
        key="stored_energy",
        translation_key="stored_energy",
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda s: s.get("stored"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenhausConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them all; one without a value is shown as unknown."""
    coordinator = entry.runtime_data
    async_add_entities(SonnenhausSensor(coordinator, d) for d in SENSORS)
    known: set[str | tuple[str, int]] = set()

    @callback
    def update() -> None:
        new: list[SonnenhausEntity] = []
        for d in LATER:
            if d.key not in known and d.value(coordinator.data) is not None:
                known.add(d.key)
                new.append(SonnenhausSensor(coordinator, d))
        for s in coordinator.data.get("strings", []):
            if (which := (s["inverter"], s["nr"])) not in known:
                known.add(which)
                new.append(StringSensor(coordinator, *which))
        if new:
            async_add_entities(new)

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))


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


class StringSensor(SonnenhausEntity, SensorEntity):
    """The power of one row of panels."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: SonnenhausCoordinator, inverter: str, nr: int) -> None:
        """Name the inverter only if there are several."""
        super().__init__(coordinator, f"string_{inverter}_{nr}_power")
        self._which = (inverter, nr)
        several = len({s["inverter"] for s in coordinator.data["strings"]}) > 1
        self._attr_translation_key = "inverter_string_power" if several else "string_power"
        self._attr_translation_placeholders = {"inverter": inverter, "number": str(nr)}

    @property
    @override
    def native_value(self) -> float | None:
        return next(
            (
                s["w"]
                for s in self.coordinator.data.get("strings", [])
                if (s["inverter"], s["nr"]) == self._which
            ),
            None,
        )
