"""GPA-configured momentary trigger actions."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import GiraFunctionEntity
from .runtime import GiraConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: GiraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Expose unambiguous On/Off commands on writable trigger channels."""
    async_add_entities(GiraButton.discover(entry, "button"))


class GiraButton(GiraFunctionEntity, ButtonEntity):
    """Send a single configured trigger value on press."""

    _attr_name = None

    @property
    def _commands(self) -> list[str | None]:
        return [
            p.get("value")
            for p in self._function_data.get("parameters", [])
            if p.get("key") == "Command"
        ]

    @property
    def supported(self) -> bool:
        """Require one known command and a writable point."""
        return bool(
            self._function_data.get("channelType")
            in ("de.gira.schema.channels.Trigger", "de.gira.schema.channels.Trigger2")
            and self._get_dp_uid("Trigger")
            and self._can_write_dp("Trigger")
            and self._commands in (["On"], ["Off"])
        )

    async def async_press(self) -> None:
        """Trigger the configured action without replaying failed requests."""
        await self._send_command("Trigger", int(self._commands == ["On"]))
