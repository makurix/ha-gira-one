"""Platform for Gira One Switch entities."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DP_ON_OFF,
    SWITCH,
)
from .entity import GiraOneEntity
from .icons import SWITCH_ICONS
from .runtime import GiraConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GiraConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Gira Switch entities from a config entry."""
    async_add_entities(GiraSwitch.discover(config_entry, SWITCH))


class GiraSwitch(GiraOneEntity, SwitchEntity):
    """Representation of a Gira Switch."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize the Gira Switch."""
        super().__init__(*args, **kwargs)
        icon_id = self._function_data.get("iconID")
        self._icons = SWITCH_ICONS.get(icon_id) if type(icon_id) is int else None

    @property
    def icon(self) -> str | None:
        """Use the chosen GPA pictogram once the switch state is known."""
        if self._icons is None or self.is_on is None:
            return None
        return self._icons[1 if self.is_on else 0]

    def _update_state_from_dp_value(self, dp_uid_updated: str, value: Any) -> bool:
        """Update internal state. Returns True if state changed."""
        for dp_name, dp_info in self._data_points.items():
            if dp_info["uid"] == dp_uid_updated:
                if dp_name == DP_ON_OFF:
                    try:
                        is_on = bool(int(value))
                    except (ValueError, TypeError, OverflowError):
                        return False
                    if self._attr_is_on != is_on:
                        self._attr_is_on = is_on
                        return True
                return False
        return False

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        await self._send_command(DP_ON_OFF, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        await self._send_command(DP_ON_OFF, 0)
