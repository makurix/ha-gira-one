"""Platform for Gira One sensor entities."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import GiraApiClient
from .const import (
    CLIMATE,
    DP_CURRENT_TEMP,
    DP_DOCUMENTED_CURRENT_TEMP,
    DP_TARGET_TEMP,
    GIRA_FUNCTION_TYPE_TO_HA_PLATFORM,
    SENSOR,
)
from .entity import GiraOneEntity, finite_float
from .runtime import GiraConfigEntry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GiraConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Gira One sensor entities from a config entry."""
    data = config_entry.runtime_data
    entities: list[SensorEntity] = list(GiraFloatStatus.discover(config_entry, SENSOR))
    for function in data.ui_config.get("functions", []):
        if (
            GIRA_FUNCTION_TYPE_TO_HA_PLATFORM.get(function.get("functionType"))
            != CLIMATE
        ):
            continue
        points = {dp["name"]: dp for dp in function.get("dataPoints", [])}
        current = points.get(DP_CURRENT_TEMP) or points.get(DP_DOCUMENTED_CURRENT_TEMP)
        entities.extend(
            GiraTemperatureSensor(
                config_entry,
                data.client,
                function,
                data.hub_device_id,
                data.location_map.get(function["uid"]),
                point=point,
                kind=kind,
            )
            for kind, point in (
                ("current_temperature", current),
                ("target_temperature", points.get(DP_TARGET_TEMP)),
            )
            if point
        )
    async_add_entities(entities)


class GiraTemperatureSensor(GiraOneEntity, SensorEntity):
    """Temperature sensor exposed alongside a Gira climate function."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(
        self,
        config_entry: GiraConfigEntry,
        api_client: GiraApiClient,
        function_data: dict[str, Any],
        hub_device_id: str,
        suggested_area: str | None,
        *,
        point: dict[str, Any],
        kind: str,
    ) -> None:
        """Initialize the temperature sensor."""
        super().__init__(
            config_entry,
            api_client,
            # Only this point is read; the climate entity already reads all of them.
            {**function_data, "dataPoints": [point]},
            hub_device_id,
            suggested_area,
        )
        self._point_uid = point["uid"]
        self._attr_unique_id = f"{function_data['uid']}_{kind}"
        self._attr_translation_key = kind

    def _update_state_from_dp_value(self, dp_uid_updated: str, value: Any) -> bool:
        """Parse and store the temperature value, returning True if changed."""
        if dp_uid_updated != self._point_uid:
            return False
        try:
            new_value = finite_float(value)
        except (TypeError, ValueError):
            _LOGGER.warning(
                "Could not parse temperature value '%s' for sensor %s",
                value,
                self._attr_unique_id,
            )
            return False
        if self._attr_native_value == new_value:
            return False
        self._attr_native_value = new_value
        return True


class GiraFloatStatus(GiraOneEntity, SensorEntity):
    """Represent a numeric GPA status value."""

    _attr_name = None

    @property
    def supported(self) -> bool:
        """Require a readable Float datapoint."""
        return bool(
            self._get_dp_uid("Float") and self._data_points["Float"].get("canRead")
        )

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Use a unit only when the project provides one unambiguous Unit."""
        units = {
            p["value"].strip()
            for p in self._function_data.get("parameters", [])
            if p.get("key") == "Unit"
            and isinstance(p.get("value"), str)
            and p["value"].strip()
        }
        return next(iter(units)) if len(units) == 1 else None

    @property
    def _is_humidity(self) -> bool:
        """Gira marks humidity only as a percentage, so the name has to decide."""
        name = self._display_name.casefold()
        return self.native_unit_of_measurement == PERCENTAGE and (
            "feucht" in name or "humid" in name
        )

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Classify humidity readings."""
        return SensorDeviceClass.HUMIDITY if self._is_humidity else None

    @property
    def state_class(self) -> SensorStateClass | None:
        """Keep long-term statistics for humidity readings."""
        return SensorStateClass.MEASUREMENT if self._is_humidity else None

    def _update_state_from_dp_value(self, dp_uid_updated: str, value: Any) -> bool:
        """Keep finite numeric values including zero and negative readings."""
        if dp_uid_updated != self._get_dp_uid("Float"):
            return False
        try:
            parsed = finite_float(str(value))
        except ValueError:
            parsed = None
        if parsed == self.native_value:
            return False
        self._attr_native_value = parsed
        return True
