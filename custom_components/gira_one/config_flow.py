"""Config flow for the Gira One integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from contextlib import suppress
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.instance_id import async_get as async_get_instance_id
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    GiraApiAuthError,
    GiraApiClient,
    GiraApiClientError,
    GiraApiConnectionError,
    GiraApiRequestError,
)
from .callback_url import detect_callback_url, normalize_callback_url
from .const import CLIENT_URN_PREFIX, CONF_CALLBACK_URL, DOMAIN
from .device_website import GiraDeviceSession

_LOGGER = logging.getLogger(__name__)

CALLBACK_SCHEMA = vol.Schema({vol.Optional(CONF_CALLBACK_URL): str})

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
).extend(CALLBACK_SCHEMA.schema)

STEP_RECONFIGURE_DATA_SCHEMA = vol.Schema({vol.Required(CONF_HOST): str}).extend(
    CALLBACK_SCHEMA.schema
)

STEP_REAUTH_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


def _callback_input(
    user_input: dict[str, Any], detected: str | None, errors: dict[str, str]
) -> str | None:
    """Normalize a manual override or require a usable automatic address."""
    raw = user_input.get(CONF_CALLBACK_URL, "").strip()
    if raw:
        override = normalize_callback_url(raw)
        if not override:
            errors[CONF_CALLBACK_URL] = "invalid_callback_url"
        return override
    if not detected:
        errors[CONF_CALLBACK_URL] = "callback_url_required"
    return None


def _host(raw: str) -> str:
    """Accept an address copied from a browser."""
    return raw.strip().split("://")[-1].split("/")[0]


def _form_error(err: Exception) -> str:
    """Return the translated form error for a failed validation."""
    if isinstance(err, GiraApiAuthError):
        return "invalid_auth"
    if isinstance(err, GiraApiConnectionError):
        return "cannot_connect"
    if isinstance(err, GiraApiRequestError):
        return "device_locked" if "locked" in str(err).lower() else "api_error"
    _LOGGER.error("Unexpected exception in the Gira One config flow", exc_info=err)
    return "unknown"


@callback
def _is_same_project(
    hass: HomeAssistant, entry: ConfigEntry, ui_config: dict[str, Any]
) -> bool:
    """Whether most known devices exist there; setup deletes all others."""
    hub_identifier = entry.unique_id or entry.data[CONF_HOST]
    known = {
        (identifier, device.model)
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
        for domain, identifier in device.identifiers
        if domain == DOMAIN and identifier != hub_identifier
    }
    found = {
        (function.get("uid"), function.get("functionType"))
        for function in ui_config["functions"]
    }
    return not known or len(known & found) * 2 > len(known)


async def _async_validate_input(
    hass: HomeAssistant, data: dict[str, Any]
) -> dict[str, Any]:
    """Validate the user input allows us to connect and return server info."""
    host = data[CONF_HOST]
    username = data[CONF_USERNAME]
    password = data[CONF_PASSWORD]

    # Keep the client ID of an existing entry, else use one for this HA instance.
    client_id = (
        data.get("client_id")
        or f"{CLIENT_URN_PREFIX}:{await async_get_instance_id(hass)}"
    )

    api_client = GiraApiClient(host, username, password, hass, auth_error_callback=None)

    # Step 1: Check if the host is a Gira device (unauthenticated)
    await api_client.check_api_availability()

    # Step 2: Register and get a token (authenticated with user/pass)
    token = await api_client.register_client(client_id)

    # Step 3: Fetch detailed server info
    server_info = await api_client.get_server_details()

    # Step 4: Build a friendly title, including the host for clarity.
    device_name = server_info.get("deviceName")
    if device_name and device_name.lower() != host.lower():
        title = f"{device_name} ({host})"
    else:
        title = host

    # Prefer a stable device identifier over the host for the unique_id.
    # Fall back to the host if none is advertised by the server.
    unique_id = (
        server_info.get("deviceId")
        or server_info.get("serialNumber")
        or server_info.get("uid")
        or host
    )

    return {
        "title": title,
        "unique_id": str(unique_id),
        "client_id": client_id,
        "access_token": token,
        "server_info": server_info,
        "api_client": api_client,
    }


class GiraOneConfigFlowHandler(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Gira One."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:  # noqa: ARG004
        """Open the device maintenance dialog for this entry."""
        return GiraDeviceMaintenanceFlow()

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._reauth_entry_data: dict[str, Any] | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial user step."""
        errors: dict[str, str] = {}

        detected = detect_callback_url(self.hass)
        if user_input is not None:
            override = _callback_input(user_input, detected, errors)
        if user_input is not None and not errors:
            host = _host(user_input[CONF_HOST])
            user_input = {**user_input, CONF_HOST: host}
            self._async_abort_entries_match({CONF_HOST: host})
            try:
                validated = await _async_validate_input(self.hass, user_input)
            except Exception as err:
                _LOGGER.debug("Validation failed during setup: %s", err)
                errors["base"] = _form_error(err)
            else:
                await self.async_set_unique_id(validated["unique_id"])
                # An address as identity may belong to an entry that moved elsewhere.
                self._abort_if_unique_id_configured(
                    updates=None
                    if validated["unique_id"] == host
                    else {CONF_HOST: host}
                )
                # The same server under another spelling returns the same token.
                self._async_abort_entries_match(
                    {"access_token": validated["access_token"]}
                )
                return self.async_create_entry(
                    title=validated["title"],
                    data={
                        CONF_HOST: host,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        **({CONF_CALLBACK_URL: override} if override else {}),
                        "client_id": validated["client_id"],
                        "access_token": validated["access_token"],
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA,
                {
                    key: value
                    for key, value in (user_input or {}).items()
                    if key != CONF_PASSWORD
                },
            ),
            description_placeholders={"detected_url": detected or "-"},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the server or callback address and keep all identities."""
        entry = self._get_reconfigure_entry()
        detected = detect_callback_url(self.hass)
        errors: dict[str, str] = {}
        if user_input is not None:
            override = _callback_input(user_input, detected, errors)
            host = _host(user_input[CONF_HOST])
            old_host = entry.data[CONF_HOST]
            token = entry.data["access_token"]
            if not errors and host != old_host:
                self._async_abort_entries_match({CONF_HOST: host})
                try:
                    validated = await _async_validate_input(
                        self.hass, {**entry.data, CONF_HOST: host}
                    )
                    ui_config = await validated["api_client"].get_ui_config()
                except Exception as err:
                    errors["base"] = _form_error(err)
                else:
                    old_token, token = token, validated["access_token"]
                    self._async_abort_entries_match({"access_token": token})
                    if not _is_same_project(self.hass, entry, ui_config):
                        errors["base"] = "different_server"
                        if token != old_token:
                            with suppress(GiraApiClientError):
                                await validated["api_client"].unregister_client()
            if not errors:
                data = {**entry.data, CONF_HOST: host, "access_token": token}
                if override:
                    data[CONF_CALLBACK_URL] = override
                else:
                    data.pop(CONF_CALLBACK_URL, None)
                return self.async_update_reload_and_abort(
                    entry, title=entry.title.replace(old_host, host), data=data
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_RECONFIGURE_DATA_SCHEMA,
                entry.data if user_input is None else user_input,
            ),
            description_placeholders={"detected_url": detected or "-"},
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start a reauthentication flow when credentials become invalid."""
        self._reauth_entry_data = dict(entry_data)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm reauthentication with new credentials."""
        assert self._reauth_entry_data is not None
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()

        if user_input is not None:
            combined = {
                CONF_HOST: self._reauth_entry_data[CONF_HOST],
                CONF_USERNAME: user_input[CONF_USERNAME],
                CONF_PASSWORD: user_input[CONF_PASSWORD],
            }
            try:
                validated = await _async_validate_input(self.hass, combined)
            except Exception as err:
                errors["base"] = _form_error(err)
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data={
                        **entry.data,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        "client_id": validated["client_id"],
                        "access_token": validated["access_token"],
                    },
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            errors=errors,
            description_placeholders={"host": self._reauth_entry_data[CONF_HOST]},
        )


class GiraDeviceMaintenanceFlow(OptionsFlow):
    """Check a one-time device key, then offer an explicit restart."""

    def __init__(self) -> None:
        """Start without an authenticated website session."""
        self._device: GiraDeviceSession | None = None
        self._expiry: asyncio.TimerHandle | None = None
        self._removed = False

    @callback
    def _take_session(self) -> GiraDeviceSession | None:
        if self._expiry is not None:
            self._expiry.cancel()
            self._expiry = None
        session, self._device = self._device, None
        return session

    @callback
    def _expire(self) -> None:
        if session := self._take_session():
            self.hass.async_create_task(session.close())

    @callback
    def async_remove(self) -> None:
        """Release the session when the user dismisses the dialog."""
        self._removed = True
        self._expire()

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Verify the key without writing it to flow results or the entry."""
        host = self.config_entry.data[CONF_HOST]
        errors: dict[str, str] = {}
        if user_input is not None:
            session = GiraDeviceSession(self.hass, host)
            try:
                await session.login(user_input[CONF_PASSWORD])
                _LOGGER.info("Gira device login verified")
                if self._removed:
                    return self.async_abort(reason="session_expired")
                self._expire()
                self._device = session
                self._expiry = self.hass.loop.call_later(120, self._expire)
                return await self.async_step_confirm_restart()
            except GiraApiAuthError:
                _LOGGER.warning("Gira device login could not be verified")
                errors["base"] = "invalid_device_key"
            except GiraApiConnectionError:
                _LOGGER.warning("Gira device login unconfirmed: connection failed")
                errors["base"] = "cannot_connect"
            except GiraApiRequestError:
                _LOGGER.warning("Gira device login unconfirmed: device website error")
                errors["base"] = "device_error"
            finally:
                if self._device is not session:
                    await session.close()
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            description_placeholders={"host": host},
            errors=errors,
        )

    async def async_step_confirm_restart(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The default submission finishes after checking the login."""
        if self._device is None:
            return self.async_abort(reason="session_expired")
        if user_input is None:
            return self.async_show_form(
                step_id="confirm_restart",
                data_schema=vol.Schema({vol.Required("restart", default=False): bool}),
                description_placeholders={"host": self.config_entry.data[CONF_HOST]},
                last_step=True,
            )
        session = self._take_session()
        assert session is not None
        try:
            if user_input.get("restart") is True:
                await session.restart()
                _LOGGER.info("Gira One Server accepted the restart request")
            else:
                _LOGGER.info(
                    "Gira device login check finished without requesting a restart"
                )
        except GiraApiAuthError:
            _LOGGER.warning("Gira One Server denied the restart request")
            return self.async_abort(reason="restart_denied")
        except (GiraApiConnectionError, GiraApiRequestError):
            _LOGGER.warning("Gira One Server did not confirm the restart request")
            return self.async_abort(reason="restart_unconfirmed")
        finally:
            await session.close()
        # Options flows render a generic message when saving options. Finish with
        # a translated reason instead: this action has no options to persist.
        return self.async_abort(
            reason="restart_requested"
            if user_input.get("restart") is True
            else "login_verified",
        )
