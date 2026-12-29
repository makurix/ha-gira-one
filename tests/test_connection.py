"""Outages, changed server addresses and rejected tokens of a loaded entry."""

import asyncio
import unittest
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from tempfile import TemporaryDirectory
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import ClientConnectionError
from homeassistant import loader
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import device_registry as dr

import custom_components
import tests.test_baseline as baseline
from custom_components.gira_one import async_setup_entry, button, scene, switch
from custom_components.gira_one.api import (
    GiraApiAuthError,
    GiraApiConnectionError,
    GiraApiRequestError,
)
from custom_components.gira_one.callbacks import GiraServiceCallbackView
from custom_components.gira_one.config_flow import GiraOneConfigFlowHandler
from custom_components.gira_one.const import DOMAIN
from custom_components.gira_one.runtime import GiraData, ServerMonitor
from custom_components.gira_one.sensor import GiraTemperatureSensor
from dev.mock_gira import TOKEN
from tests import runtime

FLOW = "custom_components.gira_one.config_flow"


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    """Only a failed probe counts as an outage and only a success ends it."""

    def setUp(self) -> None:
        """Advance the monitor's timers by hand."""
        self.hass = Mock(async_create_task=asyncio.create_task)
        self.hass.loop.call_later.side_effect = lambda *_: Mock()
        self.client = Mock(available=True, get_ui_config_uid=AsyncMock())
        self.recovered = Mock()
        self.monitor = ServerMonitor(self.hass, "entry", self.client, self.recovered)
        patcher = patch("custom_components.gira_one.runtime.async_dispatcher_send")
        self.send = patcher.start()
        self.addCleanup(patcher.stop)

    async def probe(self, reply: Exception | None) -> None:
        """Run the scheduled probe with one server reply."""
        self.client.get_ui_config_uid.side_effect = [reply]
        self.hass.loop.call_later.call_args.args[1]()
        await self.monitor.task

    def delays(self) -> list[int]:
        """List the delays of all probes scheduled so far."""
        return [call.args[0] for call in self.hass.loop.call_later.call_args_list]

    async def test_one_failed_request_does_not_flicker(self) -> None:
        """Any answer to the probe keeps the entities and ends the suspicion."""
        for reply in (None, GiraApiRequestError("locked", status_code=423)):
            with self.subTest(reply=reply):
                self.hass.loop.call_later.reset_mock()
                self.monitor.check()
                self.monitor.check()
                self.assertEqual(self.delays(), [10])
                await self.probe(reply)
                self.assertEqual(self.delays(), [10])
                self.assertIsNone(self.monitor.timer)
        self.assertTrue(self.client.available)
        self.send.assert_not_called()
        self.recovered.assert_not_called()

    async def test_dead_rest_service_behind_the_gateway_is_an_outage(self) -> None:
        """A 502 comes from the gateway, not from the service."""
        self.monitor.check()
        await self.probe(GiraApiRequestError("bad gateway", status_code=502))
        self.assertFalse(self.client.available)

    async def test_outage_lasts_until_a_real_success(self) -> None:
        """Errors reported by the server do not end the outage."""
        self.monitor.check()
        await self.probe(GiraApiConnectionError("offline"))
        self.assertFalse(self.client.available)
        self.send.assert_called_once()
        for reply in (
            GiraApiConnectionError("offline"),
            GiraApiRequestError("locked", status_code=423),
            GiraApiAuthError("expired"),
        ):
            self.monitor.check()
            await self.probe(reply)
            self.assertFalse(self.client.available)
        self.send.assert_called_once()
        self.recovered.assert_not_called()
        self.assertEqual(self.delays(), [10, 30, 30, 30, 30])
        await self.probe(None)
        self.assertTrue(self.client.available)
        self.assertEqual(self.send.call_count, 2)
        self.recovered.assert_called_once_with()
        self.assertEqual(len(self.delays()), 5)

    async def test_stop_cancels_the_timer_and_a_running_probe(self) -> None:
        """An unloaded entry neither keeps probing nor starts again."""
        self.monitor.check()
        timer = self.monitor.timer
        self.monitor.stop()
        timer.cancel.assert_called_once_with()
        self.monitor.check()
        self.assertEqual(self.delays(), [10])

        self.monitor = ServerMonitor(self.hass, "entry", self.client, self.recovered)
        self.monitor.check()
        self.client.get_ui_config_uid = AsyncMock(side_effect=asyncio.Event().wait)
        self.hass.loop.call_later.call_args.args[1]()
        await asyncio.sleep(0)
        self.monitor.stop()
        with self.assertRaises(asyncio.CancelledError):
            await self.monitor.task
        self.assertEqual(self.delays(), [10, 10])


class LoadedEntryTests(unittest.IsolatedAsyncioTestCase):
    """Drive a loaded entry against the HTTPS simulator."""

    asyncSetUp = baseline.GiraBaselineTests.asyncSetUp
    version = "v3"

    @asynccontextmanager
    async def loaded(
        self, register: AsyncMock | None = None
    ) -> AsyncIterator[GiraData]:
        """Set up an entry; only HA's registries and platforms are replaced."""
        self.simulator.version = self.version
        self.simulator.registered = True
        self.entry = Mock(
            entry_id="test-entry",
            domain=DOMAIN,
            data={
                "host": self.client._host,
                "username": "test-user",
                "password": "test-password",
                "client_id": "urn:homeassistant:test",
                "access_token": TOKEN,
            },
        )
        self.reload = AsyncMock()
        module = "custom_components.gira_one."
        with (
            patch(module + "GiraApiClient", return_value=self.client),
            patch(module + "async_register_device", AsyncMock(return_value="hub")),
            patch(module + "async_cleanup_stale_devices"),
            patch(module + "async_assign_missing_areas"),
            patch(
                module + "async_register_callbacks",
                register or AsyncMock(return_value=True),
            ),
            patch(module + "async_track_time_interval") as interval,
            patch.object(
                self.hass,
                "config_entries",
                Mock(async_forward_entry_setups=AsyncMock(), async_reload=self.reload),
                create=True,
            ),
        ):
            await async_setup_entry(self.hass, self.entry)
            self.tick = interval.call_args.args[1]
            data = self.entry.runtime_data
            yield data
            self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
            await self.hass.async_block_till_done()

    async def entities(self, data: GiraData) -> list:
        """Add one entity of each kind that has its own base class."""
        found = []
        for platform in (switch, button, scene):
            add = Mock()
            with patch("custom_components.gira_one.scene._remove_deleted_scenes"):
                await platform.async_setup_entry(self.hass, self.entry, add)
            found.extend(add.call_args.args[0])
        function = data.ui_config["functions"][0]
        found.append(
            GiraTemperatureSensor(
                self.entry,
                self.client,
                function,
                "hub",
                None,
                point=function["dataPoints"][0],
                kind="key",
            )
        )
        for entity in found:
            entity.hass = self.hass
            entity.async_on_remove = self.addCleanup
            # A dispatcher target must be recognizable as an event loop callback.
            entity.async_write_ha_state = Mock(_hass_callback=True)
            await entity.async_added_to_hass()
        return found

    async def test_outage_and_recovery_reach_every_entity(self) -> None:
        """Entities follow the server and hold fresh states after it returns."""
        async with self.loaded() as data:
            entities = await self.entities(data)
            self.assertTrue(all(entity.available for entity in entities))
            monitor = data.monitor
            with patch.object(
                self.session, "request", AsyncMock(side_effect=ClientConnectionError)
            ) as request:
                with self.assertRaises(HomeAssistantError):
                    await entities[0].async_turn_on()
                self.assertTrue(all(entity.available for entity in entities))
                monitor.timer.cancel()
                monitor._start()
                await monitor.task
                self.assertFalse(any(entity.available for entity in entities))
                for entity in entities:
                    entity.async_write_ha_state.assert_called()
                with self.assertRaises(HomeAssistantError):
                    await entities[0].async_turn_on()
                request.reset_mock()
                await self.tick(datetime.now(UTC))
                await asyncio.sleep(0)
                request.assert_not_awaited()

            data.refresh.waiting_for_startup = True
            self.simulator.values["aaab"] = "1"
            self.simulator.requests.clear()
            monitor.timer.cancel()
            monitor._start()
            await monitor.task
            await asyncio.sleep(0)
            await self.hass.async_block_till_done()
            self.assertTrue(all(entity.available for entity in entities))
            self.assertFalse(data.refresh.waiting_for_startup)
            self.assertTrue(entities[0].is_on)
            self.assertIn(
                f"/api/{self.version}/uiconfig/uid",
                [path for _, path, _ in self.simulator.requests],
            )

    async def test_gateway_error_starts_a_probe(self) -> None:
        """Only a dead REST service is suspicious, not a locked server."""
        async with self.loaded() as data:
            for status, suspicious in ((423, False), (500, False), (502, True)):
                self.simulator.error_status = status
                with self.assertRaises(GiraApiRequestError):
                    await self.client.get_ui_config_uid()
                self.assertEqual(data.monitor.timer is not None, suspicious)
            data.monitor.stop()

    async def test_shutdown_ends_probing(self) -> None:
        """A failing cleanup request must not schedule another probe."""
        async with self.loaded() as data:
            data.monitor.check()
            timer = data.monitor.timer
            request = AsyncMock(side_effect=ClientConnectionError)
            with patch.object(self.session, "request", request):
                self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
                await self.hass.async_block_till_done()
            request.assert_awaited()
            self.assertTrue(timer.cancelled())
            self.assertIs(data.monitor.timer, timer)

    async def test_rejected_token_reloads_once(self) -> None:
        """Setup registers again, so the dialog is not opened from here."""
        async with self.loaded() as data:
            self.simulator.registered = False
            release = asyncio.Event()

            async def reload_entry(_entry_id: str) -> None:
                await release.wait()

            self.reload.side_effect = reload_entry
            for _ in range(2):
                with self.assertRaises(GiraApiAuthError):
                    await self.client.set_value("aaab", 1)
            data.changes.request()
            await asyncio.sleep(0.05)
            self.reload.assert_called_once_with("test-entry")
            self.entry.async_start_reauth.assert_not_called()
            release.set()

    async def test_token_rejected_during_setup_does_not_reload(self) -> None:
        """HA already retries a failed setup with an increasing delay."""

        async def register(*_args: object) -> bool:
            self.simulator.registered = False
            with self.assertRaises(GiraApiAuthError):
                await self.client.register_callbacks("https://a", "https://b")
            return False

        with self.assertRaises(ConfigEntryNotReady):
            async with self.loaded(register):
                pass
        self.reload.assert_not_called()

    async def test_lost_startup_event_does_not_block_reads(self) -> None:
        """The regular interval confirms readiness on every API version."""
        async with self.loaded() as data:
            await data.refresh.restart()
            self.simulator.requests.clear()
            await self.tick(datetime.now(UTC))
            await asyncio.sleep(0)
            await self.hass.async_block_till_done()
            self.assertFalse(data.refresh.waiting_for_startup)
            self.assertIn(
                f"/api/{self.version}/values/aaab",
                [path for _, path, _ in self.simulator.requests],
            )


class LoadedEntryV2Tests(LoadedEntryTests):
    """The same guarantees hold on the fallback version."""

    version = "v2"


class CallbackStatusTests(unittest.IsolatedAsyncioTestCase):
    """Gira unregisters the client after a 404, so it needs a real reason."""

    async def test_status_of_an_entry_without_runtime_data(self) -> None:
        """A reload is temporary, a removed entry or a foreign token is not."""
        request = Mock(json=AsyncMock(return_value={"token": "other", "events": []}))
        for known, data, status in (
            (True, {}, 503),
            (False, {}, 404),
            (True, {"runtime_data": runtime(client=Mock(token=TOKEN))}, 404),
        ):
            with self.subTest(known=known, data=data):
                hass = Mock()
                hass.config_entries.async_get_entry.return_value = (
                    SimpleNamespace(**data) if known else None
                )
                view = GiraServiceCallbackView(hass, "entry")
                self.assertEqual((await view.post(request)).status, status)


class HostFlowTests(unittest.IsolatedAsyncioTestCase):
    """Change the address of an entry with HA's real entries and device registry."""

    async def asyncSetUp(self) -> None:
        """Store an entry whose identity is its original address."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.addAsyncCleanup(self.hass.async_stop, force=True)
        self.hass.config.internal_url = "https://192.0.2.20:18124"
        self.hass.config.api = SimpleNamespace(use_ssl=True, port=8123)
        self.hass.config_entries = ConfigEntries(self.hass, {})
        dr.async_setup(self.hass)
        await self.hass.config_entries.async_initialize()
        await dr.async_load(self.hass)
        self.entry = self.add_entry("192.0.2.10")
        self.hass.config_entries.async_schedule_reload = Mock()
        self.api = Mock(
            check_api_availability=AsyncMock(),
            register_client=AsyncMock(return_value="new-token"),
            get_server_details=AsyncMock(return_value={"deviceName": "Gira"}),
            get_ui_config=AsyncMock(),
            unregister_client=AsyncMock(),
        )
        patcher = patch(f"{FLOW}.GiraApiClient", return_value=self.api)
        self.client_class = patcher.start()
        self.addCleanup(patcher.stop)

    def add_entry(self, host: str) -> ConfigEntry:
        """Store one more entry."""
        entry = ConfigEntry(
            data={
                "host": host,
                "username": "user",
                "password": "secret",
                "client_id": "stored-client",
                "access_token": "old-token",
            },
            discovery_keys=MappingProxyType({}),
            domain=DOMAIN,
            minor_version=1,
            options={},
            source="user",
            subentries_data=None,
            title=f"Gira ({host})",
            unique_id=host,
            version=1,
        )
        self.hass.config_entries._entries[entry.entry_id] = entry
        return entry

    def add_devices(self, *functions: tuple[str, str]) -> None:
        """Register the hub and known function devices."""
        for uid, model in (("192.0.2.10", "Gira One Server"), *functions):
            dr.async_get(self.hass).async_get_or_create(
                config_entry_id=self.entry.entry_id,
                identifiers={(DOMAIN, uid)},
                model=model,
            )

    def flow(self, source: str) -> GiraOneConfigFlowHandler:
        """Start a dialog without HA's flow manager."""
        flow = GiraOneConfigFlowHandler()
        flow.hass = self.hass
        flow.handler = DOMAIN
        flow.flow_id = "flow"
        flow.context = {"source": source}
        if source == "reconfigure":
            flow.context["entry_id"] = self.entry.entry_id
        return flow

    async def reconfigure(self, host: str) -> dict:
        """Submit a new address."""
        return await self.flow("reconfigure").async_step_reconfigure({"host": host})

    async def test_new_address_of_the_same_server(self) -> None:
        """Identities stay; address, token and title follow the server."""
        self.add_devices(("a", "Switch"), ("b", "Light"), ("gone", "Light"))
        self.api.get_ui_config.return_value = {
            "functions": [
                {"uid": "a", "functionType": "Switch"},
                {"uid": "b", "functionType": "Light"},
            ]
        }
        result = await self.reconfigure("gira.local")
        self.assertEqual(result["reason"], "reconfigure_successful")
        self.assertEqual(
            self.client_class.call_args.args[:3], ("gira.local", "user", "secret")
        )
        self.api.register_client.assert_awaited_once_with("stored-client")
        self.assertEqual(self.entry.data["host"], "gira.local")
        self.assertEqual(self.entry.data["access_token"], "new-token")
        self.assertEqual(self.entry.title, "Gira (gira.local)")
        self.assertEqual(self.entry.unique_id, "192.0.2.10")
        self.hass.config_entries.async_schedule_reload.assert_called_once()

    async def test_another_server_is_refused(self) -> None:
        """Accepting it would delete every device at the next setup."""
        self.add_devices(("a", "Switch"), ("b", "Light"))
        before = dict(self.entry.data)
        for functions in (
            [],
            [{"uid": "x", "functionType": "Switch"}],
            # Short UIDs repeat between projects, so the type has to match as well.
            [
                {"uid": "a", "functionType": "Light"},
                {"uid": "b", "functionType": "Light"},
            ],
        ):
            with self.subTest(functions=functions):
                self.api.get_ui_config.return_value = {"functions": functions}
                result = await self.reconfigure("192.0.2.99")
                self.assertEqual(result["errors"], {"base": "different_server"})
                self.api.unregister_client.assert_awaited_once()
                self.api.unregister_client.reset_mock()
        self.api.register_client.return_value = "old-token"
        await self.reconfigure("192.0.2.99")
        self.api.unregister_client.assert_not_called()
        self.assertEqual(dict(self.entry.data), before)
        self.hass.config_entries.async_schedule_reload.assert_not_called()

    async def test_entry_without_known_functions_is_accepted(self) -> None:
        """Without function devices there is nothing to lose."""
        self.add_devices()
        self.api.get_ui_config.return_value = {"functions": []}
        result = await self.reconfigure("192.0.2.99")
        self.assertEqual(result["reason"], "reconfigure_successful")
        self.assertEqual(self.entry.data["host"], "192.0.2.99")

    async def test_failed_validation_changes_nothing(self) -> None:
        """Every failure appears as a form error."""
        for error, key in (
            (GiraApiAuthError("x"), "invalid_auth"),
            (GiraApiConnectionError("x"), "cannot_connect"),
            (GiraApiRequestError("x", status_code=423), "device_locked"),
            (GiraApiRequestError("x"), "api_error"),
            (RuntimeError("x"), "unknown"),
        ):
            with self.subTest(key=key):
                self.api.get_ui_config.side_effect = error
                result = await self.reconfigure("192.0.2.99")
                self.assertEqual(result["errors"], {"base": key})
        self.assertEqual(self.entry.data["host"], "192.0.2.10")

    async def reauth(self, user_input: dict | None = None) -> dict:
        """Open the login dialog of the entry and submit it if input is given."""
        flow = self.flow("reauth")
        flow.context["entry_id"] = self.entry.entry_id
        form = await flow.async_step_reauth(self.entry.data)
        if user_input is None:
            return form
        return await flow.async_step_reauth_confirm(user_input)

    async def test_reauth_stores_the_new_login(self) -> None:
        """Address, identity and callback override of the entry stay."""
        self.hass.config_entries.async_update_entry(
            self.entry, data={**self.entry.data, "callback_url": "https://ha.example"}
        )
        form = await self.reauth()
        self.assertEqual(form["step_id"], "reauth_confirm")
        self.assertEqual(form["description_placeholders"]["host"], "192.0.2.10")
        result = await self.reauth({"username": "new-user", "password": "new-secret"})
        self.assertEqual(result["reason"], "reauth_successful")
        self.assertEqual(
            self.client_class.call_args.args[:3],
            ("192.0.2.10", "new-user", "new-secret"),
        )
        data = dict(self.entry.data)
        self.assertEqual(
            data.pop("client_id"), self.api.register_client.call_args[0][0]
        )
        self.assertEqual(
            data,
            {
                "host": "192.0.2.10",
                "username": "new-user",
                "password": "new-secret",
                "callback_url": "https://ha.example",
                "access_token": "new-token",
            },
        )
        self.assertEqual(self.entry.unique_id, "192.0.2.10")
        self.hass.config_entries.async_schedule_reload.assert_called_once()

    async def test_failed_reauth_keeps_the_entry(self) -> None:
        """A typo or an unreachable server shows an error and allows a retry."""
        before = dict(self.entry.data)
        for error, key in (
            (GiraApiAuthError("x"), "invalid_auth"),
            (GiraApiConnectionError("x"), "cannot_connect"),
            (GiraApiRequestError("x", status_code=423), "device_locked"),
        ):
            with self.subTest(key=key):
                self.api.register_client.side_effect = error
                result = await self.reauth({"username": "user", "password": "typo"})
                self.assertEqual(result["errors"], {"base": key})
        self.assertEqual(dict(self.entry.data), before)
        self.hass.config_entries.async_schedule_reload.assert_not_called()

    async def test_same_address_needs_no_server(self) -> None:
        """Changing only the callback address works while Gira is offline."""
        result = await self.reconfigure("192.0.2.10")
        self.assertEqual(result["reason"], "reconfigure_successful")
        self.client_class.assert_not_called()
        self.assertEqual(self.entry.data["access_token"], "old-token")

    async def test_address_of_another_entry_is_refused(self) -> None:
        """Two entries would replace each other's callbacks on one server."""
        self.add_entry("192.0.2.11")
        with self.assertRaisesRegex(AbortFlow, "already_configured"):
            await self.reconfigure("192.0.2.11")
        self.client_class.assert_not_called()

    async def test_same_server_under_another_name_is_refused(self) -> None:
        """Gira returns the known token, so both entries would share one client."""
        other = self.add_entry("192.0.2.11")
        self.hass.config_entries.async_update_entry(
            other, data={**other.data, "access_token": "other-token"}
        )
        self.api.register_client.return_value = "other-token"
        with self.assertRaisesRegex(AbortFlow, "already_configured"):
            await self.reconfigure("gira.local")
        self.api.unregister_client.assert_not_called()

    async def test_address_copied_from_a_browser(self) -> None:
        """Spaces, scheme and path do not belong to the host."""
        result = await self.flow("user").async_step_user(
            {
                "host": " https://192.0.2.99/start ",
                "username": "user",
                "password": "secret",
            }
        )
        self.assertEqual(result["data"]["host"], "192.0.2.99")
        self.assertEqual(self.client_class.call_args.args[0], "192.0.2.99")
        self.api.get_ui_config.return_value = {"functions": []}
        await self.reconfigure("https://192.0.2.98/")
        self.assertEqual(self.entry.data["host"], "192.0.2.98")

    async def test_second_server_is_refused(self) -> None:
        """Two servers can use the same short IDs; repairing an entry still works."""
        manager = self.hass.config_entries.flow
        loader.async_setup(self.hass)
        integration = loader.Integration.resolve_from_root(
            self.hass, custom_components, DOMAIN
        )
        self.hass.data[loader.DATA_INTEGRATIONS][DOMAIN] = integration
        with patch("homeassistant.config_entries._load_integration"):
            result = await manager.async_init(DOMAIN, context={"source": "user"})
            self.assertEqual(result["reason"], "single_instance_allowed")
            for source, step in (
                ("reconfigure", "reconfigure"),
                ("reauth", "reauth_confirm"),
            ):
                result = await manager.async_init(
                    DOMAIN,
                    context={"source": source, "entry_id": self.entry.entry_id},
                    data=dict(self.entry.data) if source == "reauth" else None,
                )
                self.assertEqual(result["step_id"], step)
