"""Light brightness regressions from the actual Gira callback values."""

import unittest
from typing import Any
from unittest.mock import AsyncMock, Mock

from homeassistant.components.light import ColorMode
from homeassistant.exceptions import HomeAssistantError

from custom_components.gira_one.api import GiraApiConnectionError
from custom_components.gira_one.light import GiraLight


class GiraLightTests(unittest.IsolatedAsyncioTestCase):
    """Cover brightness feedback and commands observed on actual hardware."""

    def setUp(self) -> None:
        """Create a dimmable light with an observable API boundary."""
        self.api = Mock(
            set_multiple_values=AsyncMock(return_value=True),
            set_value=AsyncMock(return_value=True),
        )
        self.light = GiraLight(
            Mock(entry_id="test-entry"),
            self.api,
            {
                "uid": "test-light",
                "displayName": "Test light",
                "functionType": "de.gira.schema.functions.KNX.Light",
                "dataPoints": [
                    {"uid": "onoff", "name": "OnOff", "canWrite": True},
                    {"uid": "brightness", "name": "Brightness", "canWrite": True},
                ],
            },
            "test-hub",
        )

    def test_real_callback_percentages_round_to_nearest_brightness(self) -> None:
        """Captured six-decimal device values must not lose a brightness step."""
        for percentage, expected in (
            ("0", 0),
            ("25.098039", 64),
            ("25.490196", 65),
            ("50.196078", 128),
            ("75", 191),
            ("100", 255),
        ):
            with self.subTest(percentage=percentage):
                self.light._update_state_from_dp_value("brightness", percentage)
                self.assertEqual(self.light.brightness, expected)

    async def test_brightness_requests_do_not_retrigger_switch_on(self) -> None:
        """Brightness alone avoids the extra ON command and its 100% excursion."""
        for state in (False, True, None):
            for brightness, percentage in ((64, 25), (191, 75), (255, 100)):
                with self.subTest(state=state, percentage=percentage):
                    self.light._attr_is_on = state
                    self.api.set_multiple_values.reset_mock()
                    await self.light.async_turn_on(brightness=brightness)
                    self.api.set_multiple_values.assert_awaited_once_with(
                        [{"uid": "brightness", "value": percentage}]
                    )

    async def test_lowest_brightness_does_not_switch_off(self) -> None:
        """HA brightness 1 rounds to 0 %, which would turn the light off."""
        await self.light.async_turn_on(brightness=1)
        self.api.set_multiple_values.assert_awaited_once_with(
            [{"uid": "brightness", "value": 1}]
        )

    async def test_color_temperature_switches_on_only_when_needed(self) -> None:
        """An extra ON would send a lit dimmer to 100 %."""
        self.light._data_points["Color-Temperature"] = {
            "uid": "temperature",
            "canWrite": True,
        }
        on = {"uid": "onoff", "value": 1}
        temperature = {"uid": "temperature", "value": 3000}
        for state, expected in (
            (True, [temperature]),
            (False, [on, temperature]),
            (None, [on, temperature]),
        ):
            with self.subTest(state=state):
                self.light._attr_is_on = state
                self.api.set_multiple_values.reset_mock()
                await self.light.async_turn_on(color_temp_kelvin=3000)
                self.api.set_multiple_values.assert_awaited_once_with(expected)

    async def test_rejected_turn_on_raises(self) -> None:
        """HA must see refused and undeliverable commands."""
        self.api.set_multiple_values.return_value = False
        with self.assertRaisesRegex(HomeAssistantError, "rejected"):
            await self.light.async_turn_on(brightness=64)
        self.api.set_multiple_values.side_effect = GiraApiConnectionError("unreachable")
        with self.assertRaisesRegex(HomeAssistantError, "unreachable"):
            await self.light.async_turn_on(brightness=64)

    async def test_brightness_only_switch_on_waits_for_hardware_feedback(self) -> None:
        """Replay the observed feedback; commands must not invent an ON state."""
        self.light._update_state_from_dp_value("onoff", "0")
        self.light._update_state_from_dp_value("brightness", "0")
        await self.light.async_turn_on(brightness=64)
        self.api.set_multiple_values.assert_awaited_once_with(
            [{"uid": "brightness", "value": 25}]
        )
        self.assertFalse(self.light.is_on)
        self.assertEqual(self.light.brightness, 0)

        # Actual callback sequence captured when starting the kitchen light at 25%.
        for uid, value in (
            ("brightness", "25"),
            ("onoff", "1"),
            ("brightness", "25.098039"),
        ):
            self.light._update_state_from_dp_value(uid, value)
        self.assertTrue(self.light.is_on)
        self.assertEqual(self.light.brightness, 64)

    async def test_plain_turn_on_keeps_the_switch_command(self) -> None:
        """A plain ON request must still reach both dimmers and binary lights."""
        for has_brightness in (True, False):
            if not has_brightness:
                self.light._data_points.pop("Brightness")
            for state in (False, True, None):
                with self.subTest(has_brightness=has_brightness, state=state):
                    self.light._attr_is_on = state
                    self.api.set_multiple_values.reset_mock()
                    await self.light.async_turn_on()
                    self.api.set_multiple_values.assert_awaited_once_with(
                        [{"uid": "onoff", "value": 1}]
                    )

    async def test_unsupported_brightness_does_not_suppress_switch_on(self) -> None:
        """An ON/OFF-only light must still switch on if brightness is passed."""
        self.light._data_points.pop("Brightness")
        await self.light.async_turn_on(brightness=64)
        self.api.set_multiple_values.assert_awaited_once_with(
            [{"uid": "onoff", "value": 1}]
        )

    async def test_turn_off_keeps_the_switch_command(self) -> None:
        """Dimmers and binary lights still turn off through their OnOff DP."""
        for has_brightness in (True, False):
            with self.subTest(has_brightness=has_brightness):
                if not has_brightness:
                    self.light._data_points.pop("Brightness")
                self.api.set_value.reset_mock()
                await self.light.async_turn_off()
                self.api.set_value.assert_awaited_once_with("onoff", 0)
        self.api.set_multiple_values.assert_not_awaited()


class ColorLightTests(unittest.IsolatedAsyncioTestCase):
    """Lights whose project limits what may be written."""

    def make(self, *writable: str, read_only: tuple[str, ...] = ()) -> GiraLight:
        """Create a light whose data point UIDs equal their names."""
        self.api = Mock(
            set_multiple_values=AsyncMock(return_value=True),
            set_value=AsyncMock(return_value=True),
        )
        light = GiraLight(
            Mock(entry_id="test-entry"),
            self.api,
            {
                "uid": "color",
                "functionType": "de.gira.schema.functions.ColoredLight",
                "dataPoints": [
                    {"uid": name, "name": name, "canWrite": name in writable}
                    for name in (*writable, *read_only)
                ],
            },
            "test-hub",
        )
        light.async_write_ha_state = Mock()
        return light

    def report(self, light: GiraLight, **values: str) -> None:
        """Deliver events one by one."""
        for name, value in values.items():
            light._update_state_from_dp_value(name, value)

    async def turn_on(self, light: GiraLight, **kwargs: Any) -> dict:
        """Turn on and return the values sent."""
        self.api.set_multiple_values.reset_mock()
        await light.async_turn_on(**kwargs)
        (payloads,) = self.api.set_multiple_values.await_args.args
        return {item["uid"]: item["value"] for item in payloads}

    def test_components_are_split_into_color_and_brightness(self) -> None:
        """The largest component is the brightness, also with a white channel."""
        light = self.make("OnOff", "Red", "Green", "Blue")
        self.report(light, Red="50.196078", Green="10.039216")
        self.assertIsNone(light.rgb_color)
        self.report(light, Blue="0")
        self.assertEqual((light.rgb_color, light.brightness), ((255, 51, 0), 128))
        for value in ("inf", "NaN", "101", None, "x"):
            self.report(light, Red=value)
        self.assertEqual((light.rgb_color, light.brightness), ((255, 51, 0), 128))
        light = self.make("OnOff", "Red", "Green", "Blue", "White")
        self.report(light, Red="0", Green="0", Blue="10", White="20")
        self.assertEqual((light.rgbw_color, light.brightness), ((0, 0, 128, 255), 51))

    async def test_dimming_very_low_keeps_the_color(self) -> None:
        """Whole percentages lose the color, the request does not."""
        light = self.make("OnOff", "Red", "Green", "Blue")
        self.report(light, OnOff="1", Red="100", Green="60", Blue="20")
        self.assertEqual(
            await self.turn_on(light, brightness=1), {"Red": 1, "Green": 1, "Blue": 0}
        )
        light.async_write_ha_state.assert_called()
        self.report(light, Red="1.176470", Green="0.784313", Blue="0")
        self.assertEqual((light.rgb_color, light.brightness), ((255, 153, 51), 1))
        self.assertEqual(
            await self.turn_on(light, brightness=255),
            {"Red": 100, "Green": 60, "Blue": 20},
        )

    async def test_color_uses_the_last_brightness(self) -> None:
        """Repeating a dark color must not dim the light further each time."""
        light = self.make("OnOff", "Red", "Green", "Blue")
        self.report(light, OnOff="1", Red="50", Green="50", Blue="50")
        for _ in range(2):
            self.assertEqual(
                await self.turn_on(light, rgb_color=(128, 64, 0)),
                {"Red": 50, "Green": 25, "Blue": 0},
            )
            self.assertEqual((light.rgb_color, light.brightness), ((255, 128, 0), 128))
        self.assertEqual(
            await self.turn_on(light, rgb_color=(0, 0, 255), brightness=51),
            {"Red": 0, "Green": 0, "Blue": 20},
        )
        self.assertEqual(
            await self.turn_on(light, rgb_color=(0, 0, 0)),
            {"Red": 0, "Green": 0, "Blue": 0},
        )
        self.assertEqual(light.rgb_color, (0, 0, 255))

    async def test_switching_off_point_by_point_keeps_the_color(self) -> None:
        """The last point to go dark must not become the remembered color."""
        light = self.make("OnOff", "Red", "Green", "Blue")
        await self.turn_on(light, rgb_color=(255, 128, 0))
        self.report(light, OnOff="1", Red="100", Green="50", Blue="0")
        self.report(light, Red="0", Green="0", OnOff="0")
        self.assertEqual((light.rgb_color, light.brightness), ((255, 128, 0), 255))
        self.assertEqual(
            await self.turn_on(light, brightness=128),
            {"OnOff": 1, "Red": 50, "Green": 25, "Blue": 0},
        )

    async def test_unknown_color_becomes_white(self) -> None:
        """A light that was dark since the start can still be dimmed."""
        light = self.make("OnOff", "Red", "Green", "Blue")
        self.report(light, OnOff="0", Red="0", Green="0", Blue="0")
        self.assertIsNone(light.rgb_color)
        self.assertEqual(
            await self.turn_on(light, brightness=128),
            {"OnOff": 1, "Red": 50, "Green": 50, "Blue": 50},
        )
        light = self.make("OnOff", "Red", "Green", "Blue", "White")
        self.assertEqual(
            await self.turn_on(light, brightness=255),
            {"OnOff": 1, "Red": 0, "Green": 0, "Blue": 0, "White": 100},
        )

    async def test_rejected_color_is_not_shown(self) -> None:
        """Only accepted requests replace the reported color."""
        light = self.make("OnOff", "Red", "Green", "Blue")
        self.report(light, OnOff="1", Red="100", Green="0", Blue="0")
        self.api.set_multiple_values.return_value = False
        with self.assertRaises(HomeAssistantError):
            await light.async_turn_on(rgb_color=(0, 255, 0))
        self.assertEqual(light.rgb_color, (255, 0, 0))

    async def test_read_only_points_are_no_controls(self) -> None:
        """Gira would reject the command, so HA must not offer it."""
        rgb = ("Red", "Green", "Blue")
        for writable, read_only, mode in (
            (("OnOff",), ("Brightness",), ColorMode.ONOFF),
            (("OnOff",), ("Color-Temperature",), ColorMode.ONOFF),
            (("OnOff", "Brightness"), rgb, ColorMode.BRIGHTNESS),
            (("OnOff", "Brightness", "Red", "Green"), ("Blue",), ColorMode.BRIGHTNESS),
            (("OnOff", "Brightness", *rgb), ("White",), ColorMode.RGB),
        ):
            with self.subTest(writable=writable, read_only=read_only):
                light = self.make(*writable, read_only=read_only)
                self.assertEqual(light.supported_color_modes, {mode})
        light = self.make("OnOff", read_only=("Brightness",))
        self.report(light, Brightness="50.196078")
        self.assertEqual(light.brightness, 128)
        self.assertEqual(await self.turn_on(light, brightness=64), {"OnOff": 1})

    async def test_read_only_brightness_on_a_color_light(self) -> None:
        """The components carry the brightness then."""
        light = self.make("OnOff", "Red", "Green", "Blue", read_only=("Brightness",))
        self.report(light, OnOff="1", Red="20", Green="0", Blue="0", Brightness="100")
        self.assertEqual((light.rgb_color, light.brightness), ((255, 0, 0), 51))
        self.assertEqual(
            await self.turn_on(light, brightness=255),
            {"Red": 100, "Green": 0, "Blue": 0},
        )

    async def test_read_only_switch_is_never_written(self) -> None:
        """Other points still work; without any, HA must see an error."""
        light = self.make("Brightness", read_only=("OnOff",))
        self.assertEqual(await self.turn_on(light, brightness=255), {"Brightness": 100})
        self.api.set_multiple_values.reset_mock()
        for command in (light.async_turn_on, light.async_turn_off):
            with self.assertRaisesRegex(HomeAssistantError, "read-only"):
                await command()
        self.api.set_multiple_values.assert_not_awaited()
        self.api.set_value.assert_not_awaited()

    def test_infinite_values_are_ignored(self) -> None:
        """They must not raise in the dispatcher."""
        light = self.make("OnOff", "Brightness", "Color-Temperature")
        for name in ("OnOff", "Brightness", "Color-Temperature"):
            for value in ("inf", float("inf"), "NaN"):
                self.assertFalse(light._update_state_from_dp_value(name, value))
