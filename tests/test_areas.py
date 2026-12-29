"""Rooms from the Gira project reach Home Assistant's device registry."""

import asyncio
import unittest
from tempfile import TemporaryDirectory
from types import MappingProxyType
from unittest.mock import Mock

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr

from custom_components.gira_one import (
    _async_assign_missing_areas,
    _build_location_map,
    binary_sensor,
    button,
    climate,
    cover,
    light,
    media_player,
    scene,
    sensor,
    switch,
)
from custom_components.gira_one.const import (
    DATA_API_CLIENT,
    DATA_HUB_DEVICE_ID,
    DATA_LOCATION_MAP,
    DATA_UI_CONFIG,
    DOMAIN,
)


def function(
    kind: str, *points: str, name: str = "Test", unit: str = "", channel: str = ""
) -> dict:
    """Build a function whose UID is its type."""
    return {
        "uid": kind,
        "displayName": name,
        "functionType": f"de.gira.schema.functions.{kind}",
        "channelType": f"de.gira.schema.channels.{channel or kind}",
        "dataPoints": [
            {"uid": f"{kind}-{point}", "name": point, "canRead": True, "canWrite": True}
            for point in points
        ],
        "parameters": [
            {"key": "Command", "value": "On"},
            {"key": "Unit", "value": unit},
        ],
        **({"scenes": [{"name": "Test", "number": 1}]} if "Scene" in kind else {}),
    }


async def entities(platform: object, item: dict) -> list:
    """Run the discovery of one platform."""
    data = {
        DATA_API_CLIENT: Mock(),
        DATA_UI_CONFIG: {"functions": [item]},
        DATA_HUB_DEVICE_ID: "hub",
        DATA_LOCATION_MAP: {item["uid"]: "Kitchen"},
    }
    add = Mock()
    await platform.async_setup_entry(
        Mock(data={DOMAIN: {"entry": data}}),
        Mock(entry_id="entry", domain=DOMAIN),
        add,
    )
    return list(add.call_args.args[0])


class AreaTests(unittest.IsolatedAsyncioTestCase):
    """Cover new devices and those registered before rooms were passed on."""

    async def test_every_platform_suggests_the_room(self) -> None:
        """HA reads the room only from the device information."""
        for platform, item in (
            (switch, function("Switch", "OnOff")),
            (light, function("KNX.Light", "OnOff", "Brightness")),
            (cover, function("Covering", "Up-Down", "Position")),
            (climate, function("KNX.HeatingCooling", "Current", "Set-Point")),
            (sensor, function("KNX.HeatingCooling", "Current", "Set-Point")),
            (sensor, function("KNX.HeatingCooling", "Temperature", "Set-Point")),
            (sensor, function("NumericFloatStatus", "Float")),
            (binary_sensor, function("BinaryStatus", "Binary")),
            (
                media_player,
                function("Audio", "Play", "Volume", channel="AudioWithCover"),
            ),
            (button, function("Trigger", "Trigger")),
            (scene, function("FunctionScene", "Execute")),
        ):
            with self.subTest(platform=platform.__name__, uid=item["uid"]):
                found = await entities(platform, item)
                self.assertTrue(found)
                for entity in found:
                    self.assertEqual(entity.device_info["suggested_area"], "Kitchen")

    def test_unnamed_location_creates_no_room(self) -> None:
        """A missing name must not turn into an area called Unknown."""
        self.assertEqual(
            _build_location_map(
                [
                    {
                        "functions": ["a"],
                        "locations": [{"displayName": "Bath", "functions": ["b"]}],
                    }
                ]
            ),
            {"b": "Bath"},
        )

    async def test_existing_devices_receive_a_room_once(self) -> None:
        """Fill gaps once; rooms chosen or removed by the user stay as they are."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        hass = HomeAssistant(directory.name)
        self.addAsyncCleanup(hass.async_stop, force=True)
        hass.config_entries = ConfigEntries(hass, {})
        dr.async_setup(hass)
        await asyncio.gather(
            hass.config_entries.async_initialize(),
            *(registry.async_load(hass) for registry in (lr, fr, ar, dr, er)),
        )
        entry = ConfigEntry(
            data={"host": "gira"},
            discovery_keys=MappingProxyType({}),
            domain=DOMAIN,
            minor_version=1,
            options={},
            source="user",
            subentries_data=None,
            title="Gira",
            unique_id="hub",
            version=1,
        )
        hass.config_entries._entries[entry.entry_id] = entry
        registry = dr.async_get(hass)
        office = ar.async_get(hass).async_create("Office")
        devices = {
            uid: registry.async_get_or_create(
                config_entry_id=entry.entry_id, identifiers={(DOMAIN, uid)}
            ).id
            for uid in ("hub", "empty", "chosen", "unlocated", "entity")
        }
        registry.async_update_device(devices["chosen"], area_id=office.id)
        entities = er.async_get(hass)
        named = entities.async_get_or_create(
            "sensor", DOMAIN, "entity", config_entry=entry, device_id=devices["entity"]
        )
        entities.async_update_entity(
            named.entity_id, name="Own name", area_id=office.id
        )

        def area(uid: str) -> str | None:
            area_id = registry.async_get(devices[uid]).area_id
            return ar.async_get(hass).async_get_area(area_id).name if area_id else None

        _async_assign_missing_areas(hass, entry, {})
        _async_assign_missing_areas(
            hass, entry, dict.fromkeys(("empty", "chosen", "entity"), "Kitchen")
        )
        self.assertEqual(
            [area(uid) for uid in devices], [None, "Kitchen", "Office", None, None]
        )
        self.assertEqual(entry.data["host"], "gira")
        registry.async_update_device(devices["empty"], area_id=None)
        _async_assign_missing_areas(hass, entry, {"empty": "Kitchen"})
        self.assertIsNone(area("empty"))


class HumidityTests(unittest.IsolatedAsyncioTestCase):
    """Gira marks humidity only with a percent sign, so the name decides."""

    async def test_humidity_is_recognized_by_name_and_unit(self) -> None:
        """Other percentages stay generic rather than being mislabeled."""
        for name, unit, humidity in (
            ("Raumfeuchte", "%", True),
            ("Bad LUFTFEUCHTIGKEIT", "%", True),
            ("Humidity", "%", True),
            ("Ventil", "%", False),
            ("Raumfeuchte", "", False),
            ("Raumfeuchte", "g/m³", False),
        ):
            with self.subTest(name=name, unit=unit):
                [entity] = await entities(
                    sensor,
                    function("NumericFloatStatus", "Float", name=name, unit=unit),
                )
                self.assertEqual(
                    entity.device_class,
                    SensorDeviceClass.HUMIDITY if humidity else None,
                )
                self.assertEqual(
                    entity.state_class,
                    SensorStateClass.MEASUREMENT if humidity else None,
                )
