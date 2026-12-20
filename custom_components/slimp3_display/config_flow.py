"""Configure one original SLIMP3 discovered through DHCP or by IPv4 address."""

from ipaddress import IPv4Address
from typing import Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .const import (
    BRIGHTNESS_CODES,
    CONF_CLOCK_BRIGHTNESS,
    CONF_LARGE_CLOCK,
    CONF_LARGE_PLAYBACK,
    CONF_LARGE_SCROLL_PAUSE,
    CONF_LARGE_SCROLL_RATE,
    CONF_PLAYBACK_BRIGHTNESS,
    CONF_SCROLL_MODE,
    CONF_SCROLL_PAUSE,
    CONF_SCROLL_RATE,
    CONF_SHOW_IDLE_CLOCK,
    DEFAULT_BRIGHTNESS,
    DEFAULT_SCROLL_MODE,
    DEFAULT_SCROLL_PAUSES,
    DEFAULT_SCROLL_RATES,
    DOMAIN,
    SCROLL_MODES,
)
from .display import async_find_player_mac

_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})
_BRIGHTNESS_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=list(BRIGHTNESS_CODES),
        mode=SelectSelectorMode.DROPDOWN,
        translation_key="brightness",
    )
)
_SCROLL_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=list(SCROLL_MODES),
        mode=SelectSelectorMode.DROPDOWN,
        translation_key=CONF_SCROLL_MODE,
    )
)
_SCROLL_RATE_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=0.05,
        max=2,
        step=0.005,
        unit_of_measurement="s",
        mode=NumberSelectorMode.BOX,
    )
)
_SCROLL_PAUSE_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=0, max=30, step=0.1, unit_of_measurement="s", mode=NumberSelectorMode.BOX
    )
)


def _parse_host(value: str) -> str:
    ip = IPv4Address(value.strip())
    if ip.is_unspecified or ip.is_multicast or int(ip) == 0xFFFFFFFF:
        raise ValueError
    return str(ip)


def _parse_mac(value: str) -> bytes:
    mac = bytes.fromhex(value.replace(":", ""))
    if len(mac) != 6 or not any(mac) or mac[0] & 1:
        raise ValueError
    return mac


class Slimp3ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Offer verified DHCP discovery and retain manual setup."""

    MINOR_VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Expose the idle clock setting in the integration's options."""
        return Slimp3OptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            try:
                host = _parse_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"

            else:
                if (mac := await async_find_player_mac(host)) is not None:
                    await self.async_set_unique_id(mac.hex(), raise_on_progress=False)
                    self._abort_if_unique_id_configured()
                    return self._create_player(host, mac)
                errors[CONF_HOST] = "not_verified"

        return self.async_show_form(step_id="user", data_schema=_SCHEMA, errors=errors)

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Verify the original SLIMP3 protocol before offering setup."""
        try:
            host = _parse_host(discovery_info.ip)
            mac = _parse_mac(discovery_info.macaddress)
        except ValueError:
            return self.async_abort(reason="not_verified")

        await self.async_set_unique_id(mac.hex())
        self._abort_if_unique_id_configured()
        if await async_find_player_mac(host, expected_mac=mac) is None:
            return self.async_abort(reason="not_verified")

        self._discovered = host, mac
        self.context["title_placeholders"] = {"name": f"SLIMP3 ({host})"}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wait for the user to confirm the detected player."""
        host, mac = self._discovered
        if user_input is not None:
            return self._create_player(host, mac)

        self._set_confirm_only()
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={"host": host, "mac": mac.hex(":")},
        )

    def _create_player(self, host: str, mac: bytes) -> ConfigFlowResult:
        return self.async_create_entry(
            title=f"SLIMP3 ({host})", data={CONF_HOST: host, CONF_MAC: mac.hex()}
        )


class Slimp3OptionsFlow(OptionsFlow):
    """Choose sizes, brightness levels, and the idle display."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_LARGE_PLAYBACK,
                        default=options.get(CONF_LARGE_PLAYBACK, False),
                    ): bool,
                    probatio.Required(
                        CONF_PLAYBACK_BRIGHTNESS,
                        default=options.get(
                            CONF_PLAYBACK_BRIGHTNESS, DEFAULT_BRIGHTNESS
                        ),
                    ): _BRIGHTNESS_SELECTOR,
                    probatio.Required(
                        CONF_SCROLL_MODE,
                        default=options.get(CONF_SCROLL_MODE, DEFAULT_SCROLL_MODE),
                    ): _SCROLL_SELECTOR,
                    probatio.Required(
                        CONF_SCROLL_RATE,
                        default=options.get(CONF_SCROLL_RATE, DEFAULT_SCROLL_RATES[0]),
                    ): _SCROLL_RATE_SELECTOR,
                    probatio.Required(
                        CONF_LARGE_SCROLL_RATE,
                        default=options.get(
                            CONF_LARGE_SCROLL_RATE, DEFAULT_SCROLL_RATES[1]
                        ),
                    ): _SCROLL_RATE_SELECTOR,
                    probatio.Required(
                        CONF_SCROLL_PAUSE,
                        default=options.get(
                            CONF_SCROLL_PAUSE, DEFAULT_SCROLL_PAUSES[0]
                        ),
                    ): _SCROLL_PAUSE_SELECTOR,
                    probatio.Required(
                        CONF_LARGE_SCROLL_PAUSE,
                        default=options.get(
                            CONF_LARGE_SCROLL_PAUSE, DEFAULT_SCROLL_PAUSES[1]
                        ),
                    ): _SCROLL_PAUSE_SELECTOR,
                    probatio.Required(
                        CONF_SHOW_IDLE_CLOCK,
                        default=options.get(CONF_SHOW_IDLE_CLOCK, False),
                    ): bool,
                    probatio.Required(
                        CONF_LARGE_CLOCK, default=options.get(CONF_LARGE_CLOCK, False)
                    ): bool,
                    probatio.Required(
                        CONF_CLOCK_BRIGHTNESS,
                        default=options.get(CONF_CLOCK_BRIGHTNESS, DEFAULT_BRIGHTNESS),
                    ): _BRIGHTNESS_SELECTOR,
                }
            ),
        )
