"""Models for the EufyLife Scale integration."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .const import CONF_COUNTRY, DEFAULT_COUNTRY

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry


def entry_country(data: Mapping[str, Any]) -> str:
    """Return the country a config entry authenticates with."""
    country = data.get(CONF_COUNTRY)
    if isinstance(country, str) and country:
        return country
    return DEFAULT_COUNTRY


@dataclass
class EufyLifeScaleData:
    """Runtime data for EufyLife Scale integration."""

    email: str
    access_token: str
    user_id: str
    device_id: str | None
    customer_ids: list[str]
    expires_at: float


EufyLifeConfigEntry = "ConfigEntry[EufyLifeScaleData]"
