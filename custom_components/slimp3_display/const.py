"""Constants for the SLIMP3 Display integration."""

DOMAIN = "slimp3_display"
CONF_SHOW_IDLE_CLOCK = "show_idle_clock"
CONF_LARGE_PLAYBACK = "large_playback"
CONF_LARGE_CLOCK = "large_clock"
CONF_PLAYBACK_BRIGHTNESS = "playback_brightness"
CONF_CLOCK_BRIGHTNESS = "clock_brightness"
CONF_SCROLL_MODE = "scroll_mode"
CONF_SCROLL_RATE = "scroll_rate"
CONF_LARGE_SCROLL_RATE = "large_scroll_rate"
CONF_SCROLL_PAUSE = "scroll_pause"
CONF_LARGE_SCROLL_PAUSE = "large_scroll_pause"

DEFAULT_BRIGHTNESS = "100%"
# The Noritake brightness byte goes from 0 (full) to 3 (dim).
BRIGHTNESS_CODES = {"0%": None, "25%": 3, "50%": 2, "75%": 1, "100%": 0}

SCROLL_MODES = ("repeat", "once", "off")
DEFAULT_SCROLL_MODE = "repeat"
DEFAULT_SCROLL_RATES = (0.15, 0.10)
DEFAULT_SCROLL_PAUSES = (3.6, 1.0)
