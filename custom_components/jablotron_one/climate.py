"""Climate entities for Jablotron thermostats and heating circuits."""

from __future__ import annotations

from typing import Any, ClassVar

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity, heating_control, target_temperature_values

_MODE_TO_HVAC = {
    "STANDBY": HVACMode.OFF,
    "STAND_BY": HVACMode.OFF,
    "OFF": HVACMode.OFF,
    "MANUAL": HVACMode.HEAT,
    "ON": HVACMode.HEAT,
    "SCHEDULED": HVACMode.AUTO,
    "AUTO": HVACMode.AUTO,
}
_HVAC_TO_MODE = {
    HVACMode.OFF: "standby",
    HVACMode.HEAT: "manual",
    HVACMode.AUTO: "scheduled",
}
_HEATING_STATE_TO_ACTION = {
    "HEATING_ON": HVACAction.HEATING,
    "HEATING_OFF": HVACAction.IDLE,
    "HEATING_BLOCKED": HVACAction.IDLE,
}


def _current_temperature_from_sensors(circuit: dict[str, Any]) -> float | None:
    """Extract a temperature reading from the circuit sensor data."""

    sensors = circuit.get("sensors")
    if isinstance(sensors, dict):
        value = sensors.get("tempCurrent")
        if isinstance(value, (int, float)):
            return float(value)
        return None
    if not isinstance(sensors, list):
        return None
    for sensor in sensors:
        if not isinstance(sensor, dict):
            continue
        label = f"{sensor.get('name', '')} {sensor.get('type', '')}".lower()
        if "temp" not in label:
            continue
        value = sensor.get("value")
        if isinstance(value, (int, float)):
            return float(value)
    return None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up thermostat and heating circuit climate entities."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[ClimateEntity] = []

    for service in coordinator.data.get("services", []):
        service_id = str(service.get("service-id", ""))
        service_type = str(service.get("service-type", ""))
        panel = coordinator.data.get("panels", {}).get(service_id, {})
        for device in panel.get("thermostats", []):
            device_id = device.get("object-device-id")
            # Thermometers only measure; sensor.py exposes their temperature.
            if device_id and device.get("type") != "THERMOMETER":
                entities.append(
                    JablotronThermostatClimate(coordinator, service_id, service_type, device)
                )

        heating = coordinator.data.get("devices", {}).get(service_id)
        if heating:
            if heating.get("heating_unit"):
                entities.append(JablotronFuturaClimate(coordinator, service_id, heating))
                continue
            for circuit in heating.get("circuits", []):
                circuit_id = circuit.get("id")
                if circuit_id:
                    entities.append(
                        JablotronCircuitClimate(coordinator, service_id, heating, circuit)
                    )

    async_add_entities(entities)


class JablotronThermostatClimate(JablotronEntity, ClimateEntity):
    """A thermostat from the alarm panel API."""

    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_hvac_modes: ClassVar[list[HVACMode]] = [HVACMode.OFF, HVACMode.HEAT, HVACMode.AUTO]
    _attr_native_temperature_unit = "°C"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        device: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._device_id = device["object-device-id"]
        self._attr_unique_id = f"{DOMAIN}_thermostat_{service_id}_{self._device_id}"
        self._attr_name = device.get("name") or self._device_id
        self._update_from_data()

    def _state(self) -> dict[str, Any]:
        for device in self._panel().get("thermostats", []):
            if device.get("object-device-id") == self._device_id:
                return device.get("state", {})
        return {}

    def _update_from_data(self) -> None:
        state = self._state()
        self._attr_native_current_temperature = state.get("temperature")
        self._attr_native_target_temperature = state.get("temperature-set")
        self._attr_hvac_mode = _MODE_TO_HVAC.get(str(state.get("mode", "")).upper())
        self._attr_hvac_action = _HEATING_STATE_TO_ACTION.get(str(state.get("heating-state")))

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the target temperature."""

        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        await self.coordinator.client.async_control_thermo_device(
            int(self._service_id),
            self._service_type,
            self._device_id,
            temperature=float(temperature),
        )
        await self.coordinator.async_refresh_service(self._service_id)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the thermostat mode."""

        mode = {"OFF": "OFF", "HEAT": "MANUAL", "AUTO": "SCHEDULED"}.get(hvac_mode.value.upper())
        if mode is None:
            return
        await self.coordinator.client.async_control_thermo_device(
            int(self._service_id), self._service_type, self._device_id, heating_mode=mode
        )
        await self.coordinator.async_refresh_service(self._service_id)


class JablotronCircuitClimate(JablotronEntity, ClimateEntity):
    """A circuit of a Volta, Ambienta or compatible heating device."""

    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_hvac_modes: ClassVar[list[HVACMode]] = [HVACMode.OFF, HVACMode.HEAT, HVACMode.AUTO]
    _attr_native_temperature_unit = "°C"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        self._attr_unique_id = f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}"
        self._attr_name = circuit.get("name") or f"Circuit {self._circuit_id}"
        self._update_from_data()

    def _update_from_data(self) -> None:
        circuit = self._circuit()
        self._attr_native_current_temperature = _current_temperature_from_sensors(circuit)
        self._attr_native_target_temperature = circuit.get("tempDesired") or circuit.get(
            "tempManual"
        )
        self._attr_hvac_mode = _MODE_TO_HVAC.get(str(circuit.get("mode", "")).upper())

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the target circuit temperature."""

        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        await self._async_update_circuit(
            target_temperature_values(self._circuit(), float(temperature))
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the circuit mode."""

        mode = _HVAC_TO_MODE.get(hvac_mode)
        if mode:
            await self._async_update_circuit({"mode": mode})


class JablotronFuturaClimate(JablotronEntity, ClimateEntity):
    """Main climate control of a Futura heating unit."""

    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_hvac_modes: ClassVar[list[HVACMode]] = [HVACMode.HEAT, HVACMode.AUTO]
    _attr_native_temperature_unit = "°C"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "FUTURA")))
        self._attr_unique_id = f"{DOMAIN}_futura_{service_id}_climate"
        self._attr_name = str(heating.get("device", {}).get("title") or "Futura")
        self._update_from_data()

    def _update_from_data(self) -> None:
        heating = self._heating()
        properties = (
            heating_control(heating, "control_temperature").get("extended_properties") or {}
        )
        value = properties.get("value")
        self._attr_native_target_temperature = (
            float(value) if isinstance(value, (int, float)) else None
        )
        self._attr_min_temp = float(properties.get("min", 16))
        self._attr_max_temp = float(properties.get("max", 28))

        current: float | None = None
        for periphery in heating.get("peripheries") or []:
            if periphery.get("id") == "fut_temp_indoor":
                reading = (periphery.get("extended_properties") or {}).get("value")
                if isinstance(reading, (int, float)):
                    current = float(reading)
                break
        self._attr_native_current_temperature = current
        mode = str((heating.get("summary") or {}).get("mode", "")).lower()
        self._attr_hvac_mode = HVACMode.AUTO if mode == "scheduled" else HVACMode.HEAT

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the Futura target temperature."""

        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        await self._async_control_heating_unit(
            {"mode": "manual", "manual": {"temperature": float(temperature)}}
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Switch between manual and scheduled mode."""

        command_id = "mode_scheduled" if hvac_mode == HVACMode.AUTO else "mode_manual"
        await self._async_control_heating_unit({"commands": [{"id": command_id}]})
