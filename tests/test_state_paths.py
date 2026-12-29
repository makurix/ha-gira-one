"""Values between Gira and entities, and the devices those entities belong to."""

import unittest
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import AsyncMock, Mock

from homeassistant.components.light import ColorMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send

import tests.test_connection as connection
from custom_components.gira_one import climate, light, sensor
from custom_components.gira_one.const import DOMAIN, SIGNAL_DATA_UPDATE
from custom_components.gira_one.devices import (
    async_cleanup_stale_devices,
    async_register_device,
)
from tests import runtime


class StatePathTests(unittest.IsolatedAsyncioTestCase):
    """Create entities as HA does; every point's UID is its name."""

    async def asyncSetUp(self) -> None:
        """Deliver pushed values through HA's real dispatcher."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.addAsyncCleanup(self.hass.async_stop, force=True)

    async def load(self, platform: ModuleType, kind: str, **values: str) -> dict:
        """Add a function's entities, keyed by unique ID, with their first values."""
        points = [{"uid": name, "value": value} for name, value in values.items()]
        self.api = Mock(
            available=True,
            set_value=AsyncMock(return_value=True),
            get_value=AsyncMock(
                side_effect=lambda uid: {
                    "values": [point for point in points if point["uid"] == uid]
                }
            ),
            get_function_values=AsyncMock(return_value={"values": points}),
        )
        function = {
            "uid": "test",
            "displayName": "Test",
            "functionType": f"de.gira.schema.functions.{kind}",
            "dataPoints": [
                {"uid": name, "name": name, "canRead": True, "canWrite": True}
                for name in values
            ],
        }
        data = runtime(client=self.api, ui_config={"functions": [function]})
        add = Mock()
        await platform.async_setup_entry(
            self.hass, Mock(entry_id="entry", runtime_data=data), add
        )
        found = {entity.unique_id: entity for entity in add.call_args.args[0]}
        for entity in found.values():
            entity.hass = self.hass
            entity.async_on_remove = self.addCleanup
            # A dispatcher target must be recognizable as an event loop callback.
            entity.async_write_ha_state = Mock(_hass_callback=True)
            await entity.async_added_to_hass()
            entity.async_write_ha_state.reset_mock()
        return found

    def push(self, point: str, value: str) -> None:
        """Deliver a value as the callback view does."""
        async_dispatcher_send(self.hass, f"{SIGNAL_DATA_UPDATE}_entry", point, value)

    async def test_target_temperature_is_sent_and_shown(self) -> None:
        """The new target shows without waiting for Gira's event."""
        points = {"Current": "20", "Set-Point": "21"}
        entity = (await self.load(climate, "KNX.HeatingCooling", **points))["test"]
        self.assertEqual(entity.native_target_temperature, 21)
        await entity.async_set_temperature(temperature=22.5)
        self.api.set_value.assert_awaited_once_with("Set-Point", 22.5)
        self.assertEqual(entity.native_target_temperature, 22.5)
        entity.async_write_ha_state.assert_called_once_with()

    async def test_presets_use_the_knx_mode_numbers(self) -> None:
        """Written out here, so that a swapped constant is noticed."""
        points = {"Mode": "0", "Status": "0", "Heating": "0"}
        entity = (await self.load(climate, "KNX.HeatingCooling", **points))["test"]
        presets = {"comfort": 1, "away": 2, "eco": 3, "protection": 4}
        self.assertEqual(set(entity.preset_modes), set(presets))
        for preset, number in presets.items():
            with self.subTest(preset=preset):
                self.api.set_value.reset_mock()
                await entity.async_set_preset_mode(preset)
                self.api.set_value.assert_awaited_once_with("Mode", number)
                self.push("Status", str(number))
                self.assertEqual(entity.preset_mode, preset)

    async def test_temperature_sensors_follow_only_their_own_point(self) -> None:
        """Both sensors of a controller receive every value of the server."""
        for name in ("Current", "Temperature"):
            with self.subTest(name=name):
                points = {name: "20.5", "Set-Point": "21"}
                found = await self.load(sensor, "KNX.HeatingCooling", **points)
                # Changed IDs would orphan the users' entities and their history.
                self.assertEqual(
                    set(found), {"test_current_temperature", "test_target_temperature"}
                )
                current = found["test_current_temperature"]
                target = found["test_target_temperature"]
                self.assertEqual(
                    (current.native_value, target.native_value), (20.5, 21)
                )
                self.push(name, "19")
                self.assertEqual((current.native_value, target.native_value), (19, 21))
                current.async_write_ha_state.assert_called_once_with()
                target.async_write_ha_state.assert_not_called()
                self.push("Set-Point", "23")
                self.assertEqual((current.native_value, target.native_value), (19, 23))

    async def test_pushed_color_temperature_is_shown(self) -> None:
        """Gira reports kelvin."""
        points = {"OnOff": "1", "Color-Temperature": "4000"}
        entity = (await self.load(light, "TunableLight", **points))["test"]
        self.push("Color-Temperature", "2700")
        self.assertEqual(entity.color_mode, ColorMode.COLOR_TEMP)
        self.assertEqual(entity.color_temp_kelvin, 2700)
        entity.async_write_ha_state.assert_called_once_with()


class DeviceCleanupTests(unittest.IsolatedAsyncioTestCase):
    """Use HA's real device registry."""

    asyncSetUp = connection.HostFlowTests.asyncSetUp
    add_entry = connection.HostFlowTests.add_entry
    add_devices = connection.HostFlowTests.add_devices

    async def test_only_devices_of_vanished_functions_are_removed(self) -> None:
        """The server is no function, but every other device hangs on it."""
        hub = await async_register_device(self.hass, self.entry, self.api)
        self.add_devices(("kept", "Switch"), ("vanished", "Switch"))
        function = {"uid": "kept", "functionType": "de.gira.schema.functions.Switch"}
        async_cleanup_stale_devices(self.hass, self.entry, {"functions": [function]})
        registry = dr.async_get(self.hass)
        left = dr.async_entries_for_config_entry(registry, self.entry.entry_id)
        self.assertIn(hub, [device.id for device in left])
        self.assertEqual(
            {identifier for device in left for identifier in device.identifiers},
            {(DOMAIN, self.entry.unique_id), (DOMAIN, "kept")},
        )
