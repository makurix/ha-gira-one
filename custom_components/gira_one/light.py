"""Platform for Gira One Light entities."""

import logging
import math
from typing import Any

import homeassistant.util.color as color_util
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_XY_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import GiraApiClient
from .const import (
    DATA_API_CLIENT,
    DATA_HUB_DEVICE_ID,
    DATA_LOCATION_MAP,
    DATA_UI_CONFIG,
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
    GIRA_FUNCTION_TYPE_TO_HA_PLATFORM,
    LIGHT,
)
from .entity import GiraOneEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Gira Light entities from a config entry."""
    api_client: GiraApiClient = hass.data[config_entry.domain][config_entry.entry_id][
        DATA_API_CLIENT
    ]
    ui_config: dict[str, Any] = hass.data[config_entry.domain][config_entry.entry_id][
        DATA_UI_CONFIG
    ]
    location_map: dict[str, str] = hass.data[config_entry.domain][
        config_entry.entry_id
    ].get(DATA_LOCATION_MAP, {})
    hub_device_id: str = hass.data[config_entry.domain][config_entry.entry_id][
        DATA_HUB_DEVICE_ID
    ]

    entities = []
    for function_data in ui_config.get("functions", []):
        if (
            GIRA_FUNCTION_TYPE_TO_HA_PLATFORM.get(function_data.get("functionType"))
            == LIGHT
        ):
            suggested_area = location_map.get(function_data.get("uid"))
            light_class = (
                GiraHueLight
                if function_data["functionType"] == FUNCTION_HUE_LIGHT
                else GiraLight
            )
            entities.append(
                light_class(
                    config_entry,
                    api_client,
                    function_data,
                    hub_device_id,
                    suggested_area,
                )
            )
            _LOGGER.info(
                "Adding Gira Light: %s (UID: %s)",
                function_data.get("displayName"),
                function_data.get("uid"),
            )
    async_add_entities(entities)


class GiraLight(GiraOneEntity, LightEntity):
    """Representation of a Gira Light."""

    def __init__(
        self,
        config_entry: ConfigEntry,
        api_client: GiraApiClient,
        function_data: dict[str, Any],
        hub_device_id: str,
        suggested_area: str | None = None,
    ) -> None:
        """Initialize the Gira Light."""
        super().__init__(
            config_entry, api_client, function_data, hub_device_id, suggested_area
        )

        # Light-specific attributes
        self._attr_is_on = None
        self._attr_brightness = None
        self._attr_color_temp_kelvin = None
        self._color_values: dict[str, int] = {}
        self._color_points = (DP_RED, DP_GREEN, DP_BLUE)
        if self._has_dp(DP_WHITE):
            self._color_points += (DP_WHITE,)

        if all(self._has_dp(dp) for dp in self._color_points):
            mode = ColorMode.RGBW if self._has_dp(DP_WHITE) else ColorMode.RGB
        elif self._has_dp(DP_COLOR_TEMPERATURE):
            mode = ColorMode.COLOR_TEMP
        elif self._has_dp(DP_BRIGHTNESS):
            mode = ColorMode.BRIGHTNESS
        else:
            mode = ColorMode.ONOFF
        self._attr_color_mode = mode
        self._attr_supported_color_modes = {mode}

    async def _fetch_initial_state(self) -> None:
        """Fetch the initial state of the light."""
        try:
            data = await self._api.get_function_values(self._function_data)
            if data and "values" in data:
                for dp_value_info in data["values"]:
                    self._update_state_from_dp_value(
                        dp_value_info["uid"], dp_value_info["value"]
                    )
        except Exception as e:
            _LOGGER.exception(
                "Error fetching initial state for light %s: %s", self._display_name, e
            )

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
                    elif dp_name == DP_BRIGHTNESS:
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
                    elif dp_name in self._color_points:
                        percentage = float(value)
                        if not 0 <= percentage <= 100:
                            return False
                        self._color_values[dp_name] = round(percentage * 255 / 100)
                        if all(
                            point in self._color_values for point in self._color_points
                        ):
                            color = tuple(
                                self._color_values[point]
                                for point in self._color_points
                            )
                            if (
                                self.color_mode == ColorMode.RGBW
                                and self.rgbw_color != color
                            ):
                                self._attr_rgbw_color = color
                                changed = True
                            elif (
                                self.color_mode == ColorMode.RGB
                                and self.rgb_color != color
                            ):
                                self._attr_rgb_color = color
                                changed = True
                except (ValueError, TypeError):
                    return False
                return changed
        return False

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on."""
        payloads = []
        has_brightness = ATTR_BRIGHTNESS in kwargs and self._has_dp(DP_BRIGHTNESS)

        # Brightness
        if has_brightness:
            ha_brightness = kwargs[ATTR_BRIGHTNESS]
            gira_brightness = max(1, round((ha_brightness / 255) * 100))
            payloads.append(
                {"uid": self._get_dp_uid(DP_BRIGHTNESS), "value": gira_brightness}
            )

        # Color Temperature
        if ATTR_COLOR_TEMP_KELVIN in kwargs and self._has_dp(DP_COLOR_TEMPERATURE):
            payloads.append(
                {
                    "uid": self._get_dp_uid(DP_COLOR_TEMPERATURE),
                    "value": kwargs[ATTR_COLOR_TEMP_KELVIN],
                }
            )

        # HA translates user-selected colors to the advertised native mode.
        color = kwargs.get(ATTR_RGBW_COLOR) or kwargs.get(ATTR_RGB_COLOR)
        if color is None and ATTR_HS_COLOR in kwargs:
            color = color_util.color_hs_to_RGB(*kwargs[ATTR_HS_COLOR])
        if color is not None and self.color_mode in (ColorMode.RGB, ColorMode.RGBW):
            payloads.extend(
                {"uid": self._get_dp_uid(point), "value": round(component * 100 / 255)}
                for point, component in zip(self._color_points, color, strict=False)
            )

        # Brightness also switches on; an extra ON can recall switch-on brightness.
        if (
            self._has_dp(DP_ON_OFF)
            and not has_brightness
            and (not self._attr_is_on or not payloads)
        ):
            payloads.insert(0, {"uid": self._get_dp_uid(DP_ON_OFF), "value": 1})

        if payloads:
            # Use the more efficient multi-value call if available
            await self._send_values(payloads)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off."""
        if self._has_dp(DP_ON_OFF):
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
        if brightness is not None and self._has_dp(DP_BRIGHTNESS):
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
        if not self._attr_is_on or not payloads:
            payloads.insert(0, {"uid": self._get_dp_uid(DP_ON_OFF), "value": 1})
        await self._send_values(payloads)
        # Gira sends no event when the requested value is already stored.
        for name, value in requested.items():
            setattr(self, name, value)
        self.async_write_ha_state()


def _white_point(kelvin: int) -> tuple[float, float]:
    """Return the xy color HA uses for a color temperature."""
    return color_util.color_RGB_to_xy(
        *(round(part) for part in color_util.color_temperature_to_rgb(kelvin))
    )
