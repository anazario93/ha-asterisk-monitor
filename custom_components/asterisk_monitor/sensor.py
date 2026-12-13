"""Sensors for Asterisk parking, queues and voicemail."""
from __future__ import annotations

import re

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


def _slug(value: str) -> str:
    """Create a stable entity-id-safe mailbox token."""
    return re.sub(r"[^a-z0-9_]+", "_", value.lower().replace("@", "_")).strip("_")


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    """Create entities for enabled monitoring modules."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []
    config = {**entry.data, **entry.options}

    if config.get("enable_parking", True):
        entities.extend(ParkingSlotSensor(coordinator, entry, slot) for slot in coordinator.slots)
        entities.append(ParkingTotalSensor(coordinator, entry))
    if config.get("enable_queues", True):
        entities.extend(
            QueueMetricSensor(coordinator, entry, metric)
            for metric in ("waiting_calls", "available_agents", "waiting_callers", "abandoned_calls")
        )
    if config.get("enable_voicemail", True):
        entities.extend(
            VoicemailTotalSensor(coordinator, entry, metric)
            for metric in ("voicemail_new", "voicemail_old", "voicemail_total")
        )
        for mailbox in coordinator.mailboxes:
            entities.extend(
                VoicemailMailboxSensor(coordinator, entry, mailbox, kind)
                for kind in ("new", "old", "urgent", "total")
            )
    async_add_entities(entities)


class AsteriskEntity(CoordinatorEntity, SensorEntity):
    """Common entity metadata for the integration."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator, entry: ConfigEntry, unique: str, name: str, icon: str,
        unit: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{unique}"
        self._attr_name = name
        self._attr_icon = icon
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "Asterisk Monitor",
            "manufacturer": "Asterisk",
            "model": "Parking, Queue & Voicemail Monitor",
        }
        if unit:
            self._attr_native_unit_of_measurement = unit


class ParkingSlotSensor(AsteriskEntity):
    """One parking-space status sensor."""

    def __init__(self, coordinator, entry, slot):
        super().__init__(coordinator, entry, f"parking_{slot}", f"Parking {slot}", "mdi:phone-in-talk")
        self.slot = slot

    @property
    def native_value(self):
        return self.coordinator.data["parking"].get(self.slot, {}).get("status", "Unknown")

    @property
    def extra_state_attributes(self):
        return {
            **self.coordinator.data["parking"].get(self.slot, {}),
            "parking_slot": self.slot,
            "parking_lot": self.coordinator.parkinglot,
        }


class ParkingTotalSensor(AsteriskEntity):
    """Total occupied parking slots."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "parked_calls_count", "Total Parked Calls", "mdi:phone-log", "calls")

    @property
    def native_value(self):
        return self.coordinator.data["parked_calls"]


class QueueMetricSensor(AsteriskEntity):
    """Aggregate queue metric or caller-list sensor."""

    def __init__(self, coordinator, entry, metric):
        labels = {
            "waiting_calls": ("Waiting Calls", "mdi:phone-clock", "calls"),
            "available_agents": ("Available Agents", "mdi:account-headset", "agents"),
            "waiting_callers": ("Waiting Callers", "mdi:format-list-bulleted", "callers"),
            "abandoned_calls": ("Abandoned Calls", "mdi:phone-missed", "calls"),
        }
        label, icon, unit = labels[metric]
        super().__init__(coordinator, entry, metric, label, icon, unit)
        self.metric = metric
        self._attr_state_class = SensorStateClass.MEASUREMENT
        if metric == "abandoned_calls":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        data = self.coordinator.data
        return len(data["callers"]) if self.metric == "waiting_callers" else data[self.metric]

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if self.metric in ("waiting_calls", "waiting_callers"):
            return {
                "queues": {name: len(state["callers"]) for name, state in data["queues"].items()},
                "callers": data["callers"],
            }
        if self.metric == "available_agents":
            return {
                "members": data["members"],
                "unique_members": data["unique_members"],
                "total_agents": len(data["unique_members"]),
            }
        return {
            "per_queue": {name: state["abandoned_calls"] for name, state in data["queues"].items()},
            "connected": data["connected"],
        }


class VoicemailTotalSensor(AsteriskEntity):
    """Aggregate voicemail message count."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry, metric):
        labels = {
            "voicemail_new": ("New Voicemail Messages", "mdi:email-alert"),
            "voicemail_old": ("Old Voicemail Messages", "mdi:email-open"),
            "voicemail_total": ("Total Voicemail Messages", "mdi:voicemail"),
        }
        name, icon = labels[metric]
        super().__init__(coordinator, entry, metric, name, icon, "messages")
        self.metric = metric

    @property
    def native_value(self):
        return self.coordinator.data[self.metric]

    @property
    def extra_state_attributes(self):
        return {"mailboxes": self.coordinator.data["mailboxes"]}


class VoicemailMailboxSensor(AsteriskEntity):
    """One mailbox message count."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry, mailbox, kind):
        labels = {
            "new": ("New", "mdi:email-alert"),
            "old": ("Old", "mdi:email-open"),
            "urgent": ("Urgent", "mdi:alert"),
            "total": ("Total", "mdi:voicemail"),
        }
        label, icon = labels[kind]
        super().__init__(
            coordinator, entry, f"voicemail_{_slug(mailbox)}_{kind}",
            f"{mailbox} {label}", icon, "messages",
        )
        self.mailbox, self.kind = mailbox, kind

    @property
    def native_value(self):
        counts = self.coordinator.data["mailboxes"].get(self.mailbox, {})
        return counts.get("new", 0) + counts.get("old", 0) if self.kind == "total" else counts.get(self.kind, 0)

    @property
    def extra_state_attributes(self):
        counts = self.coordinator.data["mailboxes"].get(self.mailbox, {})
        return {
            "mailbox": self.mailbox,
            "new": counts.get("new", 0),
            "old": counts.get("old", 0),
            "urgent": counts.get("urgent", 0),
            "available": counts.get("available", False),
        }
