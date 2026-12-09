"""Select platform for the Tibber app integration."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import TibberConfigEntry
from .const import (
    BATTERY_MODES,
    GIZMO_BATTERY,
    GIZMO_EV_CHARGER,
    PREFERRED_VEHICLE_AUTO,
)
from .coordinator import TibberDataUpdateCoordinator, TibberDevice
from .entity import TibberEntity

_AUTO_LABEL = "Auto"
_SWITCH_TIMEOUT = timedelta(minutes=2)
_SWITCH_REFRESH_DELAYS = (15, 30)


PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TibberConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tibber app select entities."""
    coordinator = entry.runtime_data.coordinator
    entities: list[SelectEntity] = []

    for dev in coordinator.devices_of_type(GIZMO_EV_CHARGER):
        entities.append(TibberPreferredVehicleSelect(coordinator, dev))
    for dev in coordinator.devices_of_type(GIZMO_BATTERY):
        entities.append(TibberBatteryModeSelect(coordinator, dev))

    async_add_entities(entities)


class TibberPreferredVehicleSelect(TibberEntity, SelectEntity):
    """Pick which paired vehicle the charger prefers (or Auto)."""

    _attr_translation_key = "preferred_vehicle"

    def __init__(
        self, coordinator: TibberDataUpdateCoordinator, device: TibberDevice
    ) -> None:
        super().__init__(coordinator, device, "preferred_vehicle")
        self._pending: tuple[str, datetime] | None = None

    @property
    def _charger(self) -> dict[str, Any]:
        return self.coordinator.data.chargers.get(self._device.id) or {}

    @property
    def _name_to_id(self) -> dict[str, str]:
        mapping = {_AUTO_LABEL: PREFERRED_VEHICLE_AUTO}
        for vehicle in self._charger.get("vehicles") or []:
            if vehicle.get("name") and vehicle.get("id"):
                mapping[vehicle["name"]] = vehicle["id"]
        return mapping

    @property
    def options(self) -> list[str]:
        return list(self._name_to_id)

    @property
    def _api_option(self) -> str:
        for vehicle in self._charger.get("vehicles") or []:
            if vehicle.get("isPreferred"):
                return vehicle.get("name")
        return _AUTO_LABEL

    @property
    def current_option(self) -> str | None:
        # Tibber takes ~20s to apply a switch and reports no preferred car in
        # between, so show the requested car until the API agrees or we give up.
        if (
            self._pending
            and dt_util.utcnow() < self._pending[1]
            and self._api_option != self._pending[0]
        ):
            return self._pending[0]
        self._pending = None
        return self._api_option

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"switching": self.current_option != self._api_option}

    async def async_select_option(self, option: str) -> None:
        vehicle_id = self._name_to_id.get(option, PREFERRED_VEHICLE_AUTO)
        # Mirrors the app (26.48+): with a car plugged in, switching goes through
        # the `selectPreferredVehicle` action so it applies to the running
        # session; `preferredVehicleId` only sticks while unplugged. Auto is
        # always the zero UUID on `preferredVehicleId`.
        plugged_in = str(self._charger.get("chargingStatus")).lower() in (
            "charging",
            "not_charging",
        )
        key = (
            "selectPreferredVehicle"
            if plugged_in and vehicle_id != PREFERRED_VEHICLE_AUTO
            else "preferredVehicleId"
        )
        self._pending = (option, dt_util.utcnow() + _SWITCH_TIMEOUT)
        await self.coordinator.async_set_charger_setting(
            self._device.id, self._device.home_id, key, vehicle_id
        )
        # Poll again once the switch has likely landed instead of waiting a
        # full scan interval.
        for delay in _SWITCH_REFRESH_DELAYS:
            self.async_on_remove(
                async_call_later(self.hass, delay, self._async_refresh_later)
            )

    async def _async_refresh_later(self, _now: Any) -> None:
        await self.coordinator.async_request_refresh()


class TibberBatteryModeSelect(TibberEntity, SelectEntity):
    """Select the home battery operation mode."""

    _attr_translation_key = "battery_mode"
    _attr_options = BATTERY_MODES

    def __init__(
        self, coordinator: TibberDataUpdateCoordinator, device: TibberDevice
    ) -> None:
        super().__init__(coordinator, device, "battery_mode")

    @property
    def options(self) -> list[str]:
        node = self.coordinator.data.batteries.get(self._device.id) or {}
        supported = [
            m.get("value")
            for m in node.get("supportedOperationModes") or []
            if m.get("value")
        ]
        return supported or BATTERY_MODES

    @property
    def current_option(self) -> str | None:
        node = self.coordinator.data.batteries.get(self._device.id) or {}
        return (node.get("currentOperationMode") or {}).get("value")

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_battery_mode(
            self._device.home_id, self._device.id, option
        )
