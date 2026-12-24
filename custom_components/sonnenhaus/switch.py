"""A switch for every automation that was released for Home Assistant."""

from __future__ import annotations

from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import DOMAIN
from .coordinator import SonnenhausConfigEntry, SonnenhausCoordinator
from .entity import SonnenhausEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenhausConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Follow the automations: they come and go while this is running."""
    coordinator = entry.runtime_data
    known: set[int] = set()
    prefix = f"{entry.entry_id}_automation_"

    @callback
    def update() -> None:
        now = {a["id"] for a in coordinator.data["automations"] if a["remote"]}
        async_add_entities(AutomationSwitch(coordinator, i) for i in sorted(now - known))
        known.clear()
        known.update(now)
        registry = er.async_get(hass)
        for e in er.async_entries_for_config_entry(registry, entry.entry_id):
            if e.domain == Platform.SWITCH and e.unique_id.startswith(prefix):
                if int(e.unique_id.removeprefix(prefix)) not in now:
                    registry.async_remove(e.entity_id)

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))


class AutomationSwitch(SonnenhausEntity, SwitchEntity):
    """On: it applies whenever its conditions hold. What it may do was decided in Sonnenhaus."""

    _attr_translation_key = "automation"

    def __init__(self, coordinator: SonnenhausCoordinator, automation: int) -> None:
        """Remember the number; the name can change."""
        super().__init__(coordinator, f"automation_{automation}")
        self._id = automation

    @property
    def _automation(self) -> dict[str, Any] | None:
        return next(
            (a for a in self.coordinator.data["automations"] if a["id"] == self._id and a["remote"]),
            None,
        )

    @property
    @override
    def name(self) -> str | None:
        return a["name"] if (a := self._automation) else None

    @property
    @override
    def available(self) -> bool:
        a = self._automation
        return super().available and a is not None and a["state"] != "off"

    @property
    @override
    def is_on(self) -> bool | None:
        return a["on"] if (a := self._automation) else None

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if (a := self._automation) is None:
            return None
        return {"steering": a["acts"], "test_mode": a["state"] == "test", "status": a["status"]}

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._switch(True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._switch(False)

    async def _switch(self, on: bool) -> None:
        try:
            await self.coordinator.switch(self._id, on)
        except UpdateFailed as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="no_connection",
                translation_placeholders={"error": str(err)},
            ) from err
