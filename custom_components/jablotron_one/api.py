"""Asynchronous client for the Jablotron Cloud API used by Jablotron One."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from .const import (
    API_URL,
    DEFAULT_TIMEOUT,
    HEADERS,
    JSON_ENDPOINT_HEADERS,
    REST_ENDPOINT_HEADERS,
)


class JablotronOneError(Exception):
    """Base class for Jablotron One API errors."""


class AuthenticationError(JablotronOneError):
    """Raised when login fails or the session is no longer valid."""


class ApiError(JablotronOneError):
    """Raised when the cloud API returns an error response."""


class RateLimitError(ApiError):
    """Raised when the cloud API applies rate limiting."""

    def __init__(self, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class JablotronOneClient:
    """Small async wrapper around the endpoints used by the MyJablotron mobile app."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        pin_code: str | None = None,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._pin_code = pin_code
        self._timeout = timeout
        self._headers = dict(HEADERS)
        self._logged_in = False
        self._login_lock = asyncio.Lock()

    @property
    def logged_in(self) -> bool:
        """Return whether the client has an authenticated session."""

        return self._logged_in

    def _require_pin(self, pin_code: str | None) -> str:
        pin = pin_code or self._pin_code
        if not pin:
            raise AuthenticationError("A PIN code is required for this control action.")
        return pin

    async def _request(
        self,
        method: str,
        endpoint: str,
        *,
        payload: dict[str, Any] | None = None,
        namespace: str | None = None,
    ) -> tuple[Any, dict[str, str], list[str], str]:
        headers = dict(self._headers)
        headers.update(
            JSON_ENDPOINT_HEADERS if endpoint.endswith(".json") else REST_ENDPOINT_HEADERS
        )
        if namespace:
            headers["x-client-namespace"] = namespace

        url = f"{API_URL}/{endpoint.lstrip('/')}"
        timeout = aiohttp.ClientTimeout(total=self._timeout)

        try:
            async with self._session.request(
                method, url, headers=headers, json=payload, timeout=timeout
            ) as response:
                cookies = {key: cookie.value for key, cookie in response.cookies.items()}
                header_getall = getattr(response.headers, "getall", None)
                set_cookies = list(header_getall("Set-Cookie", [])) if header_getall else []
                text = await response.text()
                try:
                    data = json.loads(text) if text else {}
                except ValueError:
                    data = {}
                # The app also treats an in-body "http-code": 401 or JLT's "status": "relogin"
                # (both with HTTP 200) as an expired session.
                expired = isinstance(data, dict) and (
                    data.get("http-code") == 401 or data.get("status") == "relogin"
                )
                if response.status == 401 or expired:
                    self._logged_in = False
                    raise AuthenticationError("Jablotron Cloud rejected the session.")
                if response.status == 429:
                    retry_after = response.headers.get("Retry-After")
                    try:
                        seconds = int(retry_after) if retry_after else None
                    except ValueError:
                        seconds = None
                    raise RateLimitError(
                        f"Jablotron Cloud rate limit reached: {text[:200]}", seconds
                    )
                # Writes to the device API answer 204 No Content on success.
                if not 200 <= response.status < 300:
                    raise ApiError(f"Jablotron Cloud returned HTTP {response.status}: {text[:200]}")
                if not isinstance(data, (dict, list)):
                    data = {}
                return data, cookies, set_cookies, text
        except aiohttp.ClientError as error:
            raise ApiError(f"Cannot reach Jablotron Cloud: {error}") from error

    async def _async_login_unlocked(self) -> None:
        """Authenticate and remember the PHPSESSID cookie; caller holds the login lock."""

        data, cookies, set_cookies, text = await self._request(
            "POST",
            "userAuthorize.json",
            payload={"login": self._username, "password": self._password},
        )
        if _rejected(data):
            raise AuthenticationError(f"Login rejected: {_error_detail(data)}")
        session_id = cookies.get("PHPSESSID")
        if not session_id:
            for header in set_cookies:
                for part in header.split(";"):
                    name, _, value = part.strip().partition("=")
                    if name == "PHPSESSID":
                        session_id = value.strip().strip('"')
                        break
                if session_id:
                    break
        if not session_id:
            # The app does the same: it sends its stored cookie with the login and keeps it when
            # the reply has no Set-Cookie (the server then authorised the session we sent).
            sent = self._headers.get("Cookie", "")
            if sent.startswith("PHPSESSID="):
                session_id = sent.removeprefix("PHPSESSID=")
        if not session_id:
            preview = " ".join(text.split())[:160]
            # No cookie is a cloud fault (e.g. a maintenance page), not a rejected password.
            raise ApiError(
                "Login response did not contain a PHPSESSID cookie. "
                f"Response: {preview or '<empty>'}"
            )
        self._headers["Cookie"] = f"PHPSESSID={session_id}"
        self._logged_in = True

    async def async_login(self) -> None:
        """Authenticate, serialising simultaneous login attempts."""

        async with self._login_lock:
            await self._async_login_unlocked()

    async def _api_call(
        self,
        method: str,
        endpoint: str,
        *,
        payload: dict[str, Any] | None = None,
        namespace: str | None = None,
    ) -> Any:
        """Run an API call, transparently re-logging in once if the session expired."""

        marker = self._headers.get("Cookie")
        try:
            data, *_ = await self._request(method, endpoint, payload=payload, namespace=namespace)
        except AuthenticationError:
            async with self._login_lock:
                if self._headers.get("Cookie") == marker:
                    await self._async_login_unlocked()
            try:
                data, *_ = await self._request(
                    method, endpoint, payload=payload, namespace=namespace
                )
            except AuthenticationError as error:
                # The login just succeeded, so the password is fine; treat it as a cloud hiccup.
                raise ApiError(f"Jablotron Cloud rejected a fresh session: {error}") from error
        # Many endpoints answer HTTP 200 and report failure (wrong PIN, offline device) in the body.
        if _rejected(data):
            raise ApiError(f"Jablotron Cloud rejected {endpoint}: {_error_detail(data)}")
        return data

    async def async_get_services(self) -> list[dict[str, Any]]:
        """Return all services visible to the account."""

        data = await self._api_call(
            "POST",
            "serviceListGet.json",
            payload={"list-type": "EXTENDED", "visibility": "DEFAULT"},
        )
        services = data.get("data", {}).get("services", [])
        return services if isinstance(services, list) else []

    async def async_get_programmable_gates(
        self, service_id: int, service_type: str
    ) -> dict[str, Any]:
        """Return programmable gates and their states for one panel service."""

        data = await self._api_call(
            "POST",
            f"{service_type}/programmableGatesGet.json",
            payload={
                "connect-device": True,
                "list-type": "FULL",
                "service-id": service_id,
                "service-states": True,
            },
        )
        return data.get("data", {})

    async def async_control_component(
        self,
        service_id: int,
        service_type: str,
        component_id: str,
        action: str,
        state: str,
        pin_code: str | None = None,
    ) -> dict[str, Any]:
        """Control a programmable gate or section."""

        data = await self._api_call(
            "POST",
            f"{service_type}/controlComponent.json",
            payload={
                "service-id": service_id,
                "authorization": {"authorization-code": self._require_pin(pin_code)},
                "control-components": [
                    {
                        "actions": {"action": action, "value": state.upper()},
                        "component-id": component_id,
                        "force": False,
                    }
                ],
            },
        )
        return data.get("data", {})

    async def async_get_thermo_devices(
        self, service_id: int, service_type: str
    ) -> list[dict[str, Any]]:
        """Return thermostat metadata merged with live states."""

        data = await self._api_call(
            "POST",
            f"{service_type}/thermoDevicesGet.json",
            payload={
                "connect-device": True,
                "list-type": "FULL",
                "service-id": service_id,
                "service-states": False,
            },
        )
        payload = data.get("data", {})
        devices = payload.get("thermo-devices", [])
        states = payload.get("states", [])
        by_id = {
            device["object-device-id"]: device for device in devices if "object-device-id" in device
        }

        result: list[dict[str, Any]] = []
        for state in states:
            device_id = state.get("object-device-id")
            if not device_id:
                continue
            device = by_id.get(device_id, {})
            result.append(
                {
                    "object-device-id": device_id,
                    "name": device.get("name", device_id),
                    "type": device.get("type"),
                    "state": state,
                }
            )
        return result

    async def async_control_thermo_device(
        self,
        service_id: int,
        service_type: str,
        object_device_id: str,
        *,
        heating_mode: str | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        """Set the mode and/or target temperature of an alarm thermostat."""

        actions: dict[str, Any] = {}
        if heating_mode:
            actions["set-heating-mode"] = heating_mode
        if temperature is not None:
            actions["set-temperature"] = temperature
        if not actions:
            raise ApiError("No thermostat action was provided.")

        data = await self._api_call(
            "POST",
            f"{service_type}/controlThermoDevice.json",
            payload={
                "service-id": service_id,
                "control-components": [{"actions": actions, "component-id": object_device_id}],
            },
        )
        return data.get("data", {})

    async def async_get_device(self, device_id: str | int, namespace: str) -> dict[str, Any]:
        """Return a heating device from the clientJLT device API."""

        data = await self._api_call("GET", f"{device_id}", namespace=namespace)
        return data.get("data", data)

    async def async_get_circuits(
        self, device_id: str | int, namespace: str
    ) -> list[dict[str, Any]]:
        """Return the circuits of a heating device."""

        data = await self._api_call("GET", f"{device_id}/circuits", namespace=namespace)
        if isinstance(data, list):
            return data
        circuits = data.get("data", data.get("circuits", []))
        return circuits if isinstance(circuits, list) else []

    async def async_get_mode(self, device_id: str | int, namespace: str) -> dict[str, Any]:
        """Return the mode of a heating device."""

        data = await self._api_call("GET", f"{device_id}/mode", namespace=namespace)
        return data.get("data", data)

    async def async_set_mode(
        self, device_id: str | int, namespace: str, desired: str
    ) -> dict[str, Any]:
        """Set the desired mode of a heating device."""

        data = await self._api_call(
            "PUT", f"{device_id}/mode", payload={"desired": desired}, namespace=namespace
        )
        return data.get("data", data)

    async def async_update_circuit(
        self, device_id: str | int, circuit_id: str, namespace: str, values: dict[str, Any]
    ) -> dict[str, Any]:
        """Patch one circuit of a heating device."""

        data = await self._api_call(
            "PATCH",
            f"{device_id}/circuits/{circuit_id}",
            payload={"id": circuit_id, **values},
            namespace=namespace,
        )
        return data.get("data", data)

    async def async_get_heating_unit(
        self, device_id: str | int, device_type: str, namespace: str
    ) -> dict[str, Any]:
        """Return a Futura heating unit using the older cloud device API."""

        data = await self._api_call(
            "POST",
            "getDevice.json",
            payload={"id": str(device_id), "type": device_type, "status": "true"},
            namespace=namespace,
        )
        device = data.get("device", data) if isinstance(data, dict) else {}
        return device if isinstance(device, dict) else {}

    async def async_set_heating_unit(
        self, device_id: str | int, device_type: str, namespace: str, values: dict[str, Any]
    ) -> dict[str, Any]:
        """Send a control/settings update to a Futura heating unit."""

        data = await self._api_call(
            "POST",
            "setDevice.json",
            payload={"device": {"id": str(device_id), "type": device_type, **values}},
            namespace=namespace,
        )
        return data if isinstance(data, dict) else {}

    async def async_get_sections(self, service_id: int, service_type: str) -> dict[str, Any]:
        """Return alarm sections and their states for one panel service."""

        data = await self._api_call(
            "POST",
            f"{service_type}/sectionsGet.json",
            payload={
                "connect-device": True,
                "list-type": "FULL",
                "service-id": service_id,
                "service-states": True,
            },
        )
        return data.get("data", {})

    async def async_get_service_information(self, service_id: int) -> dict[str, Any]:
        """Return hardware and registration information for one service."""

        data = await self._api_call(
            "POST", "serviceInformationGet.json", payload={"service-id": service_id}
        )
        return data.get("data", {})

    async def async_get_schedule(
        self, device_id: str | int, circuit_id: str, namespace: str
    ) -> dict[str, Any]:
        """Return the weekly schedule of one JLT circuit."""

        data = await self._api_call(
            "GET", f"{device_id}/circuits/{circuit_id}/schedule", namespace=namespace
        )
        return data if isinstance(data, dict) else {}

    async def async_set_schedule(
        self,
        device_id: str | int,
        circuit_id: str,
        namespace: str,
        schedule: dict[str, Any] | list[dict[str, Any]],
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Write the weekly schedule entries of one JLT circuit; only the entry list is sent."""

        if isinstance(schedule, dict):
            entries = schedule.get("set") or schedule.get("schedule") or schedule.get("data") or []
        else:
            entries = schedule
        if not isinstance(entries, list):
            entries = []
        data = await self._api_call(
            "POST",
            "setDeviceSchedule.json",
            payload={
                "schedule": entries,
                "id": str(device_id),
                "type": (device_type or namespace).lower(),
                "system": "Android",
            },
            namespace=namespace,
        )
        return data if isinstance(data, dict) else {}

    async def async_get_heating_schedule(
        self,
        device_id: str | int,
        device_type: str,
        namespace: str,
        room_id: str,
    ) -> dict[str, Any]:
        """Return the schedule of one Futura heating-unit room."""

        data = await self._api_call(
            "POST",
            "getDeviceSchedule.json",
            payload={"id": str(device_id), "type": device_type, "room_id": room_id, "status": True},
            namespace=namespace,
        )
        return data if isinstance(data, dict) else {}

    async def async_set_heating_schedule(
        self,
        device_id: str | int,
        device_type: str,
        namespace: str,
        room_id: str,
        schedule: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Write the schedule of one Futura heating-unit room."""

        data = await self._api_call(
            "POST",
            "setDeviceSchedule.json",
            payload={
                "id": str(device_id),
                "type": device_type,
                "system": "Android",
                "schedule": [{"room_id": room_id, "data": schedule}],
            },
            namespace=namespace,
        )
        return data if isinstance(data, dict) else {}


def _rejected(data: Any) -> bool:
    return isinstance(data, dict) and data.get("status") is False


def _error_detail(data: dict[str, Any]) -> str:
    return str(data.get("error-status") or data.get("message") or "unknown error")
