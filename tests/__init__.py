"""Regression tests for the Gira integration."""

from typing import Any
from unittest.mock import Mock

from custom_components.gira_one.runtime import GiraData


def runtime(**values: Any) -> GiraData:
    """Build the state of a loaded entry; tests name only the parts they need."""
    defaults = {
        "client": Mock(),
        "ui_config": {},
        "location_map": {},
        "hub_device_id": "hub",
        "refresh": Mock(),
        "changes": Mock(),
        "monitor": Mock(),
    }
    return GiraData(**{**defaults, **values})
