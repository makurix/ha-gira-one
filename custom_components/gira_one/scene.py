"""Gira scene recall through the execution datapoint advertised by the channel."""

from collections.abc import Iterable
from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SCENE
from .entity import GiraFunctionEntity
from .icons import SCENE_ICONS
from .runtime import GiraConfigEntry

_RECALL_POINTS = {
    (
        "de.gira.schema.functions.FunctionScene",
        "de.gira.schema.channels.FunctionScene",
    ): "Execute",
    ("de.gira.schema.functions.Scene", "de.gira.schema.channels.SceneSet"): "Execute",
    ("de.gira.schema.functions.Scene", "de.gira.schema.channels.SceneControl"): "Scene",
}


def _is_scene(scene: Any) -> bool:
    """Accept only scenes with a number that Gira can recall."""
    if not isinstance(scene, dict):
        return False
    number = scene.get("number")
    return type(number) is int and 0 <= number <= 64


def _scene_names(function: dict[str, Any]) -> dict[int, str | None]:
    """Index scenes by their published number, also accepting legacy GPA parameters."""
    names = {}
    for scene in function.get("scenes") or []:
        if _is_scene(scene):
            number = scene["number"]
            names.setdefault(number, scene.get("name") or f"Scene {number}")
    if names:
        return names
    for param in function.get("parameters") or []:
        if param.get("key") == "Scene":
            value = str(param.get("value"))
            if (
                value.isascii()
                and value.isdecimal()
                and len(value) <= 2
                and 1 <= int(value) <= 64
            ):
                names[int(value)] = None
    return names


@callback
def _remove_deleted_scenes(
    hass: HomeAssistant,
    entry: GiraConfigEntry,
    function: dict[str, Any],
    numbers: Iterable[int],
) -> None:
    """Remove entities of scenes missing from a completely readable scene list."""
    scenes = function.get("scenes")
    if not isinstance(scenes, list) or not scenes or not all(map(_is_scene, scenes)):
        return
    prefix = f"{function['uid']}_scene_"
    current = {f"{prefix}{number}" for number in numbers}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            entity.domain == SCENE
            and entity.platform == DOMAIN
            and entity.unique_id.startswith(prefix)
            and entity.unique_id not in current
        ):
            registry.async_remove(entity.entity_id)


async def async_setup_entry(
    hass: HomeAssistant, entry: GiraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Discover only scenes with an identified number and a writable recall point."""
    data = entry.runtime_data
    entities = []
    for function in data.ui_config.get("functions", []):
        point = _RECALL_POINTS.get(
            (function.get("functionType"), function.get("channelType"))
        )
        if not point:
            continue
        if not any(
            dp.get("name") == point and dp.get("canWrite") and dp.get("uid")
            for dp in function.get("dataPoints", [])
        ):
            continue
        names = _scene_names(function)
        _remove_deleted_scenes(hass, entry, function, names)
        entities.extend(
            GiraScene(
                entry,
                data.client,
                function,
                data.hub_device_id,
                data.location_map.get(function["uid"]),
                point=point,
                number=number,
                name=name,
            )
            for number, name in names.items()
        )
    async_add_entities(entities)


class GiraScene(GiraFunctionEntity, Scene):
    """Recall one configured scene without subscribing to write-only datapoints."""

    def __init__(self, *args: Any, point: str, number: int, name: str | None) -> None:
        """Bind the recall to its function device and fixed scene number."""
        super().__init__(*args)
        self._point = point
        self._number = number
        self._attr_name = name
        icon_id = self._function_data.get("iconID")
        if type(icon_id) is int and icon_id in SCENE_ICONS:
            self._attr_icon = SCENE_ICONS[icon_id]
        self._attr_unique_id = f"{self._function_data['uid']}_scene_{number}"

    async def async_activate(self, **kwargs: Any) -> None:
        """Send exactly one recall and surface a rejected command to the caller."""
        await self._send_command(self._point, self._number)
