"""Cover positions and the direction shown while a cover moves."""

import unittest
from unittest.mock import AsyncMock, Mock

from homeassistant.exceptions import HomeAssistantError

from custom_components.gira_one.cover import GiraCover


class GiraCoverTests(unittest.IsolatedAsyncioTestCase):
    """Drive one cover with commands and Gira events."""

    def make(
        self, *names: str, position: str | None = "50", accepted: bool = True
    ) -> GiraCover:
        """Create a cover whose data point UIDs equal their names."""
        cover = GiraCover(
            Mock(entry_id="test-entry"),
            Mock(set_value=AsyncMock(return_value=accepted)),
            {
                "uid": "cover",
                "displayName": "Cover",
                "functionType": "de.gira.schema.functions.Covering",
                "dataPoints": [
                    {"uid": name, "name": name, "canWrite": name != "Movement"}
                    for name in names
                ],
            },
            "test-hub",
        )
        cover.async_write_ha_state = Mock()
        if position is not None:
            cover._update_state_from_dp_value("Position", position)
        return cover

    def make_full(self, **kwargs: str | bool | None) -> GiraCover:
        """Create a cover with every point of a BlindWithPos channel."""
        return self.make(
            "Position",
            "Slat-Position",
            "Up-Down",
            "Step-Up-Down",
            "Movement",
            **kwargs,
        )

    def assert_direction(self, cover: GiraCover, direction: str | None) -> None:
        """Compare both direction flags."""
        self.assertEqual(
            (cover.is_opening, cover.is_closing),
            (direction == "opening", direction == "closing"),
        )

    def test_positions_round_without_faking_an_end(self) -> None:
        """Only the end positions themselves are reported as such."""
        cover = self.make_full()
        for gira, position in (
            ("0", 100),
            ("25.098039", 75),
            ("74.901961", 25),
            ("99.607843", 1),
            ("100", 0),
        ):
            with self.subTest(gira=gira):
                cover._update_state_from_dp_value("Position", gira)
                cover._update_state_from_dp_value("Slat-Position", gira)
                self.assertEqual(cover.current_cover_position, position)
                self.assertEqual(cover.current_cover_tilt_position, position)
                self.assertEqual(cover.is_closed, gira == "100")

    async def test_no_direction_without_movement_feedback(self) -> None:
        """Nothing would ever end the motion of such a cover."""
        for names in (("Up-Down", "Step-Up-Down"), ("Position",)):
            cover = self.make(*names)
            await cover.async_open_cover()
            self.assert_direction(cover, None)
            await cover.async_close_cover()
            self.assert_direction(cover, None)

    async def test_direction_follows_commands_until_movement_ends(self) -> None:
        """Commands show their direction and Movement 0 always clears it."""
        for command, args, direction in (
            ("async_open_cover", {}, "opening"),
            ("async_close_cover", {}, "closing"),
            ("async_set_cover_position", {"position": 80}, "opening"),
            ("async_set_cover_position", {"position": 20}, "closing"),
            ("async_set_cover_position", {"position": 50}, None),
        ):
            for events in (("0",), ("1", "0")):
                with self.subTest(command=command, args=args, events=events):
                    cover = self.make_full()
                    await getattr(cover, command)(**args)
                    self.assert_direction(cover, direction)
                    for value in events:
                        cover._update_state_from_dp_value("Movement", value)
                    self.assert_direction(cover, None)

    async def test_commands_at_the_end_position_show_no_motion(self) -> None:
        """Gira sends no event for a cover that is already there."""
        cover = self.make_full(position="0")
        await cover.async_open_cover()
        self.assert_direction(cover, None)
        cover = self.make_full(position="100")
        await cover.async_close_cover()
        self.assert_direction(cover, None)

    async def test_open_while_moving_to_the_open_position(self) -> None:
        """The requested position is not yet the real one."""
        cover = self.make_full()
        await cover.async_set_cover_position(position=100)
        await cover.async_open_cover()
        self.assert_direction(cover, "opening")

    async def test_stopping_the_tilt_ends_the_motion(self) -> None:
        """Both stop services send the same command."""
        cover = self.make_full()
        await cover.async_open_cover()
        await cover.async_stop_cover_tilt()
        self.assert_direction(cover, None)

    async def test_external_movement_gets_its_direction_from_reports(self) -> None:
        """Movement itself does not tell the direction."""
        for reports, direction in (
            (("45", "40"), "opening"),
            (("55", "60"), "closing"),
        ):
            cover = self.make_full()
            cover._update_state_from_dp_value("Movement", "1")
            for report in reports:
                cover._update_state_from_dp_value("Position", report)
            self.assert_direction(cover, direction)
            self.assertTrue(cover._update_state_from_dp_value("Movement", "0"))
            self.assert_direction(cover, None)

    async def test_requested_position_is_no_report(self) -> None:
        """Reports on the way to the target must not reverse the direction."""
        cover = self.make_full()
        await cover.async_set_cover_position(position=20)
        for movement in ("0", "1"):
            cover._update_state_from_dp_value("Movement", movement)
        cover._update_state_from_dp_value("Position", "55")
        self.assert_direction(cover, None)
        cover._update_state_from_dp_value("Position", "60")
        self.assert_direction(cover, "closing")

    async def test_rejected_commands_leave_the_state(self) -> None:
        """A refused command must not show motion or a new position."""
        cover = self.make_full(accepted=False)
        for command, args in (
            (cover.async_open_cover, {}),
            (cover.async_close_cover, {}),
            (cover.async_set_cover_position, {"position": 80}),
        ):
            with self.assertRaises(HomeAssistantError):
                await command(**args)
            self.assert_direction(cover, None)
            self.assertEqual(cover.current_cover_position, 50)


if __name__ == "__main__":
    unittest.main()
