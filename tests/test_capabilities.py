"""Tests for device capability gating."""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.config_entries import ConfigEntry
from jablotron_one import number
from jablotron_one.const import DOMAIN

DEVICES = {
    "1": {
        "service-type": "AMBIENTA",
        "namespace": "ambienta",
        "circuits": [
            {
                "id": "ch1",
                "name": "Water",
                "type": "dhw",
                "tempDesired": 54,
                "tempMin": 30,
                "tempMax": 60,
            }
        ],
    },
    "2": {
        "service-type": "VOLTA",
        "namespace": "volta",
        "device": {"info": {"deviceType": "VOLTAL"}},
        "circuits": [
            {
                "id": "ch1",
                "name": "Floor",
                "tempDesired": 20.5,
                "tempMin": 3,
                "tempMax": 30,
                "equithermSlope": 0.2,
                "equithermOffset": 1.5,
            }
        ],
    },
}


class FakeCoordinator:
    """Coordinator stub exposing only what number entities need."""

    def __init__(self) -> None:
        self.data = {"services": [], "panels": {}, "devices": DEVICES}
        self.client = None


def test_futura_setting_switches_write_settings() -> None:
    """Futura setting switches mirror settings and write them via setDevice settings."""

    from jablotron_one import switch

    calls: list = []

    class Client:
        async def async_set_heating_unit(self, *args):
            calls.append(args)

    coordinator = FakeCoordinator()
    coordinator.client = Client()
    coordinator.async_refresh_service = lambda service_id: asyncio.sleep(0)
    coordinator.data["devices"] = {
        "4": {
            "service-type": "FUTURA2",
            "namespace": "futura2",
            "heating_unit": True,
            "device": {
                "settings": {
                    "extended_properties": {
                        "radon_protection": "disabled",
                        "heating": "enabled",
                        "cooling": "disabled",
                        "bypass": "enabled",
                        "boost": {"duration_short": 300},
                    }
                }
            },
        }
    }
    entry = ConfigEntry()
    entry.runtime_data = coordinator
    captured: list = []
    asyncio.run(switch.async_setup_entry(None, entry, lambda e: captured.extend(e)))

    switches = {e._attr_unique_id: e for e in captured}
    assert {uid: e._attr_is_on for uid, e in switches.items()} == {
        f"{DOMAIN}_4_futura_radon_protection_switch": False,
        f"{DOMAIN}_4_futura_heating_switch": True,
        f"{DOMAIN}_4_futura_cooling_switch": False,
        f"{DOMAIN}_4_futura_bypass_switch": True,
    }
    asyncio.run(switches[f"{DOMAIN}_4_futura_radon_protection_switch"].async_turn_on())
    asyncio.run(switches[f"{DOMAIN}_4_futura_bypass_switch"].async_turn_off())
    assert [args[3] for args in calls] == [
        {"settings": {"extended_properties": {"radon_protection": "enabled"}}},
        {"settings": {"extended_properties": {"bypass": "disabled"}}},
    ]


def test_equitherm_only_created_for_volta() -> None:
    """Ambienta never gets equitherm number entities."""

    entry = ConfigEntry()
    entry.runtime_data = FakeCoordinator()
    captured: list = []

    asyncio.run(number.async_setup_entry(None, entry, lambda entities: captured.extend(entities)))

    unique_ids = {entity._attr_unique_id for entity in captured}
    assert f"{DOMAIN}_circuit_2_ch1_equitherm_slope" in unique_ids
    assert f"{DOMAIN}_circuit_2_ch1_equitherm_offset" in unique_ids
    assert f"{DOMAIN}_circuit_1_ch1_equitherm_slope" not in unique_ids
    assert f"{DOMAIN}_circuit_1_ch1_equitherm_offset" not in unique_ids
    assert f"{DOMAIN}_circuit_1_ch1_target_temperature" in unique_ids


def test_ambienta_exposes_regulation_type_not_device_mode() -> None:
    """Ambienta gets a regulation type select and no seasonal device mode."""

    from homeassistant.config_entries import ConfigEntry
    from jablotron_one import select

    entry = ConfigEntry()
    entry.runtime_data = FakeCoordinator()
    captured: list = []

    asyncio.run(select.async_setup_entry(None, entry, lambda entities: captured.extend(entities)))

    unique_ids = {entity._attr_unique_id for entity in captured}
    assert f"{DOMAIN}_device_1_mode" not in unique_ids
    assert f"{DOMAIN}_circuit_1_ch1_regulation_type" in unique_ids
    assert f"{DOMAIN}_circuit_2_ch1_regulation_type" in unique_ids


def test_no_equitherm_entities_without_fields() -> None:
    """Circuits without equitherm fields never get unknown equitherm numbers."""

    circuit = {"id": "ch9", "name": "Room", "tempDesired": 19, "tempMin": 3, "tempMax": 30}
    heating = {
        "service-type": "VOLTA",
        "namespace": "volta",
        "circuits": [circuit],
    }
    coordinator = FakeCoordinator()
    coordinator.data["devices"] = {"9": heating}
    entry = ConfigEntry()
    entry.runtime_data = coordinator
    captured: list = []

    asyncio.run(number.async_setup_entry(None, entry, lambda entities: captured.extend(entities)))

    unique_ids = {entity._attr_unique_id for entity in captured}
    assert f"{DOMAIN}_circuit_9_ch9_equitherm_slope" not in unique_ids
    assert f"{DOMAIN}_circuit_9_ch9_equitherm_offset" not in unique_ids
    assert f"{DOMAIN}_circuit_9_ch9_target_temperature" in unique_ids


def test_regulation_options_follow_device_subtype() -> None:
    """Regulation options match the options offered by the mobile app."""

    from jablotron_one import select

    coordinator = FakeCoordinator()
    coordinator.data["devices"]["3"] = {
        "service-type": "VOLTA",
        "namespace": "volta",
        "device": {"info": {"deviceType": "VOLTAE"}},
        "circuits": [{"id": "ch1", "name": "Room", "regulationType": "constant_air"}],
    }
    entry = ConfigEntry()
    entry.runtime_data = coordinator
    captured: list = []

    asyncio.run(select.async_setup_entry(None, entry, lambda entities: captured.extend(entities)))

    options = {
        entity._attr_unique_id: entity._attr_options
        for entity in captured
        if isinstance(entity, select.JablotronRegulationTypeSelect)
    }
    assert options[f"{DOMAIN}_circuit_2_ch1_regulation_type"] == ["equitherm", "spatial"]
    assert options[f"{DOMAIN}_circuit_3_ch1_regulation_type"] == ["constant_floor", "constant_air"]


def test_ambienta_has_no_active_modes_sensor() -> None:
    """Ambienta does not create the seasonal Active modes sensor."""

    from jablotron_one import sensor

    entry = ConfigEntry()
    entry.runtime_data = FakeCoordinator()
    captured: list = []

    asyncio.run(sensor.async_setup_entry(None, entry, lambda entities: captured.extend(entities)))

    unique_ids = {entity._attr_unique_id for entity in captured}
    assert f"{DOMAIN}_device_1_active_modes" not in unique_ids


def test_futura_entities_from_heating_unit_api() -> None:
    """Futura gets controls parsed from getDevice.json."""

    from jablotron_one import button, climate, number, select, sensor

    futura = {
        "service-type": "FUTURA2",
        "namespace": "futura2",
        "heating_unit": True,
        "device": {
            "title": "Futura",
            "rooms": [{"id": "room-0", "title": "Living room"}],
        },
        "summary": {"mode": "manual", "humidity_mode": "humid", "temperature_mode": "heating"},
        "controls": [
            {
                "id": "control_temperature",
                "title": "Temperature",
                "extended_properties": {"value": 23, "min": 16, "max": 28, "step": 0.5},
            },
            {
                "id": "control_fan_power",
                "title": "Fan power",
                "extended_properties": {"value": 3, "min": 0, "max": 6, "step": 1},
            },
            {
                "id": "control_humidity",
                "title": "Humidity",
                "extended_properties": {
                    "value": "humid",
                    "options": [{"id": "dry"}, {"id": "comfort"}, {"id": "humid"}],
                },
            },
            {"id": "program_boost", "title": "Boost", "extended_properties": {}},
        ],
        "peripheries": [
            {
                "id": "fut_temp_indoor",
                "title": "Indoor temperature",
                "type": "sensor_temperature",
                "extended_properties": {"value": 22.3, "units": "°C"},
            }
        ],
    }
    coordinator = FakeCoordinator()
    coordinator.data["devices"] = {"4": futura}
    coordinator.data["services"] = [{"service-id": 4, "service-type": "FUTURA2"}]
    entry = ConfigEntry()
    entry.runtime_data = coordinator

    captured_number: list = []
    captured_select: list = []
    captured_button: list = []
    captured_sensor: list = []
    captured_climate: list = []
    asyncio.run(number.async_setup_entry(None, entry, lambda e: captured_number.extend(e)))
    asyncio.run(select.async_setup_entry(None, entry, lambda e: captured_select.extend(e)))
    asyncio.run(button.async_setup_entry(None, entry, lambda e: captured_button.extend(e)))
    asyncio.run(sensor.async_setup_entry(None, entry, lambda e: captured_sensor.extend(e)))
    asyncio.run(climate.async_setup_entry(None, entry, lambda e: captured_climate.extend(e)))

    number_ids = {e._attr_unique_id for e in captured_number}
    select_ids = {e._attr_unique_id for e in captured_select}
    button_ids = {e._attr_unique_id for e in captured_button}
    sensor_ids = {e._attr_unique_id for e in captured_sensor}
    climate_ids = {e._attr_unique_id for e in captured_climate}

    assert f"{DOMAIN}_futura_4_control_temperature" in number_ids
    assert f"{DOMAIN}_futura_4_control_fan_power" in number_ids
    assert f"{DOMAIN}_futura_4_humidity" in select_ids
    assert f"{DOMAIN}_futura_4_mode" in select_ids
    assert f"{DOMAIN}_futura_4_program_boost" in button_ids
    assert f"{DOMAIN}_futura_4_fut_temp_indoor" in sensor_ids
    assert f"{DOMAIN}_futura_4_climate" in climate_ids


def test_panel_thermometer_is_sensor_only() -> None:
    """Thermometers get a temperature sensor but no climate; thermostats get both."""

    from jablotron_one import climate, sensor

    coordinator = FakeCoordinator()
    coordinator.data["services"] = [{"service-id": 10, "service-type": "JA100F"}]
    coordinator.data["panels"] = {
        "10": {
            "thermostats": [
                {
                    "object-device-id": "THS-1",
                    "name": "Bathroom",
                    "type": "THERMOSTAT",
                    "state": {"temperature": 21.2, "mode": "MANUAL", "heating-state": "HEATING_ON"},
                },
                {
                    "object-device-id": "THM-2",
                    "name": "Outside",
                    "type": "THERMOMETER",
                    "state": {"temperature": -0.3},
                },
            ]
        }
    }
    entry = ConfigEntry()
    entry.runtime_data = coordinator

    captured_sensor: list = []
    captured_climate: list = []
    asyncio.run(sensor.async_setup_entry(None, entry, lambda e: captured_sensor.extend(e)))
    asyncio.run(climate.async_setup_entry(None, entry, lambda e: captured_climate.extend(e)))

    temps = {
        e._attr_unique_id: e._attr_native_value
        for e in captured_sensor
        if e._attr_unique_id.startswith(f"{DOMAIN}_thermo_")
    }
    assert temps == {
        f"{DOMAIN}_thermo_10_THS-1_temperature": 21.2,
        f"{DOMAIN}_thermo_10_THM-2_temperature": -0.3,
    }
    assert [e._attr_unique_id for e in captured_climate] == [f"{DOMAIN}_thermostat_10_THS-1"]
    assert captured_climate[0]._attr_hvac_action.value == "heating"


def test_alarm_section_entities() -> None:
    """Alarm sections are exposed as alarm control panels."""

    from jablotron_one import alarm_control_panel

    coordinator = FakeCoordinator()
    coordinator.data["services"] = [{"service-id": 10, "service-type": "JA100F"}]
    coordinator.data["panels"] = {
        "10": {
            "sections": [{"cloud-component-id": "SEC-1", "name": "Inside", "can-control": True}],
            "section_states": {"SEC-1": "DISARM"},
        }
    }
    entry = ConfigEntry()
    entry.runtime_data = coordinator
    captured: list = []

    asyncio.run(alarm_control_panel.async_setup_entry(None, entry, lambda e: captured.extend(e)))

    assert [e._attr_unique_id for e in captured] == [f"{DOMAIN}_section_10_SEC-1"]


def test_full_schedule_sensor_exposes_intervals() -> None:
    """Weekly schedule intervals are visible as sensor attributes."""

    from jablotron_one import sensor

    coordinator = FakeCoordinator()
    coordinator.data["services"] = [{"service-id": 11, "service-type": "AMBIENTA"}]
    coordinator.data["devices"]["11"] = {
        "service-type": "AMBIENTA",
        "circuits": [
            {
                "id": "dhw",
                "name": "Circuit dhw",
                "_schedule": {"defaultMode": "eco", "set": [{"day": 1, "mode": "comfort"}]},
            }
        ],
    }
    entity = sensor.JablotronFullScheduleSensor(
        coordinator,
        "11",
        "AMBIENTA",
        "circuit_dhw_schedule_data",
        "DHW weekly schedule",
        circuit_id="dhw",
    )

    assert entity._attr_native_value == "configured"
    assert entity._attr_extra_state_attributes["defaultMode"] == "eco"
    assert entity._attr_extra_state_attributes["set"][0]["mode"] == "comfort"


def test_alarm_disarm_sends_typed_code_and_requires_one() -> None:
    """Disarming is authorised by the code the user typed, never silently by the stored PIN."""

    from homeassistant.exceptions import ServiceValidationError
    from jablotron_one import alarm_control_panel

    class Client:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def async_control_component(self, *args, pin_code=None):
            self.calls.append({"state": args[4], "pin_code": pin_code})

    async def refresh() -> None:
        return None

    coordinator = FakeCoordinator()
    coordinator.client = Client()
    coordinator.async_request_refresh = refresh
    coordinator.data["panels"] = {"10": {"section_states": {"SEC-1": "ARM"}}}
    entity = alarm_control_panel.JablotronSectionAlarm(
        coordinator, "10", "JA100F", {"name": "Inside"}, "SEC-1"
    )

    asyncio.run(entity.async_alarm_disarm("1111"))
    with pytest.raises(ServiceValidationError):
        asyncio.run(entity.async_alarm_disarm(None))

    assert coordinator.client.calls == [{"state": "DISARM", "pin_code": "1111"}]


def test_futura_detail_sensors() -> None:
    """Futura device-information values become sensors."""

    from jablotron_one import sensor

    coordinator = FakeCoordinator()
    coordinator.data["services"] = [{"service-id": 12, "service-type": "FUTURA2"}]
    device_payload = {
        "type": "futura2",
        "summary": {"filter_health": 85, "airflow": [220, 230, 235, 255, 300]},
        "details": {"schema": {"ambient": {"temp": 27.8, "humidity": 23}}},
    }
    coordinator.data["devices"]["12"] = {
        "service-type": "FUTURA2",
        "heating_unit": True,
        "device": device_payload,
    }

    filter_sensor = sensor.JablotronFuturaDetailSensor(
        coordinator,
        "12",
        "FUTURA2",
        "filter_health",
        "Filter clogging",
        ("summary", "filter_health"),
        None,
        "%",
    )
    airflow_sensor = sensor.JablotronFuturaDetailSensor(
        coordinator,
        "12",
        "FUTURA2",
        "airflow_1",
        "Airflow level 1",
        ("summary", "airflow", 0),
        None,
        "m³/h",
    )
    outdoor_sensor = sensor.JablotronFuturaDetailSensor(
        coordinator,
        "12",
        "FUTURA2",
        "outdoor_air_temperature",
        "Outdoor air temperature",
        ("details", "schema", "ambient", "temp"),
        None,
        "°C",
    )

    assert filter_sensor._attr_native_value == 85.0
    assert airflow_sensor._attr_native_value == 220.0
    assert outdoor_sensor._attr_native_value == 27.8


def test_jlt_device_info_sensors() -> None:
    """Device diagnostics from the JLT root are exposed as sensors."""

    from jablotron_one import sensor

    coordinator = FakeCoordinator()
    coordinator.data["services"] = [{"service-id": 11, "service-type": "AMBIENTA"}]
    coordinator.data["devices"]["11"] = {
        "service-type": "AMBIENTA",
        "device": {
            "connection": {"status": "online", "type": "LAN"},
            "info": {"eventCounts": {"errors": 0, "warnings": 2}},
        },
    }

    status = sensor.JablotronJltInfoSensor(
        coordinator,
        "11",
        "AMBIENTA",
        "connection_status",
        "Connection status",
        ("connection", "status"),
    )
    warnings = sensor.JablotronJltInfoSensor(
        coordinator,
        "11",
        "AMBIENTA",
        "event_warnings",
        "Warning events",
        ("info", "eventCounts", "warnings"),
    )

    assert status._attr_native_value == "online"
    assert warnings._attr_native_value == 2.0


def test_volta_supply_return_delta_sensor() -> None:
    """Volta delta sensor computes supply minus return temperature."""

    from jablotron_one import sensor

    coordinator = FakeCoordinator()
    coordinator.data["services"] = [{"service-id": 13, "service-type": "VOLTA"}]
    circuit = {
        "id": "ch1",
        "name": "Circuit ch1",
        "sensors": {"tempInput": 27.3, "tempReturn": 24.5},
    }
    coordinator.data["devices"]["13"] = {
        "service-type": "VOLTA",
        "circuits": [circuit],
    }

    entity = sensor.JablotronCircuitDeltaSensor(
        coordinator, "13", coordinator.data["devices"]["13"], circuit
    )

    assert entity._attr_native_value == pytest.approx(2.8)
    assert entity._attr_native_unit_of_measurement == "K"
