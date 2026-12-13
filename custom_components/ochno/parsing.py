"""Read Ochno Operated API payloads.

No Home Assistant imports, so every quirk of Ochno's payloads lives (and is
tested) here. Where Ochno's documentation and its responses disagree, both
are accepted:

- Port details (``connections``) are at the top level of a hub in responses,
  but inside ``data`` in the documentation.
- The token endpoint is documented as returning camelCase fields
  (``accessToken``, ``accessTokenExpiresAt``) inside ``{"data": ...}``; the
  integration guide shows standard snake_case OAuth2 fields.

Voltages are in millivolts, currents in milliamps, power in watts.
"""

from __future__ import annotations

import base64
from datetime import datetime
import json
import time
from typing import Any

DEFAULT_PORT_COUNT = 4
DEFAULT_EXPIRES_IN = 3600
# Never report a token as expiring sooner than this, or Home Assistant would
# refresh it on every request.
MIN_EXPIRES_IN = 60

# Settings Ochno reports that are status, not settings; never sent back.
READ_ONLY_CONFIG_KEYS = frozenset({"t", "certprovisioned"})


def _dict(value: Any) -> dict[str, Any]:
    """Return the value if it is a dict, else an empty one."""
    return value if isinstance(value, dict) else {}


def unwrap(body: Any) -> Any:
    """Return the payload of a ``{"data": ...}`` envelope, else the body itself.

    Only a bare envelope is unwrapped: a hub also has a ``data`` key.
    """
    if isinstance(body, dict) and "data" in body and body.keys() <= {"data", "status", "message"}:
        return body["data"]
    return body


def to_float(value: Any) -> float | None:
    """Return the value as a float, or None if it is not a number."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def from_milli(value: Any) -> float | None:
    """Millivolts or milliamps to volts or amps."""
    number = to_float(value)
    return None if number is None else round(number / 1000, 3)


def hub_data(hub: dict[str, Any]) -> dict[str, Any]:
    """Return the hub's reported data."""
    return _dict(hub.get("data"))


def hub_online(hub: dict[str, Any]) -> bool | None:
    """Return whether Ochno can see the hub, or None if it does not say."""
    presence = hub_data(hub).get("presence")
    return None if presence is None else bool(presence)


def hub_config(hub: dict[str, Any]) -> dict[str, Any]:
    """Return the hub's settings."""
    return _dict(hub_data(hub).get("config"))


def hub_state(hub: dict[str, Any]) -> dict[str, Any]:
    """Return the hub's state."""
    return _dict(hub_data(hub).get("state"))


def port_count(hub: dict[str, Any]) -> int:
    """Return how many ports the hub has."""
    for ports in (hub_config(hub).get("enabledports"), hub_state(hub).get("connected")):
        if isinstance(ports, list) and ports:
            return len(ports)
    return DEFAULT_PORT_COUNT


def port_connection(hub: dict[str, Any], port: int) -> dict[str, Any]:
    """Return the connection details of a port; ports count from 1."""
    for connections in (hub.get("connections"), hub_data(hub).get("connections")):
        connection = _dict(connections).get(f"usb{port}")
        if isinstance(connection, dict):
            return connection
    return {}


def port_charging(hub: dict[str, Any], port: int) -> dict[str, Any]:
    """Return the charging details of a port."""
    return _dict(port_connection(hub, port).get("charging"))


def port_is_connected(hub: dict[str, Any], port: int) -> bool | None:
    """Return whether something is plugged into a port."""
    connection = port_connection(hub, port)
    if "connected" in connection:
        return bool(connection["connected"])
    connected = hub_state(hub).get("connected")
    if isinstance(connected, list) and len(connected) >= port:
        return bool(connected[port - 1])
    return None


def port_enabled(hub: dict[str, Any], port: int) -> bool | None:
    """Return whether a port is turned on in the hub's settings."""
    enabled = hub_config(hub).get("enabledports")
    if isinstance(enabled, list) and len(enabled) >= port:
        return bool(enabled[port - 1])
    return None


def allocated_power(charging: dict[str, Any]) -> float | None:
    """Watts the hub has set aside for a port.

    Ochno sends null when nothing is allocated, which its console shows as 0 W.
    """
    if "allocatedpower" not in charging:
        return None
    return to_float(charging["allocatedpower"]) or 0.0


def requested_power(charging: dict[str, Any]) -> dict[str, float | None]:
    """Return what the plugged-in device asked for."""
    volts = from_milli(charging.get("requestedvoltage"))
    amps = from_milli(charging.get("requestedcurrent"))
    watts = None if volts is None or amps is None else round(volts * amps, 1)
    return {"requested_voltage": volts, "requested_current": amps, "requested_power": watts}


def editable_config(hub: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the hub's config, ready to change and send back.

    Ochno does not say whether a config PUT merges or replaces, so every
    setting is sent back rather than risk resetting the ones left out.
    """
    return {k: v for k, v in hub_config(hub).items() if k not in READ_ONLY_CONFIG_KEYS}


def config_with_port(hub: dict[str, Any], port: int, enabled: bool) -> dict[str, Any]:
    """Return the hub's config with one port turned on or off."""
    config = editable_config(hub)
    ports = list(config.get("enabledports") or [])
    if len(ports) < port:
        raise ValueError(f"Ochno did not report a setting for port {port}")
    ports[port - 1] = enabled
    config["enabledports"] = ports
    return config


def format_mac(raw: Any) -> str | None:
    """``02000000AA01`` to ``02:00:00:00:aa:01``."""
    if not isinstance(raw, str):
        return None
    digits = raw.replace(":", "").replace("-", "").lower()
    if len(digits) != 12 or not all(c in "0123456789abcdef" for c in digits):
        return None
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def _jwt_expiry(token: str) -> float | None:
    """Return the ``exp`` claim of a JWT. Not verified: it is only used as a hint."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(claims["exp"])
    except (IndexError, KeyError, TypeError, ValueError):
        return None


def _seconds_until(expires_at: Any, now: float) -> float | None:
    """Seconds until an ISO 8601 time or epoch timestamp (seconds or ms)."""
    if isinstance(expires_at, str):
        try:
            when = datetime.fromisoformat(expires_at)
        except ValueError:
            return None
        return when.timestamp() - now if when.tzinfo else None
    seconds = to_float(expires_at)
    if seconds is None:
        return None
    if seconds > 1e12:
        seconds /= 1000
    return seconds - now


def normalise_token(body: Any, now: float | None = None) -> dict[str, Any]:
    """Return a standard OAuth2 token from any of Ochno's token response shapes.

    Raises ValueError when there is no access token.
    """
    now = time.time() if now is None else now
    body = unwrap(body)
    if not isinstance(body, dict):
        raise ValueError("Ochno's token response is not a JSON object")

    access = body.get("access_token") or body.get("accessToken")
    if not isinstance(access, str) or not access:
        # Name the fields Ochno sent, never their values.
        raise ValueError(f"Ochno's token response has no access token: {sorted(body)}")

    expires_in = to_float(body.get("expires_in"))
    if expires_in is None:
        expires_in = _seconds_until(body.get("accessTokenExpiresAt"), now)
    if expires_in is None and (exp := _jwt_expiry(access)) is not None:
        expires_in = exp - now
    if expires_in is None:
        expires_in = DEFAULT_EXPIRES_IN

    token: dict[str, Any] = {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": int(max(expires_in, MIN_EXPIRES_IN)),
    }
    refresh = body.get("refresh_token") or body.get("refreshToken")
    if isinstance(refresh, str) and refresh:
        token["refresh_token"] = refresh
    return token


def user_identity(body: Any) -> tuple[str | None, str | None]:
    """User id and email from the userinfo endpoint."""
    info = _dict(unwrap(body))
    user_id = info.get("sub") or info.get("id")
    email = info.get("email")
    return (str(user_id) if user_id else None, email if isinstance(email, str) and email else None)
