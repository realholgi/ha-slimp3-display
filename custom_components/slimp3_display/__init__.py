"""Set up the original SLIMP3 display without LMS."""

import asyncio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_LARGE_SCROLL_RATE,
    CONF_SCROLL_RATE,
    DEFAULT_SCROLL_RATES,
    DOMAIN,
)
from .display import PORT, Slimp3Display
from .services import async_setup_services
from .session import DisplaySession

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type Slimp3ConfigEntry = ConfigEntry[DisplaySession]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the action even if the player is not configured."""
    async_setup_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: Slimp3ConfigEntry) -> bool:
    """Preserve previously selected scroll speeds."""
    if entry.version != 1:
        return False

    if entry.minor_version == 1:
        options = dict(entry.options)
        speed = options.pop("scroll_speed", None)
        if speed is not None:
            rate, large_rate = {
                "slow": (0.25, 0.20),
                "normal": DEFAULT_SCROLL_RATES,
                "fast": (0.10, 0.075),
            }[speed]
            options[CONF_SCROLL_RATE] = rate
            options[CONF_LARGE_SCROLL_RATE] = large_rate
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Slimp3ConfigEntry) -> None:
    """Start one listener without requiring the player to be online."""
    display = Slimp3Display(entry.data[CONF_HOST], bytes.fromhex(entry.data[CONF_MAC]))
    try:
        await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: display, local_addr=("0.0.0.0", PORT)
        )
    except OSError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_bind",
            translation_placeholders={"port": str(PORT), "error": str(err)},
        ) from err
    entry.runtime_data = DisplaySession(hass, display, entry.options)
    entry.async_on_unload(entry.add_update_listener(_async_update_options))


async def _async_update_options(hass: HomeAssistant, entry: Slimp3ConfigEntry) -> None:
    entry.runtime_data.set_options(entry.options)


async def async_unload_entry(hass: HomeAssistant, entry: Slimp3ConfigEntry) -> None:
    """Stop the listener and release its port."""
    await entry.runtime_data.close()
