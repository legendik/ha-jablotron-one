"""Number entities for Jablotron heating circuits."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import JablotronOneCoordinator
from .device import JablotronEntity, heating_control, target_temperature_values

NUMBER_DEFINITIONS = {
    "target_temperature": {
        "field": "tempDesired",
        "name": "Temperature",
        "min": 5.0,
        "max": 35.0,
        "step": 0.5,
        "bounds": "circuit",
    },
    "comfort_temperature": {
        "field": "tempComfort",
        "name": "Comfort temperature",
        "min": 5.0,
        "max": 35.0,
        "step": 0.5,
        "bounds": "circuit",
    },
    "eco_temperature": {
        "field": "tempEco",
        "name": "Eco temperature",
        "min": 5.0,
        "max": 35.0,
        "step": 0.5,
        "bounds": "circuit",
    },
    "hysteresis": {
        "field": "tempHysteresis",
        "name": "Hysteresis",
        "min": 0.1,
        "max": 10.0,
        "step": 0.1,
        "bounds": "default",
    },
    "floor_hysteresis": {
        "field": "floorHysteresis",
        "name": "Floor hysteresis",
        "min": 0.1,
        "max": 5.0,
        "step": 0.1,
        "bounds": "default",
    },
    "floor_temperature_limit": {
        "field": "thresholdSetpoint",
        "name": "Max floor temperature",
        "min": 0.0,
        "max": 99.0,
        "step": 0.5,
        "bounds": "water",
    },
    "water_temperature_max": {
        "field": "tempWaterMax",
        "name": "Max water temperature",
        "min": 20.0,
        "max": 70.0,
        "step": 1.0,
        "bounds": "default",
    },
    "equitherm_slope": {
        "field": "equithermSlope",
        "name": "Equitherm slope",
        "min": 0.0,
        "max": 2.0,
        "step": 0.1,
        "bounds": "default",
    },
    "equitherm_offset": {
        "field": "equithermOffset",
        "name": "Equitherm offset",
        "min": -10.0,
        "max": 10.0,
        "step": 0.5,
        "bounds": "default",
    },
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up circuit number entities."""

    coordinator: JablotronOneCoordinator = entry.runtime_data
    entities: list[JablotronCircuitNumber] = []

    for service_id, heating in coordinator.data.get("devices", {}).items():
        if heating.get("heating_unit"):
            for control_id, manual_field in (
                ("control_temperature", "temperature"),
                ("control_fan_power", "fan_power"),
            ):
                control = heating_control(heating, control_id)
                if control.get("id"):
                    entities.append(
                        JablotronHeatingUnitNumber(
                            coordinator, service_id, heating, control, manual_field
                        )
                    )
            continue
        for circuit in heating.get("circuits", []):
            circuit_id = circuit.get("id")
            if not circuit_id:
                continue
            disabled = circuit.get("controlDisabledFields") or []
            for key, definition in NUMBER_DEFINITIONS.items():
                field = str(definition["field"])
                # Device families expose different field sets: Ambienta has no equitherm,
                # Delta circuits have no equitherm either. Never create an entity whose
                # value is unknown because the field is absent or read-only.
                if field not in circuit or field in disabled:
                    continue
                entities.append(
                    JablotronCircuitNumber(
                        coordinator, service_id, heating, circuit, key, definition
                    )
                )

    async_add_entities(entities)


class JablotronCircuitNumber(JablotronEntity, NumberEntity):
    """A writable numeric circuit setting."""

    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        circuit: dict[str, Any],
        key: str,
        definition: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "")))
        self._circuit_id = str(circuit["id"])
        self._key = key
        self._field = str(definition["field"])
        self._attr_unique_id = f"{DOMAIN}_circuit_{service_id}_{self._circuit_id}_{key}"
        circuit_name = circuit.get("name") or f"Circuit {self._circuit_id}"
        if circuit.get("type") == "dhw":
            circuit_name = "Water"
        self._attr_name = f"{circuit_name} {definition['name']}"

        bounds = definition.get("bounds", "default")
        if bounds == "circuit":
            minimum = circuit.get("tempMin", definition["min"])
            maximum = circuit.get("tempMax", definition["max"])
        elif bounds == "water":
            minimum = circuit.get("tempWaterMin", definition["min"])
            maximum = circuit.get("tempWaterMax", definition["max"])
        else:
            minimum, maximum = definition["min"], definition["max"]
        self._attr_native_min_value = float(minimum)
        self._attr_native_max_value = float(maximum)
        self._attr_native_step = float(definition["step"])
        self._update_from_data()

    def _update_from_data(self) -> None:
        value = self._circuit().get(self._field)
        self._attr_native_value = float(value) if isinstance(value, (int, float)) else None

    async def async_set_native_value(self, value: float) -> None:
        """Write the value to the circuit."""

        if self._key == "target_temperature":
            await self._async_update_circuit(target_temperature_values(self._circuit(), value))
        else:
            await self._async_update_circuit({self._field: value})


class JablotronHeatingUnitNumber(JablotronEntity, NumberEntity):
    """A numeric manual control of a Futura heating unit."""

    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: JablotronOneCoordinator,
        service_id: str,
        heating: dict[str, Any],
        control: dict[str, Any],
        manual_field: str,
    ) -> None:
        super().__init__(coordinator, service_id, str(heating.get("service-type", "FUTURA")))
        self._control_id = str(control["id"])
        self._manual_field = manual_field
        properties = control.get("extended_properties") or {}
        self._attr_unique_id = f"{DOMAIN}_futura_{service_id}_{self._control_id}"
        self._attr_name = control.get("title") or self._control_id
        self._attr_native_min_value = float(properties.get("min", 0))
        self._attr_native_max_value = float(properties.get("max", 10))
        self._attr_native_step = float(properties.get("step", 1))
        self._update_from_data()

    def _update_from_data(self) -> None:
        control = heating_control(self._heating(), self._control_id)
        value = (control.get("extended_properties") or {}).get("value")
        self._attr_native_value = float(value) if isinstance(value, (int, float)) else None

    async def async_set_native_value(self, value: float) -> None:
        """Apply the manual value through setDevice.json."""

        await self._async_control_heating_unit(
            {"mode": "manual", "manual": {self._manual_field: value}}
        )
