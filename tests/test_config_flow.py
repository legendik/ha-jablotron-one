"""Tests for Jablotron One config flow error reporting."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from jablotron_one.api import ApiError, JablotronOneClient
from jablotron_one.config_flow import JablotronOneConfigFlow


def test_api_error_detail_is_exposed() -> None:
    """Config flow keeps the API error detail for the user."""

    flow = JablotronOneConfigFlow()
    with patch.object(
        JablotronOneClient, "async_login", side_effect=ApiError("HTTP 429: slow down")
    ):
        result = asyncio.run(
            flow.async_step_user({CONF_USERNAME: "user@example.com", CONF_PASSWORD: "secret"})
        )

    assert result["errors"]["base"] == "api_error"
    assert result["description_placeholders"]["detail"] == "HTTP 429: slow down"
