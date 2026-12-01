"""Data update coordinator for Jablotron One."""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    AuthenticationError,
    JablotronOneClient,
    JablotronOneError,
    RateLimitError,
)
from .const import (
    DEFAULT_POLL_INTERVAL,
    DEVICE_DATA_INTERVAL,
    DEVICE_NAMESPACES,
    DEVICE_SERVICE_TYPES,
    DOMAIN,
    HEATING_UNIT_SERVICE_TYPES,
    PANEL_SERVICE_TYPES,
)

_LOGGER = logging.getLogger(__name__)

# Consecutive rejected logins (one per poll) before asking the user for the password again.
AUTH_FAILURES_BEFORE_REAUTH = 3


class JablotronOneCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch all Jablotron services, panels and heating devices."""

    def __init__(self, hass: HomeAssistant, client: JablotronOneClient, entry: ConfigEntry) -> None:
        self.client = client
        self._base_interval = timedelta(seconds=DEFAULT_POLL_INTERVAL)
        self._capabilities: dict[str, dict[str, bool]] = {}
        self._service_info_cache: dict[str, dict[str, Any]] = {}
        self._services: list[dict[str, Any]] | None = None
        self._next_device_load: dict[str, float] = {}
        self._schedule_cache: dict[str, dict[str, Any]] = {}
        self._auth_failures = 0
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=self._base_interval,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            if not self.client.logged_in:
                await self.client.async_login()
            # Entities are created from this list at setup, so a new device needs a reload anyway.
            if self._services is None:
                self._services = await self.client.async_get_services()
            services = self._services
            previous = self.data or {}
            now = time.monotonic()
            loaded: list[str] = []

            panels: dict[str, dict[str, Any]] = {}
            devices: dict[str, dict[str, Any]] = {}
            service_info: dict[str, dict[str, Any]] = {}

            for service in services:
                service_id = service.get("service-id")
                service_type = str(service.get("service-type", "")).upper()
                if service_id is None:
                    continue
                key = str(service_id)

                # Service information (model, firmware, registration key) is static.
                if key not in self._service_info_cache:
                    try:
                        self._service_info_cache[
                            key
                        ] = await self.client.async_get_service_information(int(service_id))
                    except RateLimitError:
                        raise
                    except JablotronOneError as error:
                        _LOGGER.debug(
                            "Cannot load service information for %s: %s", service_id, error
                        )
                service_info[key] = self._service_info_cache.get(key, {})

                if service_type in PANEL_SERVICE_TYPES:
                    kind = "panels"
                elif service_type in DEVICE_SERVICE_TYPES:
                    kind = "devices"
                else:
                    continue
                # Alarm sections and gates poll every time; heating data and panel thermostats
                # change slowly and reload on DEVICE_DATA_INTERVAL or right after a write.
                old = previous.get(kind, {}).get(key)
                due = old is None or now >= self._next_device_load.get(key, 0.0)
                if due:
                    loaded.append(key)
                if kind == "panels":
                    panels[key] = await self._async_load_panel(
                        int(service_id), service_type, None if due else old["thermostats"]
                    )
                else:
                    devices[key] = (
                        await self._async_load_device(service_id, service_type) if due else old
                    )
        except AuthenticationError as error:
            self._auth_failures += 1
            # The cloud sometimes rejects logins during outages; only a persistent rejection (or
            # one at setup, where HA would otherwise retry forever) means a wrong password.
            if self.data is None or self._auth_failures >= AUTH_FAILURES_BEFORE_REAUTH:
                raise ConfigEntryAuthFailed(str(error)) from error
            raise UpdateFailed(str(error)) from error
        except RateLimitError as error:
            self._auth_failures = 0
            self._apply_backoff(error.retry_after)
            raise UpdateFailed(str(error)) from error
        except JablotronOneError as error:
            self._auth_failures = 0
            raise UpdateFailed(str(error)) from error
        except TimeoutError:
            self._auth_failures = 0  # HA reports timeouts itself; only break the streak
            raise

        self.update_interval = self._base_interval
        self._auth_failures = 0
        self._next_device_load.update(dict.fromkeys(loaded, now + DEVICE_DATA_INTERVAL))
        return {
            "services": services,
            "panels": panels,
            "devices": devices,
            "service-info": service_info,
        }

    def _apply_backoff(self, retry_after: int | None) -> None:
        """Stretch polling during a cloud rate limit."""

        seconds = retry_after or DEFAULT_POLL_INTERVAL * 10
        self.update_interval = timedelta(seconds=seconds)
        _LOGGER.warning("Jablotron Cloud rate limited; backing off for %s seconds", seconds)

    async def async_invalidate_schedules(self) -> None:
        """Drop cached schedules after a schedule was written."""

        self._schedule_cache.clear()

    async def async_refresh_service(self, service_id: str | int) -> None:
        """Refresh after a write, reloading the written service even if it is not due."""

        self._next_device_load.pop(str(service_id), None)
        await self.async_request_refresh()

    async def _async_load_panel(
        self, service_id: int, service_type: str, thermostats: list[dict[str, Any]] | None
    ) -> dict[str, Any]:
        """Load gates, thermostats and sections, skipping endpoints with no devices."""

        key = str(service_id)
        first = key not in self._capabilities
        caps = self._capabilities.get(key, {"gates": True, "thermo": True, "sections": True})

        result: dict[str, Any] = {
            "gates": [],
            "gate_states": {},
            "thermostats": [],
            "sections": [],
            "section_states": {},
        }
        if first or caps["gates"]:
            try:
                gates = await self.client.async_get_programmable_gates(service_id, service_type)
                result["gates"] = gates.get("programmableGates") or []
                states = gates.get("states") or []
                result["gate_states"] = {
                    str(state.get("cloud-component-id")): state.get("state")
                    for state in states
                    if state.get("cloud-component-id")
                }
                if first:
                    caps["gates"] = bool(result["gates"])
            except RateLimitError:
                raise
            except JablotronOneError as error:
                _LOGGER.warning(
                    "Cannot load programmable gates for service %s: %s", service_id, error
                )

        if thermostats is not None:
            result["thermostats"] = thermostats
        elif first or caps["thermo"]:
            try:
                result["thermostats"] = await self.client.async_get_thermo_devices(
                    service_id, service_type
                )
                if first:
                    caps["thermo"] = bool(result["thermostats"])
            except RateLimitError:
                raise
            except JablotronOneError as error:
                _LOGGER.warning("Cannot load thermostats for service %s: %s", service_id, error)

        if first or caps["sections"]:
            try:
                sections = await self.client.async_get_sections(service_id, service_type)
                result["sections"] = sections.get("sections") or []
                result["section_states"] = {
                    str(state.get("cloud-component-id")): state.get("state")
                    for state in (sections.get("states") or [])
                    if state.get("cloud-component-id")
                }
                if first:
                    caps["sections"] = bool(result["sections"])
            except RateLimitError:
                raise
            except JablotronOneError as error:
                _LOGGER.warning("Cannot load sections for service %s: %s", service_id, error)

        if first:
            self._capabilities[key] = caps
        return result

    async def _async_load_device(self, service_id: str | int, service_type: str) -> dict[str, Any]:
        """Load a Futura, Volta, Ambienta or compatible heating device."""

        namespace = DEVICE_NAMESPACES[service_type]
        key = str(service_id)
        result: dict[str, Any] = {
            "service-type": service_type,
            "namespace": namespace,
            "device": {},
            "mode": {},
            "circuits": [],
        }

        if service_type in HEATING_UNIT_SERVICE_TYPES:
            # Futura uses getDevice.json / setDevice.json, not the JLT circuit API.
            try:
                device = await self.client.async_get_heating_unit(service_id, namespace, namespace)
            except RateLimitError:
                raise
            except JablotronOneError as error:
                _LOGGER.warning("Cannot load Futura heating unit %s: %s", service_id, error)
                return result
            data = device.get("data") or {}
            result.update(
                {
                    "heating_unit": True,
                    "device": device,
                    "controls": data.get("controls") or [],
                    "peripheries": device.get("peripheries") or [],
                    "summary": data.get("summary") or {},
                    "mode": {"active": [data.get("summary", {}).get("mode", "manual")]},
                }
            )
            schedules = self._schedule_cache.setdefault(key, {})
            if not schedules:
                for room in device.get("rooms") or []:
                    room_id = room.get("id") if isinstance(room, dict) else None
                    if not room_id:
                        continue
                    try:
                        schedules[str(room_id)] = await self.client.async_get_heating_schedule(
                            service_id, namespace, namespace, str(room_id)
                        )
                    except RateLimitError:
                        raise
                    except JablotronOneError as error:
                        _LOGGER.debug("Cannot load Futura schedule for %s: %s", room_id, error)
            result["schedules"] = dict(schedules)
            return result

        for name, loader in (
            ("device", self.client.async_get_device),
            ("mode", self.client.async_get_mode),
            ("circuits", self.client.async_get_circuits),
        ):
            try:
                result[name] = await loader(service_id, namespace)
            except RateLimitError:
                raise
            except JablotronOneError as error:
                _LOGGER.warning("Cannot load %s for %s: %s", name, service_type, error)

        schedules = self._schedule_cache.setdefault(key, {})
        if not schedules:
            for circuit in result.get("circuits", []):
                circuit_id = circuit.get("id") if isinstance(circuit, dict) else None
                if not circuit_id:
                    continue
                try:
                    schedules[str(circuit_id)] = await self.client.async_get_schedule(
                        service_id, str(circuit_id), namespace
                    )
                except RateLimitError:
                    raise
                except JablotronOneError as error:
                    _LOGGER.debug(
                        "Cannot load schedule for %s/%s: %s", service_id, circuit_id, error
                    )

        circuits = []
        for circuit in result.get("circuits", []):
            circuit = dict(circuit)
            circuit_id = circuit.get("id") if isinstance(circuit, dict) else None
            if circuit_id:
                circuit["_schedule"] = schedules.get(str(circuit_id))
            circuits.append(circuit)
        result["circuits"] = circuits

        return result
