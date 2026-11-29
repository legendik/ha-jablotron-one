"""The Jablotron One integration."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import JablotronOneClient, RateLimitError
from .const import CONF_PIN_CODE, DOMAIN
from .coordinator import JablotronOneCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
SERVICE_SET_SCHEDULE = "set_schedule"
SET_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): str,
        vol.Required("target_id"): str,
        vol.Required("schedule"): object,
    }
)

PLATFORMS = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Register Jablotron One services."""

    async def async_set_schedule(call: ServiceCall) -> None:
        """Write a schedule to one device circuit or room."""

        device_id = str(call.data["device_id"])
        target_id = str(call.data["target_id"])
        schedule = call.data["schedule"]

        coordinator: JablotronOneCoordinator | None = None
        for entry in hass.config_entries.async_entries(DOMAIN):
            candidate = getattr(entry, "runtime_data", None)  # unset while an entry is not loaded
            if candidate and device_id in candidate.data.get("devices", {}):
                coordinator = candidate
                break
        if coordinator is None:
            raise HomeAssistantError(f"Unknown Jablotron One device {device_id}")

        heating = coordinator.data["devices"][device_id]
        namespace = str(heating.get("namespace", ""))
        try:
            if heating.get("heating_unit"):
                entries = schedule.get("data", []) if isinstance(schedule, dict) else schedule
                if not isinstance(entries, list):
                    raise HomeAssistantError("Futura schedule must contain a data list")
                await coordinator.client.async_set_heating_schedule(
                    device_id, namespace, namespace, target_id, entries
                )
            else:
                if not isinstance(schedule, (dict, list)):
                    raise HomeAssistantError("Circuit schedule must be an object or list")
                await coordinator.client.async_set_schedule(
                    device_id,
                    target_id,
                    namespace,
                    schedule,
                    str(heating.get("service-type", "")),
                )
        except RateLimitError as error:
            raise HomeAssistantError(
                f"Jablotron Cloud rate limit reached; retry after {error.retry_after or 30} seconds"
            ) from error
        await coordinator.async_invalidate_schedules()
        await coordinator.async_refresh_service(device_id)

    hass.services.async_register(
        DOMAIN, SERVICE_SET_SCHEDULE, async_set_schedule, schema=SET_SCHEDULE_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Jablotron One from a config entry."""

    client = JablotronOneClient(
        # Own session without a cookie jar: a shared jar would override our PHPSESSID header
        # with whichever account logged in last.
        session=async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar()),
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        pin_code=entry.data.get(CONF_PIN_CODE),
    )
    coordinator = JablotronOneCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Jablotron One config entry."""

    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the integration after an options update."""

    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Allow HA to remove devices that belong to this config entry."""

    return any(identifier == DOMAIN for identifier, _ in device_entry.identifiers)
