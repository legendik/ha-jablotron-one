"""Minimal Home Assistant stubs so the integration can be tested without HA core."""

from __future__ import annotations

import enum
import sys
from pathlib import Path
from types import ModuleType

try:
    import aiohttp
except ImportError:
    aiohttp = ModuleType("aiohttp")

    class ClientError(Exception):
        """Minimal aiohttp error stub."""

    class ClientTimeout:
        def __init__(self, **kwargs) -> None:
            self.__dict__.update(kwargs)

    class ContentTypeError(ClientError):
        """Minimal content-type error stub."""

    class ClientSession:
        """Minimal session stub."""

    class DummyCookieJar:
        """Minimal cookie jar stub."""

    aiohttp.ClientError = ClientError
    aiohttp.ClientTimeout = ClientTimeout
    aiohttp.ContentTypeError = ContentTypeError
    aiohttp.ClientSession = ClientSession
    aiohttp.DummyCookieJar = DummyCookieJar
    sys.modules["aiohttp"] = aiohttp

try:
    import voluptuous
except ImportError:
    voluptuous = ModuleType("voluptuous")

    def Required(key, default=None):
        return key

    def Optional(key, default=None):
        return key

    class Schema:
        def __init__(self, schema) -> None:
            self.schema = schema

    voluptuous.Required = Required
    voluptuous.Optional = Optional
    voluptuous.Schema = Schema
    sys.modules["voluptuous"] = voluptuous

PROJECT_ROOT = Path(__file__).resolve().parents[1]
COMPONENTS_DIR = PROJECT_ROOT / "custom_components"
if str(COMPONENTS_DIR) not in sys.path:
    sys.path.insert(0, str(COMPONENTS_DIR))


def _module(name: str) -> ModuleType:
    module = ModuleType(name)
    sys.modules[name] = module
    return module


def _ensure_package(name: str) -> ModuleType:
    parts = name.split(".")
    for index in range(1, len(parts) + 1):
        package_name = ".".join(parts[:index])
        if package_name not in sys.modules:
            package = ModuleType(package_name)
            package.__path__ = []
            sys.modules[package_name] = package
    return sys.modules[name]


if "homeassistant" not in sys.modules:
    ha = _ensure_package("homeassistant")

    const = _module("homeassistant.const")
    const.CONF_USERNAME = "username"
    const.CONF_PASSWORD = "password"

    class Platform(enum.Enum):
        CLIMATE = "climate"
        BUTTON = "button"
        ALARM_CONTROL_PANEL = "alarm_control_panel"
        NUMBER = "number"
        SELECT = "select"
        SENSOR = "sensor"
        SWITCH = "switch"

    const.Platform = Platform

    core = _module("homeassistant.core")
    core.HomeAssistant = type("HomeAssistant", (), {})
    core.ServiceCall = type("ServiceCall", (), {})
    core.callback = lambda function: function

    exceptions = _module("homeassistant.exceptions")

    class HomeAssistantError(Exception):
        pass

    exceptions.HomeAssistantError = HomeAssistantError
    exceptions.ServiceValidationError = type("ServiceValidationError", (HomeAssistantError,), {})
    exceptions.ConfigEntryAuthFailed = type("ConfigEntryAuthFailed", (HomeAssistantError,), {})

    config_entries = _module("homeassistant.config_entries")
    config_entries.ConfigFlowResult = dict

    class ConfigFlow:
        def __init_subclass__(cls, **kwargs):
            return None

        def __init__(self) -> None:
            self.hass = None

        async def async_set_unique_id(self, unique_id: str) -> None:
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            return None

        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}

        def async_create_entry(self, **kwargs):
            return {"type": "create_entry", **kwargs}

        def _get_reauth_entry(self):
            return self.reauth_entry

        def async_update_reload_and_abort(self, entry, data_updates):
            entry.data = {**entry.data, **data_updates}
            return {"type": "abort", "reason": "reauth_successful"}

    config_entries.ConfigFlow = ConfigFlow

    class ConfigEntry:
        def __init__(self, data: dict | None = None, entry_id: str = "test") -> None:
            self.data = data or {}
            self.entry_id = entry_id
            self.runtime_data = None

        def async_on_unload(self, callback) -> None:
            return None

        def add_update_listener(self, callback):
            return callback

    config_entries.ConfigEntry = ConfigEntry

    helpers = _ensure_package("homeassistant.helpers")
    aiohttp_client = _module("homeassistant.helpers.aiohttp_client")
    aiohttp_client.async_get_clientsession = lambda hass: None
    aiohttp_client.async_create_clientsession = lambda hass, **kwargs: None

    config_validation = _module("homeassistant.helpers.config_validation")
    config_validation.config_entry_only_config_schema = lambda domain: None

    update_coordinator = _module("homeassistant.helpers.update_coordinator")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(
            self, hass, logger, config_entry=None, name=None, update_interval=None
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data = None

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()

        async def async_request_refresh(self) -> None:
            self.data = await self._async_update_data()

    class CoordinatorEntity:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, coordinator) -> None:
            self.coordinator = coordinator

        def _handle_coordinator_update(self) -> None:
            self.async_write_ha_state()

        def async_write_ha_state(self) -> None:
            return None

    update_coordinator.UpdateFailed = UpdateFailed
    update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
    update_coordinator.CoordinatorEntity = CoordinatorEntity

    device_registry = _module("homeassistant.helpers.device_registry")
    device_registry.DeviceInfo = dict
    device_registry.DeviceEntry = type("DeviceEntry", (), {})

    entity_platform = _module("homeassistant.helpers.entity_platform")
    entity_platform.AddEntitiesCallback = object

    components = _ensure_package("homeassistant.components")

    switch = _module("homeassistant.components.switch")
    switch.SwitchEntity = type("SwitchEntity", (), {})

    button = _module("homeassistant.components.button")
    button.ButtonEntity = type("ButtonEntity", (), {})

    alarm = _module("homeassistant.components.alarm_control_panel")

    class AlarmControlPanelEntityFeature(enum.IntFlag):
        ARM_HOME = 1
        ARM_AWAY = 2

    class CodeFormat(enum.Enum):
        NUMBER = "number"

    class AlarmControlPanelState(enum.StrEnum):
        DISARMED = "disarmed"
        ARMED_AWAY = "armed_away"
        ARMED_HOME = "armed_home"

    alarm.AlarmControlPanelEntityFeature = AlarmControlPanelEntityFeature
    alarm.AlarmControlPanelState = AlarmControlPanelState
    alarm.CodeFormat = CodeFormat
    alarm.AlarmControlPanelEntity = type("AlarmControlPanelEntity", (), {})

    climate = _module("homeassistant.components.climate")

    class ClimateEntityFeature:
        TARGET_TEMPERATURE = 1

    class HVACMode(enum.Enum):
        OFF = "off"
        HEAT = "heat"
        AUTO = "auto"

    class HVACAction(enum.Enum):
        HEATING = "heating"
        IDLE = "idle"

    climate.ClimateEntityFeature = ClimateEntityFeature
    climate.HVACAction = HVACAction
    climate.HVACMode = HVACMode
    climate.ClimateEntity = type("ClimateEntity", (), {})

    number = _module("homeassistant.components.number")

    class NumberMode(enum.Enum):
        BOX = "box"

    number.NumberMode = NumberMode
    number.NumberEntity = type("NumberEntity", (), {})

    select = _module("homeassistant.components.select")
    select.SelectEntity = type("SelectEntity", (), {})

    sensor = _module("homeassistant.components.sensor")

    class SensorDeviceClass(enum.Enum):
        TEMPERATURE = "temperature"
        PRESSURE = "pressure"
        HUMIDITY = "humidity"
        CO2 = "carbon_dioxide"
        TIMESTAMP = "timestamp"

    class SensorStateClass(enum.Enum):
        MEASUREMENT = "measurement"

    sensor.SensorDeviceClass = SensorDeviceClass
    sensor.SensorStateClass = SensorStateClass
    sensor.SensorEntity = type("SensorEntity", (), {})
