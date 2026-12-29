"""Platform for Gira One Light entities."""

import math
from typing import Any

import homeassistant.util.color as color_util
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_XY_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DP_BLUE,
    DP_BRIGHTNESS,
    DP_COLOR_TEMPERATURE,
    DP_GREEN,
    DP_HUE_COLOR_TEMPERATURE,
    DP_HUE_XYY,
    DP_ON_OFF,
    DP_RED,
    DP_WHITE,
    FUNCTION_HUE_LIGHT,
    LIGHT,
)
from .entity import GiraOneEntity
from .runtime import GiraConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GiraConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Gira Light entities from a config entry."""
    async_add_entities(
        GiraLight.discover(config_entry, LIGHT, {FUNCTION_HUE_LIGHT: GiraHueLight})
    )


class GiraLight(GiraOneEntity, LightEntity):
    """Representation of a Gira Light."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Offer only what the project lets us control."""
        super().__init__(*args, **kwargs)
        self._color_values: dict[str, float] = {}
        self._color_points = (DP_RED, DP_GREEN, DP_BLUE)
        if self._can_write_dp(DP_WHITE):
            self._color_points += (DP_WHITE,)

        has_brightness = self._can_write_dp(DP_BRIGHTNESS)
        if all(self._can_write_dp(dp) for dp in self._color_points):
            mode = ColorMode.RGBW if DP_WHITE in self._color_points else ColorMode.RGB
        elif self._can_write_dp(DP_COLOR_TEMPERATURE):
            # shortcut: HA always shows a slider here, even without a usable Brightness.
            mode = ColorMode.COLOR_TEMP
        elif has_brightness:
            mode = ColorMode.BRIGHTNESS
        else:
            mode = ColorMode.ONOFF
        self._attr_color_mode = mode
        self._attr_supported_color_modes = {mode}

        # Without a Brightness point, the color points carry the brightness too.
        self._dims_by_color = not has_brightness and mode in (
            ColorMode.RGB,
            ColorMode.RGBW,
        )
        self._color: tuple[int, ...] | None = None
        self._requested: tuple[tuple[int, ...] | None, int | None] = (None, None)
        self._sent: list[int] = []

    def _update_state_from_dp_value(self, dp_uid_updated: str, value: Any) -> bool:
        """Update internal state. Returns True if state changed."""
        changed = False
        for dp_name, dp_info in self._data_points.items():
            if dp_info["uid"] == dp_uid_updated:
                try:
                    if dp_name == DP_ON_OFF:
                        is_on = bool(int(value))
                        if self._attr_is_on != is_on:
                            self._attr_is_on = is_on
                            changed = True
                    elif dp_name == DP_BRIGHTNESS and not self._dims_by_color:
                        # Gira 0-100 -> HA 0-255
                        brightness = round(float(value) * 255 / 100)
                        if self._attr_brightness != brightness:
                            self._attr_brightness = brightness
                            changed = True
                    elif dp_name == DP_COLOR_TEMPERATURE:
                        color_temp = int(float(value))
                        if self._attr_color_temp_kelvin != color_temp:
                            self._attr_color_temp_kelvin = color_temp
                            changed = True
                    elif dp_name in self._color_points and self.color_mode in (
                        ColorMode.RGB,
                        ColorMode.RGBW,
                    ):
                        percentage = float(value)
                        if not 0 <= percentage <= 100:
                            return False
                        self._color_values[dp_name] = percentage
                        if len(self._color_values) == len(self._color_points):
                            changed = self._update_color()
                except (ValueError, TypeError, OverflowError):
                    return False
                return changed
        return False

    def _update_color(self) -> bool:
        """Show the color points. Returns True if state changed."""
        values = [self._color_values[point] for point in self._color_points]
        if self._dims_by_color:
            state = self._split_brightness(values)
        else:
            state = tuple(round(v * 255 / 100) for v in values), self._attr_brightness
        if state == (self._color, self._attr_brightness):
            return False
        self._show_color(*state)
        return True

    def _split_brightness(
        self, values: list[float]
    ) -> tuple[tuple[int, ...] | None, int | None]:
        """Return the full-scale color and the brightness the points stand for."""
        peak = max(values)
        if peak == 0:
            # shortcut: points go dark one by one, so without a color sent by HA
            # the last one's color stays; remember older ones if that ever matters.
            return (
                self._requested if self._sent else (self._color, self._attr_brightness)
            )
        # Whole percentages are too coarse to derive the color of a dimmed light.
        if [round(v) for v in values] == self._sent:
            return self._requested
        return (
            tuple(round(v * 255 / peak) for v in values),
            max(1, round(peak * 255 / 100)),
        )

    def _show_color(
        self, color: tuple[int, ...] | None, brightness: int | None
    ) -> None:
        self._color = color
        self._attr_brightness = brightness
        if self.color_mode == ColorMode.RGBW:
            self._attr_rgbw_color = color
        else:
            self._attr_rgb_color = color

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on."""
        payloads = []
        has_brightness = ATTR_BRIGHTNESS in kwargs and self._can_write_dp(DP_BRIGHTNESS)

        # Brightness
        if has_brightness:
            ha_brightness = kwargs[ATTR_BRIGHTNESS]
            gira_brightness = max(1, round((ha_brightness / 255) * 100))
            payloads.append(
                {"uid": self._get_dp_uid(DP_BRIGHTNESS), "value": gira_brightness}
            )

        # Color Temperature
        if ATTR_COLOR_TEMP_KELVIN in kwargs and self._can_write_dp(
            DP_COLOR_TEMPERATURE
        ):
            payloads.append(
                {
                    "uid": self._get_dp_uid(DP_COLOR_TEMPERATURE),
                    "value": kwargs[ATTR_COLOR_TEMP_KELVIN],
                }
            )

        # HA translates user-selected colors to the advertised native mode.
        color = kwargs.get(ATTR_RGBW_COLOR) or kwargs.get(ATTR_RGB_COLOR)
        dims_by_color = self._dims_by_color and (color or ATTR_BRIGHTNESS in kwargs)
        percentages: list[int] = []
        if dims_by_color:
            brightness = kwargs.get(ATTR_BRIGHTNESS) or self._attr_brightness or 255
            white = (
                (0, 0, 0, 255) if self.color_mode == ColorMode.RGBW else (255, 255, 255)
            )
            color = color or self._color or white
            peak = max(color) or 1
            color = tuple(round(component * 255 / peak) for component in color)
            level = max(1, brightness * 100 / 255)
            percentages = [round(component * level / 255) for component in color]
        elif color and self.color_mode in (ColorMode.RGB, ColorMode.RGBW):
            percentages = [round(component * 100 / 255) for component in color]
        payloads.extend(
            {"uid": self._get_dp_uid(point), "value": value}
            for point, value in zip(self._color_points, percentages, strict=False)
        )

        # Brightness also switches on; an extra ON can recall switch-on brightness.
        await self._send_turn_on(payloads, not has_brightness and not self._attr_is_on)

        if dims_by_color and any(percentages):
            # Later events then match the request, whatever order they come in.
            self._sent = percentages
            self._color_values = dict(
                zip(self._color_points, percentages, strict=False)
            )
            self._requested = (color, brightness)
            self._show_color(color, brightness)
            self.async_write_ha_state()

    async def _send_turn_on(
        self, payloads: list[dict[str, Any]], switch_on: bool
    ) -> None:
        """Send the values, with an ON if requested or if there is nothing else."""
        if (switch_on or not payloads) and self._can_write_dp(DP_ON_OFF):
            payloads.insert(0, {"uid": self._get_dp_uid(DP_ON_OFF), "value": 1})
        if payloads:
            await self._send_values(payloads)
        else:
            # Raises, because the point is missing or read-only.
            await self._send_command(DP_ON_OFF, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off."""
        await self._send_command(DP_ON_OFF, 0)


class GiraHueLight(GiraLight):
    """A Philips Hue light, whose color is one packed xyY number.

    Values read from a Gira One Server fit KNX DPT 242.600: 16 bits x, 16 bits y,
    8 bits brightness and 8 bits flags. Color temperatures are taken as kelvin.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Offer the color modes the project grants write access to."""
        super().__init__(*args, **kwargs)
        self._last_brightness = 255
        modes = {
            mode
            for mode, point in (
                (ColorMode.COLOR_TEMP, DP_HUE_COLOR_TEMPERATURE),
                (ColorMode.XY, DP_HUE_XYY),
            )
            if self._can_write_dp(point)
        }
        if modes:
            self._attr_supported_color_modes = modes
            self._attr_color_mode = (
                ColorMode.COLOR_TEMP if ColorMode.COLOR_TEMP in modes else ColorMode.XY
            )

    def _update_state_from_dp_value(self, dp_uid_updated: str, value: Any) -> bool:
        """Decode the Hue color points and leave the others to the base class."""
        if dp_uid_updated == self._get_dp_uid(DP_HUE_COLOR_TEMPERATURE):
            return self._update_color_temperature(value)
        if dp_uid_updated == self._get_dp_uid(DP_HUE_XYY):
            return self._update_xy(value)
        changed = super()._update_state_from_dp_value(dp_uid_updated, value)
        if self._attr_brightness:
            self._last_brightness = self._attr_brightness
        return changed

    def _update_color_temperature(self, value: Any) -> bool:
        try:
            kelvin = round(float(value))
        except (ValueError, TypeError, OverflowError):
            return False
        if kelvin <= 0 or kelvin == self._attr_color_temp_kelvin:
            return False
        self._attr_color_temp_kelvin = kelvin
        # shortcut: Gira reports no active mode, so the point that changed last wins.
        self._set_color_mode(ColorMode.COLOR_TEMP)
        return True

    def _update_xy(self, value: Any) -> bool:
        try:
            packed = int(value).to_bytes(6, "big")
        except (ValueError, TypeError, OverflowError):
            return False
        # Bit 1 marks x and y as valid; a lamp without a color reports 0.
        if not packed[5] & 2:
            return False
        xy = (
            round(int.from_bytes(packed[:2], "big") / 65535, 4),
            round(int.from_bytes(packed[2:4], "big") / 65535, 4),
        )
        if xy == self._attr_xy_color:
            return False
        self._attr_xy_color = xy
        # Setting a color temperature may also move xy, which is not a color change.
        kelvin = self._attr_color_temp_kelvin
        if kelvin is None or math.dist(xy, _white_point(kelvin)) > 0.05:
            self._set_color_mode(ColorMode.XY)
        return True

    def _set_color_mode(self, mode: ColorMode) -> None:
        if mode in (self._attr_supported_color_modes or ()):
            self._attr_color_mode = mode

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Send colors with their brightness, which is part of the xyY value."""
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        payloads = []
        requested: dict[str, Any] = {}
        if brightness is not None and self._can_write_dp(DP_BRIGHTNESS):
            requested["_last_brightness"] = max(1, brightness)
            payloads.append(
                {
                    "uid": self._get_dp_uid(DP_BRIGHTNESS),
                    "value": max(1, round(brightness * 100 / 255)),
                }
            )
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            kelvin = min(
                max(kwargs[ATTR_COLOR_TEMP_KELVIN], self.min_color_temp_kelvin),
                self.max_color_temp_kelvin,
            )
            requested["_attr_color_mode"] = ColorMode.COLOR_TEMP
            requested["_attr_color_temp_kelvin"] = kelvin
            payloads.append(
                {"uid": self._get_dp_uid(DP_HUE_COLOR_TEMPERATURE), "value": kelvin}
            )
        elif ATTR_XY_COLOR in kwargs:
            requested["_attr_color_mode"] = ColorMode.XY
            requested["_attr_xy_color"] = kwargs[ATTR_XY_COLOR]
            x, y = (round(part * 65535) for part in kwargs[ATTR_XY_COLOR])
            level = self._last_brightness if brightness is None else max(1, brightness)
            payloads.append(
                {
                    "uid": self._get_dp_uid(DP_HUE_XYY),
                    "value": x << 32 | y << 16 | level << 8 | 3,
                }
            )
        await self._send_turn_on(payloads, not self._attr_is_on)
        # Gira sends no event when the requested value is already stored.
        for name, value in requested.items():
            setattr(self, name, value)
        self.async_write_ha_state()


def _white_point(kelvin: int) -> tuple[float, float]:
    """Return the xy color HA uses for a color temperature."""
    return color_util.color_RGB_to_xy(
        *(round(part) for part in color_util.color_temperature_to_rgb(kelvin))
    )
