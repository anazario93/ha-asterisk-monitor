"""Coordinators for parking, queue and FreePBX voicemail data."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .ami import AmiClient
from .const import DOMAIN, RECONNECT_SECONDS

_LOGGER = logging.getLogger(__name__)


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _truth(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "yes", "true", "on"}


class AsteriskMonitorCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Own the single AMI connection and coordinate all monitor modules."""

    def __init__(
        self, hass: HomeAssistant, client: AmiClient, config: dict[str, Any], entry_id: str
    ) -> None:
        self.client = client
        self.config = config
        self.entry_id = entry_id
        self.parkinglot = config.get("parkinglot", "default")
        self.slots = tuple(
            str(x) for x in range(int(config.get("slot_start", 401)), int(config.get("slot_end", 403)) + 1)
        )
        self.mailboxes = self._parse_mailboxes(
            config.get("mailboxes", ""), config.get("default_context", "default")
        )
        self.parking = {slot: self._empty_parked() for slot in self.slots}
        self.queues: dict[str, dict[str, Any]] = {}
        self.mailbox_data = {mailbox: self._empty_mailbox() for mailbox in self.mailboxes}
        self._queue_lock = asyncio.Lock()
        self._mailbox_lock = asyncio.Lock()
        self._parking_lock = asyncio.Lock()
        self._stopped = False
        self._last_mailbox_refresh = 0.0
        self._reconnect_task: asyncio.Task | None = None
        interval = max(1, _int(config.get("queue_refresh_interval", 1), 1))
        super().__init__(
            hass, _LOGGER, name=DOMAIN, update_interval=timedelta(seconds=interval)
        )
        client.add_event_listener(self._handle_event)
        self.data = self._make_data()

    @staticmethod
    def _empty_parked() -> dict[str, Any]:
        return {"status": "Unknown", "caller_id": None, "caller_id_name": None, "channel": None}

    @staticmethod
    def _empty_mailbox() -> dict[str, Any]:
        return {"new": 0, "old": 0, "urgent": 0, "available": False}

    @staticmethod
    def _parse_mailboxes(raw: str, default_context: str) -> tuple[str, ...]:
        result: list[str] = []
        for item in str(raw or "").replace("\n", ",").split(","):
            mailbox = item.strip()
            if not mailbox:
                continue
            if "@" not in mailbox:
                mailbox = f"{mailbox}@{default_context or 'default'}"
            if mailbox not in result:
                result.append(mailbox)
        return tuple(result)

    async def async_start(self) -> None:
        """Connect, seed the initial snapshots, and start reconnect monitoring."""
        await self.client.async_connect()
        await self._async_refresh_parking()
        await self._async_refresh_queues()
        await self._async_refresh_mailboxes()
        self.async_set_updated_data(self._make_data())
        self._reconnect_task = self.hass.async_create_background_task(
            self._connection_watch(), f"{DOMAIN} reconnect"
        )

    async def async_stop(self) -> None:
        """Stop reconnect monitoring and close AMI."""
        self._stopped = True
        if self._reconnect_task and not self._reconnect_task.done():
            self._reconnect_task.cancel()
            try:
                await self._reconnect_task
            except asyncio.CancelledError:
                pass
        await self.client.async_close()

    async def _connection_watch(self) -> None:
        while not self._stopped:
            if not self.client.connected:
                try:
                    await self.client.async_connect()
                    await self._async_refresh_parking()
                    await self._async_refresh_queues()
                    await self._async_refresh_mailboxes()
                    self.async_set_updated_data(self._make_data())
                except Exception as err:
                    _LOGGER.warning("Unable to reconnect to Asterisk AMI: %s", err)
            await asyncio.sleep(RECONNECT_SECONDS)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            if not self.client.connected:
                await self.client.async_connect()
                await self._async_refresh_parking()
                await self._async_refresh_mailboxes()
            await self._async_refresh_queues()
            mailbox_interval = max(
                15, _int(self.config.get("mailbox_refresh_interval", 60), 60)
            )
            if time.monotonic() - self._last_mailbox_refresh >= mailbox_interval:
                await self._async_refresh_mailboxes()
            return self._make_data()
        except Exception as err:
            raise UpdateFailed(f"AMI update failed: {err}") from err

    async def _async_refresh_parking(self) -> None:
        if not self.config.get("enable_parking", True):
            return
        async with self._parking_lock:
            packets = await self.client.async_snapshot(
                "ParkingStatus", {"Parkinglot": self.parkinglot}, "ParkingStatusComplete", timeout=15
            )
            found: dict[str, dict[str, Any]] = {}
            for packet in packets:
                if packet.get("Event", "").lower() != "parkedcall":
                    continue
                if packet.get("Parkinglot", self.parkinglot) != self.parkinglot:
                    continue
                slot = packet.get("ParkingSpace")
                if slot in self.slots:
                    found[slot] = {
                        "status": "Call Waiting",
                        "caller_id": packet.get("ParkeeCallerIDNum") or packet.get("CallerIDNum"),
                        "caller_id_name": packet.get("ParkeeCallerIDName") or packet.get("CallerIDName"),
                        "channel": packet.get("ParkeeChannel") or packet.get("Channel"),
                    }
            for slot in self.slots:
                self.parking[slot] = found.get(
                    slot, {"status": "Free", "caller_id": None, "caller_id_name": None, "channel": None}
                )

    async def _async_refresh_queues(self) -> None:
        if not self.config.get("enable_queues", True):
            return
        async with self._queue_lock:
            packets = await self.client.async_snapshot("QueueStatus", {}, "QueueStatusComplete", timeout=20)
            queues: dict[str, dict[str, Any]] = {}
            for packet in packets:
                kind = packet.get("Event", "")
                queue = packet.get("Queue")
                if not queue:
                    continue
                state = queues.setdefault(
                    queue, {"callers": [], "members": [], "abandoned_calls": 0}
                )
                if kind == "QueueParams":
                    state["abandoned_calls"] = _int(packet.get("Abandoned"))
                elif kind == "QueueEntry":
                    state["callers"].append({
                        "queue": queue, "position": _int(packet.get("Position")),
                        "caller_id": packet.get("CallerIDNum", "Unknown"),
                        "caller_name": packet.get("CallerIDName", ""),
                        "channel": packet.get("Channel", ""),
                        "unique_id": packet.get("Uniqueid", ""),
                        "wait_seconds": _int(packet.get("Wait")),
                    })
                elif kind == "QueueMember":
                    state["members"].append({
                        "name": packet.get("Name", packet.get("Location", "Unknown")),
                        "interface": packet.get("Location", packet.get("Interface", "")),
                        "status": _int(packet.get("Status"), -1),
                        "paused": _truth(packet.get("Paused", "0")),
                        "in_call": _truth(packet.get("InCall", "0")),
                        "calls_taken": _int(packet.get("CallsTaken")),
                        "last_call": _int(packet.get("LastCall")),
                    })
            self.queues = queues

    async def _async_refresh_mailboxes(self) -> None:
        if not self.config.get("enable_voicemail", True):
            return
        async with self._mailbox_lock:
            for mailbox in self.mailboxes:
                await self._async_refresh_one_mailbox_locked(mailbox)
            self._last_mailbox_refresh = time.monotonic()

    async def _async_refresh_one_mailbox_locked(self, mailbox: str) -> None:
        try:
            # MailboxCount accepts mailbox@context and returns message counts.
            response = await self.client.async_action("MailboxCount", {"Mailbox": mailbox}, timeout=8)
            self.mailbox_data[mailbox] = {
                "new": _int(response.get("NewMessages")),
                "old": _int(response.get("OldMessages")),
                "urgent": _int(response.get("UrgentMessages")),
                "available": True,
            }
        except Exception as err:
            _LOGGER.debug("Mailbox count unavailable for %s: %s", mailbox, err)
            self.mailbox_data[mailbox] = {
                **self.mailbox_data.get(mailbox, self._empty_mailbox()), "available": False
            }

    async def _async_refresh_one_mailbox(self, mailbox: str) -> None:
        try:
            async with self._mailbox_lock:
                await self._async_refresh_one_mailbox_locked(mailbox)
                self.async_set_updated_data(self._make_data())
        except Exception as err:
            _LOGGER.debug("Mailbox event refresh failed for %s: %s", mailbox, err)

    @callback
    def _handle_event(self, packet: dict[str, str]) -> None:
        event = packet.get("Event", "").lower()
        if event in {
            "parkedcall", "unparkedcall", "parkedcallgiveup",
            "parkedcalltimeout", "parkedcallhangup",
        }:
            if packet.get("Parkinglot", self.parkinglot) != self.parkinglot:
                return
            slot = packet.get("ParkingSpace")
            if slot in self.parking:
                if event == "parkedcall":
                    self.parking[slot] = {
                        "status": "Call Waiting",
                        "caller_id": packet.get("ParkeeCallerIDNum") or packet.get("CallerIDNum"),
                        "caller_id_name": packet.get("ParkeeCallerIDName") or packet.get("CallerIDName"),
                        "channel": packet.get("ParkeeChannel") or packet.get("Channel"),
                    }
                else:
                    self.parking[slot] = {
                        "status": "Free", "caller_id": None, "caller_id_name": None, "channel": None
                    }
                self.async_set_updated_data(self._make_data())
        elif event == "messagewaiting":
            # MessageWaiting New/Old fields are on/off state flags, not counts.
            # Re-query MailboxCount for authoritative totals.
            mailbox = packet.get("Mailbox", "")
            if mailbox in self.mailbox_data and not self._stopped:
                self.hass.async_create_task(self._async_refresh_one_mailbox(mailbox))

    def _make_data(self) -> dict[str, Any]:
        callers, members = [], []
        for queue_name, state in self.queues.items():
            callers.extend(state["callers"])
            members.extend([{**member, "queue": queue_name} for member in state["members"]])
        callers.sort(key=lambda item: (item["queue"].lower(), item["position"]))
        unique: dict[str, dict[str, Any]] = {}
        for member in members:
            key = (
                member.get("interface") or member.get("name") or ""
            ).strip().lower() or f"{member['queue']}:unknown"
            old = unique.get(key)
            if old is None or member["paused"] or member["in_call"] or member["status"] != 1:
                unique[key] = member
        new_total = sum(item["new"] for item in self.mailbox_data.values())
        old_total = sum(item["old"] for item in self.mailbox_data.values())
        return {
            "parking": self.parking.copy(),
            "parked_calls": sum(item["status"] == "Call Waiting" for item in self.parking.values()),
            "queues": self.queues.copy(),
            "callers": callers,
            "members": members,
            "unique_members": list(unique.values()),
            "waiting_calls": len(callers),
            "available_agents": sum(
                item["status"] == 1 and not item["paused"] and not item["in_call"]
                for item in unique.values()
            ),
            "abandoned_calls": sum(state["abandoned_calls"] for state in self.queues.values()),
            "mailboxes": self.mailbox_data.copy(),
            "voicemail_new": new_total,
            "voicemail_old": old_total,
            "voicemail_total": new_total + old_total,
            "connected": self.client.connected,
        }
