"""Static asset serving and Lovelace card auto-registration for HANS."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN, FRONTEND_CARD_URL

_LOGGER = logging.getLogger(__name__)

_FRONTEND_DIR = Path(__file__).parent / "frontend"
_REGISTERED_KEY = f"{DOMAIN}_frontend_registered"


def _card_version_hash(card_file: Path) -> str:
    """Return an 8-char content hash for cache-busting the Lovelace JS bundle."""
    return hashlib.sha256(card_file.read_bytes()).hexdigest()[:8]


async def async_register_frontend(hass: HomeAssistant) -> None:
    """Serve HANS custom Lovelace cards and register resource in storage mode."""
    if hass.data.get(_REGISTERED_KEY):
        return

    card_file = _FRONTEND_DIR / "hans-cards.js"
    if not card_file.exists():
        _LOGGER.debug("HANS frontend bundle %s not present yet", card_file)
        return

    version_hash = await hass.async_add_executor_job(_card_version_hash, card_file)
    versioned_url = f"{FRONTEND_CARD_URL}?v={version_hash}"

    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    url_path=FRONTEND_CARD_URL,
                    path=str(card_file),
                    cache_headers=False,
                )
            ]
        )

    lovelace: Any = hass.data.get("lovelace")
    resources = getattr(lovelace, "resources", None) if lovelace is not None else None
    if resources is not None and getattr(resources, "store", None) is not None:
        try:
            if not getattr(resources, "loaded", True):
                await resources.async_load()
            existing = [
                item
                for item in resources.async_items()
                if str(item.get("url", "")).startswith(FRONTEND_CARD_URL)
            ]
            if not existing:
                await resources.async_create_item(
                    {"res_type": "module", "url": versioned_url}
                )
                _LOGGER.info("Registered HANS Lovelace resource: %s", versioned_url)
            elif existing[0].get("url") != versioned_url:
                item_id = existing[0].get("id")
                if item_id is not None:
                    await resources.async_update_item(
                        item_id, {"res_type": "module", "url": versioned_url}
                    )
                    _LOGGER.info("Updated HANS Lovelace resource: %s", versioned_url)
        except Exception as err:
            _LOGGER.debug("Could not auto-register Lovelace resource: %s", err)

    hass.data[_REGISTERED_KEY] = True
