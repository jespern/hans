"""Live mountain webcam platform for HANS (Cetursa + Feratel JPEG snapshots)."""

from __future__ import annotations

import logging
import time
from typing import Any

import aiohttp
from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEVICE_WEBCAMS, USER_AGENT, WEBCAMS, WebcamSpec
from .coordinator import HansConfigEntry
from .entity import hans_device_info

_LOGGER = logging.getLogger(__name__)
_CACHE_TTL_S = 15.0


class HansWebcamCamera(Camera):
    """On-demand live JPEG webcam entity for Sierra Nevada."""

    _attr_has_entity_name = True
    _attr_frame_interval = 30.0

    def __init__(self, entry_id: str, spec: WebcamSpec) -> None:
        super().__init__()
        self._spec = spec
        self._attr_unique_id = f"{entry_id}_webcam_{spec.slug}"
        self._attr_name = spec.name
        self._attr_entity_registry_enabled_default = spec.enabled_by_default
        self._attr_device_info = hans_device_info(entry_id, DEVICE_WEBCAMS)
        self._cached_image: bytes | None = None
        self._cached_at: float = 0.0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "area": self._spec.area,
            "elevation_m": self._spec.elevation_m,
            "source_url": self._spec.image_url,
        }

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Fetch live JPEG snapshot on demand with short-lived in-memory cache."""
        now = time.monotonic()
        if self._cached_image is not None and (now - self._cached_at) < _CACHE_TTL_S:
            return self._cached_image

        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                self._spec.image_url,
                headers={"User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status != 200:
                    _LOGGER.debug(
                        "Webcam %s returned HTTP %s", self._spec.slug, resp.status
                    )
                    return self._cached_image
                img = await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Webcam %s fetch failed: %s", self._spec.slug, err)
            return self._cached_image

        if img:
            self._cached_image = img
            self._cached_at = now
        return self._cached_image


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HansConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Register all 22 Sierra Nevada webcams (5 hero enabled, 17 opt-in)."""
    async_add_entities([HansWebcamCamera(entry.entry_id, spec) for spec in WEBCAMS])
