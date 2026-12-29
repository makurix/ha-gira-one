"""Stored logins and the end of an entry, against the HTTPS simulator."""

import unittest
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.exceptions import ConfigEntryAuthFailed

import tests.test_baseline as baseline
from custom_components.gira_one import (
    async_remove_entry,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.gira_one.const import DOMAIN
from dev.mock_gira import PASSWORD, TOKEN, USERNAME


class LoginTests(unittest.IsolatedAsyncioTestCase):
    """Only HA's registries, platforms and session are replaced."""

    async def asyncSetUp(self) -> None:
        """Prepare an entry whose client the server still knows."""
        await baseline.GiraBaselineTests.asyncSetUp(self)
        self.simulator.version = "v3"
        self.simulator.registered = True
        self.entry = Mock(
            entry_id="test-entry",
            domain=DOMAIN,
            data={
                "host": self.client._host,
                "username": USERNAME,
                "password": PASSWORD,
                "client_id": "urn:homeassistant:test",
                "access_token": TOKEN,
            },
        )
        self.hass.config_entries = Mock(
            async_forward_entry_setups=AsyncMock(),
            async_unload_platforms=AsyncMock(return_value=True),
        )
        module = "custom_components.gira_one."
        for patcher in (
            patch(module + "api.async_get_clientsession", return_value=self.session),
            patch(module + "async_register_device", AsyncMock(return_value="hub")),
            patch(module + "async_cleanup_stale_devices"),
            patch(module + "async_assign_missing_areas"),
            patch(module + "async_register_callbacks", AsyncMock(return_value=True)),
            patch(module + "async_track_time_interval"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    async def test_rejected_token_is_replaced_and_stored(self) -> None:
        """Otherwise every restart would have to register again."""
        self.entry.data["access_token"] = "rejected"  # noqa: S105
        self.assertTrue(await async_setup_entry(self.hass, self.entry))
        self.hass.config_entries.async_update_entry.assert_called_once_with(
            self.entry, data={**self.entry.data, "access_token": TOKEN}
        )
        self.assertEqual(self.entry.runtime_data.client.token, TOKEN)

    async def test_rejected_password_asks_for_a_new_login(self) -> None:
        """HA opens its login dialog only for this exception."""
        self.entry.data.update(access_token="rejected", password="wrong")  # noqa: S106
        with self.assertRaises(ConfigEntryAuthFailed):
            await async_setup_entry(self.hass, self.entry)
        self.hass.config_entries.async_update_entry.assert_not_called()

    async def test_unload_removes_callbacks_but_keeps_the_client(self) -> None:
        """The token stays valid for the next start."""
        await async_setup_entry(self.hass, self.entry)
        callbacks = {"valueCallback": "https://192.0.2.20/values"}
        self.simulator.callbacks = callbacks
        unload = self.hass.config_entries.async_unload_platforms
        unload.return_value = False
        self.assertFalse(await async_unload_entry(self.hass, self.entry))
        self.assertEqual(self.simulator.callbacks, callbacks)
        unload.return_value = True
        self.assertTrue(await async_unload_entry(self.hass, self.entry))
        self.assertEqual(self.simulator.callbacks, {})
        self.assertTrue(self.simulator.registered)

    async def test_removal_unregisters_the_client(self) -> None:
        """An unreachable service must not keep the entry from being removed."""
        self.simulator.error_status = 503
        await async_remove_entry(self.hass, self.entry)
        self.assertTrue(self.simulator.registered)
        self.simulator.error_status = None
        await async_remove_entry(self.hass, self.entry)
        self.assertFalse(self.simulator.registered)
