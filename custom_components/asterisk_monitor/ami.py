"""Shared asynchronous Asterisk Manager Interface client."""
from __future__ import annotations

import asyncio
import itertools
import logging
from collections.abc import Callable
from typing import Any

_LOGGER = logging.getLogger(__name__)


def parse_packet(raw: bytes) -> dict[str, str]:
    """Parse an AMI packet into case-preserving headers."""
    result: dict[str, str] = {}
    for line in raw.decode("utf-8", errors="replace").split("\r\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip()
    return result


class AmiClient:
    """One persistent AMI socket with action correlation and event fan-out."""

    def __init__(self, host: str, port: int, username: str, secret: str) -> None:
        self.host, self.port, self.username, self.secret = host, int(port), username, secret
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self._reader_task: asyncio.Task | None = None
        self._listeners: list[Callable[[dict[str, str]], None]] = []
        self._ids = itertools.count(1)
        self._pending: dict[str, asyncio.Future] = {}
        self._snapshots: dict[str, list[dict[str, str]]] = {}
        self._snapshot_complete: dict[str, str] = {}
        self._write_lock = asyncio.Lock()
        self._connect_lock = asyncio.Lock()
        self.connected = False

    def add_event_listener(self, listener: Callable[[dict[str, str]], None]) -> None:
        self._listeners.append(listener)

    async def async_connect(self) -> None:
        """Open the socket and authenticate."""
        async with self._connect_lock:
            if self.connected and self.writer and not self.writer.is_closing():
                return
            await self._close_socket()
            self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
            await asyncio.wait_for(self.reader.readline(), timeout=5)
            # Start reader before login so the response is received by the normal dispatcher.
            self._reader_task = asyncio.create_task(self._reader_loop(), name="asterisk-monitor-ami-reader")
            response = await self._send_login()
            if response.get("Response", "").lower() != "success":
                await self._close_socket()
                raise ConnectionError(response.get("Message", "AMI login rejected"))
            self.connected = True

    async def _send_login(self) -> dict[str, str]:
        action_id = str(next(self._ids))
        future = asyncio.get_running_loop().create_future()
        self._pending[action_id] = future
        try:
            await self._write({
                "Action": "Login", "Username": self.username, "Secret": self.secret,
                "Events": "on", "ActionID": action_id,
            })
            return await asyncio.wait_for(future, timeout=10)
        finally:
            self._pending.pop(action_id, None)

    async def async_action(
        self, action: str, fields: dict[str, Any] | None = None, timeout: int = 10
    ) -> dict[str, str]:
        """Execute a single-response AMI action."""
        if not self.connected:
            await self.async_connect()
        action_id = str(next(self._ids))
        future = asyncio.get_running_loop().create_future()
        self._pending[action_id] = future
        packet = {
            "Action": action,
            **{key: str(value) for key, value in (fields or {}).items()},
            "ActionID": action_id,
        }
        try:
            await self._write(packet)
            result = await asyncio.wait_for(future, timeout=timeout)
            if result.get("Response", "").lower() != "success":
                raise RuntimeError(result.get("Message", f"AMI {action} failed"))
            return result
        finally:
            self._pending.pop(action_id, None)

    async def async_snapshot(
        self, action: str, fields: dict[str, Any], complete_event: str, timeout: int = 20
    ) -> list[dict[str, str]]:
        """Execute an AMI list action and collect events until its completion event."""
        if not self.connected:
            await self.async_connect()
        action_id = str(next(self._ids))
        future = asyncio.get_running_loop().create_future()
        self._pending[action_id] = future
        self._snapshots[action_id] = []
        self._snapshot_complete[action_id] = complete_event.lower()
        try:
            await self._write({
                "Action": action,
                **{key: str(value) for key, value in fields.items()},
                "ActionID": action_id,
            })
            return await asyncio.wait_for(future, timeout=timeout)
        finally:
            self._pending.pop(action_id, None)
            self._snapshots.pop(action_id, None)
            self._snapshot_complete.pop(action_id, None)

    async def _write(self, fields: dict[str, Any]) -> None:
        if not self.writer or self.writer.is_closing():
            raise ConnectionError("AMI socket is not connected")
        payload = "".join(f"{key}: {value}\r\n" for key, value in fields.items()) + "\r\n"
        async with self._write_lock:
            self.writer.write(payload.encode())
            await self.writer.drain()

    async def _reader_loop(self) -> None:
        """Read and dispatch all AMI packets."""
        try:
            while self.reader:
                packet = parse_packet(await self.reader.readuntil(b"\r\n\r\n"))
                action_id = packet.get("ActionID")
                event = packet.get("Event", "").lower()

                if action_id in self._snapshots:
                    # List actions emit Response: Success followed by events.
                    # Only event packets belong in the snapshot collection.
                    if packet.get("Response", "").lower() == "error":
                        future = self._pending.get(action_id)
                        if future and not future.done():
                            future.set_exception(RuntimeError(packet.get("Message", "AMI list action failed")))
                    elif event:
                        self._snapshots[action_id].append(packet)
                        future = self._pending.get(action_id)
                        if event == self._snapshot_complete.get(action_id) and future and not future.done():
                            future.set_result(self._snapshots[action_id])
                elif action_id in self._pending and packet.get("Response"):
                    future = self._pending[action_id]
                    if not future.done():
                        future.set_result(packet)

                for listener in tuple(self._listeners):
                    try:
                        listener(packet)
                    except Exception:
                        _LOGGER.exception("AMI event listener failed")
        except asyncio.CancelledError:
            raise
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as err:
            _LOGGER.warning("AMI connection lost: %s", err)
        finally:
            self.connected = False
            for future in tuple(self._pending.values()):
                if not future.done():
                    future.set_exception(ConnectionError("AMI connection closed"))

    async def _close_socket(self) -> None:
        task, self._reader_task = self._reader_task, None
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.connected = False
        writer, self.writer = self.writer, None
        self.reader = None
        if writer:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, ConnectionError):
                pass

    async def async_close(self) -> None:
        """Close the socket and reader task."""
        await self._close_socket()
