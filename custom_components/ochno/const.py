"""Constants for the Ochno Operated integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "ochno"

BASE_URL = "https://operated.ochno.com"
OAUTH2_AUTHORIZE = f"{BASE_URL}/identity/oauth/v2/authorize"
OAUTH2_TOKEN = f"{BASE_URL}/identity/oauth/v2/token"
USERINFO_URL = f"{BASE_URL}/identity/oauth/v2/userinfo"
HUBS_URL = f"{BASE_URL}/api/hubs/v1"

# Scopes Ochno documents for custom OAuth2 integrations.
SCOPES = ("sub", "email", "hubs:read", "hubs:write")

UPDATE_INTERVAL = timedelta(seconds=60)
