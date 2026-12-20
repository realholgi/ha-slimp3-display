"""Display-only UDP protocol for the original SLIMP3."""

import asyncio
import logging
import socket
import unicodedata

from text_unidecode import unidecode

from .const import DEFAULT_SCROLL_MODE, DEFAULT_SCROLL_PAUSES, DEFAULT_SCROLL_RATES
from .large_font import GlyphBank, double_size

PORT = 3483
_WIDTH = 40
_SCROLL_GAP = b" " * 6
_HELLO = b"h" + bytes(17)
_VERIFY_TIMEOUT = 1.5
_HEADER = b"l" + b" " * 17
_VFD = _HEADER + bytes.fromhex("02 33 02 00 02 30 03")
_BLANK = _VFD + b"\x03\x02\x08"
_UMLAUTS = str.maketrans(
    {
        "ä": "ae",
        "ö": "oe",
        "ü": "ue",
        "Ä": "Ae",
        "Ö": "Oe",
        "Ü": "Ue",
        "ß": "ss",
        "ẞ": "SS",
    }
)
_CONTROLS = dict.fromkeys((*range(32), 127), " ")
_LOGGER = logging.getLogger(__name__)


async def async_find_player_mac(
    host: str, expected_mac: bytes | None = None
) -> bytes | None:
    """Read the MAC from an original SLIMP3 hello without claiming UDP 3483."""
    loop = asyncio.get_running_loop()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            for _ in range(
                3
            ):  # DHCP may finish before the player's UDP listener starts.
                try:
                    async with asyncio.timeout(_VERIFY_TIMEOUT):
                        await loop.sock_sendto(sock, _HELLO, (host, PORT))
                        while True:
                            data, (sender_ip, _) = await loop.sock_recvfrom(sock, 1024)
                            if (
                                sender_ip == host
                                and len(data) == len(_HELLO)
                                and data.startswith(b"h\x01")
                            ):
                                mac = data[12:]
                                if (
                                    any(mac)
                                    and not mac[0] & 1
                                    and (expected_mac is None or mac == expected_mac)
                                ):
                                    return mac
                except TimeoutError:
                    continue
    except OSError as err:
        _LOGGER.debug("Could not verify SLIMP3 candidate %s: %s", host, err)
    return None


def _text(value: str) -> bytes:
    ascii_text = unidecode(unicodedata.normalize("NFC", value).translate(_UMLAUTS))
    return " ".join(ascii_text.translate(_CONTROLS).split()).encode("ascii")


def _window(line: bytes, offset: int) -> bytes:
    if len(line) <= _WIDTH:
        return line.ljust(_WIDTH)
    return line[offset : offset + _WIDTH]


def _characters(row: bytes) -> bytearray:
    words = bytearray(b"\x03" * (2 * _WIDTH))
    words[1::2] = row
    return words


class Slimp3Display(asyncio.DatagramProtocol):
    """Keep the desired display independent of whether the player is connected."""

    def __init__(self, host: str, mac: bytes) -> None:
        self._loop = asyncio.get_running_loop()
        self._closed = self._loop.create_future()
        self._address = (host, PORT)
        self._host = host
        self._mac = mac
        self._last_hello: float | None = None
        self._hello_timer: asyncio.TimerHandle | None = None
        self._scroll_timer: asyncio.TimerHandle | None = None
        self._rows = (b"", b"")
        self._scroll_rows = self._rows
        self._large = False
        self._brightness = 0
        self._offset = 0
        self._glyph_bank = GlyphBank()
        self._next_refresh = 0.0
        self._scroll_mode = DEFAULT_SCROLL_MODE
        self._scroll_rates = DEFAULT_SCROLL_RATES
        self._scroll_pauses = DEFAULT_SCROLL_PAUSES

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:
        self._transport = transport
        port = transport.get_extra_info("sockname")[1]
        self._discovery = b"D" + bytes(5) + port.to_bytes(2, "big") + bytes(10)
        self._probe()

    def connection_lost(self, exc: Exception | None) -> None:
        if self._hello_timer is not None:
            self._hello_timer.cancel()
        self._stop_scroll()
        self._closed.set_result(None)

    def error_received(self, exc: Exception) -> None:
        _LOGGER.debug("SLIMP3 UDP error: %s", exc)

    async def close(self) -> None:
        """Release the port and timers before Home Assistant reloads the entry."""
        self._transport.close()
        await self._closed

    def _probe(self) -> None:
        if self._last_hello is not None and self._loop.time() - self._last_hello >= 25:
            self._last_hello = None
            self._stop_scroll()
        self._transport.sendto(_HELLO, self._address)
        if self._last_hello is None and self._address[0] != self._host:
            self._transport.sendto(_HELLO, (self._host, PORT))
        interval = 3 if self._last_hello is None else 10
        self._hello_timer = self._loop.call_later(interval, self._probe)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if len(data) != len(_HELLO):
            return
        mac = data[12:18]
        if data[0] == ord("d"):
            # Some revisions send zeros in discovery; require the known IP in that case.
            if mac == self._mac or (
                mac == bytes(6) and addr[0] in (self._host, self._address[0])
            ):
                self._transport.sendto(self._discovery, addr)
                self._transport.sendto(_HELLO, addr)
        elif data[0] == ord("h") and mac == self._mac:
            reconnect = self._last_hello is None or addr != self._address
            self._address = addr
            self._last_hello = self._loop.time()
            if reconnect:
                self._restart_scroll()
            else:
                # A hello from the same address can also follow a power cycle.
                self._render()

    def set_display(
        self,
        *,
        title: str = "",
        artist: str = "",
        album: str = "",
        station: str = "",
        blank: bool = False,
        large: bool = False,
        brightness: int | None = 0,
    ) -> None:
        """Replace both rows, or explicitly turn the display off."""
        if brightness is None:
            brightness, blank = 0, True
        rows = (
            (b"", b"")
            if blank
            else (
                _text(title),
                b" / ".join(
                    filter(None, (_text(artist), _text(album) or _text(station)))
                ),
            )
        )
        if large:
            text = b" / ".join(filter(None, rows))
            if text:
                top, bottom = double_size(text)
                rows = (top.center(_WIDTH), bottom.center(_WIDTH))
        layout_changed = rows != self._rows or large != self._large
        if not layout_changed and brightness == self._brightness:
            return

        self._rows, self._large, self._brightness = rows, large, brightness
        if self._last_hello is not None:
            if layout_changed:
                self._restart_scroll()
            else:
                self._render()

    def configure_scroll(
        self, mode: str, rates: tuple[float, float], pauses: tuple[float, float]
    ) -> None:
        """Apply timing at the next step or restart when the mode changes."""
        mode_changed = mode != self._scroll_mode
        self._scroll_mode, self._scroll_rates, self._scroll_pauses = mode, rates, pauses
        if (
            mode_changed
            and self._last_hello is not None
            and any(len(row) > _WIDTH for row in self._rows)
        ):
            self._restart_scroll()

    def _stop_scroll(self) -> None:
        if self._scroll_timer is not None:
            self._scroll_timer.cancel()
            self._scroll_timer = None

    def _restart_scroll(self) -> None:
        self._stop_scroll()
        self._offset = 0
        rows = self._rows
        if not self._large and len(rows[1]) > _WIDTH:
            # Lyrion scrolls one normal-text row, preferring the lower row.
            rows = (rows[0][:_WIDTH], rows[1])
        scrolling = self._scroll_mode != "off" and any(
            len(row) > _WIDTH for row in rows
        )
        self._scroll_rows = (
            tuple(
                row + _SCROLL_GAP + row[:_WIDTH] if len(row) > _WIDTH else row
                for row in rows
            )
            if scrolling
            else rows
        )
        self._render()
        if scrolling:
            delay = self._scroll_rates[self._large] + max(
                0.5, self._scroll_pauses[self._large]
            )
            self._scroll_timer = self._loop.call_later(delay, self._scroll)

    def _scroll(self) -> None:
        end = max(map(len, self._scroll_rows)) - _WIDTH
        self._offset = (self._offset + 1) % end
        self._render(full=self._offset == 0 or self._loop.time() >= self._next_refresh)

        delay = self._scroll_rates[self._large]
        if self._offset == 0:
            if self._scroll_mode == "once" and not self._large:
                self._scroll_timer = None
                return
            delay += self._scroll_pauses[self._large]
        self._scroll_timer = self._loop.call_later(delay, self._scroll)

    def _render(self, *, full: bool = True) -> None:
        first, second = self._scroll_rows
        if not (first or second):
            self._transport.sendto(_BLANK, self._address)
            return

        first = _window(first, self._offset)
        second = _window(second, self._offset)
        glyphs: bytes | bytearray = b""
        if self._large:
            glyphs, first, second = self._glyph_bank.encode(first, second, refresh=full)
        if full:
            # Periodically resend brightness and glyphs even if a UDP packet was lost.
            self._next_refresh = self._loop.time() + 1
            header = _VFD + bytes((self._brightness, 2, 6))
            first_row = b"\x02\x02\x02\x0c"
        else:
            header = _HEADER
            first_row = b"\x02\x80"
        self._transport.sendto(
            header
            + glyphs
            + first_row
            + _characters(first)
            + b"\x02\xc0"
            + _characters(second),
            self._address,
        )
