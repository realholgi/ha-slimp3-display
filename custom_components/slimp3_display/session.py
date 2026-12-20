"""Select playback metadata, a local clock, or a blank display."""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util.dt import now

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
)
from .display import Slimp3Display


class DisplaySession:
    """Keep the chosen idle behavior independent of the UDP connection."""

    def __init__(
        self, hass: HomeAssistant, display: Slimp3Display, options: Mapping[str, Any]
    ) -> None:
        self._hass = hass
        self._display = display
        self._options = options
        self._idle = False
        self._metadata: dict[str, str] | None = None
        self._cancel_clock: Callable[[], None] | None = None
        self._configure_scroll()

    def set_display(self, *, idle: bool, blank: bool, **metadata: str) -> None:
        """Apply the requested display state; explicit blanking takes priority."""
        self._idle = idle and not blank
        self._metadata = None if idle or blank else metadata
        self._apply()

    def set_options(self, options: Mapping[str, Any]) -> None:
        """Apply the new settings to the current display."""
        if options != self._options:
            self._options = options
            self._configure_scroll()
            self._apply()

    def _configure_scroll(self) -> None:
        options = self._options
        self._display.configure_scroll(
            options.get(CONF_SCROLL_MODE, DEFAULT_SCROLL_MODE),
            (
                options.get(CONF_SCROLL_RATE, DEFAULT_SCROLL_RATES[0]),
                options.get(CONF_LARGE_SCROLL_RATE, DEFAULT_SCROLL_RATES[1]),
            ),
            (
                options.get(CONF_SCROLL_PAUSE, DEFAULT_SCROLL_PAUSES[0]),
                options.get(CONF_LARGE_SCROLL_PAUSE, DEFAULT_SCROLL_PAUSES[1]),
            ),
        )

    def _brightness(self, key: str) -> int | None:
        return BRIGHTNESS_CODES[self._options.get(key, DEFAULT_BRIGHTNESS)]

    def _apply(self) -> None:
        if not (
            self._idle
            and self._options.get(CONF_SHOW_IDLE_CLOCK)
            and self._brightness(CONF_CLOCK_BRIGHTNESS) is not None
        ):
            self._stop_clock()
            if self._metadata is None:
                self._display.set_display(blank=True)
            else:
                self._display.set_display(
                    **self._metadata,
                    large=self._options.get(CONF_LARGE_PLAYBACK, False),
                    brightness=self._brightness(CONF_PLAYBACK_BRIGHTNESS),
                )
            return
        self._render_clock(now())
        if self._cancel_clock is None:
            self._cancel_clock = async_track_time_change(
                self._hass, self._render_clock, second=0
            )

    @callback
    def _render_clock(self, local_time: datetime) -> None:
        self._display.set_display(
            title=local_time.strftime("%H:%M"),
            large=self._options.get(CONF_LARGE_CLOCK, False),
            brightness=self._brightness(CONF_CLOCK_BRIGHTNESS),
        )

    def _stop_clock(self) -> None:
        if self._cancel_clock is not None:
            self._cancel_clock()
            self._cancel_clock = None

    async def close(self) -> None:
        """Stop minute updates and the UDP endpoint."""
        self._stop_clock()
        await self._display.close()
