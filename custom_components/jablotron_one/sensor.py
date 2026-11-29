"""Sensor entities for Jablotron One."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .climate import _current_temperature_from_sensors
from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity

DEVICE_VALUES = {
    "tempPrimaryDesired": ("Water setpoint", SensorDeviceClass.TEMPERATURE, "°C"),
    "tempPrimary": ("Water temperature", SensorDeviceClass.TEMPERATURE, "°C"),
    "tempReturn": ("Water return", SensorDeviceClass.TEMPERATURE, "°C"),
    "tempOutside": ("Outdoor temperature", SensorDeviceClass.TEMPERATURE, "°C"),
    "pressure": ("Pressure", SensorDeviceClass.PRESSURE, "bar"),
}

CIRCUIT_VALUES = {
    "tempOutside": ("Outdoor temperature", SensorDeviceClass.TEMPERATURE, "°C"),
    "tempInput": ("Water input", SensorDeviceClass.TEMPERATURE, "°C"),
    "tempReturn": ("Water return", SensorDeviceClass.TEMPERATURE, "°C"),
    "pumpPower": ("Pump power", None, "%"),
    "heatingPower": ("Heating power", None, "%"),
    "humidity": ("Humidity", SensorDeviceClass.HUMIDITY, "%"),
    "co2": ("CO2", SensorDeviceClass.CO2, "ppm"),
}


# Values shown in MyJablotron's Futura "Informace o zařízení" screens.
FUTURA_DETAIL_VALUES: dict[str, tuple[str, tuple[str, ...], Any, str | None]] = {
    "outdoor_air_temperature": (
        "Outdoor air temperature",
        ("details", "schema", "ambient", "temp"),
        SensorDeviceClass.TEMPERATURE,
        "°C",
    ),
    "outdoor_air_humidity": (
        "Outdoor air humidity",
        ("details", "schema", "ambient", "humidity"),
        SensorDeviceClass.HUMIDITY,
        "%",
    ),
    "supply_air_temperature": (
        "Supply air temperature",
        ("details", "schema", "fresh", "temp"),
        SensorDeviceClass.TEMPERATURE,
        "°C",
    ),
    "supply_air_humidity": (
        "Supply air humidity",
        ("details", "schema", "fresh", "humidity"),
        SensorDeviceClass.HUMIDITY,
        "%",
    ),
    "extract_air_temperature": (
        "Extract air temperature",
        ("details", "schema", "indoor", "temp"),
        SensorDeviceClass.TEMPERATURE,
        "°C",
    ),
    "extract_air_humidity": (
        "Extract air humidity",
        ("details", "schema", "indoor", "humidity"),
        SensorDeviceClass.HUMIDITY,
        "%",
    ),
    "exhaust_air_temperature": (
        "Exhaust air temperature",
        ("details", "schema", "waste", "temp"),
        SensorDeviceClass.TEMPERATURE,
        "°C",
    ),
    "exhaust_air_humidity": (
        "Exhaust air humidity",
        ("details", "schema", "waste", "humidity"),
        SensorDeviceClass.HUMIDITY,
        "%",
    ),
    "filter_health": ("Filter clogging", ("summary", "filter_health"), None, "%"),
    "device_consumption": ("Unit power consumption", ("summary", "device_consumption"), None, "W"),
    "heating_consumption": (
        "Heating consumption",
        ("summary", "temperature_adjustments_consumption"),
        None,
        "W",
    ),
    "recovered_energy": (
        "Recovered thermal energy",
        ("summary", "heating_recovered_current"),
        None,
        "W",
    ),
    "supply_fan_speed": (
        "Supply fan speed",
        ("details", "schema", "fan_power_in", "value"),
        None,
        "RPM",
    ),
    "supply_fan_power": (
        "Supply fan power",
        ("details", "schema", "fan_power_in", "sub"),
        None,
        "%",
    ),
    "extract_fan_speed": (
        "Extract fan speed",
        ("details", "schema", "fan_power_out", "value"),
        None,
        "RPM",
    ),
    "extract_fan_power": (
        "Extract fan power",
        ("details", "schema", "fan_power_out", "sub"),
        None,
        "%",
    ),
    "drying_servo": ("Drying servo", ("summary", "current_servo_drying"), None, None),
    "bypass_servo": ("Bypass servo", ("summary", "current_servo_bypass"), None, None),
    "last_synced": (
        "Last settings synchronization",
        ("settings", "last_synced"),
        SensorDeviceClass.TIMESTAMP,
        None,
    ),
    "device_data_updated": (
        "Device data updated",
        ("time_updated",),
        SensorDeviceClass.TIMESTAMP,
        None,
    ),
    "cloud_status": ("Cloud connection", ("details", "cloud", "status"), None, None),
    "cooling_enabled": ("Cooling", ("settings", "extended_properties", "cooling"), None, None),
    "heating_enabled": ("Heating", ("settings", "extended_properties", "heating"), None, None),
    "bypass_setting": ("Bypass", ("settings", "extended_properties", "bypass"), None, None),
    "radon_protection": (
        "Radon protection",
        ("settings", "extended_properties", "radon_protection"),
        None,
        None,
    ),
    "technical_access": ("Technical access", ("settings", "technical_access"), None, None),
    "hardware_revision": ("Hardware revision", ("details", "hw_revision"), None, None),
    "firmware_version": ("Firmware version", ("details", "fw_version"), None, None),
}
for _level in range(5):
    FUTURA_DETAIL_VALUES[f"airflow_{_level + 1}"] = (
        f"Airflow level {_level + 1}",
        ("summary", "airflow", _level),
        None,
        "m³/h",
    )


JLT_INFO_VALUES: dict[str, tuple[str, tuple[str, ...]]] = {
    "connection_status": ("Connection status", ("connection", "status")),
    "connection_type": ("Connection type", ("connection", "type")),
    "connection_time": ("Last cloud contact", ("connection", "time")),
    "event_errors": ("Error events", ("info", "eventCounts", "errors")),
    "event_warnings": ("Warning events", ("info", "eventCounts", "warnings")),
    "maintenance_info": ("Maintenance info", ("info", "maintenanceInfo")),
    "installer_access": ("Installer access", ("settings", "installerAccessType")),
    "device_role": ("Account role", ("me", "role")),
    "regulation_strategy": ("Regulation strategy", ("regulationStrategy", "active")),
}


def _nested_value(data: Any, path: tuple[str | int, ...]) -> Any:
    """Return a nested value from dicts/lists using a path."""

    value = data
    for part in path:
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and isinstance(part, int) and -len(value) < part < len(value):
            value = value[part]
        else:
            return None
    return value


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Jablotron One sensors."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[SensorEntity] = []

    for service in coordinator.data.get("services", []):
        service_id = str(service.get("service-id", ""))
        service_type = str(service.get("service-type", ""))
        panel = coordinator.data.get("panels", {}).get(service_id, {})
        for device in panel.get("thermostats", []):
            if device.get("object-device-id"):
                entities.append(
                    JablotronThermoTemperatureSensor(coordinator, service_id, service_type, device)
                )

    for service_id, heating in coordinator.data.get("devices", {}).items():
        service_type = str(heating.get("service-type", ""))
        # Ambienta is a water heater; its seasonal "Active modes" value is not useful
        # there and was the source of a confusing entity in the UI.
        if service_type != "AMBIENTA":
            entities.append(JablotronActiveModesSensor(coordinator, service_id, service_type))

        if heating.get("heating_unit"):
            for key, (name, path, device_class, unit) in FUTURA_DETAIL_VALUES.items():
                entities.append(
                    JablotronFuturaDetailSensor(
                        coordinator, service_id, service_type, key, name, path, device_class, unit
                    )
                )
            for periphery in heating.get("peripheries") or []:
                properties = periphery.get("extended_properties") or {}
                value = properties.get("value")
                if not isinstance(value, (int, float)):
                    continue
                entities.append(JablotronFuturaSensor(coordinator, service_id, heating, periphery))
            for room_id, schedule in (heating.get("schedules") or {}).items():
                if _nested_value(schedule, ("schedule", 0, "default")):
                    entities.append(
                        JablotronScheduleSensor(
                            coordinator,
                            service_id,
                            service_type,
                            f"futura_{room_id}_default",
                            "Default program",
                            room_id=room_id,
                        )
                    )
                entities.append(
                    JablotronFullScheduleSensor(
                        coordinator,
                        service_id,
                        service_type,
                        f"futura_{room_id}_schedule_data",
                        f"Room {room_id} weekly schedule",
                        room_id=room_id,
                    )
                )
            continue

        device = heating.get("device") or {}
        for key, (name, path) in JLT_INFO_VALUES.items():
            if _nested_value(device, path) is not None:
                entities.append(
                    JablotronJltInfoSensor(coordinator, service_id, service_type, key, name, path)
                )
        operational = device.get("info", {}).get("operationalData", {})
        for key, (name, device_class, unit) in DEVICE_VALUES.items():
            value = operational.get(key)
            if isinstance(value, (int, float)):
                entities.append(
                    JablotronDeviceValueSensor(
                        coordinator, service_id, service_type, key, name, device_class, unit
                    )
                )

        for circuit in heating.get("circuits", []):
            if not circuit.get("id"):
                continue
            circuit_id = str(circuit["id"])
            summary = circuit.get("scheduleSummary") or {}
            for field, name in (
                ("currentMode", "Current schedule mode"),
                ("nextMode", "Next schedule mode"),
                ("defaultMode", "Default schedule mode"),
            ):
                if summary.get(field):
                    entities.append(
                        JablotronScheduleSensor(
                            coordinator,
                            service_id,
                            service_type,
                            f"circuit_{circuit_id}_{field}",
                            f"{circuit.get('name') or circuit_id} {name}",
                            circuit_id=circuit_id,
                            field=field,
                        )
                    )
            entities.append(
                JablotronFullScheduleSensor(
                    coordinator,
                    service_id,
                    service_type,
                    f"circuit_{circuit_id}_schedule_data",
                    f"{circuit.get('name') or circuit_id} weekly schedule",
                    circuit_id=circuit_id,
                )
            )
            sensors = circuit.get("sensors") or {}
            if (
                service_type in {"VOLTA", "TCU"}
                and isinstance(sensors, dict)
                and isinstance(sensors.get("tempInput"), (int, float))
                and isinstance(sensors.get("tempReturn"), (int, float))
            ):
                entities.append(
                    JablotronCircuitDeltaSensor(coordinator, service_id, heating, circuit)
                )
            if _current_temperature_from_sensors(circuit) is not None:
                entities.append(
                    JablotronCircuitTemperatureSensor(coordinator, service_id, heating, circuit)
                )
            if isinstance(sensors, dict):
                for key, (name, device_class, unit) in CIRCUIT_VALUES.items():
                    value = sensors.get(key)
                    if isinstance(value, (int, float)):
                        entities.append(
                            JablotronCircuitValueSensor(
                                coordinator,
                                service_id,
                                heating,
                                circuit,
                                key,
                                name,
                                device_class,
                                unit,
                            )
                        )

    async_add_entities(entities)


class JablotronThermoTemperatureSensor(JablotronEntity, SensorEntity):
    """Temperature measured by a panel thermostat or thermometer."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "°C"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        device: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._device_id = device["object-device-id"]
        self._attr_unique_id = f"{DOMAIN}_thermo_{service_id}_{self._device_id}_temperature"
        self._attr_name = device.get("name") or self._device_id
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = None
        for device in self._panel().get("thermostats", []):
            if device.get("object-device-id") == self._device_id:
                value = device.get("state", {}).get("temperature")
        self._attr_native_value = float(value) if isinstance(value, (int, float)) else None


class JablotronActiveModesSensor(JablotronEntity, SensorEntity):
    """Comma-separated list of currently active device modes."""

    _attr_icon = "mdi:list-status"

    def __init__(
        self, coordinator: JablotronOneCoordinator, service_id: str, service_type: str
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._attr_unique_id = f"{DOMAIN}_device_{service_id}_active_modes"
        self._attr_name = "Active modes"
        self._update_from_data()

    def _update_from_data(self) -> None:
        mode = self._heating().get("mode", {})
        active = mode.get("active") if isinstance(mode, dict) else None
        if isinstance(active, list):
            self._attr_native_value = ", ".join(str(item) for item in active)
        else:
            self._attr_native_value = active if active else None


class JablotronDeviceValueSensor(JablotronEntity, SensorEntity):
    """A numeric value from the device operational data."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        key: str,
        name: str,
        device_class: SensorDeviceClass | None,
        unit: str,
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._key = key
        self._attr_unique_id = f"{DOMAIN}_device_{service_id}_{key}"
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._update_from_data()

    def _update_from_data(self) -> None:
        device = self._heating().get("device") or {}
        value = device.get("info", {}).get("operationalData", {}).get(self._key)
        self._attr_native_value = float(value) if isinstance(value, (int, float)) else None


class JablotronCircuitTemperatureSensor(JablotronEntity, SensorEntity):
    """Measured temperature reported by a circuit sensor."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "°C"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        self._attr_unique_id = f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}_temperature"
        circuit_name = circuit.get("name") or f"Circuit {self._circuit_id}"
        self._attr_name = f"{circuit_name} temperature"
        self._update_from_data()

    def _update_from_data(self) -> None:
        self._attr_native_value = _current_temperature_from_sensors(self._circuit())


class JablotronCircuitValueSensor(JablotronEntity, SensorEntity):
    """A numeric value from a circuit sensor dictionary."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
        key: str,
        name: str,
        device_class: SensorDeviceClass | None,
        unit: str,
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        self._key = key
        circuit_name = (
            "Water" if circuit.get("type") == "dhw" else (circuit.get("name") or self._circuit_id)
        )
        self._attr_unique_id = f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}_{key}"
        self._attr_name = f"{circuit_name} {name}"
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._update_from_data()

    def _update_from_data(self) -> None:
        sensors = self._circuit().get("sensors") or {}
        value = sensors.get(self._key) if isinstance(sensors, dict) else None
        self._attr_native_value = float(value) if isinstance(value, (int, float)) else None


class JablotronCircuitDeltaSensor(JablotronEntity, SensorEntity):
    """Supply minus return water temperature of one circuit."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "K"
    _attr_icon = "mdi:thermometer-lines"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        circuit_name = circuit.get("name") or f"Circuit {self._circuit_id}"
        self._attr_unique_id = (
            f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}_supply_return_delta"
        )
        self._attr_name = f"{circuit_name} supply/return delta"
        self._update_from_data()

    def _update_from_data(self) -> None:
        sensors = self._circuit().get("sensors") or {}
        supply = sensors.get("tempInput") if isinstance(sensors, dict) else None
        return_temp = sensors.get("tempReturn") if isinstance(sensors, dict) else None
        if isinstance(supply, (int, float)) and isinstance(return_temp, (int, float)):
            self._attr_native_value = round(float(supply) - float(return_temp), 1)
        else:
            self._attr_native_value = None


class JablotronFuturaSensor(JablotronEntity, SensorEntity):
    """A periphery sensor reported by a Futura heating unit."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        periphery: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "FUTURA")))
        self._periphery_id = str(periphery["id"])
        properties = periphery.get("extended_properties") or {}
        self._attr_unique_id = f"{DOMAIN}_futura_{service_id}_{self._periphery_id}"
        self._attr_name = periphery.get("title") or self._periphery_id
        self._attr_native_unit_of_measurement = properties.get("units")
        sensor_type = str(periphery.get("type", ""))
        if sensor_type == "sensor_temperature":
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
        elif sensor_type == "sensor_humidity":
            self._attr_device_class = SensorDeviceClass.HUMIDITY
        elif sensor_type == "sensor_co2":
            self._attr_device_class = SensorDeviceClass.CO2
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = None
        for periphery in self._heating().get("peripheries") or []:
            if str(periphery.get("id")) == self._periphery_id:
                value = (periphery.get("extended_properties") or {}).get("value")
                break
        self._attr_native_value = float(value) if isinstance(value, (int, float)) else None


class JablotronScheduleSensor(JablotronEntity, SensorEntity):
    """Current, next or default schedule mode of a circuit, or a Futura room's default program."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        key: str,
        name: str,
        *,
        circuit_id: str = "",
        field: str = "",
        room_id: str | None = None,
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._circuit_id = circuit_id
        self._field = field
        self._room_id = room_id
        self._attr_unique_id = f"{DOMAIN}_{service_id}_{key}"
        self._attr_name = name
        self._update_from_data()

    def _update_from_data(self) -> None:
        if self._room_id is None:
            value = (self._circuit().get("scheduleSummary") or {}).get(self._field)
        else:
            value = _nested_value(
                self._heating().get("schedules"), (self._room_id, "schedule", 0, "default")
            )
        self._attr_native_value = str(value) if value else None


class JablotronFullScheduleSensor(JablotronEntity, SensorEntity):
    """Expose a full weekly schedule of a circuit or Futura room as entity attributes."""

    _attr_icon = "mdi:calendar-month"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        key: str,
        name: str,
        *,
        circuit_id: str = "",
        room_id: str | None = None,
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._circuit_id = circuit_id
        self._room_id = room_id
        self._attr_unique_id = f"{DOMAIN}_{service_id}_{key}"
        self._attr_name = name
        self._update_from_data()

    def _update_from_data(self) -> None:
        if self._room_id is None:
            schedule = self._circuit().get("_schedule")
        else:
            schedule = (self._heating().get("schedules") or {}).get(self._room_id)

        attributes: dict[str, Any] = {}
        if isinstance(schedule, dict):
            attributes.update(schedule)
        elif isinstance(schedule, list):
            attributes["entries"] = schedule
        self._attr_extra_state_attributes = attributes
        self._attr_native_value = "configured" if attributes else None


class JablotronFuturaDetailSensor(JablotronEntity, SensorEntity):
    """Futura device-information value from getDevice.json."""

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        key: str,
        name: str,
        path: tuple[str | int, ...],
        device_class: Any,
        unit: str | None,
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._path = path
        self._attr_unique_id = f"{DOMAIN}_{service_id}_futura_{key}"
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = SensorStateClass.MEASUREMENT if unit else None
        # The cloud sends raw floats such as 68.01708984375 %.
        if device_class == SensorDeviceClass.HUMIDITY:
            self._attr_suggested_display_precision = 0
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = _nested_value(self._heating().get("device") or {}, self._path)
        if self._path[-1] in {"current_servo_drying", "current_servo_bypass"}:
            self._attr_native_value = "open" if value else "closed"
        elif self._path[-1] in {"last_synced", "time_updated", "updated"} and isinstance(
            value, (int, float)
        ):
            self._attr_native_value = datetime.fromtimestamp(value, UTC)
        elif isinstance(value, (int, float)):
            self._attr_native_value = float(value)
        elif isinstance(value, str):
            self._attr_native_value = value
        else:
            self._attr_native_value = None


class JablotronJltInfoSensor(JablotronEntity, SensorEntity):
    """Diagnostic value from a clientJLT device root."""

    _attr_icon = "mdi:information-outline"

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        service_type: str,
        key: str,
        name: str,
        path: tuple[str, ...],
    ) -> None:
        super().__init__(coordinator, service_id, service_type)
        self._path = path
        self._attr_unique_id = f"{DOMAIN}_{service_id}_device_{key}"
        self._attr_name = name
        self._attr_device_class = SensorDeviceClass.TIMESTAMP if key == "connection_time" else None
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = _nested_value(self._heating().get("device") or {}, self._path)
        if self._attr_device_class == SensorDeviceClass.TIMESTAMP:
            self._attr_native_value = (
                datetime.fromisoformat(value) if isinstance(value, str) else None
            )
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            self._attr_native_value = value
        elif isinstance(value, (str, bool)):
            self._attr_native_value = str(value)
        else:
            self._attr_native_value = None
