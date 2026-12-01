"""Tests for the Jablotron One coordinator."""

from __future__ import annotations

import asyncio

from homeassistant.config_entries import ConfigEntry
from jablotron_one.coordinator import AUTH_FAILURES_BEFORE_REAUTH, JablotronOneCoordinator


class FakeClient:
    """Client stub returning a small but realistic service set."""

    logged_in = True

    async def async_get_services(self):
        return [
            {"service-id": 10, "service-type": "JA100F", "name": "Panel"},
            {"service-id": 11, "service-type": "AMBIENTA", "name": "Water heater"},
        ]

    async def async_get_programmable_gates(self, service_id, service_type):
        return {
            "programmableGates": [
                {"cloud-component-id": "PG-1", "name": "Gate 1", "can-control": True}
            ],
            "states": [{"cloud-component-id": "PG-1", "state": "OFF"}],
        }

    async def async_get_thermo_devices(self, service_id, service_type):
        return [
            {
                "object-device-id": "TH-1",
                "name": "Thermostat 1",
                "state": {"mode": "MANUAL", "temperature": 21.0, "temperature-set": 22.0},
            }
        ]

    async def async_get_device(self, device_id, namespace):
        return {"id": device_id}

    async def async_get_mode(self, device_id, namespace):
        return {"desired": "auto", "active": ["auto"]}

    async def async_get_circuits(self, device_id, namespace):
        return [{"id": "ch1", "name": "Circuit 1", "mode": "manual", "tempDesired": 52.0}]

    async def async_get_service_information(self, service_id):
        return {"device": {"family": "TEST", "firmware": "1.0"}}

    async def async_get_sections(self, service_id, service_type):
        return {
            "sections": [{"cloud-component-id": "SEC-1", "name": "Inside", "can-control": True}],
            "states": [{"cloud-component-id": "SEC-1", "state": "DISARM"}],
        }

    async def async_get_schedule(self, device_id, circuit_id, namespace, device_type=None):
        return {"defaultMode": "eco", "set": []}

    async def async_get_heating_schedule(self, device_id, device_type, namespace, room_id):
        return {"schedule": [{"default": "fan_power_1", "data": []}]}


def test_coordinator_builds_panel_and_device_data() -> None:
    """Coordinator separates alarm panels from heating devices."""

    coordinator = JablotronOneCoordinator(object(), FakeClient(), ConfigEntry())
    data = asyncio.run(coordinator._async_update_data())

    assert data["panels"]["10"]["gate_states"] == {"PG-1": "OFF"}
    assert data["panels"]["10"]["thermostats"][0]["object-device-id"] == "TH-1"
    assert data["devices"]["11"]["namespace"] == "ambienta"
    assert data["devices"]["11"]["circuits"][0]["tempDesired"] == 52.0


def test_coordinator_polls_slow_data_less_often() -> None:
    """Sections poll every time; device data reloads only when due or after a write."""

    class CountingClient(FakeClient):
        def __init__(self) -> None:
            self.calls: dict[str, int] = {}

        def _count(self, name: str) -> None:
            self.calls[name] = self.calls.get(name, 0) + 1

        async def async_get_services(self):
            self._count("services")
            return await super().async_get_services()

        async def async_get_service_information(self, service_id):
            self._count("service_info")
            return await super().async_get_service_information(service_id)

        async def async_get_programmable_gates(self, service_id, service_type):
            self._count("gates")
            return {"programmableGates": [], "states": []}

        async def async_get_thermo_devices(self, service_id, service_type):
            self._count("thermo")
            return []

        async def async_get_sections(self, service_id, service_type):
            self._count("sections")
            return await super().async_get_sections(service_id, service_type)

        async def async_get_device(self, device_id, namespace):
            self._count("device")
            return await super().async_get_device(device_id, namespace)

        async def async_get_schedule(self, device_id, circuit_id, namespace, device_type=None):
            self._count("schedule")
            return await super().async_get_schedule(device_id, circuit_id, namespace)

        async def async_get_mode(self, device_id, namespace):
            self._count("mode")
            return await super().async_get_mode(device_id, namespace)

        async def async_get_circuits(self, device_id, namespace):
            self._count("circuits")
            return await super().async_get_circuits(device_id, namespace)

    client = CountingClient()
    coordinator = JablotronOneCoordinator(object(), client, ConfigEntry())

    asyncio.run(coordinator.async_request_refresh())
    asyncio.run(coordinator.async_request_refresh())

    assert client.calls == {
        "services": 1,
        "service_info": 2,
        "gates": 1,
        "thermo": 1,
        "sections": 2,
        "device": 1,
        "schedule": 1,
        "mode": 1,
        "circuits": 1,
    }
    assert coordinator.data["devices"]["11"]["circuits"][0]["tempDesired"] == 52.0

    # A write to the device reloads it immediately; schedules stay cached.
    asyncio.run(coordinator.async_refresh_service("11"))
    assert (client.calls["device"], client.calls["mode"], client.calls["circuits"]) == (2, 2, 2)
    assert client.calls["sections"] == 3
    assert client.calls["schedule"] == 1


def test_rejected_credentials_trigger_reauth() -> None:
    """A rejected login stops polling via ConfigEntryAuthFailed instead of retrying forever."""

    import pytest
    from homeassistant.exceptions import ConfigEntryAuthFailed
    from jablotron_one.api import AuthenticationError

    class LoggedOutClient(FakeClient):
        logged_in = False

        async def async_login(self):
            raise AuthenticationError("Login rejected: BAD_CREDENTIALS")

    coordinator = JablotronOneCoordinator(object(), LoggedOutClient(), ConfigEntry())

    with pytest.raises(ConfigEntryAuthFailed):
        asyncio.run(coordinator._async_update_data())


def test_transient_login_rejection_does_not_trigger_reauth() -> None:
    """A running entry retries a rejected login a few times before asking for the password."""

    import pytest
    from homeassistant.exceptions import ConfigEntryAuthFailed
    from homeassistant.helpers.update_coordinator import UpdateFailed
    from jablotron_one.api import ApiError, AuthenticationError

    class FlakyLoginClient(FakeClient):
        logged_in = False
        reject = True
        down = False

        async def async_login(self):
            if self.down == "timeout":
                raise TimeoutError
            if self.down:
                raise ApiError("Cannot reach Jablotron Cloud")
            if self.reject:
                raise AuthenticationError("Login rejected: SERVICE_UNAVAILABLE")
            self.logged_in = True

    client = FlakyLoginClient()
    coordinator = JablotronOneCoordinator(object(), client, ConfigEntry())
    coordinator.data = {"panels": {}, "devices": {}}

    for _ in range(AUTH_FAILURES_BEFORE_REAUTH - 1):
        with pytest.raises(UpdateFailed):
            asyncio.run(coordinator._async_update_data())
    client.down = True
    with pytest.raises(UpdateFailed):  # another kind of error breaks the streak
        asyncio.run(coordinator._async_update_data())
    client.down = False
    for _ in range(AUTH_FAILURES_BEFORE_REAUTH - 1):
        with pytest.raises(UpdateFailed):
            asyncio.run(coordinator._async_update_data())
    client.down = "timeout"
    with pytest.raises(TimeoutError):  # so does a request timeout
        asyncio.run(coordinator._async_update_data())
    client.down = False
    for _ in range(AUTH_FAILURES_BEFORE_REAUTH - 1):
        with pytest.raises(UpdateFailed):
            asyncio.run(coordinator._async_update_data())
    client.reject = False
    asyncio.run(coordinator._async_update_data())  # a success resets the count
    client.logged_in, client.reject = False, True
    for _ in range(AUTH_FAILURES_BEFORE_REAUTH - 1):
        with pytest.raises(UpdateFailed):
            asyncio.run(coordinator._async_update_data())
    with pytest.raises(ConfigEntryAuthFailed):
        asyncio.run(coordinator._async_update_data())


def test_transient_panel_error_does_not_disable_endpoint() -> None:
    """A failed first gate load is retried on the next poll instead of being skipped forever."""

    from jablotron_one.api import ApiError

    class FlakyClient(FakeClient):
        def __init__(self) -> None:
            self.gate_calls = 0

        async def async_get_programmable_gates(self, service_id, service_type):
            self.gate_calls += 1
            if self.gate_calls == 1:
                raise ApiError("timeout")
            return await super().async_get_programmable_gates(service_id, service_type)

    client = FlakyClient()
    coordinator = JablotronOneCoordinator(object(), client, ConfigEntry())

    asyncio.run(coordinator._async_update_data())
    data = asyncio.run(coordinator._async_update_data())

    assert data["panels"]["10"]["gate_states"] == {"PG-1": "OFF"}
