"""Select entities for Jablotron heating devices."""

from __future__ import annotations

from typing import Any, ClassVar

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity, heating_control

DEVICE_MODES = ["auto", "winter", "summer", "standby"]
CIRCUIT_MODES = ["manual", "scheduled", "standby"]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up heating device select entities."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[SelectEntity] = []

    for service_id, heating in coordinator.data.get("devices", {}).items():
        service_type = str(heating.get("service-type", ""))
        if heating.get("heating_unit"):
            if heating_control(heating, "control_humidity").get("id"):
                entities.append(
                    JablotronHeatingUnitSelect(coordinator, service_id, heating, "humidity")
                )
            entities.append(JablotronHeatingUnitSelect(coordinator, service_id, heating, "mode"))
            continue
        # Ambienta is a water heater; its useful controls are the circuit regulation
        # type and temperature, not the seasonal device mode.
        if service_type != "AMBIENTA":
            entities.append(
                JablotronDeviceModeSelect(coordinator, service_id, service_type, heating)
            )
        for circuit in heating.get("circuits", []):
            if circuit.get("id"):
                entities.append(
                    JablotronCircuitModeSelect(coordinator, service_id, heating, circuit)
                )
                entities.append(
                    JablotronRegulationTypeSelect(coordinator, service_id, heating, circuit)
                )

    async_add_entities(entities)


class JablotronDeviceModeSelect(JablotronEntity, SelectEntity):
    """Desired mode of the whole heating device."""

    _attr_options: ClassVar[list[str]] = DEVICE_MODES
    _attr_translation_key = "device_mode"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        heating: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._attr_unique_id = f"{DOMAIN}_device_{service_id}_mode"
        self._update_from_data()

    def _update_from_data(self) -> None:
        mode = self._heating().get("mode", {})
        value = mode.get("desired") if isinstance(mode, dict) else None
        if not value and isinstance(mode, dict):
            active = mode.get("active")
            if isinstance(active, list) and active:
                value = active[0]
        self._attr_current_option = str(value).lower() if value else None

    async def async_select_option(self, option: str) -> None:
        """Set the desired device mode."""

        await self.coordinator.client.async_set_mode(self._service_id, self._namespace, option)
        await self.coordinator.async_refresh_service(self._service_id)


class JablotronCircuitModeSelect(JablotronEntity, SelectEntity):
    """Mode of one heating circuit."""

    _attr_options: ClassVar[list[str]] = CIRCUIT_MODES
    _attr_translation_key = "circuit_mode"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        self._attr_unique_id = f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}_mode"
        circuit_name = circuit.get("name") or f"Circuit {self._circuit_id}"
        self._attr_name = f"{circuit_name} mode"
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = self._circuit().get("mode")
        self._attr_current_option = str(value).lower() if value else None

    async def async_select_option(self, option: str) -> None:
        """Set the circuit mode."""

        await self._async_update_circuit({"mode": option})


class JablotronRegulationTypeSelect(JablotronEntity, SelectEntity):
    """Regulation strategy of one heating circuit."""

    _attr_translation_key = "regulation_type"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        self._attr_unique_id = f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}_regulation_type"
        circuit_name = (
            "Water" if circuit.get("type") == "dhw" else (circuit.get("name") or self._circuit_id)
        )
        self._attr_name = f"{circuit_name} regulation type"

        device = heating.get("device") or {}
        device_sub_type = str(device.get("info", {}).get("deviceType", "")).upper()
        current = str(circuit.get("regulationType", "")).lower()

        if device_sub_type == "VOLTAE":
            # MyJablotron offers exactly these two strategies for the Delta controller.
            self._attr_options = ["constant_floor", "constant_air"]
        elif device_sub_type == "AMBIENTA":
            provided = heating.get("regulationStrategy", {}).get("provided", [])
            if isinstance(provided, list) and provided:
                self._attr_options = [str(item).lower() for item in provided]
            else:
                self._attr_options = ["intelligent", "economy", "comfort", "fast_heating"]
        elif device_sub_type == "VOLTAL" or current in ("equitherm", "spatial", "constant"):
            # App logic for the boiler: equitherm + spatial, plus constant when already selected.
            self._attr_options = ["equitherm", "spatial"]
            if current == "constant":
                self._attr_options.insert(0, "constant")
        else:
            self._attr_options = [current] if current else []
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = self._circuit().get("regulationType")
        self._attr_current_option = str(value).lower() if value else None

    async def async_select_option(self, option: str) -> None:
        """Set the circuit regulation type."""

        await self._async_update_circuit({"regulationType": option})


class JablotronHeatingUnitSelect(JablotronEntity, SelectEntity):
    """Humidity or mode selector of a Futura heating unit."""

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        kind: str,
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "FUTURA")))
        self._kind = kind
        self._attr_unique_id = f"{DOMAIN}_futura_{service_id}_{kind}"
        self._attr_translation_key = "humidity_mode" if kind == "humidity" else "operating_mode"
        if kind == "humidity":
            control = heating_control(heating, "control_humidity")
            options = (control.get("extended_properties") or {}).get("options") or []
            self._attr_options = [str(item.get("id")) for item in options if item.get("id")]
        else:
            self._attr_options = ["manual", "scheduled"]
        self._update_from_data()

    def _update_from_data(self) -> None:
        heating = self._heating()
        if self._kind == "humidity":
            control = heating_control(heating, "control_humidity")
            value = (control.get("extended_properties") or {}).get("value")
        else:
            value = (heating.get("summary") or {}).get("mode")
        self._attr_current_option = str(value).lower() if value else None

    async def async_select_option(self, option: str) -> None:
        """Apply the selection through setDevice.json."""

        if self._kind == "humidity":
            await self._async_control_heating_unit(
                {"mode": "manual", "manual": {"humidity": option}}
            )
        else:
            command_id = "mode_manual" if option == "manual" else "mode_scheduled"
            await self._async_control_heating_unit({"commands": [{"id": command_id}]})
