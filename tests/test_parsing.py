"""Tests for reading Ochno's payloads."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest

from custom_components.ochno import parsing

NOW = 1_800_000_000.0


def _jwt(payload: dict[str, Any]) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"header.{body}.signature"


# --- unwrap -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"data": [1, 2]}, [1, 2]),
        ({"data": {"a": 1}, "status": 200, "message": "ok"}, {"a": 1}),
        # A hub has a "data" key of its own: it must not be unwrapped.
        ({"id": "hub-1", "data": {"presence": True}}, {"id": "hub-1", "data": {"presence": True}}),
        ([1, 2], [1, 2]),
        (None, None),
    ],
)
def test_unwrap(body: Any, expected: Any) -> None:
    """Only a pure wrapper is unwrapped."""
    assert parsing.unwrap(body) == expected


# --- numbers ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [(9208, 9.208), ("5000", 5.0), (0, 0.0), (None, None), ("x", None), (True, None)],
)
def test_from_milli(value: Any, expected: float | None) -> None:
    """Millivolts and milliamps become volts and amps."""
    assert parsing.from_milli(value) == expected


# --- hubs and ports ---------------------------------------------------------


def test_port_helpers(hub: dict[str, Any]) -> None:
    """Port details are read from the top-level connections."""
    assert parsing.port_count(hub) == 4
    assert parsing.port_is_connected(hub, 1) is True
    assert parsing.port_is_connected(hub, 4) is False
    assert parsing.port_charging(hub, 1)["mode"] == "SPR"
    assert parsing.port_charging(hub, 4) == {}
    assert parsing.port_enabled(hub, 2) is True


def test_port_connection_inside_data(hub: dict[str, Any]) -> None:
    """Connections inside "data", as Ochno's documentation shows, also work."""
    hub["data"]["connections"] = hub.pop("connections")
    assert parsing.port_charging(hub, 1)["mode"] == "SPR"


def test_port_connected_falls_back_to_state() -> None:
    """Without connection details, the hub's connected list is used."""
    hub = {"data": {"state": {"connected": [0, 1]}}}
    assert parsing.port_is_connected(hub, 1) is False
    assert parsing.port_is_connected(hub, 2) is True
    assert parsing.port_is_connected(hub, 3) is None
    assert parsing.port_count(hub) == 2


def test_port_count_default() -> None:
    """A hub that reports no ports is assumed to have four."""
    assert parsing.port_count({}) == parsing.DEFAULT_PORT_COUNT


@pytest.mark.parametrize(
    ("charging", "expected"),
    [({"allocatedpower": 27}, 27.0), ({"allocatedpower": None}, 0.0), ({}, None)],
)
def test_allocated_power(charging: dict[str, Any], expected: float | None) -> None:
    """Null means nothing allocated (0 W); a missing field means unknown."""
    assert parsing.allocated_power(charging) == expected


def test_requested_power() -> None:
    """The request is converted to V, A and W."""
    assert parsing.requested_power({"requestedvoltage": 9000, "requestedcurrent": 3000}) == {
        "requested_voltage": 9.0,
        "requested_current": 3.0,
        "requested_power": 27.0,
    }
    assert parsing.requested_power({})["requested_power"] is None


def test_config_with_port(hub: dict[str, Any]) -> None:
    """One port changes; status fields are dropped; other settings are kept."""
    config = parsing.config_with_port(hub, 2, False)
    assert config["enabledports"] == [True, False, True, True]
    assert "t" not in config
    assert "certprovisioned" not in config
    assert config["powerbalancingmode"] == "fairshare"
    assert config["powerinterval"] == 600
    # The hub's own data is not changed.
    assert hub["data"]["config"]["enabledports"] == [True, True, True, True]


def test_config_with_unknown_port(hub: dict[str, Any]) -> None:
    """A port the hub has no setting for is refused."""
    with pytest.raises(ValueError, match="port 5"):
        parsing.config_with_port(hub, 5, True)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("02000000AA01", "02:00:00:00:aa:01"),
        ("02:00:00:00:AA:01", "02:00:00:00:aa:01"),
        ("short", None),
        ("ZZ0000000000", None),
        (None, None),
    ],
)
def test_format_mac(raw: Any, expected: str | None) -> None:
    """MAC addresses are formatted for the device registry."""
    assert parsing.format_mac(raw) == expected


# --- tokens -----------------------------------------------------------------


def test_token_snake_case() -> None:
    """A standard OAuth2 response is passed through."""
    token = parsing.normalise_token(
        {"access_token": "a", "refresh_token": "r", "expires_in": 1800}, now=NOW
    )
    assert token == {
        "access_token": "a",
        "refresh_token": "r",
        "token_type": "Bearer",
        "expires_in": 1800,
    }


def test_token_camel_case_wrapped_iso_expiry() -> None:
    """Ochno's documented shape: camelCase in a data wrapper, ISO expiry."""
    token = parsing.normalise_token(
        {
            "data": {
                "accessToken": "a",
                "refreshToken": "r",
                "accessTokenExpiresAt": "2027-01-15T08:00:00.000Z",
            }
        },
        now=parsing.datetime.fromisoformat("2027-01-15T07:00:00+00:00").timestamp(),
    )
    assert token["access_token"] == "a"
    assert token["refresh_token"] == "r"
    assert token["expires_in"] == 3600


def test_token_epoch_milliseconds_expiry() -> None:
    """An expiry in epoch milliseconds is understood."""
    token = parsing.normalise_token(
        {"accessToken": "a", "accessTokenExpiresAt": (NOW + 600) * 1000}, now=NOW
    )
    assert token["expires_in"] == 600
    assert "refresh_token" not in token


def test_token_expiry_from_jwt() -> None:
    """Without an expiry field, the JWT's exp claim is used."""
    token = parsing.normalise_token({"access_token": _jwt({"exp": NOW + 900})}, now=NOW)
    assert token["expires_in"] == 900


def test_token_default_expiry() -> None:
    """With no expiry anywhere, an hour is assumed."""
    token = parsing.normalise_token({"access_token": "opaque"}, now=NOW)
    assert token["expires_in"] == parsing.DEFAULT_EXPIRES_IN


def test_token_expiry_floor() -> None:
    """An expiry in the past is raised to the minimum, not passed on."""
    token = parsing.normalise_token({"access_token": "a", "expires_in": -5}, now=NOW)
    assert token["expires_in"] == parsing.MIN_EXPIRES_IN


def test_token_without_access_token_does_not_leak_values() -> None:
    """The error names the fields Ochno sent but never their values."""
    with pytest.raises(ValueError) as err:
        parsing.normalise_token({"refreshToken": "secret-refresh"}, now=NOW)
    assert "refreshToken" in str(err.value)
    assert "secret-refresh" not in str(err.value)


@pytest.mark.parametrize("body", [None, [], "text"])
def test_token_not_an_object(body: Any) -> None:
    """Anything but an object is refused."""
    with pytest.raises(ValueError):
        parsing.normalise_token(body, now=NOW)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"sub": "u1", "email": "a@example.com"}, ("u1", "a@example.com")),
        ({"data": {"id": 42}}, ("42", None)),
        ({}, (None, None)),
        ("nonsense", (None, None)),
    ],
)
def test_user_identity(body: Any, expected: tuple[str | None, str | None]) -> None:
    """The user id and email are read from userinfo."""
    assert parsing.user_identity(body) == expected


def test_editable_config_is_a_copy(hub: dict[str, Any]) -> None:
    """Status fields are left out, and changing the copy leaves the hub alone."""
    config = parsing.editable_config(hub)
    assert "t" not in config
    assert "certprovisioned" not in config
    config["powerinterval"] = 60
    assert hub["data"]["config"]["powerinterval"] == 600
