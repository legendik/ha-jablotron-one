"""Programmable gate and Futura setting switches for Jablotron One."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity

# Futura settings.extended_properties keys that toggle between "enabled" and "disabled".
FUTURA_SETTING_SWITCHES = {
    "radon_protection": ("Radon protection", "mdi:radioactive"),
    "heating": ("Heating", "mdi:radiator"),
    "cooling": ("Cooling", "mdi:snowflake"),
    "bypass": ("Bypass", "mdi:valve"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up programmable gate and Futura setting switches."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[SwitchEntity] = []

    for service in coordinator.data.get("services", []):
        service_id = str(service.get("service-id", ""))
        service_type = str(service.get("service-type", ""))
        panel = coordinator.data.get("panels", {}).get(service_id, {})
        for gate in panel.get("gates", []):
            component_id = gate.get("cloud-component-id")
            if component_id:
                entities.append(
                    JablotronPgSwitch(coordinator, service_id, service_type, gate, component_id)
                )

    for service_id, heating in coordinator.data.get("devices", {}).items():
        if not heating.get("heating_unit"):
            continue
        settings = (heating.get("device") or {}).get("settings") or {}
        present = settings.get("extended_properties") or {}
        for key, (name, icon) in FUTURA_SETTING_SWITCHES.items():
            if key in present:
                entities.append(
                    JablotronFuturaSettingSwitch(coordinator, service_id, heating, key, name, icon)
                )

    async_add_entities(entities)


class JablotronPgSwitch(JablotronEntity, SwitchEntity):
    """A programmable gate exposed as a switch."""

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        gate: dict[str, Any],
        component_id: str,
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._component_id = component_id
        self._can_control = gate.get("can-control", True) is not False
        self._attr_unique_id = f"{DOMAIN}_pg_{service_id}_{component_id}"
        self._attr_name = gate.get("name") or f"PG {component_id}"
        self._update_from_data()

    def _update_from_data(self) -> None:
        self._attr_is_on = self._panel().get("gate_states", {}).get(self._component_id) == "ON"

    async def _async_set_state(self, state: str) -> None:
        if not self._can_control:
            raise ServiceValidationError(f"{self._attr_name} cannot be controlled by this account")
        await self.coordinator.client.async_control_component(
            int(self._service_id),
            self._service_type,
            self._component_id,
            "CONTROL-PG",
            state,
        )
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the programmable gate on."""

        await self._async_set_state("ON")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the programmable gate off."""

        await self._async_set_state("OFF")


class JablotronFuturaSettingSwitch(JablotronEntity, SwitchEntity):
    """An enabled/disabled Futura setting from settings.extended_properties."""

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        key: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "FUTURA")))
        self._key = key
        self._attr_unique_id = f"{DOMAIN}_{service_id}_futura_{key}_switch"
        self._attr_name = name
        self._attr_icon = icon
        self._update_from_data()

    def _update_from_data(self) -> None:
        settings = (self._heating().get("device") or {}).get("settings") or {}
        value = (settings.get("extended_properties") or {}).get(self._key)
        self._attr_is_on = value == "enabled" if value else None

    async def _async_set(self, value: str) -> None:
        await self.coordinator.client.async_set_heating_unit(
            self._service_id,
            self._namespace,
            self._namespace,
            {"settings": {"extended_properties": {self._key: value}}},
        )
        await self.coordinator.async_refresh_service(self._service_id)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the setting."""

        await self._async_set("enabled")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the setting."""

        await self._async_set("disabled")
