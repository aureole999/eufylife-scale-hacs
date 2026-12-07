"""The EufyLife Scale integration."""

from __future__ import annotations

import logging
import time

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .cloud import EufyLifeAuthError, async_login
from .const import (
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)
from .models import EufyLifeScaleData, entry_country

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_refresh_token(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Silently re-authenticate using stored credentials and update the config entry."""
    session = async_get_clientsession(hass)

    try:
        auth_data = await async_login(
            session,
            entry.data[CONF_EMAIL],
            entry.data[CONF_PASSWORD],
            entry_country(entry.data),
        )
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                "access_token": auth_data["access_token"],
                "user_id": auth_data["user_id"],
                "expires_at": auth_data["expires_at"],
                "device_id": auth_data.get("device_id") or entry.data.get("device_id"),
                "customer_ids": auth_data.get("customer_ids")
                or entry.data.get("customer_ids", []),
            },
        )
        _LOGGER.info("EufyLife Scale token silently refreshed")
        return True
    except EufyLifeAuthError as err:
        _LOGGER.warning("Silent token refresh rejected by API: %s", err)
    except (aiohttp.ClientError, TimeoutError) as err:
        _LOGGER.error("Network error during silent token refresh: %s", err)
    except Exception as err:  # pylint: disable=broad-except
        _LOGGER.error("Unexpected error during silent token refresh: %s", err)

    return False


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up EufyLife Scale from a config entry."""
    _LOGGER.info("Setting up EufyLife Scale integration (entry_id: %s)", entry.entry_id)

    stored_expires_at = entry.data.get("expires_at", 0)
    time_until_expiry = stored_expires_at - time.time()

    if time_until_expiry <= 300:
        _LOGGER.warning(
            "Account token expiring soon (%.1f min), re-authenticating...",
            time_until_expiry / 60,
        )
        refreshed = await async_refresh_token(hass, entry)
        if not refreshed:
            _LOGGER.error(
                "Silent token refresh failed — credentials may have changed. "
                "Triggering reauth UI."
            )
            entry.async_start_reauth(hass)
            raise ConfigEntryNotReady(
                "Token expired and silent refresh failed — please re-authenticate"
            )
    else:
        _LOGGER.debug("Token is valid for %.1f more minutes", time_until_expiry / 60)

    customer_ids = entry.data.get("customer_ids", [])
    entry.runtime_data = EufyLifeScaleData(
        email=entry.data[CONF_EMAIL],
        access_token=entry.data["access_token"],
        user_id=entry.data["user_id"],
        device_id=entry.data.get("device_id"),
        customer_ids=customer_ids,
        expires_at=entry.data.get("expires_at", 0),
    )

    update_interval = entry.data.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
    _LOGGER.info(
        "EufyLife Scale setup with %ds update interval for %d customers",
        update_interval,
        len(customer_ids),
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    async def handle_refresh_data(call: ServiceCall) -> None:
        """Handle the refresh_data service call."""
        _LOGGER.info("Manual data refresh service called")
        coordinators = hass.data.get(DOMAIN, {})
        for entry_id, coordinator in coordinators.items():
            _LOGGER.debug("Refreshing coordinator for entry %s", entry_id)
            await coordinator.async_request_refresh()

    if not hass.services.has_service(DOMAIN, "refresh_data"):
        hass.services.async_register(
            DOMAIN,
            "refresh_data",
            handle_refresh_data,
            schema=vol.Schema({vol.Optional("entity_id"): cv.entity_id}),
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.info("Unloading EufyLife Scale integration (entry_id: %s)", entry.entry_id)
    success = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if success:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if not hass.data.get(DOMAIN) and hass.services.has_service(
            DOMAIN, "refresh_data"
        ):
            hass.services.async_remove(DOMAIN, "refresh_data")
    return success


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update."""
    _LOGGER.info(
        "EufyLife Scale options updated for entry %s, reloading...",
        entry.entry_id,
    )
    await hass.config_entries.async_reload(entry.entry_id)
