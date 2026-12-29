"""Climate behavior for the channel reported by a real Gira One server."""

import unittest
from unittest.mock import AsyncMock, Mock

from homeassistant.components.climate import HVACAction, HVACMode

from custom_components.gira_one.climate import GiraClimate


def climate(parameters: list[dict] | None = None, *, on_off: bool = False) -> tuple:
    """Build a controller; a Gira One heating controller has no OnOff point."""
    points = {
        "Current": False,
        "Set-Point": True,
        "Mode": True,
        "Status": False,
        "Heating": False,
        "Cooling": False,
    }
    if on_off:
        points["OnOff"] = True
    api = Mock(set_value=AsyncMock(return_value=True))
    entity = GiraClimate(
        Mock(entry_id="test-entry"),
        api,
        {
            "uid": "test-climate",
            "displayName": "Test climate",
            "functionType": "de.gira.schema.functions.KNX.HeatingCooling",
            "dataPoints": [
                {"uid": name, "name": name, "canWrite": writable}
                for name, writable in points.items()
            ],
            "parameters": parameters or [],
        },
        "test-hub",
    )
    entity.async_write_ha_state = Mock()
    return entity, api


class GiraClimateTests(unittest.IsolatedAsyncioTestCase):
    """Offer only what the controller can actually do."""

    def test_only_the_active_mode_is_offered(self) -> None:
        """Gira switches between heating and cooling itself, so HA only shows it."""
        entity, _ = climate()
        self.assertEqual(entity.hvac_modes, [HVACMode.HEAT])
        entity._update_state_from_dp_value("Cooling", "1")
        self.assertEqual(entity.hvac_modes, [HVACMode.COOL])
        self.assertEqual(entity.hvac_mode, HVACMode.COOL)
        entity._update_state_from_dp_value("Cooling", "0")
        self.assertEqual(entity.hvac_modes, [HVACMode.COOL])
        self.assertEqual(entity.hvac_action, HVACAction.IDLE)
        entity._update_state_from_dp_value("Heating", "1")
        self.assertEqual(entity.hvac_modes, [HVACMode.HEAT])
        self.assertEqual(entity.hvac_mode, HVACMode.HEAT)

    def test_both_names_of_the_room_temperature(self) -> None:
        """The API document says Temperature; actual firmware sends Current."""
        entity, _ = climate()
        entity._update_state_from_dp_value("Current", "21.5")
        self.assertEqual(entity.native_current_temperature, 21.5)
        entity._data_points["Temperature"] = {"uid": "Temperature"}
        entity._update_state_from_dp_value("Temperature", "5")
        self.assertEqual(entity.native_current_temperature, 21.5)
        del entity._data_points["Current"]
        entity._update_state_from_dp_value("Temperature", "22")
        self.assertEqual(entity.native_current_temperature, 22)

    async def test_off_is_kept_when_the_controller_has_it(self) -> None:
        """Switching off and back on returns to the mode Gira last reported."""
        entity, api = climate(on_off=True)
        entity._update_state_from_dp_value("Cooling", "1")
        await entity.async_set_hvac_mode(HVACMode.OFF)
        self.assertEqual(entity.hvac_mode, HVACMode.OFF)
        self.assertEqual(set(entity.hvac_modes), {HVACMode.OFF, HVACMode.COOL})
        await entity.async_set_hvac_mode(HVACMode.COOL)
        self.assertEqual(entity.hvac_mode, HVACMode.COOL)
        self.assertEqual(
            [call.args for call in api.set_value.await_args_list],
            [("OnOff", 0), ("OnOff", 1)],
        )

    def test_limits_come_from_the_project(self) -> None:
        """The GPA range and step replace HA's generic 7 to 35 degrees."""
        entity, _ = climate(
            [
                {"set": "Visu", "key": "SetPointRangeMin", "value": "15"},
                {"set": "Visu", "key": "SetPointRangeMax", "value": "28"},
                {"set": "Visu", "key": "StepSize", "value": "0.5"},
            ]
        )
        self.assertEqual((entity.min_temp, entity.max_temp), (15, 28))
        self.assertEqual(entity.target_temperature_step, 0.5)

    def test_unusable_limits_keep_the_defaults(self) -> None:
        """Broken project values must not make the target temperature unsettable."""
        for low, high, step in (
            (None, None, None),
            ("", "abc", "0"),
            ("28", "15", "-1"),
            ("nan", "inf", "nan"),
            ("15", "inf", "inf"),
            ("15", None, "x"),
        ):
            with self.subTest(low=low, high=high, step=step):
                entity, _ = climate(
                    [
                        {"key": "SetPointRangeMin", "value": low},
                        {"key": "SetPointRangeMax", "value": high},
                        {"key": "StepSize", "value": step},
                    ]
                )
                self.assertEqual((entity.min_temp, entity.max_temp), (7, 35))
                self.assertIsNone(entity.target_temperature_step)
