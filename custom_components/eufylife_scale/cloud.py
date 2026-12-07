"""EufyLife cloud authentication for smart scales."""

from __future__ import annotations

import time
from typing import Any

import aiohttp

from .const import (
    AUTH_API_BASE_URL,
    CLIENT_ID,
    CLIENT_SECRET,
    USER_AGENT_VERSION,
)


class EufyLifeAuthError(Exception):
    """Raised when EufyLife rejects account credentials."""


class EufyLifeCloudError(Exception):
    """Raised when EufyLife cloud returns an invalid response."""


async def async_login(
    session: aiohttp.ClientSession,
    email: str,
    password: str,
    country: str,
) -> dict[str, Any]:
    """Authenticate with EufyLife cloud and return account tokens and customer IDs."""
    headers = {
        "Accept": "*/*",
        "User-Agent": f"EufyLife-Android-{USER_AGENT_VERSION}",
        "Category": "Health",
        "Language": "en",
        "Timezone": "UTC",
        "Country": country.upper(),
        "Content-Type": "application/json",
    }
    body = {
        "client_id": CLIENT_ID,
        "client_Secret": CLIENT_SECRET,
        "email": email,
        "password": password,
        "ab": country.lower(),
        "un_subscribe_flag": True,
    }

    async with session.post(
        f"{AUTH_API_BASE_URL}/user/v2/email/login/",
        headers=headers,
        json=body,
        timeout=aiohttp.ClientTimeout(total=30),
    ) as response:
        response.raise_for_status()
        data = await response.json(content_type=None)

    if not isinstance(data, dict):
        raise EufyLifeCloudError("Login returned an invalid response")
    if data.get("res_code") != 1:
        raise EufyLifeAuthError(str(data.get("res_code", "invalid response")))

    access_token = data.get("access_token")
    user_id = data.get("user_id")
    if not isinstance(access_token, str) or not isinstance(user_id, str):
        raise EufyLifeCloudError("Login response is missing account tokens")

    expires_in = data.get("expires_in", 2592000)
    return {
        "access_token": access_token,
        "user_id": user_id,
        "expires_at": time.time() + int(expires_in),
        "device_id": data.get("device_id"),
        "customer_ids": [
            customer["id"]
            for customer in data.get("customers", [])
            if isinstance(customer, dict) and customer.get("id")
        ],
    }
