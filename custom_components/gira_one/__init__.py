"""Gira One integration."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.event import async_track_time_interval

from .api import (
    GiraApiAuthError,
    GiraApiClient,
    GiraApiClientError,
    GiraApiConnectionError,
    GiraApiRequestError,
)
from .callbacks import async_register_callbacks
from .const import (
    API_VERSION,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    PLATFORMS,
)
from .devices import (
    async_assign_missing_areas,
    async_cleanup_stale_devices,
    async_register_device,
    build_location_map,
)
from .runtime import (
    ConfigChange,
    GiraConfigEntry,
    GiraData,
    ServerMonitor,
    StateRefresh,
)

_LOGGER = logging.getLogger(__name__)


async def _fetch_ui_config(
    api_client: GiraApiClient,
) -> tuple[dict[str, Any], str | None]:
    """Fetch the configuration and the UID that later change checks compare against.

    The UID comes first: a change in between then causes a reload, not a missed update.
    """
    try:
        uid = await api_client.get_ui_config_uid()
    except GiraApiRequestError:
        uid = None
    ui_config = await api_client.get_ui_config()
    return ui_config, uid or ui_config.get("uid")


async def async_setup_entry(hass: HomeAssistant, entry: GiraConfigEntry) -> bool:
    """Set up Gira One from a config entry."""
    host = entry.data[CONF_HOST]
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]
    client_id = entry.data["client_id"]
    access_token = entry.data["access_token"]

    api_client = GiraApiClient(host, username, password, hass)
    api_client.set_credentials(token=access_token, client_id=client_id)

    try:
        await api_client.check_api_availability()
        _LOGGER.debug("Attempting to fetch UI config with stored token")
        ui_config, config_uid = await _fetch_ui_config(api_client)
    except GiraApiAuthError:
        _LOGGER.info(
            "Stored token is invalid or expired, attempting to re-register client"
        )
        try:
            new_token = await api_client.register_client(client_id)
        except GiraApiAuthError as reauth_err:
            raise ConfigEntryAuthFailed(
                f"Authentication with Gira One Server failed: {reauth_err}"
            ) from reauth_err
        except (GiraApiConnectionError, GiraApiRequestError) as retry_err:
            raise ConfigEntryNotReady(
                f"Could not re-register client with Gira One Server: {retry_err}"
            ) from retry_err

        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "access_token": new_token}
        )
        api_client.set_credentials(token=new_token, client_id=client_id)
        try:
            ui_config, config_uid = await _fetch_ui_config(api_client)
        except GiraApiClientError as retry_err:
            raise ConfigEntryNotReady(
                f"Failed to fetch UI config after re-registration: {retry_err}"
            ) from retry_err
    except (GiraApiConnectionError, GiraApiRequestError) as err:
        raise ConfigEntryNotReady(
            f"Failed to communicate with Gira One Server: {err}"
        ) from err

    location_map = build_location_map(ui_config.get("locations", []))

    _LOGGER.info("Successfully connected to Gira IoT API and fetched UI config")

    # The hub device must exist before any child device references it via
    # 'via_device_id', so register it first and keep its registry id around.
    hub_device_id = await async_register_device(hass, entry, api_client)

    refresh = StateRefresh(
        hass, entry.entry_id, api_client, ui_config.get("functions", [])
    )
    changes = ConfigChange(hass, entry.entry_id, api_client, config_uid)

    @callback
    def _recovered() -> None:
        refresh.startup()
        changes.request()

    monitor = ServerMonitor(hass, entry.entry_id, api_client, _recovered)
    entry.runtime_data = GiraData(
        client=api_client,
        ui_config=ui_config,
        location_map=location_map,
        hub_device_id=hub_device_id,
        refresh=refresh,
        changes=changes,
        monitor=monitor,
    )

    # Register callback views with HA and callback URLs with the Gira device
    if not await async_register_callbacks(hass, entry, api_client):
        await changes.stop()
        await refresh.stop()
        # HA clears this only when unloading a loaded entry.
        del entry.runtime_data
        raise ConfigEntryNotReady(
            "Could not register Gira One callback URLs. Ensure Home Assistant "
            "is reachable from the Gira One Server via an HTTPS URL"
        )

    api_client.set_connection_error_callback(monitor.check)

    # Register callbacks before loading platforms, so a failed attempt can retry cleanly.
    async_cleanup_stale_devices(hass, entry, ui_config)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # HA restores devices of a re-added entry only now, without a suggested area.
    async_assign_missing_areas(hass, entry, location_map)

    async def _refresh_states(_now: datetime) -> None:
        # The monitor is already probing and reconciles when the server returns.
        if not api_client.available:
            return
        # The event announcing a configuration change can be lost on any version.
        changes.request()
        # A startup callback can itself be lost. Confirm readiness before
        # re-enabling value reads on the regular five-minute interval.
        if refresh.waiting_for_startup:
            try:
                await api_client.get_server_details()
            except GiraApiClientError:
                return
            if refresh.waiting_for_startup:
                refresh.startup()
        # v3 may suppress callbacks after an event storm without notifying clients.
        elif api_client.api_version == API_VERSION:
            refresh.request()

    entry.async_on_unload(
        async_track_time_interval(
            hass,
            _refresh_states,
            timedelta(minutes=5),
        )
    )

    async def _async_stop(_event: Event) -> None:
        await _async_cleanup_resources(entry)

    # Remove callbacks on shutdown while preserving this test/client's token.
    entry.async_on_unload(
        hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP,
            _async_stop,
        )
    )

    # Only now: a rejected token during setup would reload without HA's retry delay.
    api_client.set_auth_error_callback(changes.reload)
    return True


async def _async_cleanup_resources(entry: GiraConfigEntry) -> None:
    """Stop background work and remove the callbacks.

    The client stays registered, so its token remains valid across restarts.
    """
    data = entry.runtime_data
    await data.changes.stop()
    await data.refresh.stop()
    data.monitor.stop()

    # Prevent re-auth loop during cleanup
    data.client.disable_auth_error_callback()

    _LOGGER.info("Cleaning up Gira One resources for %s", entry.title)
    try:
        await data.client.remove_callbacks()
    except GiraApiClientError as err:
        _LOGGER.warning("Error removing Gira callbacks: %s", err)


async def async_remove_entry(hass: HomeAssistant, entry: GiraConfigEntry) -> None:
    """Unregister the client when the config entry is permanently removed."""
    host = entry.data[CONF_HOST]
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]
    client_id = entry.data.get("client_id")
    access_token = entry.data.get("access_token")

    if not access_token or not client_id:
        return

    api_client = GiraApiClient(host, username, password, hass)
    api_client.set_credentials(token=access_token, client_id=client_id)
    try:
        await api_client.check_api_availability()
        await api_client.unregister_client()
    except GiraApiClientError:
        _LOGGER.warning("Could not unregister client during entry removal")


async def async_unload_entry(hass: HomeAssistant, entry: GiraConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.info("Unloading Gira One entry: %s", entry.title)

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        await _async_cleanup_resources(entry)
        _LOGGER.info("Gira One entry %s unloaded successfully", entry.title)

    return unload_ok
