# SPDX-License-Identifier: GPL-2.0-only
# Logitech Media Server Copyright 2001-2024 Logitech.
# Lyrion Music Server Copyright 2024 Lyrion Community.
# Adapted to Python on 2026-12-20 from the Modern Font in Slim/Display/Lib/TextVFD.pm:
# https://github.com/LMS-Community/slimserver/blob/8ef55482b1cbd586ffd672130ab1b722c4fd43db/Slim/Display/Lib/TextVFD.pm
# See LICENSE.Lyrion for the license text.

"""Lyrion's two-row Modern font and its custom-character encoding."""

from itertools import chain

_FIRST_CUSTOM = 128
_BITMAPS = (
    (127, 0, 0, 0, 0, 0, 0, 0),  # toplinechar
    (31, 0, 0, 0, 0, 0, 0, 31),  # doublelinecharM
    (127, 1, 1, 2, 4, 8, 16, 32),  # Ztop
    (1, 2, 4, 8, 16, 16, 31, 0),  # Zbottom
    (3, 4, 8, 8, 16, 16, 16, 0),  # slashM
    (24, 4, 2, 2, 1, 1, 1, 0),  # backslashM
    (16, 16, 16, 8, 8, 4, 3, 0),  # islash
    (1, 1, 1, 2, 2, 4, 24, 0),  # ibackslash
    (16, 16, 16, 16, 16, 16, 16, 0),  # leftvbar
    (1, 1, 1, 1, 1, 1, 1, 0),  # rightvbar
    (16, 16, 8, 4, 2, 1, 1, 0),  # backslash
)
_MAP = {
    32: (b"  ", b"  "),
    33: (b"|", b"."),  # !
    34: (b"''", b"  "),  # "
    35: (b"_\x83\x83", b"\x82\x82\x80"),  # #
    36: (b"$$", b"$$"),  # $
    37: (b"o/", b"/o"),  # %
    38: (b"_L", b"\x85\x88"),  # &
    39: (b"|", b" "),  # '
    40: (b"\x84", b"\x86"),  # (
    41: (b"\x85", b"\x87"),  # )
    42: (b"**", b"**"),  # *
    43: (b"_L", b" \x88"),  # +
    44: (b" ", b"/"),  # ,
    45: (b"__", b"  "),  # -
    46: (b" ", b"."),  # .
    47: (b" \x84", b"\x84 "),  # /
    48: (b" \x84\x85", b" \x86\x87"),  # 0
    49: (b" '\x88", b" _L"),  # 1
    50: (b" \x80)", b" \x84_"),  # 2
    51: (b" \x81)", b" _)"),  # 3
    52: (b"\x89_\x88", b"  \x88"),  # 4
    53: (b"\x89\x81\x80", b" _)"),  # 5
    54: (b" / ", b"(\x81)"),  # 6
    55: (b"\x80\x80/", b" \x84 "),  # 7
    56: (b"(\x81)", b"(_)"),  # 8
    57: (b"(\x81)", b" \x84 "),  # 9
    58: (b".", b"."),  # :
    59: (b".", b","),  # ;
    60: (b"/", b"\\"),  # <
    61: (b"--", b"--"),  # =
    62: (b"\\", b"/"),  # >
    63: (b"\x80\x82", b" ."),  # ?
    64: (b"\x84d", b"\x85_"),  # @
    65: (b" \x84\x85 ", b"\x89\x80\x80\x88"),  # A
    66: (b"\x89\x81)", b"\x89_)"),  # B
    67: (b"\x84\x80", b"\x86_"),  # C
    68: (b"\x89\x80\x85", b"\x89_\x87"),  # D
    69: (b"\x89\x81", b"\x89_"),  # E
    70: (b"\x89\x81", b"\x89 "),  # F
    71: (b"\x84\x81 ", b"\x86_\x88"),  # G
    72: (b"\x89_\x88", b"\x89 \x88"),  # H
    73: (b" \x88", b" \x88"),  # I
    74: (b" \x89", b"\x86\x87"),  # J
    75: (b"\x89\x87", b"\x89\x85"),  # K
    76: (b"\x89 ", b"\x89_"),  # L
    77: (b"\x89\x86\x87\x88", b"\x89  \x88"),  # M
    78: (b"\x89\x85 \x88", b"\x89 \x85\x88"),  # N: diagonal spans both rows.
    79: (b"\x84\x85", b"\x86\x87"),  # O
    80: (b"\x89\x81)", b"\x89  "),  # P
    81: (b"\x84\x8a", b"\x86X"),  # Q
    82: (b"\x89\x81)", b"\x89 \x85"),  # R
    83: (b"(\x80", b"_)"),  # S
    84: (b"\x80T\x80", b" | "),  # T
    85: (b"\x88\x89", b"\x86\x87"),  # U
    86: (b"\x88\x89", b"\x85\x84"),  # V
    87: (b"\x88  \x89", b"\x86\x87\x86\x87"),  # W
    88: (b"\x86\x87", b"\x84\x85"),  # X
    89: (b"\x86\x87", b"\x89\x88"),  # Y
    90: (b"\x80/", b"/_"),  # Z
    91: (b"\x89\x80", b"\x89_"),  # [
    92: (b"\x85 ", b" \x85"),  # \
    93: (b"\x80\x88", b"_\x88"),  # ]
    94: (b"\x84\x85", b"  "),  # ^
    95: (b"  ", b"__"),  # _
    96: (b"\x85", b" "),  # `
    123: (b"(", b"("),  # {
    124: (b"|", b"|"),  # |
    125: (b")", b")"),  # }
    126: (b"\x84\x80", b"  "),  # ~
}

# Use ROM approximations if the visible text needs more than eight custom cells.
_FALLBACK = b"_-///\\/\\[]\\"
_CGRAM = tuple(
    bytes(chain.from_iterable((3, row) for row in bitmap)) for bitmap in _BITMAPS
)
_KERN_LEFT = b"\x80\x89\x82_\x83"
_KERN_RIGHT = b"\x80\x88\x83_\x8a/"


def double_size(text: bytes) -> tuple[bytes, bytes]:
    """Expand ASCII text into the font's two rows, before windowing."""
    first, second = bytearray(), bytearray()
    previous = ord(" ")
    for char in text.upper():
        upper, lower = _MAP.get(char, _MAP[ord("?")])
        if (
            65 <= char <= 90
            and previous not in b" 0123456789"
            and not (previous in b"CGLSTZ" and char in b"COQ")
            and (
                (first[-1] in _KERN_LEFT and upper[0] in _KERN_RIGHT)
                or (second[-1] in _KERN_LEFT and lower[0] in _KERN_RIGHT)
            )
        ):
            first.append(32)
            second.append(32)
        first.extend(upper)
        second.extend(lower)
        previous = char
    return bytes(first), bytes(second)


class GlyphBank:
    """Keep VFD slots stable while their glyphs are still on screen."""

    def __init__(self) -> None:
        self._slots: list[int | None] = [None] * 8
        self._table = bytearray(range(256))
        self._table[0x5C] = 0x8C  # Backslash in the SLIMP3 Katakana ROM.
        self._fallback = _FALLBACK.translate(self._table)
        self._table[_FIRST_CUSTOM : _FIRST_CUSTOM + len(_BITMAPS)] = self._fallback

    def encode(
        self, first: bytes, second: bytes, *, refresh: bool
    ) -> tuple[bytearray, bytes, bytes]:
        """Translate two rows and emit commands for new or refreshed slots."""
        used = dict.fromkeys(
            cell for cell in chain(first, second) if cell >= _FIRST_CUSTOM
        )
        available = (
            slot for slot, glyph in enumerate(self._slots) if glyph not in used
        )
        missing = (glyph for glyph in used if self._table[glyph] >= 8)
        commands = bytearray()

        for glyph, slot in zip(missing, available, strict=False):
            if (previous := self._slots[slot]) is not None:
                self._table[previous] = self._fallback[previous - _FIRST_CUSTOM]
            self._slots[slot] = glyph
            self._table[glyph] = slot
            if not refresh:
                commands.extend((2, 0x40 + slot * 8))
                commands.extend(_CGRAM[glyph - _FIRST_CUSTOM])

        if refresh:
            # After a reset, later scroll frames can still reference hidden slots.
            for slot, glyph in enumerate(self._slots):
                if glyph is not None:
                    commands.extend((2, 0x40 + slot * 8))
                    commands.extend(_CGRAM[glyph - _FIRST_CUSTOM])

        return commands, first.translate(self._table), second.translate(self._table)
