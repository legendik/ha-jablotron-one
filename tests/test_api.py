"""Tests for the Jablotron One API client."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from jablotron_one.api import (
    ApiError,
    AuthenticationError,
    JablotronOneClient,
    RateLimitError,
)


class FakeHeaders:
    """Minimal header container with getall."""

    def __init__(self, set_cookies: list[str], retry_after: str | None = None) -> None:
        self._set_cookies = set_cookies
        self._retry_after = retry_after

    def getall(self, name: str, default: list[str] | None = None) -> list[str]:
        return self._set_cookies if name == "Set-Cookie" else (default or [])

    def get(self, name: str, default: str | None = None) -> str | None:
        return self._retry_after if name == "Retry-After" else default


class FakeResponse:
    """Minimal async context-manager response."""

    def __init__(
        self,
        data: dict[str, Any],
        status: int = 200,
        cookies: dict[str, str] | None = None,
        set_cookies: list[str] | None = None,
        retry_after: str | None = None,
    ) -> None:
        self._data = data
        self.status = status
        self.cookies = {
            key: type("Cookie", (), {"value": value})() for key, value in (cookies or {}).items()
        }
        self.headers = FakeHeaders(set_cookies or [], retry_after)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def json(self, content_type: str | None = None) -> dict[str, Any]:
        return self._data

    async def text(self) -> str:
        return json.dumps(self._data)


class FakeSession:
    """Record requests and return queued responses."""

    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self.responses.pop(0)


def test_login_sets_session_cookie() -> None:
    """Login stores the PHPSESSID cookie."""

    session = FakeSession([FakeResponse({"status": True}, cookies={"PHPSESSID": "abc123"})])
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())

    assert client.logged_in is True
    assert client._headers["Cookie"] == "PHPSESSID=abc123"
    assert session.calls[0]["url"].endswith("/userAuthorize.json")


def test_login_falls_back_to_set_cookie_header() -> None:
    """Login can recover the session id from a raw Set-Cookie header."""

    session = FakeSession(
        [
            FakeResponse(
                {"status": True},
                set_cookies=["PHPSESSID=xyz789; path=/api/2.2; HttpOnly"],
            )
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())

    assert client.logged_in is True
    assert client._headers["Cookie"] == "PHPSESSID=xyz789"


def test_control_component_payload() -> None:
    """Programmable gate control uses the app's action payload."""

    session = FakeSession([FakeResponse({"data": {"status": True}})])
    client = JablotronOneClient(session, "user@example.com", "secret", pin_code="1234")

    asyncio.run(client.async_control_component(42, "JA100F", "PG-1", "CONTROL-PG", "ON"))

    call = session.calls[0]
    assert call["method"] == "POST"
    assert call["url"].endswith("/JA100F/controlComponent.json")
    assert call["json"] == {
        "service-id": 42,
        "authorization": {"authorization-code": "1234"},
        "control-components": [
            {
                "actions": {"action": "CONTROL-PG", "value": "ON"},
                "component-id": "PG-1",
                "force": False,
            }
        ],
    }


def test_ambienta_circuit_patch_uses_namespace() -> None:
    """Ambienta circuit writes use the clientJLT path and namespace header."""

    session = FakeSession([FakeResponse({"data": {"status": True}})])
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_update_circuit(7, "ch1", "ambienta", {"mode": "manual"}))

    call = session.calls[0]
    assert call["method"] == "PATCH"
    assert call["url"].endswith("/7/circuits/ch1")
    assert call["headers"]["x-client-namespace"] == "ambienta"
    assert call["json"] == {"id": "ch1", "mode": "manual"}


def test_no_content_write_is_success() -> None:
    """Device API writes answer HTTP 204 with an empty body on success."""

    session = FakeSession([FakeResponse({}, status=204)])
    client = JablotronOneClient(session, "user@example.com", "secret")

    assert asyncio.run(client.async_update_circuit(7, "ch1", "volta", {"equithermOffset": 2})) == {}


def test_get_circuits_accepts_raw_list() -> None:
    """The device API returns circuits as a bare list."""

    session = FakeSession([FakeResponse([{"id": "dhw"}])])
    client = JablotronOneClient(session, "user@example.com", "secret")

    result = asyncio.run(client.async_get_circuits(3129689, "ambienta"))

    assert result == [{"id": "dhw"}]


def test_api_call_relogs_in_once_when_session_expires() -> None:
    """An expired session triggers exactly one transparent re-login."""

    session = FakeSession(
        [
            FakeResponse({}, cookies={"PHPSESSID": "old"}),
            FakeResponse({}, status=401),
            FakeResponse({}, cookies={"PHPSESSID": "new"}),
            FakeResponse({"data": {"services": []}}),
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret", pin_code="1234")

    asyncio.run(client.async_login())
    result = asyncio.run(client.async_get_services())

    assert result == []
    assert client._headers["Cookie"] == "PHPSESSID=new"
    assert [call["url"].split("/")[-1] for call in session.calls] == [
        "userAuthorize.json",
        "serviceListGet.json",
        "userAuthorize.json",
        "serviceListGet.json",
    ]


def test_cloud_faults_during_relogin_are_not_auth_errors() -> None:
    """A 401 right after a fresh login, or a login without cookie, is not a bad password."""

    session = FakeSession(
        [
            FakeResponse({}, cookies={"PHPSESSID": "old"}),
            FakeResponse({}, status=401),
            FakeResponse({}, cookies={"PHPSESSID": "new"}),
            FakeResponse({}, status=401),
            FakeResponse({}),
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())
    with pytest.raises(ApiError, match="fresh session") as error:
        asyncio.run(client.async_get_services())
    assert not isinstance(error.value, AuthenticationError)
    # Relogin without Set-Cookie keeps the session id sent with the request, like the app.
    asyncio.run(client.async_login())
    assert client._headers["Cookie"] == "PHPSESSID=new"
    # A first login without any cookie is still a cloud fault.
    fresh = JablotronOneClient(FakeSession([FakeResponse({})]), "user@example.com", "secret")
    with pytest.raises(ApiError, match="PHPSESSID") as error:
        asyncio.run(fresh.async_login())
    assert not isinstance(error.value, AuthenticationError)


def test_rate_limit_error_exposes_retry_after() -> None:
    """HTTP 429 carries the Retry-After value for coordinator backoff."""

    session = FakeSession(
        [
            FakeResponse({}, cookies={"PHPSESSID": "abc"}),
            FakeResponse({}, status=429, retry_after="120"),
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())
    try:
        asyncio.run(client.async_get_services())
    except RateLimitError as error:
        assert error.retry_after == 120
    else:
        raise AssertionError("RateLimitError was not raised")


def test_jlt_schedule_uses_app_endpoint() -> None:
    """Weekly schedules use getDeviceSchedule.json / setDeviceSchedule.json."""

    session = FakeSession(
        [
            FakeResponse({}, cookies={"PHPSESSID": "abc"}),
            FakeResponse({"defaultMode": "eco", "set": []}),
            FakeResponse({"status": True}),
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())
    schedule = asyncio.run(client.async_get_schedule("3129689", "dhw", "ambienta"))
    asyncio.run(
        client.async_set_schedule(
            "3129689", "dhw", "ambienta", {"set": [{"day": 1, "mode": "comfort"}]}, "AMBIENTA"
        )
    )

    assert schedule == {"defaultMode": "eco", "set": []}
    get_call = session.calls[1]
    set_call = session.calls[2]
    assert get_call["url"].endswith("/3129689/circuits/dhw/schedule")
    assert get_call["method"] == "GET"
    assert set_call["url"].endswith("/setDeviceSchedule.json")
    assert set_call["json"]["type"] == "ambienta"
    assert set_call["json"]["schedule"] == [{"day": 1, "mode": "comfort"}]


def test_rejected_body_raises_instead_of_succeeding() -> None:
    """HTTP 200 with status false is a failure for commands and for login."""

    session = FakeSession(
        [
            FakeResponse({"status": False, "error-status": "WRONG_CODE"}),
            FakeResponse(
                {"status": False, "error-status": "BAD_CREDENTIALS"}, cookies={"PHPSESSID": "x"}
            ),
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret", pin_code="1234")

    with pytest.raises(ApiError, match="WRONG_CODE"):
        asyncio.run(client.async_control_component(42, "JA100F", "SEC-1", "CONTROL-SECTION", "ARM"))
    with pytest.raises(AuthenticationError, match="BAD_CREDENTIALS"):
        asyncio.run(client.async_login())


def test_headers_follow_the_app_per_endpoint_type() -> None:
    """User-Agent differs per endpoint type; the app's static Authorization is never sent."""

    session = FakeSession(
        [FakeResponse({}, cookies={"PHPSESSID": "abc"}), FakeResponse({"data": {}})]
    )
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())
    asyncio.run(client.async_get_device("1", "volta"))

    login, rest = (call["headers"] for call in session.calls)
    assert login["x-client-version"] == "MYJ-PUB-ANDROID-8.4.0.3211"
    assert login["User-Agent"] == "Swagger-Codegen/1.0.0/android"
    assert "Authorization" not in login
    assert rest["User-Agent"] == "Swagger-Codegen/1.0.0/java"
    assert "Authorization" not in rest


@pytest.mark.parametrize("body", [{"http-code": 401}, {"status": "relogin"}])
def test_in_body_session_expiry_triggers_relogin(body: dict[str, Any]) -> None:
    """HTTP 200 with http-code 401 / status relogin is an expired session, like in the app."""

    session = FakeSession(
        [
            FakeResponse({}, cookies={"PHPSESSID": "old"}),
            FakeResponse(body),
            FakeResponse({}, cookies={"PHPSESSID": "new"}),
            FakeResponse({"data": {"services": []}}),
        ]
    )
    client = JablotronOneClient(session, "user@example.com", "secret")

    asyncio.run(client.async_login())
    assert asyncio.run(client.async_get_services()) == []
    assert client._headers["Cookie"] == "PHPSESSID=new"
