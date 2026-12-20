"""Exercise the config flow, automation, action and UDP display together."""

import asyncio
import socket
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from homeassistant import loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config_entries import (
    SOURCE_DHCP,
    SOURCE_USER,
    ConfigEntries,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "slimp3_display"
PLAYER = "media_player.living_room_2"
MAC = bytes.fromhex("00 04 20 04 14 4b")
HELLO = b"h\x01\x23" + bytes(9) + MAC
DISCOVERY = b"d\x00\x01\x23" + bytes(14)
BLANK = b"l" + b" " * 17 + bytes.fromhex("02 33 02 00 02 30 03 03 02 08")


def udp_player():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.setblocking(False)
    return sock


async def receive(sock, token=b"l"):
    loop = asyncio.get_running_loop()
    async with asyncio.timeout(2):
        while True:
            data, addr = await loop.sock_recvfrom(sock, 1024)
            if data[:1] == token:
                return data, addr


def rows(frame):
    return tuple(bytes(row).decode() for row in large_rows(frame))


def large_rows(frame, glyphs=None):
    """Decode VFD cells into either ROM bytes or their uploaded bitmaps."""
    full = frame[18:20] == b"\x02\x33"
    glyph_start = 28 if full else 18
    first_row = b"\x02\x02\x02\x0c" if full else b"\x02\x80"
    glyph_end = len(frame) - 162 - len(first_row)
    glyph_bytes = glyph_end - glyph_start
    assert 0 <= glyph_bytes <= 8 * 18 and glyph_bytes % 18 == 0
    glyphs = {} if glyphs is None else glyphs
    for start in range(glyph_start, glyph_end, 18):
        command, address = frame[start : start + 2]
        assert command == 2 and 0x40 <= address <= 0x78 and address % 8 == 0
        assert frame[start + 2 : start + 18 : 2] == b"\x03" * 8
        glyphs[(address - 0x40) // 8] = tuple(frame[start + 3 : start + 18 : 2])

    assert frame[glyph_end : glyph_end + len(first_row)] == first_row
    assert frame[-82:-80] == b"\x02\xc0"
    first = frame[-161:-82:2]
    second = frame[-79::2]
    return tuple(
        tuple(glyphs[code] if code < 8 else code for code in row)
        for row in (first, second)
    )


class Slimp3Tests(unittest.IsolatedAsyncioTestCase):
    def test_large_font_fits_the_custom_character_bank(self):
        from custom_components.slimp3_display.large_font import (
            GlyphBank,
            double_size,
        )

        upper, lower = double_size(b"AQ#OWBZ4")
        assert len(upper) == len(lower) < 40
        bank = GlyphBank()
        glyphs, top, bottom = bank.encode(
            upper.ljust(40), lower.ljust(40), refresh=True
        )
        assert len(glyphs) == 8 * 18
        assert set(top + bottom) & set(range(32)) == set(range(8))
        commands, next_top, next_bottom = bank.encode(
            upper.ljust(40)[::-1], lower.ljust(40)[::-1], refresh=False
        )
        assert not commands
        assert (next_top, next_bottom) == (top[::-1], bottom[::-1])

    def test_full_refresh_restores_glyphs_that_scroll_back_after_reset(self):
        from custom_components.slimp3_display.large_font import GlyphBank, double_size

        def uploaded_glyphs(commands):
            return {
                (commands[start + 1] - 0x40) // 8: commands[start + 3 : start + 18 : 2]
                for start in range(0, len(commands), 18)
            }

        bank = GlyphBank()
        original, _, _ = bank.encode(*double_size(b"AQ"), refresh=True)
        reset_refresh, _, _ = bank.encode(*double_size(b"A"), refresh=True)
        delta, top, bottom = bank.encode(*double_size(b"Q"), refresh=False)
        original_glyphs = uploaded_glyphs(original)
        restored_glyphs = uploaded_glyphs(reset_refresh + delta)
        q_slots = {cell for cell in top + bottom if cell < 8}
        assert q_slots
        assert {slot: restored_glyphs[slot] for slot in q_slots} == {
            slot: original_glyphs[slot] for slot in q_slots
        }

    async def test_scroll_wraps_and_pauses_at_the_start(self):
        from custom_components.slimp3_display.display import Slimp3Display
        from custom_components.slimp3_display.large_font import double_size

        for large in (False, True):
            for mode in ("repeat", "once", "off"):
                for pause in (0, 0.8):
                    with self.subTest(large=large, mode=mode, pause=pause):
                        display = Slimp3Display("127.0.0.1", MAC)
                        clock = Mock()
                        clock.time.return_value = 0
                        display._loop = clock
                        display._transport = Mock()
                        display._last_hello = 0
                        rates = (0.15, 0.1)
                        pauses = (pause, pause * 2)
                        display.configure_scroll(mode, rates, pauses)
                        title = (
                            "!" * 41
                            if large
                            else "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcde"
                        )
                        source = (
                            tuple(row.decode() for row in double_size(title.encode()))
                            if large
                            else (title, "Artist")
                        )
                        display.set_display(
                            title=title, artist="" if large else "Artist", large=large
                        )

                        def shown(display=display):
                            return rows(display._transport.sendto.call_args.args[0])

                        initial = tuple(row[:40].ljust(40) for row in source)
                        assert shown() == initial
                        if mode == "off":
                            clock.call_later.assert_not_called()
                            continue

                        rate, wait = rates[large], pauses[large]
                        assert clock.call_later.call_args.args[0] == rate + max(
                            0.5, wait
                        )
                        length = max(map(len, source))
                        cycle = length + 6
                        wrapped = tuple(
                            row.ljust(length) + " " * 6 + row[:40]
                            if len(row) > 40
                            else row.ljust(40)
                            for row in source
                        )
                        for step in range(
                            1, cycle * (2 if mode == "repeat" else 1) + 1
                        ):
                            delay, callback = clock.call_later.call_args.args
                            clock.time.return_value += delay
                            scheduled = clock.call_later.call_count
                            callback()
                            offset = step % cycle
                            assert shown() == tuple(
                                row[offset : offset + 40] if len(row) > 40 else row
                                for row in wrapped
                            )
                            if offset == 0 and mode == "once":
                                assert clock.call_later.call_count == scheduled
                                assert display._scroll_timer is None
                            else:
                                assert clock.call_later.call_args.args[0] == (
                                    rate + wait if offset == 0 else rate
                                )

        for title in ("", "Short", "X" * 40):
            with self.subTest(title=title):
                display = Slimp3Display("127.0.0.1", MAC)
                display._loop = Mock()
                display._loop.time.return_value = 0
                display._transport = Mock()
                display._last_hello = 0
                display.set_display(title=title, artist="Artist")
                assert rows(display._transport.sendto.call_args.args[0]) == (
                    title.ljust(40),
                    "Artist".ljust(40),
                )
                display._loop.call_later.assert_not_called()

    async def create_hass(self, config):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        Path(directory, "custom_components").symlink_to(ROOT / "custom_components")
        hass = HomeAssistant(directory)
        loader.async_setup(hass)
        self.addAsyncCleanup(hass.async_stop, force=True)
        hass.config_entries = ConfigEntries(hass, config)
        assert await async_load_base_functionality(hass)
        return hass

    async def test_dhcp_verifies_original_player_before_offering_setup(self):
        hass = await self.create_hass({})
        assert await async_setup_component(hass, DOMAIN, {})
        assert {
            "domain": DOMAIN,
            "macaddress": "000420*",
        } in await loader.async_get_dhcp(hass)
        discovery = DhcpServiceInfo("127.0.0.1", "slimp3", MAC.hex())
        loop = asyncio.get_running_loop()

        def start_discovery():
            return asyncio.create_task(
                hass.config_entries.flow.async_init(
                    DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
                )
            )

        with (
            udp_player() as player,
            patch("custom_components.slimp3_display.PORT", 0),
            patch(
                "custom_components.slimp3_display.display.PORT",
                player.getsockname()[1],
            ),
            patch("custom_components.slimp3_display.display._VERIFY_TIMEOUT", 0.15),
        ):
            candidate = start_discovery()
            for bad_reply in (
                b"h\x02" + HELLO[2:],
                HELLO[:-1] + b"\xff",
                HELLO + b"\x00",
            ):
                packet, source = await receive(player, b"h")
                assert packet == b"h" + bytes(17)
                await loop.sock_sendto(player, bad_reply, source)
            rejected = await candidate
            assert rejected["type"] is FlowResultType.ABORT
            assert rejected["reason"] == "not_verified"
            assert not hass.config_entries.async_entries(DOMAIN)

            candidate = start_discovery()
            _, source = await receive(player, b"h")
            await loop.sock_sendto(player, HELLO, source)
            flow = await candidate
            assert flow["type"] is FlowResultType.FORM
            assert flow["step_id"] == "discovery_confirm"
            assert not hass.config_entries.async_entries(DOMAIN)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rebound:
                rebound.bind(
                    source
                )  # The verification socket is gone before confirmation.

            repeated = await start_discovery()
            assert repeated["type"] is FlowResultType.ABORT
            created = await hass.config_entries.flow.async_configure(
                flow["flow_id"], {}
            )
            assert created["type"] is FlowResultType.CREATE_ENTRY
            entry = created["result"]
            assert entry.data == {"host": "127.0.0.1", "mac": MAC.hex()}
            assert entry.state is ConfigEntryState.LOADED
            repeated = await start_discovery()
            assert repeated["type"] is FlowResultType.ABORT
            assert await hass.config_entries.async_unload(entry.entry_id)

    async def test_setup_automation_and_reconnect(self):
        automation = load_yaml(str(ROOT / "music-assistant-display.yaml"))
        config = {"automation": [automation]}
        loop = asyncio.get_running_loop()
        original_call_later = loop.call_later
        clock_time = datetime(2026, 12, 20, 23, 59, tzinfo=ZoneInfo("Europe/Berlin"))
        clock_listeners = set()

        def subscribe_minute(_hass, callback, *, second):
            clock_listeners.add(callback)
            return lambda: clock_listeners.remove(callback)

        def advance_minute():
            nonlocal clock_time
            clock_time += timedelta(minutes=1)
            for listener in tuple(clock_listeners):
                listener(clock_time)

        def shorter_delays(delay, callback, *args, context=None):
            delay = 0.15 if delay == 20 else delay
            return original_call_later(delay, callback, *args, context=context)

        hass = await self.create_hass(config)
        with (
            udp_player() as player,
            patch("custom_components.slimp3_display.PORT", 0),
            patch(
                "custom_components.slimp3_display.display.PORT",
                player.getsockname()[1],
            ),
            patch.object(loop, "call_later", shorter_delays),
            patch("custom_components.slimp3_display.session.now", lambda: clock_time),
            patch(
                "custom_components.slimp3_display.session.async_track_time_change",
                subscribe_minute,
            ),
        ):
            assert await async_setup_component(hass, DOMAIN, config)
            with self.assertRaises(ServiceValidationError):
                await hass.services.async_call(
                    DOMAIN, "set_display", {"blank": True}, blocking=True
                )
            flow = await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_USER}
            )
            assert flow["type"] is FlowResultType.FORM
            invalid = await hass.config_entries.flow.async_configure(
                flow["flow_id"], {"host": "239.1.1.1"}
            )
            assert invalid["errors"] == {"host": "invalid_host"}
            with (
                udp_player() as silent,
                patch(
                    "custom_components.slimp3_display.display.PORT",
                    silent.getsockname()[1],
                ),
                patch("custom_components.slimp3_display.display._VERIFY_TIMEOUT", 0.05),
            ):
                unreachable = await hass.config_entries.flow.async_configure(
                    flow["flow_id"], {"host": "127.0.0.1"}
                )
            assert unreachable["errors"] == {"host": "not_verified"}
            assert not hass.config_entries.async_entries(DOMAIN)

            pending = asyncio.create_task(
                hass.config_entries.flow.async_configure(
                    flow["flow_id"], {"host": "127.0.0.1"}
                )
            )
            _, source = await receive(player, b"h")
            await loop.sock_sendto(player, HELLO[:12] + bytes(6), source)
            await loop.sock_sendto(player, HELLO, source)
            created = await pending
            assert created["type"] is FlowResultType.CREATE_ENTRY
            entry = created["result"]
            assert entry.data == {"host": "127.0.0.1", "mac": MAC.hex()}
            _, server = await receive(player, b"h")
            assert entry.state is ConfigEntryState.LOADED

            async def set_display_options(**options):
                options_flow = await hass.config_entries.options.async_init(
                    entry.entry_id
                )
                assert options_flow["type"] is FlowResultType.FORM
                saved = await hass.config_entries.options.async_configure(
                    options_flow["flow_id"], {**entry.options, **options}
                )
                assert saved["type"] is FlowResultType.CREATE_ENTRY

            await set_display_options(scroll_pause=0)
            assert await async_setup_component(hass, "automation", config)
            hass.states.async_set(
                PLAYER,
                "playing",
                {"media_title": "1.00", "media_album_name": "Start"},
            )
            await hass.async_start()
            await hass.async_block_till_done()

            await loop.sock_sendto(player, DISCOVERY, server)
            discovery, _ = await receive(player, b"D")
            assert discovery == b"D" + bytes(5) + server[1].to_bytes(2, "big") + bytes(
                10
            )
            await loop.sock_sendto(player, HELLO[:-1] + b"\xff", server)
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(receive(player), 0.04)
            await loop.sock_sendto(player, HELLO, server)
            frame, _ = await receive(player)
            assert rows(frame) == ("1.00".ljust(40), "Start".ljust(40))

            title = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcde"
            hass.states.async_set(
                PLAYER,
                "playing",
                {
                    "media_title": title,
                    "media_artist": "Björk",
                    "media_channel": "Köln",
                },
            )
            frame, _ = await asyncio.wait_for(receive(player), 0.25)
            still = "Bjoerk / Koeln".ljust(40)
            assert rows(frame) == (title[:40], still)
            frame, _ = await receive(player)
            assert rows(frame) == (title[1:41], still)

            hass.states.async_set(
                PLAYER,
                "playing",
                {"media_title": "Next", "media_channel": "Station"},
            )
            frame, _ = await receive(player)
            assert rows(frame) == ("Next".ljust(40), "Station".ljust(40))
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(
                    receive(player), 0.4
                )  # The old scroll must not fire.

            hass.states.async_set(PLAYER, "playing", {"media_album_name": title})
            frame, _ = await receive(player)
            assert rows(frame) == (" " * 40, title[:40])
            frame, _ = await receive(player)
            assert rows(frame) == (" " * 40, title[1:41])
            await hass.services.async_call(
                DOMAIN, "set_display", {"blank": True}, blocking=True
            )
            frame, _ = await receive(player)
            assert frame == BLANK
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(receive(player), 0.4)

            hass.states.async_set(PLAYER, "paused")
            await asyncio.sleep(0.05)
            hass.states.async_set(PLAYER, "playing", {"media_title": "Resume"})
            frame, _ = await receive(player)
            assert rows(frame) == ("Resume".ljust(40), " " * 40)
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(
                    receive(player), 0.17
                )  # Resume cancelled the pending idle display.

            hass.states.async_set(PLAYER, "idle")
            await asyncio.sleep(0.10)
            hass.states.async_set(PLAYER, "idle", {"media_title": "Ignored while idle"})
            frame, _ = await asyncio.wait_for(receive(player), 0.12)
            assert frame == BLANK

            with udp_player() as reconnect:
                await loop.sock_sendto(reconnect, HELLO, server)
                frame, _ = await receive(reconnect)
                assert frame == BLANK
                await set_display_options(show_idle_clock=True)
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("23:59".ljust(40), " " * 40)
                advance_minute()
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("00:00".ljust(40), " " * 40)
                await loop.sock_sendto(reconnect, HELLO, server)
                replayed, _ = await receive(reconnect)
                assert replayed == frame

                hass.states.async_set(
                    PLAYER,
                    "playing",
                    {
                        "media_title": "After reconnect",
                        "media_album_name": "Album",
                        "media_channel": "Ignored",
                    },
                )
                frame, _ = await receive(reconnect)
                assert rows(frame) == (
                    "After reconnect".ljust(40),
                    "Album".ljust(40),
                )
                await loop.sock_sendto(reconnect, HELLO, server)
                replayed, _ = await receive(reconnect)
                assert replayed == frame
                advance_minute()
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.05)

                hass.states.async_set(PLAYER, "paused")
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.07)
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("00:01".ljust(40), " " * 40)

                await set_display_options(
                    large_clock=True,
                    clock_brightness="25%",
                    large_playback=True,
                    playback_brightness="50%",
                    large_scroll_pause=0,
                )
                clock_frame, _ = await receive(reconnect)
                assert clock_frame[25] == 3  # 25%
                top, bottom = large_rows(clock_frame)
                slash = (3, 4, 8, 8, 16, 16, 16, 0)
                backslash = (24, 4, 2, 2, 1, 1, 1, 0)
                curve_left = (16, 16, 16, 8, 8, 4, 3, 0)
                curve_right = (1, 1, 1, 2, 2, 4, 24, 0)
                left_edge = (16, 16, 16, 16, 16, 16, 16, 0)
                assert top[13:26] == (32, slash, backslash) * 2 + (
                    ord("."),
                    32,
                    slash,
                    backslash,
                    32,
                    ord("'"),
                    left_edge,
                )
                assert bottom[13:26] == (32, curve_left, curve_right) * 2 + (
                    ord("."),
                    32,
                    curve_left,
                    curve_right,
                    32,
                    ord("_"),
                    ord("L"),
                )
                assert top[:13] == bottom[:13] == (32,) * 13

                await set_display_options(clock_brightness="75%")
                brighter_clock, _ = await receive(reconnect)
                assert brighter_clock == clock_frame[:25] + b"\x01" + clock_frame[26:]
                await loop.sock_sendto(reconnect, HELLO, server)
                replayed, _ = await receive(reconnect)
                assert replayed == brighter_clock

                hass.states.async_set(PLAYER, "playing", {"media_title": "N"})
                letter, _ = await receive(reconnect)
                n_top, n_bottom = large_rows(letter)
                right_edge = (1, 1, 1, 1, 1, 1, 1, 0)
                assert n_top[18:22] == (right_edge, backslash, 32, left_edge)
                assert n_bottom[18:22] == (right_edge, 32, backslash, left_edge)

                hass.states.async_set(
                    PLAYER,
                    "playing",
                    {"media_title": "B" * 15, "media_album_name": "A"},
                )
                playback, _ = await receive(reconnect)
                assert playback[25] == 2  # 50% is independent of the clock.
                glyph_memory = {}
                upper, lower = large_rows(playback, glyph_memory)
                double_bar = (31, 0, 0, 0, 0, 0, 0, 31)
                assert upper[:3] == (right_edge, double_bar, ord(")"))
                assert lower[:3] == (right_edge, ord("_"), ord(")"))
                scrolled, _ = await receive(reconnect)
                assert len(scrolled) == 182  # Both rows, no brightness or glyph writes.
                scrolled_upper, scrolled_lower = large_rows(scrolled, glyph_memory)
                assert scrolled_upper[:39] == upper[1:]
                assert scrolled_lower[:39] == lower[1:]
                next_frame, _ = await asyncio.wait_for(receive(reconnect), 0.17)
                assert (
                    large_rows(next_frame, glyph_memory)[0][:39] == scrolled_upper[1:]
                )

                async with asyncio.timeout(1.2):
                    while True:
                        refreshed, _ = await receive(reconnect)
                        if refreshed[18:20] == b"\x02\x33":
                            break
                assert refreshed[25] == 2
                assert any(
                    isinstance(cell, tuple)
                    for row in large_rows(refreshed)
                    for cell in row
                )

                await set_display_options(playback_brightness="0%")
                frame, _ = await receive(reconnect)
                assert frame == BLANK
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.15)

                await set_display_options(
                    playback_brightness="50%", large_playback=False
                )
                frame, _ = await receive(reconnect)
                assert frame[25] == 2
                assert rows(frame) == (("B" * 15).ljust(40), "A".ljust(40))
                hass.states.async_set(PLAYER, "paused")
                frame, _ = await receive(reconnect)
                assert frame[25] == brighter_clock[25]
                assert large_rows(frame) == large_rows(brighter_clock)
                await set_display_options(clock_brightness="0%")
                frame, _ = await receive(reconnect)
                assert frame == BLANK
                assert not clock_listeners

                await set_display_options(
                    scroll_mode="off", scroll_pause=0.5, scroll_rate=0.055
                )
                title = "A" * 40 + "BC"
                hass.states.async_set(
                    PLAYER,
                    "playing",
                    {"media_title": title, "media_artist": "D" * 40 + "E"},
                )
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 40, "D" * 40)
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.15)

                await set_display_options(scroll_mode="once")
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 40, "D" * 40)
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.35)
                wrapped = (
                    title + " " * 6 + title[:40],
                    "D" * 40 + "E" + " " * 7 + "D" * 40,
                )
                for offset in range(1, len(title) + 6):
                    frame, _ = await receive(reconnect)
                    assert rows(frame) == tuple(
                        row[offset : offset + 40] for row in wrapped
                    )
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 40, "D" * 40)
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.15)

                await set_display_options(scroll_mode="repeat")
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 40, "D" * 40)
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.35)
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 39 + "B", "D" * 39 + "E")
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 38 + "BC", "D" * 38 + "E ")
                await set_display_options(scroll_mode="off")
                frame, _ = await receive(reconnect)
                assert rows(frame) == ("A" * 40, "D" * 40)
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(receive(reconnect), 0.15)

            assert await hass.config_entries.async_unload(entry.entry_id)
            hass.config_entries.async_update_entry(
                entry,
                minor_version=1,
                options={"scroll_speed": "fast", "clock_brightness": "25%"},
            )
            assert await hass.config_entries.async_setup(entry.entry_id)
            assert entry.options == {
                "scroll_rate": 0.1,
                "large_scroll_rate": 0.075,
                "clock_brightness": "25%",
            }
            assert await hass.config_entries.async_unload(entry.entry_id)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rebound:
                rebound.bind(server)
            with self.assertRaises(ServiceValidationError):
                await hass.services.async_call(
                    DOMAIN, "set_display", {"blank": True}, blocking=True
                )
