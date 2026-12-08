"""Binary sensor platform for HANS (all 23 ski lifts + DGT road alerts)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api.models import TrafficSnapshot
from .const import DEVICE_RESORT, DEVICE_TRAFFIC
from .coordinator import HansConfigEntry, ResortCoordinator, TrafficCoordinator
from .entity import HansEntity

# Canonical fallback lift list if Cetursa's snow report is temporarily unreachable at startup
DEFAULT_LIFTS: tuple[tuple[str, str], ...] = (
    ("tcalandalus", "Tc. Al-Andalus"),
    ("tcborreguiles", "Tc. Borreguiles"),
    ("tsstadium", "Ts. Stadium"),
    ("tsvirgendelasnieves", "Ts. Virgen de las Nieves"),
    ("tsjara", "Ts. Jara"),
    ("tsmonachil", "Ts. Monachil"),
    ("tslaguna", "Ts. Laguna"),
    ("tsveleta", "Ts. Veleta"),
    ("tsemilleallais", "Ts. Emile Allais"),
    ("tslomadilar", "Ts. Loma Dilar"),
    ("tsborreguiles1", "Ts. Borreguiles I"),
    ("tsmontebajo2", "Ts. Montebajo"),
    ("tsparador1", "Ts. Parador I"),
    ("tsdilar", "Ts. Dilar"),
    ("tsalhambra", "Ts. Alhambra"),
    ("tsemilioreyes", "Ts. Emilio Reyes"),
    ("tqzayas", "Tq. Zayas"),
    ("tqpuente1", "Tq. Puente I"),
    ("tqpuente2", "Tq. Puente II"),
    ("alfombraborreguiles", "Alfombra Borreguiles"),
    ("alfombradauro", "Alfombra Dauro"),
    ("alfombradauroii", "Alfombra Dauro II"),
    ("alfombraelbosque", "Alfombra El Bosque"),
)


@dataclass(frozen=True, kw_only=True)
class HansTrafficBinaryDescription(BinarySensorEntityDescription):
    """Binary sensor description for DGT traffic alerts."""

    value_fn: Callable[[TrafficSnapshot], bool | None]


TRAFFIC_BINARY_SENSORS: tuple[HansTrafficBinaryDescription, ...] = (
    HansTrafficBinaryDescription(
        key="a395_closed",
        name="A-395 Access Closed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:road-variant",
        value_fn=lambda d: d.a395.is_closed,
    ),
    HansTrafficBinaryDescription(
        key="a395_chains_required",
        name="A-395 Snow Chains Required",
        device_class=BinarySensorDeviceClass.SAFETY,
        icon="mdi:tire",
        value_fn=lambda d: d.a395.chains_required,
    ),
    HansTrafficBinaryDescription(
        key="a395_upper_pass_closed",
        name="A-395 Upper Pass Closed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:terrain",
        value_fn=lambda d: d.a395.upper_pass_closed,
    ),
    HansTrafficBinaryDescription(
        key="a395_verify",
        name="A-395 Needs Verification",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:alert-circle-check-outline",
        value_fn=lambda d: d.a395.verify,
    ),
)

ROUTE_BINARY_SENSORS: tuple[HansTrafficBinaryDescription, ...] = (
    HansTrafficBinaryDescription(
        key="route_to_resort_closed",
        name="Drive to Pradollano Closed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.route_to_resort.is_closed if d.route_to_resort else None,
    ),
    HansTrafficBinaryDescription(
        key="route_from_resort_closed",
        name="Drive from Pradollano Closed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.route_from_resort.is_closed if d.route_from_resort else None,
    ),
)


class HansLiftBinarySensor(HansEntity[ResortCoordinator], BinarySensorEntity):
    """Open/closed binary sensor for an individual Sierra Nevada ski lift."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:gondola"

    def __init__(
        self,
        coordinator: ResortCoordinator,
        entry_id: str,
        lift_slug: str,
        lift_name: str,
    ) -> None:
        super().__init__(coordinator, entry_id, DEVICE_RESORT, f"lift_{lift_slug}")
        self._lift_slug = lift_slug
        self._attr_name = lift_name

    @property
    def is_on(self) -> bool | None:
        snap = self.coordinator.data
        if snap is None:
            return None
        lift = snap.active.lifts.get(self._lift_slug)
        return lift.is_open if lift is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        snap = self.coordinator.data
        if snap is None:
            return None
        lift = snap.active.lifts.get(self._lift_slug)
        if lift is None:
            return None
        forecast_lift = (
            snap.forecast.lifts.get(self._lift_slug) if snap.forecast is not None else None
        )
        return {
            "lift_type": lift.lift_type,
            "status": lift.status,
            "forecast_status": forecast_lift.status if forecast_lift is not None else None,
            "forecast_open": (
                forecast_lift.status in ("open", "forecast")
                if forecast_lift is not None
                else None
            ),
        }


class HansTrafficBinarySensor(HansEntity[TrafficCoordinator], BinarySensorEntity):
    """Coordinator-backed DGT traffic binary sensor."""

    entity_description: HansTrafficBinaryDescription

    def __init__(
        self,
        coordinator: TrafficCoordinator,
        entry_id: str,
        description: HansTrafficBinaryDescription,
    ) -> None:
        super().__init__(coordinator, entry_id, DEVICE_TRAFFIC, f"bin_{description.key}")
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        if data is None:
            return None
        return self.entity_description.value_fn(data)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HansConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up HANS binary sensors (lifts + traffic alerts)."""
    rt = entry.runtime_data
    entities: list[BinarySensorEntity] = []

    if rt.resort.data is not None and rt.resort.data.today.lifts:
        lifts = [(lift.slug, lift.name) for lift in rt.resort.data.today.lifts.values()]
    else:
        lifts = list(DEFAULT_LIFTS)

    for slug, name in lifts:
        entities.append(HansLiftBinarySensor(rt.resort, entry.entry_id, slug, name))

    for desc in TRAFFIC_BINARY_SENSORS:
        entities.append(HansTrafficBinarySensor(rt.traffic, entry.entry_id, desc))
    if rt.route.tracks_to:
        entities.append(HansTrafficBinarySensor(rt.traffic, entry.entry_id, ROUTE_BINARY_SENSORS[0]))
    if rt.route.tracks_from:
        entities.append(HansTrafficBinarySensor(rt.traffic, entry.entry_id, ROUTE_BINARY_SENSORS[1]))

    async_add_entities(entities)
