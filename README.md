# SLIMP3 Display

Home Assistant sends Music Assistant track information to the original SLIMP3 over UDP. The player stays on stock firmware 2.3. The integration does not stream audio.

The display has two rows of 40 characters. Long text scrolls.

## Requirements

- Home Assistant with Music Assistant
- An original SLIMP3 player on firmware 2.3
- UDP port 3483 free on your network. Stop Lyrion Music Server first. Do not forward the port from the internet.

## Installation

1. Copy `custom_components/slimp3_display/` into your Home Assistant `custom_components/` directory.
2. Restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → SLIMP3 Display** and enter the player's IP address. Home Assistant reads the MAC address from the player's reply.

If the player appears under **Discovered**, confirm the setup instead. Only one SLIMP3 display works at a time.

## Automation

Call the `slimp3_display.set_display` action when a track starts, stops, or changes. The example `music-assistant-display.yaml` in this repository does this.

| Field | Type | Meaning |
| --- | --- | --- |
| `title` | text | Text for the first row |
| `artist` | text | Artist name |
| `album` | text | Album name |
| `station` | text | Station name, used if there is no album |
| `blank` | boolean | Turn the display off |
| `idle` | boolean | Show the clock or turn the display off |

## Options

Open **SLIMP3 Display → Configure**:

| Option | Default | Meaning |
| --- | --- | --- |
| Scroll mode | Repeat scrolling | Repeat, once, or no scrolling |
| Scroll interval | 0.15 s (normal), 0.10 s (large) | Time per character step. Lower is faster. |
| Scroll pause | 3.6 s (normal), 1 s (large) | Wait with the start of the text visible before scrolling |
| Large playback text | off | One line of large text across both rows |
| Large clock | off | Large digits across both rows |
| Show idle clock | off | Show the time when nothing plays |
| Playback brightness | 4 (Brightest) | Level 0 (Off) to 4 (Brightest) |
| Clock brightness | 4 (Brightest) | Level 0 (Off) to 4 (Brightest) |

Normal text scrolls one row. If both rows are too long, only the lower row scrolls. The other row shows its first 40 characters.

Scrolling wraps through six spaces until the start of the text is visible again. Repeat mode pauses there before the next cycle. Once mode stops there for normal text. Large text repeats in both scrolling modes. New text has a start pause of at least 0.5 s, even when the scroll pause is zero.

The display cannot show every character. The integration substitutes characters it cannot show and omits empty separators.

## Test the connection

Without Home Assistant, run the probe. Stop LMS and disable the integration first. Both use UDP port 3483.

```sh
python3 probe.py <PLAYER_IP> <PLAYER_MAC>
```

## More

- License: GPL-2.0. See `LICENSE`.
- [Lyrion SLIMP3 protocol reference](https://lyrion.org/reference/slimp3-protocol/)
- The large font uses Lyrion's Modern glyph map. See `custom_components/slimp3_display/LICENSE.Lyrion`.