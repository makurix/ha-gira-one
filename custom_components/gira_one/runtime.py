"""State of a loaded entry and the tasks that keep it current."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .api import (
    GiraApiAuthError,
    GiraApiClient,
    GiraApiClientError,
    GiraApiConnectionError,
    GiraApiRequestError,
)
from .const import (
    DOMAIN,
    GIRA_FUNCTION_TYPE_TO_HA_PLATFORM,
    SIGNAL_AVAILABILITY,
    SIGNAL_DATA_UPDATE,
)

_LOGGER = logging.getLogger(__name__)

_ISSUE_NO_CALLBACKS = "no_callbacks"

type GiraConfigEntry = ConfigEntry[GiraData]


@dataclass
class GiraData:
    """What the platforms and callback views share while an entry is loaded."""

    client: GiraApiClient
    ui_config: dict[str, Any]
    location_map: dict[str, str]
    hub_device_id: str
    refresh: StateRefresh
    changes: ConfigChange
    monitor: ServerMonitor


class ConfigChange:
    """Coalesce UI/project events and avoid reloading a locked REST server."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, client: GiraApiClient, uid: str | None
    ) -> None:
        """Remember the configuration the entry was set up with."""
        self.hass = hass
        self.entry_id = entry_id
        self.client = client
        self.uid = uid
        self.timer: asyncio.TimerHandle | None = None
        self.task: asyncio.Task | None = None
        self.reloading = False
        self.check_again = False
        self.stopped = False

    @callback
    def request(self, *, project: bool = False) -> None:
        """A project download takes precedence over an immediate UI check."""
        if self.stopped or self.reloading:
            return
        if project:
            if self.timer:
                self.timer.cancel()
            if self.task and not self.task.done():
                self.task.cancel()
        elif self.timer:
            return
        elif self.task and not self.task.done():
            self.check_again = True
            return
        self._schedule(10 if project else 0, 0)

    def _schedule(self, delay: int, retries: int) -> None:
        self.timer = self.hass.loop.call_later(delay, self._start, retries)

    def _start(self, retries: int) -> None:
        self.timer = None
        self.check_again = False
        self.task = self.hass.async_create_task(self._check(retries))

    async def _check(self, retries: int) -> None:
        try:
            current = await self.client.get_ui_config_uid()
        except GiraApiAuthError:
            pass
        except GiraApiClientError as err:
            # Without a readable UID there is no evidence of a change: keep running.
            if retries < 2:
                self._schedule(10, retries + 1)
            else:
                _LOGGER.warning("Gira configuration check deferred: %s", err)
            return
        else:
            if not current or self.uid == current:
                if self.check_again:
                    self._schedule(0, 0)
                return
        self.reload()

    @callback
    def reload(self) -> None:
        """Reload once, also for a rejected token: setup registers the client again."""
        if self.stopped or self.reloading:
            return
        self.reloading = True
        # Reload unloads this coordinator. Keep it outside the cancellable read.
        self.hass.async_create_task(self._reload())

    async def _reload(self) -> None:
        try:
            if not self.stopped:
                await self.hass.config_entries.async_reload(self.entry_id)
        finally:
            self.reloading = False

    async def stop(self) -> None:
        """Cancel pending reads before unloading the entry."""
        self.stopped = True
        if self.timer:
            self.timer.cancel()
        if self.task and not self.task.done():
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task


class StateRefresh:
    """Serialize interval and delivery-failure reads for one loaded entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        client: GiraApiClient,
        functions: list[dict[str, Any]],
    ) -> None:
        """Prepare reading the states of the given functions."""
        self.hass = hass
        self.entry_id = entry_id
        self.client = client
        self.functions = functions
        self.task: asyncio.Task | None = None
        self.timer: asyncio.TimerHandle | None = None
        self.pending = False
        self.waiting_for_startup = False
        self.stopped = False
        self.values: dict[str, Any] = {}
        self.delivered = False
        self.missed = 0

    @callback
    def request(self) -> None:
        """Coalesce requests, retaining failures received after a pass started."""
        if self.stopped or self.waiting_for_startup:
            return
        self.pending = True
        if self.task is None or self.task.done():
            self.task = self.hass.async_create_task(self._run())

    @callback
    def retry(self) -> None:
        """Read again soon after a failed initial read, past the rate limit pause."""
        if not self.stopped and self.timer is None:
            self.timer = self.hass.loop.call_later(10, self._retry)

    def _retry(self) -> None:
        self.timer = None
        # During an outage, the monitor reconciles when the server returns.
        if self.client.available:
            self.request()

    async def restart(self) -> None:
        """Suspend reads while Gira is restarting."""
        self.waiting_for_startup = True
        self.pending = False
        previous, self.task = self.task, None
        if previous and not previous.done():
            previous.cancel()
            with suppress(asyncio.CancelledError):
                await previous

    def startup(self) -> None:
        """Reconcile when the Gira service is ready, even without prior notice."""
        self.waiting_for_startup = False
        self.request()

    async def _run(self) -> None:
        while self.pending:
            self.pending = False
            values = await async_refresh_states(
                self.hass, self.entry_id, self.client, self.functions
            )
            self._check_delivery(values)

    @callback
    def _check_delivery(self, values: dict[str, Any]) -> None:
        """Report when states keep changing while Gira sends no value events."""
        changed = any(self.values.get(uid, new) != new for uid, new in values.items())
        self.values.update(values)
        if self.delivered:
            self._clear_issue()
            self.missed = 0
        elif changed:
            self.missed += 1
            if self.missed == 3:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    f"{_ISSUE_NO_CALLBACKS}_{self.entry_id}",
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=_ISSUE_NO_CALLBACKS,
                )
        self.delivered = False

    def _clear_issue(self) -> None:
        if self.missed >= 3:
            ir.async_delete_issue(
                self.hass, DOMAIN, f"{_ISSUE_NO_CALLBACKS}_{self.entry_id}"
            )

    async def stop(self) -> None:
        """Reject further requests and finish cancellation before cleanup."""
        self.stopped = True
        if self.timer:
            self.timer.cancel()
        self._clear_issue()
        if self.task and not self.task.done():
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task


class ServerMonitor:
    """Tell an outage from a single failed request and wait for the server's return."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        client: GiraApiClient,
        recovered: Callable[[], None],
    ) -> None:
        """Prepare probing; recovered runs when the server answers again."""
        self.hass = hass
        self.entry_id = entry_id
        self.client = client
        self.recovered = recovered
        self.timer: asyncio.TimerHandle | None = None
        self.task: asyncio.Task | None = None
        self.stopped = False

    @callback
    def check(self) -> None:
        """Probe the server soon, unless a probe is already pending or running."""
        if not self.stopped and self.timer is None:
            self._schedule(10)

    def _schedule(self, delay: int) -> None:
        self.timer = self.hass.loop.call_later(delay, self._start)

    def _start(self) -> None:
        self.task = self.hass.async_create_task(self._probe())

    async def _probe(self) -> None:
        was_available = available = self.client.available
        try:
            # Unlike the info endpoint, this one is refused while the server is locked.
            await self.client.get_ui_config_uid()
            available = True
        except GiraApiConnectionError:
            available = False
        except GiraApiRequestError as err:
            # Any other reply comes from the server, but does not end an outage yet.
            if err.status_code and err.status_code > 500:
                available = False
        except GiraApiAuthError:
            pass  # The client reports this itself, which reloads the entry.
        if available:
            self.timer = None
        else:
            self._schedule(30)
        if available == was_available:
            return
        self.client.available = available
        async_dispatcher_send(self.hass, f"{SIGNAL_AVAILABILITY}_{self.entry_id}")
        if available:
            _LOGGER.info("Gira One Server is available again")
            self.recovered()
        else:
            _LOGGER.warning("Gira One Server does not respond")

    def stop(self) -> None:
        """Cancel probing before unloading the entry."""
        self.stopped = True
        if self.timer:
            self.timer.cancel()
        if self.task:
            self.task.cancel()


async def async_refresh_states(
    hass: HomeAssistant,
    entry_id: str,
    api_client: GiraApiClient,
    functions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Reconcile readable states without writing values or generating Gira events.

    Return the values read from data points that should also send events.
    """
    values: dict[str, Any] = {}
    try:
        for function in functions:
            if function.get("functionType") not in GIRA_FUNCTION_TYPE_TO_HA_PLATFORM:
                continue
            if not any(dp.get("canRead") for dp in function.get("dataPoints", [])):
                continue
            data = await api_client.get_function_values(function)
            with_events = {
                dp["uid"] for dp in function["dataPoints"] if dp.get("canEvent")
            }
            for datapoint in data.get("values", []):
                if datapoint["uid"] in with_events:
                    values[datapoint["uid"]] = datapoint["value"]
                async_dispatch_value(
                    hass, entry_id, datapoint["uid"], datapoint["value"]
                )
    except GiraApiClientError as err:
        # Stop this pass on errors, including 429, instead of hammering the server.
        _LOGGER.warning("Could not reconcile Gira states: %s", err)
    return values


@callback
def async_dispatch_value(
    hass: HomeAssistant, entry_id: str, uid: str, value: Any
) -> None:
    """Pass a value that was read or pushed to the entities of an entry."""
    async_dispatcher_send(hass, f"{SIGNAL_DATA_UPDATE}_{entry_id}", uid, value)
