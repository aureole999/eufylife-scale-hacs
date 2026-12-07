"""Config flow for EufyLife API integration."""

from __future__ import annotations

import logging
from typing import Any
import uuid

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .cloud import EufyLifeAuthError, async_login
from .const import (
    ALGO_OFFICIAL,
    COMPARE_ALGORITHM_OPTIONS,
    CONF_ALGORITHM_DISPLAY_MODE,
    CONF_BODYFAT_ALGORITHM,
    CONF_COMPARE_BODYFAT_ALGORITHM,
    CONF_COUNTRY,
    CONF_IMPEDANCE_OFFSET,
    CONF_OFFICIAL_BODYFAT_ALGORITHM,
    CONF_SYNC_UNMATCHED_TO_OFFICIAL,
    CONF_UPDATE_INTERVAL,
    DEFAULT_COMPARE_BODYFAT_ALGORITHM,
    DEFAULT_COUNTRY,
    DEFAULT_IMPEDANCE_OFFSET,
    DEFAULT_OFFICIAL_BODYFAT_ALGORITHM,
    DEFAULT_SYNC_UNMATCHED_TO_OFFICIAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MODE_OVERRIDE,
    OFFICIAL_ALGORITHM_OPTIONS,
    UPDATE_INTERVAL_OPTIONS,
)
from .models import entry_country

_LOGGER = logging.getLogger(__name__)


class EufyLifeAPIConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EufyLife API."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize config flow."""
        self._reauth_entry = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create the options flow."""
        return EufyLifeAPIOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]
            country = user_input[CONF_COUNTRY]
            update_interval_key = user_input[CONF_UPDATE_INTERVAL]
            update_interval = UPDATE_INTERVAL_OPTIONS[update_interval_key]

            # Test the connection
            try:
                auth_data = await self._test_connection(email, password, country)
                if auth_data:
                    # Set unique ID based on user ID
                    await self.async_set_unique_id(auth_data["user_id"])
                    self._abort_if_unique_id_configured()

                    # Store the authentication data with update interval
                    return self.async_create_entry(
                        title=f"EufyLife ({email})",
                        data={
                            CONF_EMAIL: email,
                            CONF_PASSWORD: password,
                            CONF_COUNTRY: country,
                            CONF_UPDATE_INTERVAL: update_interval,
                            "user_id": auth_data["user_id"],
                            "access_token": auth_data["access_token"],
                            "user_center_id": auth_data.get("user_center_id"),
                            "user_center_token": auth_data.get("user_center_token"),
                            "openudid": str(uuid.uuid4()),
                            "expires_at": auth_data["expires_at"],
                            "device_id": auth_data.get("device_id"),
                            "customer_ids": auth_data.get("customer_ids", []),
                        },
                    )
                else:
                    errors["base"] = "invalid_auth"
            except EufyLifeAuthError:
                errors["base"] = "invalid_auth"
            except (aiohttp.ClientError, TimeoutError):
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_EMAIL,
                        default=(user_input or {}).get(CONF_EMAIL, ""),
                    ): str,
                    vol.Required(
                        CONF_PASSWORD,
                        default=(user_input or {}).get(CONF_PASSWORD, ""),
                    ): str,
                    vol.Required(
                        CONF_COUNTRY,
                        default=(user_input or {}).get(
                            CONF_COUNTRY, self.hass.config.country or DEFAULT_COUNTRY
                        ),
                    ): TextSelector(),
                    vol.Optional(
                        CONF_UPDATE_INTERVAL,
                        default=(user_input or {}).get(
                            CONF_UPDATE_INTERVAL, "5 minutes"
                        ),
                    ): vol.In(UPDATE_INTERVAL_OPTIONS.keys()),
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Handle reauth upon an API authentication error."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Dialog that informs the user that reauth is required."""
        if user_input is None:
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=vol.Schema(
                    {
                        vol.Required(
                            CONF_EMAIL, default=self._reauth_entry.data[CONF_EMAIL]
                        ): str,
                        vol.Required(CONF_PASSWORD): str,
                        vol.Required(
                            CONF_COUNTRY,
                            default=entry_country(self._reauth_entry.data),
                        ): TextSelector(),
                    }
                ),
            )

        email = user_input[CONF_EMAIL]
        password = user_input[CONF_PASSWORD]
        country = user_input[CONF_COUNTRY]

        try:
            auth_data = await self._test_connection(email, password, country)
            if auth_data:
                # Update the existing entry with new credentials
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry,
                    data={
                        **self._reauth_entry.data,
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                        CONF_COUNTRY: country,
                        "user_id": auth_data["user_id"],
                        "access_token": auth_data["access_token"],
                        "user_center_id": auth_data.get("user_center_id"),
                        "user_center_token": auth_data.get("user_center_token"),
                        "expires_at": auth_data["expires_at"],
                    },
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")
            else:
                return self.async_show_form(
                    step_id="reauth_confirm",
                    data_schema=vol.Schema(
                        {
                            vol.Required(CONF_EMAIL, default=email): str,
                            vol.Required(CONF_PASSWORD): str,
                            vol.Required(CONF_COUNTRY, default=country): TextSelector(),
                        }
                    ),
                    errors={"base": "invalid_auth"},
                )
        except EufyLifeAuthError:
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_EMAIL, default=email): str,
                        vol.Required(CONF_PASSWORD): str,
                        vol.Required(CONF_COUNTRY, default=country): TextSelector(),
                    }
                ),
                errors={"base": "invalid_auth"},
            )
        except (aiohttp.ClientError, TimeoutError):
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_EMAIL, default=email): str,
                        vol.Required(CONF_PASSWORD): str,
                        vol.Required(CONF_COUNTRY, default=country): TextSelector(),
                    }
                ),
                errors={"base": "cannot_connect"},
            )
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected exception during reauth")
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_EMAIL, default=email): str,
                        vol.Required(CONF_PASSWORD): str,
                        vol.Required(CONF_COUNTRY, default=country): TextSelector(),
                    }
                ),
                errors={"base": "unknown"},
            )

    async def _test_connection(
        self, email: str, password: str, country: str
    ) -> dict[str, Any] | None:
        """Test if we can authenticate with the given credentials."""
        session = async_get_clientsession(self.hass)
        return await async_login(session, email, password, country)


class EufyLifeAPIOptionsFlow(OptionsFlow):
    """Handle options flow for EufyLife API."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            update_interval = UPDATE_INTERVAL_OPTIONS[user_input[CONF_UPDATE_INTERVAL]]
            country = user_input[CONF_COUNTRY]

            # Update the config entry data for interval & country
            new_data = {
                **self.config_entry.data,
                CONF_UPDATE_INTERVAL: update_interval,
                CONF_COUNTRY: country,
            }
            self.hass.config_entries.async_update_entry(
                self.config_entry, data=new_data
            )

            options_data = {
                CONF_SYNC_UNMATCHED_TO_OFFICIAL: bool(
                    user_input.get(
                        CONF_SYNC_UNMATCHED_TO_OFFICIAL,
                        DEFAULT_SYNC_UNMATCHED_TO_OFFICIAL,
                    )
                ),
                CONF_OFFICIAL_BODYFAT_ALGORITHM: user_input.get(
                    CONF_OFFICIAL_BODYFAT_ALGORITHM,
                    DEFAULT_OFFICIAL_BODYFAT_ALGORITHM,
                ),
                CONF_COMPARE_BODYFAT_ALGORITHM: user_input.get(
                    CONF_COMPARE_BODYFAT_ALGORITHM,
                    DEFAULT_COMPARE_BODYFAT_ALGORITHM,
                ),
                CONF_IMPEDANCE_OFFSET: float(
                    user_input.get(CONF_IMPEDANCE_OFFSET, DEFAULT_IMPEDANCE_OFFSET)
                ),
            }
            return self.async_create_entry(title="", data=options_data)

        # Get current interval
        current_interval = self.config_entry.data.get(
            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
        )
        current_key = next(
            (
                key
                for key, value in UPDATE_INTERVAL_OPTIONS.items()
                if value == current_interval
            ),
            "5 minutes",
        )

        opts = self.config_entry.options
        current_sync = opts.get(
            CONF_SYNC_UNMATCHED_TO_OFFICIAL, DEFAULT_SYNC_UNMATCHED_TO_OFFICIAL
        )
        # Migrate legacy options cleanly if new keys are not yet saved
        if CONF_OFFICIAL_BODYFAT_ALGORITHM in opts:
            current_official_algo = opts[CONF_OFFICIAL_BODYFAT_ALGORITHM]
        elif opts.get(CONF_ALGORITHM_DISPLAY_MODE) == MODE_OVERRIDE:
            current_official_algo = opts.get(
                CONF_BODYFAT_ALGORITHM, DEFAULT_OFFICIAL_BODYFAT_ALGORITHM
            )
        else:
            current_official_algo = DEFAULT_OFFICIAL_BODYFAT_ALGORITHM

        if CONF_COMPARE_BODYFAT_ALGORITHM in opts:
            current_compare_algo = opts[CONF_COMPARE_BODYFAT_ALGORITHM]
        elif CONF_BODYFAT_ALGORITHM in opts:
            if opts.get(CONF_ALGORITHM_DISPLAY_MODE) == MODE_OVERRIDE:
                current_compare_algo = ALGO_OFFICIAL
            else:
                current_compare_algo = opts[CONF_BODYFAT_ALGORITHM]
        else:
            current_compare_algo = DEFAULT_COMPARE_BODYFAT_ALGORITHM

        current_offset = opts.get(CONF_IMPEDANCE_OFFSET, DEFAULT_IMPEDANCE_OFFSET)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_UPDATE_INTERVAL, default=current_key): vol.In(
                        UPDATE_INTERVAL_OPTIONS.keys()
                    ),
                    vol.Required(
                        CONF_COUNTRY,
                        default=entry_country(self.config_entry.data),
                    ): TextSelector(),
                    vol.Required(
                        CONF_SYNC_UNMATCHED_TO_OFFICIAL,
                        default=current_sync,
                    ): BooleanSelector(),
                    vol.Required(
                        CONF_OFFICIAL_BODYFAT_ALGORITHM,
                        default=current_official_algo,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=OFFICIAL_ALGORITHM_OPTIONS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="official_bodyfat_algorithm",
                        )
                    ),
                    vol.Required(
                        CONF_COMPARE_BODYFAT_ALGORITHM,
                        default=current_compare_algo,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=COMPARE_ALGORITHM_OPTIONS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="compare_bodyfat_algorithm",
                        )
                    ),
                    vol.Required(
                        CONF_IMPEDANCE_OFFSET,
                        default=current_offset,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=-200,
                            max=200,
                            step=1,
                            unit_of_measurement="Ω",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
        )
