"""Base entity and device definitions for HANS."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import (
    DEVICE_RESORT,
    DEVICE_SKIPASS,
    DEVICE_TRAFFIC,
    DEVICE_WEATHER,
    DEVICE_WEBCAMS,
    DOMAIN,
    MANUFACTURER,
)

_DEVICE_META: dict[str, tuple[str, str]] = {
    DEVICE_RESORT: ("Sierra Nevada Resort", "Snow Report & Lifts"),
    DEVICE_SKIPASS: ("Sierra Nevada Skipass", "Busyness & Dynamic Pricing"),
    DEVICE_WEATHER: ("Sierra Nevada Weather", "Multi-Altitude Forecast"),
    DEVICE_TRAFFIC: ("Sierra Nevada Road & Traffic", "DGT DATEX II & Routes"),
    DEVICE_WEBCAMS: ("Sierra Nevada Webcams", "Live Mountain Cameras"),
}


def hans_device_info(entry_id: str, device_key: str) -> DeviceInfo:
    """Build consistent DeviceInfo for one of HANS's logical devices."""
    name, model = _DEVICE_META[device_key]
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_{device_key}")},
        name=name,
        manufacturer=MANUFACTURER,
        model=model,
        entry_type=DeviceEntryType.SERVICE,
    )


class HansEntity[CoordT: DataUpdateCoordinator[Any]](CoordinatorEntity[CoordT]):
    """Base CoordinatorEntity for HANS platforms."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: CoordT,
        entry_id: str,
        device_key: str,
        unique_suffix: str,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{unique_suffix}"
        self._attr_device_info = hans_device_info(entry_id, device_key)
