"""Alarm section entities for Jablotron One."""

from __future__ import annotations

from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
    CodeFormat,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity

_SECTION_STATES = {
    "DISARM": AlarmControlPanelState.DISARMED,
    "ARM": AlarmControlPanelState.ARMED_AWAY,
    "PARTIAL_ARM": AlarmControlPanelState.ARMED_HOME,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up alarm sections."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[JablotronSectionAlarm] = []

    for service in coordinator.data.get("services", []):
        service_id = str(service.get("service-id", ""))
        service_type = str(service.get("service-type", ""))
        panel = coordinator.data.get("panels", {}).get(service_id, {})
        for section in panel.get("sections", []):
            component_id = section.get("cloud-component-id")
            if component_id:
                entities.append(
                    JablotronSectionAlarm(
                        coordinator, service_id, service_type, section, component_id
                    )
                )

    async_add_entities(entities)


class JablotronSectionAlarm(JablotronEntity, AlarmControlPanelEntity):
    """One alarm section of a Jablotron panel."""

    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME | AlarmControlPanelEntityFeature.ARM_AWAY
    )
    _attr_code_format = CodeFormat.NUMBER
    _attr_code_arm_required = False

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        section: dict[str, Any],
        component_id: str,
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._component_id = component_id
        self._attr_unique_id = f"{DOMAIN}_section_{service_id}_{component_id}"
        self._attr_name = section.get("name") or f"Section {component_id}"
        self._update_from_data()

    def _update_from_data(self) -> None:
        state = self._panel().get("section_states", {}).get(self._component_id)
        self._attr_alarm_state = _SECTION_STATES.get(str(state).upper())

    async def _async_control(self, state: str, code: str | None) -> None:
        # The panel checks the code; without one the client falls back to the stored PIN.
        await self.coordinator.client.async_control_component(
            int(self._service_id),
            self._service_type,
            self._component_id,
            "CONTROL-SECTION",
            state,
            pin_code=code,
        )
        await self.coordinator.async_request_refresh()

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm the section with the code the user entered."""

        if not code:
            raise ServiceValidationError("Enter the alarm code to disarm")
        await self._async_control("DISARM", code)

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Partially arm the section."""

        await self._async_control("PARTIAL_ARM", code)

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Fully arm the section."""

        await self._async_control("ARM", code)
