"""Config and options flows for Asterisk Monitor."""
from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_DEFAULT_CONTEXT, CONF_ENABLE_PARKING, CONF_ENABLE_QUEUES,
    CONF_ENABLE_VOICEMAIL, CONF_MAILBOXES, CONF_MAILBOX_INTERVAL,
    CONF_PARKINGLOT, CONF_QUEUE_INTERVAL, CONF_SLOT_END, CONF_SLOT_START,
    DEFAULT_CONTEXT, DEFAULT_MAILBOX_INTERVAL, DEFAULT_PARKINGLOT,
    DEFAULT_PORT, DEFAULT_QUEUE_INTERVAL, DEFAULT_SLOT_END, DEFAULT_SLOT_START,
    DOMAIN, MAX_SLOT_COUNT,
)


class CannotConnect(HomeAssistantError):
    """AMI connection or authentication failed."""


async def _test_ami(data: dict[str, Any]) -> None:
    """Test TCP reachability and AMI authentication."""
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(data[CONF_HOST], int(data[CONF_PORT])), timeout=5
        )
        await asyncio.wait_for(reader.readline(), timeout=5)
        writer.write((
            f"Action: Login\r\nUsername: {data[CONF_USERNAME]}\r\n"
            f"Secret: {data[CONF_PASSWORD]}\r\nEvents: off\r\n\r\n"
        ).encode())
        await writer.drain()
        response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
        if b"Response: Success" not in response:
            raise CannotConnect
        writer.write(b"Action: Logoff\r\n\r\n")
        await writer.drain()
    except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError,
            asyncio.LimitOverrunError, ValueError) as err:
        raise CannotConnect from err
    finally:
        if writer:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass


def _schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build the shared setup/options form."""
    return vol.Schema({
        vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
        vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
        vol.Required(CONF_PASSWORD, default=defaults.get(CONF_PASSWORD, "")): str,
        vol.Optional(CONF_ENABLE_PARKING, default=defaults.get(CONF_ENABLE_PARKING, True)): bool,
        vol.Optional(CONF_ENABLE_QUEUES, default=defaults.get(CONF_ENABLE_QUEUES, True)): bool,
        vol.Optional(CONF_ENABLE_VOICEMAIL, default=defaults.get(CONF_ENABLE_VOICEMAIL, True)): bool,
        vol.Optional(CONF_PARKINGLOT, default=defaults.get(CONF_PARKINGLOT, DEFAULT_PARKINGLOT)): str,
        vol.Optional(CONF_SLOT_START, default=defaults.get(CONF_SLOT_START, DEFAULT_SLOT_START)): vol.Coerce(int),
        vol.Optional(CONF_SLOT_END, default=defaults.get(CONF_SLOT_END, DEFAULT_SLOT_END)): vol.Coerce(int),
        vol.Optional(CONF_QUEUE_INTERVAL, default=defaults.get(CONF_QUEUE_INTERVAL, DEFAULT_QUEUE_INTERVAL)): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=120)
        ),
        vol.Optional(CONF_DEFAULT_CONTEXT, default=defaults.get(CONF_DEFAULT_CONTEXT, DEFAULT_CONTEXT)): str,
        vol.Optional(CONF_MAILBOXES, default=defaults.get(CONF_MAILBOXES, "")): str,
        vol.Optional(CONF_MAILBOX_INTERVAL, default=defaults.get(CONF_MAILBOX_INTERVAL, DEFAULT_MAILBOX_INTERVAL)): vol.All(
            vol.Coerce(int), vol.Range(min=15, max=3600)
        ),
    })


def _validate(user_input: dict[str, Any]) -> str | None:
    start = user_input[CONF_SLOT_START]
    end = user_input[CONF_SLOT_END]
    if start < 1 or end < start:
        return "invalid_slot_range"
    if end - start + 1 > MAX_SLOT_COUNT:
        return "slot_range_too_large"
    if user_input[CONF_ENABLE_VOICEMAIL] and not user_input[CONF_MAILBOXES].strip():
        return "mailboxes_required"
    return None


class AsteriskMonitorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure the Asterisk AMI connection and monitor modules."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            validation = _validate(user_input)
            if validation:
                errors["base"] = validation
            else:
                try:
                    await _test_ami(user_input)
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    await self.async_set_unique_id(
                        f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}:{user_input[CONF_USERNAME]}"
                    )
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"Asterisk Monitor ({user_input[CONF_HOST]})", data=user_input
                    )
        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input or {}), errors=errors
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return AsteriskMonitorOptionsFlow(config_entry)


class AsteriskMonitorOptionsFlow(config_entries.OptionsFlow):
    """Edit credentials and module settings."""

    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            validation = _validate(user_input)
            if validation:
                errors["base"] = validation
            else:
                updated = {**current, **user_input}
                try:
                    await _test_ami(updated)
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_schema(current), errors=errors
        )
