"""Shared device metadata and base entity for Jablotron One."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, PANEL_SERVICE_TYPES
from .coordinator import JablotronOneCoordinator


def build_device_info(
    coordinator: JablotronOneCoordinator,
    service_id: str,
    service_type: str,
    *,
    title: str | None = None,
) -> DeviceInfo:
    """Build DeviceInfo enriched with data from serviceInformationGet / device info."""

    service_info = coordinator.data.get("service-info", {}).get(service_id, {}) or {}
    service_device = service_info.get("device", {}) or {}
    heating = coordinator.data.get("devices", {}).get(service_id, {}) or {}
    jlt_info = (heating.get("device") or {}).get("info", {}) or {}

    kind = "panel" if service_type in PANEL_SERVICE_TYPES else "device"
    name = (
        title
        or service_device.get("service-name")
        or (heating.get("device") or {}).get("title")
        or f"Jablotron {service_type} {service_id}"
    )
    model = (
        service_device.get("model-name")
        or jlt_info.get("deviceType")
        or service_device.get("family")
    )
    sw_version = service_device.get("firmware") or jlt_info.get("firmwareVersion")
    hw_version = jlt_info.get("hardwareVersion")
    serial_number = jlt_info.get("serialNumber") or service_device.get("registration-key")

    data: dict[str, Any] = {
        "identifiers": {(DOMAIN, f"{kind}_{service_id}")},
        "manufacturer": MANUFACTURER,
        "name": str(name),
    }
    if model:
        data["model"] = str(model)
    if sw_version:
        data["sw_version"] = str(sw_version)
    if hw_version:
        data["hw_version"] = str(hw_version)
    if serial_number:
        data["serial_number"] = str(serial_number)
    return DeviceInfo(**data)


def heating_control(heating: dict[str, Any], control_id: str) -> dict[str, Any]:
    """Return one control definition from a Futura heating unit."""

    for control in heating.get("controls") or []:
        if control.get("id") == control_id:
            return control
    return {}


def target_temperature_values(circuit: dict[str, Any], temperature: float) -> dict[str, Any]:
    """Circuit fields to write for a new target temperature."""

    # Manual mode regulates on tempManual, so it must change together with tempDesired.
    if str(circuit.get("mode", "")).lower() == "manual":
        return {"tempDesired": temperature, "tempManual": temperature}
    return {"tempDesired": temperature}


class JablotronEntity(CoordinatorEntity[JablotronOneCoordinator]):
    """Entity bound to one Jablotron cloud service; optionally to one of its circuits."""

    _attr_has_entity_name = True
    _circuit_id = ""

    def __init__(
        self, coordinator: JablotronOneCoordinator, service_id: str, service_type: str
    ) -> None:
        super().__init__(coordinator)
        self._service_id = service_id
        self._service_type = service_type
        self._attr_device_info = build_device_info(coordinator, service_id, service_type)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_data()
        super()._handle_coordinator_update()

    def _update_from_data(self) -> None:
        """Copy the latest coordinator data into the entity attributes."""

    def _panel(self) -> dict[str, Any]:
        return self.coordinator.data.get("panels", {}).get(self._service_id, {})

    def _heating(self) -> dict[str, Any]:
        return self.coordinator.data.get("devices", {}).get(self._service_id, {})

    @property
    def _namespace(self) -> str:
        return str(self._heating().get("namespace", ""))

    def _circuit(self) -> dict[str, Any]:
        for circuit in self._heating().get("circuits") or []:
            if str(circuit.get("id")) == self._circuit_id:
                return circuit
        return {}

    async def _async_update_circuit(self, values: dict[str, Any]) -> None:
        await self.coordinator.client.async_update_circuit(
            self._service_id, self._circuit_id, self._namespace, values
        )
        await self.coordinator.async_refresh_service(self._service_id)

    async def _async_control_heating_unit(self, entry: dict[str, Any]) -> None:
        """Send one Futura control entry, addressed to the unit's first room when it has one."""

        rooms = (self._heating().get("device") or {}).get("rooms") or []
        if rooms and isinstance(rooms[0], dict) and rooms[0].get("id"):
            entry = {**entry, "room_id": str(rooms[0]["id"])}
        await self.coordinator.client.async_set_heating_unit(
            self._service_id, self._namespace, self._namespace, {"control": [entry]}
        )
        await self.coordinator.async_refresh_service(self._service_id)
