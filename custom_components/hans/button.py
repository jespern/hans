"""Button platform for HANS (on-demand Google Routes ETA refresh)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEVICE_TRAFFIC
from .coordinator import HansConfigEntry, RouteCoordinator, TrafficCoordinator
from .entity import HansEntity


class HansRefreshRouteButton(HansEntity[RouteCoordinator], ButtonEntity):
    """Trigger an immediate bidirectional Google Routes ETA + DGT re-projection."""

    _attr_name = "Refresh Route ETA"
    _attr_icon = "mdi:map-clock-outline"

    def __init__(
        self,
        route_coordinator: RouteCoordinator,
        traffic_coordinator: TrafficCoordinator,
        entry_id: str,
    ) -> None:
        super().__init__(route_coordinator, entry_id, DEVICE_TRAFFIC, "refresh_route_btn")
        self._traffic_coordinator = traffic_coordinator

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
        await self._traffic_coordinator.async_request_refresh()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HansConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Register the route refresh button when Route Watch is enabled."""
    rt = entry.runtime_data
    if rt.route.is_enabled:
        async_add_entities(
            [HansRefreshRouteButton(rt.route, rt.traffic, entry.entry_id)]
        )
