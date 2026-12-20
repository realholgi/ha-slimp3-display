"""Expose the desired display as one Home Assistant action."""

import probatio
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN

_SET_DISPLAY_SCHEMA = probatio.Schema(
    {
        probatio.Optional("title", default=""): cv.string,
        probatio.Optional("artist", default=""): cv.string,
        probatio.Optional("album", default=""): cv.string,
        probatio.Optional("station", default=""): cv.string,
        probatio.Optional("blank", default=False): cv.boolean,
        probatio.Optional("idle", default=False): cv.boolean,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the single-player action."""

    @callback
    def set_display(call: ServiceCall) -> None:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_loaded"
            )
        entries[0].runtime_data.set_display(**call.data)

    hass.services.async_register(
        DOMAIN, "set_display", set_display, schema=_SET_DISPLAY_SCHEMA
    )
