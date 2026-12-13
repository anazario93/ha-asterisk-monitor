"""Asterisk Monitor integration entry point."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .ami import AmiClient
from .const import DOMAIN, PLATFORMS
from .coordinator import AsteriskMonitorCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up all enabled monitors using one AMI connection."""
    config = {**entry.data, **entry.options}
    client = AmiClient(
        config[CONF_HOST], config.get(CONF_PORT, 5038),
        config[CONF_USERNAME], config[CONF_PASSWORD],
    )
    coordinator = AsteriskMonitorCoordinator(hass, client, config, entry.entry_id)
    try:
        await coordinator.async_start()
    except Exception as err:
        await coordinator.async_stop()
        raise ConfigEntryNotReady(f"Unable to initialize Asterisk AMI: {err}") from err

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await coordinator.async_stop()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload after configuration changes."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload all monitor platforms and close the shared AMI socket."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_stop()
    return unloaded
