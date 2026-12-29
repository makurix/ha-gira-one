"""Receive events from the Gira One Server."""

from __future__ import annotations

import logging

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .api import (
    GiraApiClient,
    GiraApiClientError,
    GiraApiConnectionError,
    GiraApiRequestError,
)
from .callback_url import detect_callback_urls, normalize_callback_url
from .const import (
    CONF_CALLBACK_URL,
    DOMAIN,
    EVENT_TYPE_PROJECT_CONFIG_CHANGED,
    EVENT_TYPE_RESTART,
    EVENT_TYPE_STARTUP,
    EVENT_TYPE_TEST,
    EVENT_TYPE_UI_CONFIG_CHANGED,
)
from .runtime import GiraConfigEntry, GiraData, async_dispatch_value

_LOGGER = logging.getLogger(__name__)

SERVICE_CALLBACK_PATH = f"/api/{DOMAIN}/service_callback"
VALUE_CALLBACK_PATH = f"/api/{DOMAIN}/value_callback"


async def async_register_callbacks(
    hass: HomeAssistant, entry: GiraConfigEntry, api_client: GiraApiClient
) -> bool:
    """Register callback URLs and views with Home Assistant and the Gira device."""
    override = entry.data.get(CONF_CALLBACK_URL)
    base_urls = (
        [normalize_callback_url(override)] if override else detect_callback_urls(hass)
    )
    if not any(base_urls):
        _LOGGER.error(
            "Cannot determine an HTTPS URL for Gira callbacks. Reconfigure the Gira One entry and enter a reachable HTTPS callback base URL"
        )
        return False

    registered = hass.data.setdefault(f"{DOMAIN}_callback_views", set())
    if entry.entry_id not in registered:
        hass.http.register_view(GiraServiceCallbackView(hass, entry.entry_id))
        hass.http.register_view(GiraValueCallbackView(hass, entry.entry_id))
        registered.add(entry.entry_id)

    for base_url in base_urls:
        _LOGGER.info("Registering Gira callbacks at %s", base_url)
        try:
            if await api_client.register_callbacks(
                f"{base_url}{SERVICE_CALLBACK_PATH}/{entry.entry_id}",
                f"{base_url}{VALUE_CALLBACK_PATH}/{entry.entry_id}",
            ):
                _LOGGER.info("Gira callbacks registered successfully")
                return True
            _LOGGER.error("Gira callback registration did not succeed")
        except (GiraApiRequestError, GiraApiConnectionError) as err:
            # Gira may reach the next address, for example the external one. Its
            # test of an unreachable address can outlast our own time limit.
            _LOGGER.warning("Gira rejected callbacks at %s: %s", base_url, err)
        except GiraApiClientError as err:
            _LOGGER.error("Failed to register Gira callbacks: %s", err)
            return False
    return False


class BaseGiraCallbackView(HomeAssistantView):
    """Base view for Gira callbacks."""

    requires_auth = False
    url = "OVERRIDE_IN_SUBCLASS"
    name = "OVERRIDE_IN_SUBCLASS_WITH_API_PREFIX"

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize the callback view."""
        self.hass = hass
        self.entry_id = entry_id
        self.url = f"{self.url}/{entry_id}"
        self.name = f"{self.name}:entry_{entry_id}"

    async def post(self, request: web.Request) -> web.Response:
        """Handle POST requests from the Gira API."""
        try:
            data = await request.json()
        except ValueError:
            _LOGGER.warning("Received invalid JSON in Gira callback %s", self.url)
            return self.json_message("Invalid JSON", status_code=400)

        if not isinstance(data, dict):
            return self.json_message("Expected a JSON object", status_code=400)

        _LOGGER.debug("Received Gira callback on %s", self.url)

        # The views outlive reloads, so look up the current state for each request.
        entry: GiraConfigEntry | None = self.hass.config_entries.async_get_entry(
            self.entry_id
        )
        runtime: GiraData | None = getattr(entry, "runtime_data", None)

        if not runtime or not runtime.client.token:
            # Gira unregisters the client after a 404, so a reload must not send one.
            if entry:
                return self.json_message("Entry not loaded", status_code=503)
            _LOGGER.warning(
                "Callback received for unconfigured entry %s", self.entry_id
            )
            return self.json_message("Client not configured", status_code=404)

        if data.get("token") != runtime.client.token:
            _LOGGER.error("Mismatched token in Gira callback; ignoring")
            return self.json_message("Token mismatch", status_code=404)

        events = data.get("events", [])
        if not isinstance(events, list) or any(
            not isinstance(event, dict) for event in events
        ):
            return self.json_message("Invalid events", status_code=400)
        await self.process_events(events, runtime)
        failures = data.get("failures", 0)
        # Firmware may encode this counter as a JSON number or a decimal string.
        if isinstance(failures, str) and failures.isascii() and failures.isdecimal():
            failures = failures.lstrip("0") or "0"
            if len(failures) < 20:
                failures = int(failures)
        if type(failures) is not int or failures < 0:
            _LOGGER.debug("Ignoring invalid Gira callback failure count")
        elif failures:
            _LOGGER.warning(
                "Gira reported %d failed callback deliveries for %s",
                failures,
                self.entry_id,
            )
            runtime.refresh.request()
        return self.json({}, status_code=200)

    async def process_events(self, events: list, runtime: GiraData) -> None:
        """Process the events from the callback."""
        raise NotImplementedError


class GiraServiceCallbackView(BaseGiraCallbackView):
    """View to handle Gira service callbacks."""

    url = SERVICE_CALLBACK_PATH
    name = f"api:{DOMAIN}:service_callback"

    async def process_events(self, events: list, runtime: GiraData) -> None:
        """Process service events."""
        for event_data in events:
            event_type = event_data.get("event")
            _LOGGER.info("Processing Gira service event: %s", event_type)

            if event_type == EVENT_TYPE_TEST:
                continue
            if event_type == EVENT_TYPE_RESTART:
                await runtime.refresh.restart()
            elif event_type == EVENT_TYPE_STARTUP:
                runtime.refresh.startup()
                runtime.changes.request()
            elif event_type in (
                EVENT_TYPE_PROJECT_CONFIG_CHANGED,
                EVENT_TYPE_UI_CONFIG_CHANGED,
            ):
                runtime.changes.request(
                    project=event_type == EVENT_TYPE_PROJECT_CONFIG_CHANGED
                )
            else:
                _LOGGER.warning("Unknown Gira service event type: %s", event_type)


class GiraValueCallbackView(BaseGiraCallbackView):
    """View to handle Gira value callbacks."""

    url = VALUE_CALLBACK_PATH
    name = f"api:{DOMAIN}:value_callback"

    async def process_events(self, events: list, runtime: GiraData) -> None:
        """Process value update events."""
        if events:
            runtime.refresh.delivered = True
        for event_data in events:
            uid = event_data.get("uid")
            value = event_data.get("value")
            if isinstance(uid, str):
                _LOGGER.debug("Dispatching value update for UID %s", uid)
                runtime.client.record_event(uid, value)
                async_dispatch_value(self.hass, self.entry_id, uid, value)
