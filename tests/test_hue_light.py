"""Philips Hue lights, using values read from a Gira One Server."""

import unittest
from typing import Any
from unittest.mock import AsyncMock, Mock

from homeassistant.components.light import ColorMode
from homeassistant.exceptions import HomeAssistantError

from custom_components.gira_one.api import GiraApiConnectionError
from custom_components.gira_one.const import (
    FUNCTION_HUE_LIGHT,
    GIRA_FUNCTION_TYPE_TO_HA_PLATFORM,
    LIGHT,
)
from custom_components.gira_one.light import GiraHueLight, GiraLight, async_setup_entry

BLUE = "43263498092547"  # 0x2759_116F_80_03
WARM = "170825311780867"  # 0x9B5D_5E07_00_03, read together with 2000 K


def hue_function(*writable: str) -> dict:
    """Return a Hue function with the points of a real project."""
    return {
        "uid": "hue",
        "displayName": "Hue",
        "functionType": FUNCTION_HUE_LIGHT,
        "dataPoints": [
            {"uid": name, "name": name, "canWrite": name in writable}
            for name in ("OnOff", "Brightness", "ColorTemperature", "xyY", "RGB")
        ],
    }


class GiraHueLightTests(unittest.IsolatedAsyncioTestCase):
    """Cover the packed color value and the switch between white and color."""

    def make(self, *writable: str) -> GiraHueLight:
        """Create a Hue light with an observable API boundary."""
        self.api = Mock(set_multiple_values=AsyncMock(return_value=True))
        light = GiraHueLight(
            Mock(entry_id="test-entry"), self.api, hue_function(*writable), "test-hub"
        )
        light.async_write_ha_state = Mock()
        return light

    def setUp(self) -> None:
        """Create a light that can do everything."""
        self.light = self.make("OnOff", "Brightness", "ColorTemperature", "xyY")

    async def turn_on(self, **kwargs: Any) -> dict:
        """Turn on and return the values sent, in order."""
        self.api.set_multiple_values.reset_mock()
        await self.light.async_turn_on(**kwargs)
        (payloads,) = self.api.set_multiple_values.await_args.args
        return {item["uid"]: item["value"] for item in payloads}

    async def test_setup_uses_the_hue_class_only_for_hue_functions(self) -> None:
        """The platform must find Hue lights and keep the other light class."""
        self.assertEqual(GIRA_FUNCTION_TYPE_TO_HA_PLATFORM[FUNCTION_HUE_LIGHT], LIGHT)
        plain = {
            "uid": "knx",
            "functionType": "de.gira.schema.functions.KNX.Light",
            "dataPoints": [],
        }
        entry = Mock(domain="gira_one", entry_id="test-entry")
        data = {
            "api_client": self.api,
            "ui_config": {"functions": [hue_function(), plain]},
            "hub_device_id": "test-hub",
        }
        added = Mock()
        await async_setup_entry(
            Mock(data={"gira_one": {"test-entry": data}}), entry, added
        )
        self.assertEqual(
            [type(entity) for entity in added.call_args.args[0]],
            [GiraHueLight, GiraLight],
        )

    def test_modes_follow_write_access(self) -> None:
        """Only controls that Gira lets us set are offered."""
        for writable, modes in (
            (("ColorTemperature", "xyY"), {ColorMode.COLOR_TEMP, ColorMode.XY}),
            (("ColorTemperature",), {ColorMode.COLOR_TEMP}),
            (("xyY",), {ColorMode.XY}),
            ((), {ColorMode.BRIGHTNESS}),
        ):
            with self.subTest(writable=writable):
                light = self.make(*writable)
                self.assertEqual(light.supported_color_modes, modes)
                self.assertIn(light.color_mode, modes)

    def test_real_values_are_decoded(self) -> None:
        """A blue lamp and a lamp at 2000 K, as read from the server."""
        self.light._update_state_from_dp_value("ColorTemperature", "6536")
        self.assertTrue(self.light._update_state_from_dp_value("xyY", BLUE))
        self.assertEqual(self.light.xy_color, (0.1537, 0.0681))
        self.assertEqual(self.light.color_mode, ColorMode.XY)
        self.assertFalse(self.light._update_state_from_dp_value("xyY", BLUE))

        self.light._update_state_from_dp_value("ColorTemperature", "2000")
        self.light._update_state_from_dp_value("xyY", WARM)
        self.assertEqual(self.light.color_temp_kelvin, 2000)
        self.assertEqual(self.light.color_mode, ColorMode.COLOR_TEMP)

    def test_unusable_values_are_ignored(self) -> None:
        """An unset lamp reports 1; broken values must not raise."""
        for point in ("xyY", "ColorTemperature"):
            for value in ("1" if point == "xyY" else "0", "", None, "-1", "x", "inf"):
                with self.subTest(point=point, value=value):
                    self.assertFalse(
                        self.light._update_state_from_dp_value(point, value)
                    )
        self.assertFalse(self.light._update_state_from_dp_value("xyY", str(2**48)))
        self.assertIsNone(self.light.xy_color)

    async def test_color_is_sent_with_brightness(self) -> None:
        """The color value carries a brightness, so it must match the lamp."""
        self.light._update_state_from_dp_value("OnOff", "1")
        self.light._update_state_from_dp_value("Brightness", "50.196079")
        xy = (0x2759 / 65535, 0x116F / 65535)
        self.assertEqual(await self.turn_on(xy_color=xy), {"xyY": int(BLUE)})
        self.assertEqual(self.light.color_mode, ColorMode.XY)

        sent = await self.turn_on(xy_color=xy, brightness=255)
        self.assertEqual(sent["Brightness"], 100)
        self.assertEqual(sent["xyY"] >> 8 & 0xFF, 255)

    async def test_color_after_off_uses_the_last_brightness(self) -> None:
        """Off reports brightness 0, which must not become a black color."""
        self.light._update_state_from_dp_value("Brightness", "50.196079")
        self.light._update_state_from_dp_value("OnOff", "0")
        self.light._update_state_from_dp_value("Brightness", "0")
        sent = await self.turn_on(xy_color=(0.3, 0.3))
        self.assertEqual(sent["OnOff"], 1)
        self.assertEqual(sent["xyY"] >> 8 & 0xFF, 128)

    async def test_requests_hold_until_gira_answers(self) -> None:
        """Missing feedback must not show old values or undo a brightness."""
        self.light._update_state_from_dp_value("OnOff", "1")
        self.light._update_state_from_dp_value("Brightness", "50.196079")
        self.light._update_state_from_dp_value("ColorTemperature", "6536")
        await self.turn_on(brightness=255)
        sent = await self.turn_on(xy_color=(0.6, 0.3))
        self.assertEqual(sent["xyY"] >> 8 & 0xFF, 255)
        self.assertEqual(self.light.xy_color, (0.6, 0.3))
        warmest = self.light.min_color_temp_kelvin
        self.assertEqual(
            await self.turn_on(color_temp_kelvin=1000), {"ColorTemperature": warmest}
        )
        self.assertEqual(self.light.color_temp_kelvin, warmest)
        self.light.async_write_ha_state.assert_called()

    async def test_dimming_keeps_a_mode_that_changed_meanwhile(self) -> None:
        """An event during the request must win over the mode from before it."""
        self.light._update_state_from_dp_value("OnOff", "1")
        self.light._update_state_from_dp_value("xyY", BLUE)

        async def event_during_request(_payloads: list) -> bool:
            self.light._update_state_from_dp_value("ColorTemperature", "2700")
            return True

        self.api.set_multiple_values.side_effect = event_during_request
        await self.turn_on(brightness=100)
        self.assertEqual(self.light.color_mode, ColorMode.COLOR_TEMP)

    async def test_plain_and_dim_commands(self) -> None:
        """Turning on needs OnOff; dimming a lit lamp does not."""
        self.light._update_state_from_dp_value("OnOff", "1")
        self.assertEqual(await self.turn_on(), {"OnOff": 1})
        self.assertEqual(await self.turn_on(brightness=1), {"Brightness": 1})

    async def test_white_after_color_without_an_event(self) -> None:
        """Choosing the stored temperature again must still leave color mode."""
        self.light._update_state_from_dp_value("OnOff", "1")
        self.light._update_state_from_dp_value("ColorTemperature", "2700")
        self.light._update_state_from_dp_value("xyY", BLUE)
        self.assertEqual(
            await self.turn_on(color_temp_kelvin=2700), {"ColorTemperature": 2700}
        )
        self.assertEqual(self.light.color_mode, ColorMode.COLOR_TEMP)

        for failure in (
            {"return_value": False},
            {"side_effect": GiraApiConnectionError("unreachable")},
        ):
            self.api.set_multiple_values.configure_mock(**failure)
            with self.assertRaises(HomeAssistantError):
                await self.turn_on(xy_color=(0.15, 0.06))
            self.assertEqual(self.light.color_mode, ColorMode.COLOR_TEMP)

    async def test_unusable_attribute_never_sends_an_empty_list(self) -> None:
        """A lit lamp still gets a plain ON if nothing else can be sent."""
        self.light._update_state_from_dp_value("OnOff", "1")
        self.assertEqual(await self.turn_on(transition=2), {"OnOff": 1})


if __name__ == "__main__":
    unittest.main()
