"""Button entities for Futura heating unit programs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity, heating_control

PROGRAM_CONTROLS = (
    "program_boost",
    "program_air_circulation",
    "program_overpressure",
    "program_standby",
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Futura program buttons."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[JablotronHeatingUnitButton] = []

    for service_id, heating in coordinator.data.get("devices", {}).items():
        if not heating.get("heating_unit"):
            continue
        for control_id in PROGRAM_CONTROLS:
            control = heating_control(heating, control_id)
            if control.get("id"):
                entities.append(
                    JablotronHeatingUnitButton(coordinator, service_id, heating, control)
                )

    async_add_entities(entities)


class JablotronHeatingUnitButton(JablotronEntity, ButtonEntity):
    """Start one Futura program."""

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        control: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "FUTURA")))
        self._control_id = str(control["id"])
        self._attr_unique_id = f"{DOMAIN}_futura_{service_id}_{self._control_id}"
        self._attr_name = control.get("title") or self._control_id

    async def async_press(self) -> None:
        """Start the program using the app's controlProgram payload."""

        await self._async_control_heating_unit(
            {
                "mode": "manual",
                "program": {"id": self._control_id, "mode": "indefinite", "value": 0},
            }
        )
