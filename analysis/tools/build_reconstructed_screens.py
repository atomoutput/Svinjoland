#!/usr/bin/env python3
"""Author reproducible VGA text-mode reconstructions for Svinjoland 1 and 2.

The first two games did not ship location screens. These are new illustrations,
not recovered assets. They deliberately use the exact technical restrictions of
Svinjoland 3: 80x25 cells, CP437 bytes, VGA attributes, an 8x16 bitmap strike,
and the VGA-generated ninth column for line graphics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import textwrap
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from decode_bsave_text import (
    CONTROL_GLYPHS,
    DEFAULT_FONT,
    DOS_PALETTE,
    cells,
    render_ansi,
    render_png,
    render_text,
)


WIDTH = 80
HEIGHT = 25
ART_BOTTOM = 19
CONTROL_BYTES = {glyph: value for value, glyph in CONTROL_GLYPHS.items() if value != 0}

BLACK, BLUE, GREEN, CYAN, RED, MAGENTA, BROWN, LIGHT_GRAY = range(8)
DARK_GRAY, LIGHT_BLUE, LIGHT_GREEN, LIGHT_CYAN = range(8, 12)
LIGHT_RED, LIGHT_MAGENTA, YELLOW, WHITE = range(12, 16)


@dataclass(frozen=True)
class Scene:
    game: str
    name: str
    title: str
    caption: str
    painter: str


class Canvas:
    def __init__(self, background: int = BLACK):
        self.values = [32] * (WIDTH * HEIGHT)
        self.attrs = [(LIGHT_GRAY | (background << 4))] * (WIDTH * HEIGHT)

    def set(self, x: int, y: int, char: str | int = " ", fg: int = LIGHT_GRAY, bg: int = BLACK) -> None:
        if not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            return
        if isinstance(char, int):
            value = char
        elif char in CONTROL_BYTES:
            value = CONTROL_BYTES[char]
        else:
            value = char.encode("cp437")[0]
        index = y * WIDTH + x
        self.values[index] = value
        self.attrs[index] = fg | (bg << 4)

    def fill(self, x: int, y: int, width: int, height: int, bg: int, char: str = " ", fg: int = LIGHT_GRAY) -> None:
        for row in range(y, y + height):
            for column in range(x, x + width):
                self.set(column, row, char, fg, bg)

    def put(self, x: int, y: int, text: str, fg: int = LIGHT_GRAY, bg: int = BLACK, transparent: bool = False) -> None:
        for offset, char in enumerate(text):
            if transparent and char == " ":
                continue
            self.set(x + offset, y, char, fg, bg)

    def center(self, y: int, text: str, fg: int = WHITE, bg: int = BLACK) -> None:
        self.put(max(0, (WIDTH - len(text)) // 2), y, text, fg, bg)

    def hline(self, x: int, y: int, width: int, char: str = "─", fg: int = LIGHT_GRAY, bg: int = BLACK) -> None:
        self.put(x, y, char * max(0, width), fg, bg)

    def vline(self, x: int, y: int, height: int, char: str = "│", fg: int = LIGHT_GRAY, bg: int = BLACK) -> None:
        for row in range(y, y + height):
            self.set(x, row, char, fg, bg)

    def box(self, x: int, y: int, width: int, height: int, fg: int = WHITE, bg: int = BLACK, double: bool = False) -> None:
        if double:
            tl, tr, bl, br, hz, vt = "╔", "╗", "╚", "╝", "═", "║"
        else:
            tl, tr, bl, br, hz, vt = "┌", "┐", "└", "┘", "─", "│"
        self.set(x, y, tl, fg, bg)
        self.set(x + width - 1, y, tr, fg, bg)
        self.set(x, y + height - 1, bl, fg, bg)
        self.set(x + width - 1, y + height - 1, br, fg, bg)
        self.hline(x + 1, y, width - 2, hz, fg, bg)
        self.hline(x + 1, y + height - 1, width - 2, hz, fg, bg)
        self.vline(x, y + 1, height - 2, vt, fg, bg)
        self.vline(x + width - 1, y + 1, height - 2, vt, fg, bg)

    def payload(self) -> bytes:
        result = bytearray()
        for value, attribute in zip(self.values, self.attrs):
            result.extend((value, attribute))
        return bytes(result)


def footer(canvas: Canvas, title: str, caption: str) -> None:
    canvas.fill(0, ART_BOTTOM, WIDTH, HEIGHT - ART_BOTTOM, BLACK)
    canvas.hline(0, ART_BOTTOM, WIDTH, "═", LIGHT_GRAY)
    canvas.put(1, ART_BOTTOM + 1, f"[ {title.upper()} ]", LIGHT_CYAN)
    lines = textwrap.wrap(caption, width=78, break_long_words=False)[:3]
    for row, line in enumerate(lines, ART_BOTTOM + 2):
        canvas.put(1, row, line, YELLOW)


def nearest_vga(rgb: tuple[int, int, int]) -> int:
    return min(
        range(len(DOS_PALETTE)),
        key=lambda index: sum((rgb[channel] - DOS_PALETTE[index][channel]) ** 2 for channel in range(3)),
    )


def concept_canvas(path: Path, index: int, columns: int, rows: int) -> Canvas:
    """Convert one concept panel into a legal 80x25 VGA text buffer.

    Two raster rows become one CP437 upper-half-block cell. The final screen is
    therefore still 2,000 character/attribute pairs, while the art area retains
    an effective 80x38 composition in the original 16-color palette.
    """
    source = Image.open(path).convert("RGB")
    column = index % columns
    row = index // columns
    x1 = round(column * source.width / columns) + 6
    x2 = round((column + 1) * source.width / columns) - 6
    y1 = round(row * source.height / rows) + 6
    # Remove the generated panel's label strip; the exact Serbian footer below
    # replaces it with deterministic game text.
    y2 = round((row + 1) * source.height / rows) - 38
    panel = source.crop((x1, y1, x2, y2)).resize(
        (WIDTH, ART_BOTTOM * 2),
        Image.Resampling.BOX,
    )
    pixels = panel.load()
    canvas = Canvas()
    for y in range(ART_BOTTOM):
        for x in range(WIDTH):
            top = nearest_vga(pixels[x, y * 2])
            bottom = nearest_vga(pixels[x, y * 2 + 1])
            if top == bottom:
                canvas.set(x, y, " ", LIGHT_GRAY, top)
            else:
                canvas.set(x, y, "▀", top, bottom)
    return canvas


def sign(canvas: Canvas, x: int, y: int, text: str, fg: int = YELLOW, bg: int = RED) -> None:
    width = len(text) + 4
    canvas.fill(x, y, width, 3, bg)
    canvas.box(x, y, width, 3, WHITE, bg)
    canvas.put(x + 2, y + 1, text, fg, bg)


def sky(canvas: Canvas, night: bool = False) -> None:
    color = BLACK if night else BLUE
    canvas.fill(0, 0, WIDTH, ART_BOTTOM, color)
    if night:
        for x, y in ((4, 2), (12, 5), (24, 1), (37, 4), (53, 2), (70, 5), (76, 1)):
            canvas.set(x, y, "·", WHITE, color)
    else:
        for x, y, width in ((8, 2, 8), (39, 4, 11), (64, 1, 7)):
            canvas.put(x, y, "▄" * width, WHITE, color)


def ground(canvas: Canvas, top: int = 14, color: int = DARK_GRAY) -> None:
    canvas.fill(0, top, WIDTH, ART_BOTTOM - top, color, "░", LIGHT_GRAY)
    canvas.hline(0, top, WIDTH, "▄", LIGHT_GRAY, color)


def person(canvas: Canvas, x: int, y: int, shirt: int = WHITE, fat: bool = False, facing: str = "right") -> None:
    skin = BROWN
    if fat:
        rows = [
            "  ▄████▄  ",
            " █ ·  · █ ",
            " █  ▄▄  █ ",
            "  ▀████▀  ",
            "▄████████▄",
            "██████████",
            " ▀██  ██▀ ",
            "  ██  ██  ",
        ]
    else:
        rows = [
            " ▄██▄ ",
            "█ ·· █",
            "█ ▄▄ █",
            " ▀██▀ ",
            "▄████▄",
            "  ██  ",
            " ▄██▄ ",
            "██  ██",
        ]
    if facing == "left":
        rows = [row[::-1] for row in rows]
    for index, row in enumerate(rows):
        color = skin if index < 4 else shirt
        canvas.put(x, y + index, row, color, BLACK, transparent=True)


def room(canvas: Canvas, night: bool = False) -> None:
    wall = BLUE if night else RED
    canvas.fill(0, 0, WIDTH, 14, wall, "░", LIGHT_BLUE if night else LIGHT_RED)
    canvas.fill(0, 14, WIDTH, 5, BROWN, "▒", YELLOW)
    # Bed
    canvas.fill(2, 10, 20, 4, LIGHT_GRAY)
    canvas.put(3, 10, "▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄", WHITE, LIGHT_GRAY)
    canvas.fill(4, 11, 16, 2, CYAN)
    # Wardrobe
    canvas.fill(27, 4, 17, 10, BROWN)
    canvas.box(27, 4, 17, 10, YELLOW, BROWN)
    canvas.vline(35, 5, 8, "│", YELLOW, BROWN)
    canvas.set(33, 9, "o", BLACK, BROWN)
    canvas.set(37, 9, "o", BLACK, BROWN)
    # Desk and computer
    canvas.fill(49, 10, 28, 2, BROWN)
    canvas.put(48, 9, "▄" * 30, YELLOW)
    canvas.fill(52, 4, 13, 6, LIGHT_GRAY)
    canvas.box(52, 4, 13, 6, WHITE, LIGHT_GRAY)
    canvas.fill(54, 5, 9, 3, BLACK)
    canvas.put(55, 6, "PENTIUM", LIGHT_GREEN)
    canvas.fill(67, 6, 8, 4, DARK_GRAY)
    canvas.box(67, 6, 8, 4, LIGHT_CYAN, DARK_GRAY)
    canvas.put(68, 7, "RADIO", YELLOW, DARK_GRAY)


def apartment_building(canvas: Canvas, night: bool = False) -> None:
    sky(canvas, night)
    canvas.fill(17, 2, 45, 15, DARK_GRAY, "░", LIGHT_GRAY)
    canvas.box(17, 2, 45, 15, WHITE, DARK_GRAY)
    for row in (5, 9):
        for col in (22, 32, 45, 55):
            canvas.fill(col, row, 5, 3, YELLOW if night else LIGHT_BLUE)
            canvas.box(col, row, 5, 3, WHITE, YELLOW if night else LIGHT_BLUE)
    canvas.fill(35, 11, 9, 6, GREEN)
    canvas.box(35, 11, 9, 6, LIGHT_GREEN, GREEN)
    ground(canvas, 17)


def street(canvas: Canvas, night: bool = False, alley: bool = False) -> None:
    sky(canvas, night)
    wall = DARK_GRAY if night else LIGHT_GRAY
    canvas.fill(0, 4, 22, 12, wall, "░", WHITE)
    canvas.fill(58, 3, 22, 13, wall, "░", WHITE)
    for x in (4, 13, 62, 71):
        canvas.fill(x, 7, 5, 3, YELLOW if night else BLACK)
        canvas.box(x, 7, 5, 3, LIGHT_GRAY, YELLOW if night else BLACK)
    ground(canvas, 15)
    canvas.put(22, 15, "\\" * 14, LIGHT_GRAY, DARK_GRAY)
    canvas.put(44, 15, "/" * 14, LIGHT_GRAY, DARK_GRAY)
    if alley:
        canvas.fill(34, 7, 12, 8, BLACK)
        canvas.put(36, 10, "CORSOKAK", RED)


def dumpster(canvas: Canvas, x: int = 30, y: int = 10, tipped: bool = False) -> None:
    if tipped:
        canvas.fill(x, y + 2, 18, 5, GREEN, "▒", LIGHT_GREEN)
        canvas.box(x, y + 2, 18, 5, LIGHT_GREEN, GREEN)
        canvas.put(x - 2, y + 6, "o", DARK_GRAY)
        canvas.put(x + 17, y + 7, "o", DARK_GRAY)
    else:
        canvas.fill(x, y, 16, 7, GREEN, "▒", LIGHT_GREEN)
        canvas.box(x, y, 16, 7, LIGHT_GREEN, GREEN)
        canvas.put(x + 2, y + 2, "KONTEJNER", WHITE, GREEN)


def shopfronts(canvas: Canvas, night: bool = False) -> None:
    sky(canvas, night)
    ground(canvas, 16)
    canvas.fill(1, 4, 28, 12, LIGHT_GRAY, "░", WHITE)
    sign(canvas, 4, 5, "MESARA")
    canvas.fill(5, 9, 20, 6, RED)
    canvas.box(5, 9, 20, 6, WHITE, RED)
    canvas.put(8, 11, "♪  ♪  ♪", WHITE, RED)
    canvas.fill(50, 4, 29, 12, LIGHT_GRAY, "░", WHITE)
    sign(canvas, 55, 5, "PRODAVNICA", WHITE, BLUE)
    canvas.fill(54, 9, 20, 6, CYAN)
    canvas.box(54, 9, 20, 6, WHITE, CYAN)
    canvas.put(30, 5, "\\", LIGHT_GRAY)
    canvas.put(31, 6, " \\", LIGHT_GRAY)
    canvas.put(32, 7, "  \\", LIGHT_GRAY)
    canvas.fill(34, 8, 13, 8, BLACK)


def web(canvas: Canvas) -> None:
    street(canvas, True, True)
    cx, cy = 40, 9
    for width, row in ((30, 4), (38, 7), (44, 10), (34, 13)):
        canvas.put(cx - width // 2, row, "~" * width, WHITE)
    canvas.vline(cx, 3, 12, "│", WHITE)
    for row, offset in ((4, 14), (7, 18), (10, 22), (13, 17)):
        canvas.set(cx - offset, row, "\\", WHITE)
        canvas.set(cx + offset, row, "/", WHITE)
    canvas.put(38, 8, "(X)", LIGHT_RED)


def butcher(canvas: Canvas) -> None:
    canvas.fill(0, 0, WIDTH, ART_BOTTOM, DARK_GRAY, "░", LIGHT_GRAY)
    sign(canvas, 28, 1, "MESARA SVINJOLEND")
    canvas.hline(0, 13, WIDTH, "▄", BROWN)
    canvas.fill(0, 14, WIDTH, 5, BROWN)
    canvas.put(5, 4, "┌────┐   ┌────┐   ┌────┐", WHITE)
    canvas.put(5, 5, "│ () │   │ () │   │ () │", LIGHT_RED)
    canvas.put(5, 6, "└─┬──┘   └─┬──┘   └─┬──┘", WHITE)
    canvas.put(54, 4, "   /|", WHITE)
    canvas.put(54, 5, "  / |", WHITE)
    canvas.put(54, 6, " /  |", WHITE)
    canvas.put(54, 7, "/___|", WHITE)
    person(canvas, 63, 6, WHITE, fat=True, facing="left")


def grocery(canvas: Canvas) -> None:
    canvas.fill(0, 0, WIDTH, ART_BOTTOM, BLUE, "░", LIGHT_BLUE)
    sign(canvas, 29, 1, "PRODAVNICA", WHITE, BLUE)
    for x in (3, 20, 57):
        canvas.box(x, 4, 18, 8, WHITE, DARK_GRAY)
        for row in range(5, 11, 2):
            canvas.put(x + 2, row, "[] [] [] []", YELLOW, DARK_GRAY)
    canvas.fill(0, 13, WIDTH, 6, BROWN)
    canvas.hline(0, 13, WIDTH, "▄", YELLOW, BROWN)


def toilet(canvas: Canvas) -> None:
    canvas.fill(0, 0, WIDTH, ART_BOTTOM, LIGHT_GRAY, "░", WHITE)
    for x in range(0, WIDTH, 10):
        canvas.vline(x, 0, ART_BOTTOM, "│", DARK_GRAY, LIGHT_GRAY)
    for y in range(0, ART_BOTTOM, 4):
        canvas.hline(0, y, WIDTH, "─", DARK_GRAY, LIGHT_GRAY)
    canvas.put(29, 2, "       ______", WHITE, LIGHT_GRAY)
    canvas.put(29, 3, "      / ____ \\", WHITE, LIGHT_GRAY)
    canvas.put(29, 4, "     / /    \\ \\", WHITE, LIGHT_GRAY)
    canvas.put(29, 5, "    | |      | |", WHITE, LIGHT_GRAY)
    canvas.put(29, 6, "    | |______| |", WHITE, LIGHT_GRAY)
    canvas.put(29, 7, "     \\________/", WHITE, LIGHT_GRAY)
    canvas.put(28, 8, "    .----------.", WHITE, LIGHT_GRAY)
    canvas.put(28, 9, "   /   WC SOLJA  \\", WHITE, LIGHT_GRAY)
    canvas.put(28, 10, "  /______________\\", WHITE, LIGHT_GRAY)
    canvas.put(58, 12, " (o_o)", DARK_GRAY, LIGHT_GRAY)
    canvas.put(58, 13, " /|_|\\", DARK_GRAY, LIGHT_GRAY)
    canvas.put(58, 14, "  / \\", DARK_GRAY, LIGHT_GRAY)
    canvas.put(7, 4, "      /|", WHITE, LIGHT_GRAY)
    canvas.put(7, 5, "     / |", WHITE, LIGHT_GRAY)
    canvas.put(7, 6, "====/  |", LIGHT_RED, LIGHT_GRAY)


def bank(canvas: Canvas) -> None:
    sky(canvas, True)
    canvas.fill(8, 3, 58, 14, LIGHT_GRAY, "░", WHITE)
    sign(canvas, 22, 4, "SVINJOLEND BANKA", LIGHT_GREEN, DARK_GRAY)
    for x in (15, 25, 49, 59):
        canvas.vline(x, 8, 8, "█", WHITE, LIGHT_GRAY)
    canvas.fill(32, 9, 12, 8, DARK_GRAY)
    canvas.box(32, 9, 12, 8, WHITE, DARK_GRAY)
    canvas.put(36, 12, "$$$", LIGHT_GREEN, DARK_GRAY)
    person(canvas, 68, 9, BLUE, fat=False, facing="left")
    ground(canvas, 17)


def paint_s1(scene: Scene) -> Canvas:
    c = Canvas()
    name = scene.name
    if name == "choice_01":
        toilet(c)
    elif name == "choice_02":
        c.fill(0, 0, WIDTH, ART_BOTTOM, DARK_GRAY, "░", LIGHT_GRAY)
        c.fill(19, 1, 41, 17, BROWN)
        c.box(19, 1, 41, 17, WHITE, BROWN, True)
        c.put(34, 2, "L I F T", YELLOW, BROWN)
        person(c, 22, 8, WHITE)
        person(c, 45, 7, WHITE, fat=True, facing="left")
        c.put(52, 7, "====", BROWN)
        c.put(48, 14, "[ CASOPISI ]", LIGHT_MAGENTA, BROWN)
    elif name == "choice_03":
        sky(c, True); ground(c, 13, BLUE)
        c.fill(39, 5, 33, 8, RED); c.box(39, 5, 33, 8, LIGHT_RED, RED)
        c.put(43, 7, "K A M I O N", WHITE, RED); c.put(42, 12, "O", BLACK, RED); c.put(65, 12, "O", BLACK, RED)
        for x in range(18, 40, 3): c.put(x, 13 + (x % 2), "≈≈", LIGHT_CYAN, BLUE)
        person(c, 7, 7, WHITE); c.put(11, 11, "[GAMER]", YELLOW)
    elif name == "choice_04":
        room(c, True); c.fill(23, 3, 21, 12, BROWN); c.box(23, 3, 21, 12, YELLOW, BROWN)
        c.put(29, 7, "KUC KUC", WHITE, BROWN); c.put(5, 2, "23:15", LIGHT_GREEN, BLACK)
        person(c, 47, 7, WHITE, fat=True, facing="left"); c.put(53, 15, "[SECER]", WHITE)
    elif name == "choice_05":
        sky(c); ground(c, 13); c.put(0, 12, "═" * WIDTH, WHITE, DARK_GRAY)
        for x in range(20, 58, 6): c.put(x, 13, "███", WHITE, DARK_GRAY)
        person(c, 7, 7, WHITE); person(c, 43, 8, MAGENTA, False, "left")
        c.put(49, 15, "JEDVA PRELAZIM!", YELLOW, DARK_GRAY)
    elif name == "choice_06":
        grocery(c); person(c, 18, 8, WHITE); person(c, 46, 8, MAGENTA, False, "left")
        c.put(30, 11, "~~~ KOBASICE ~~~", LIGHT_RED, BLUE)
    elif name == "choice_07":
        room(c); c.put(3, 2, "12:30", LIGHT_GREEN, BLACK); person(c, 17, 7, WHITE)
    elif name == "choice_08":
        room(c, True); c.fill(48, 3, 19, 8, LIGHT_GRAY); c.box(48, 3, 19, 8, WHITE, LIGHT_GRAY)
        c.fill(50, 4, 15, 5, BLACK); c.put(52, 5, "DIAL-UP 56K", LIGHT_CYAN); c.put(53, 7, "CONNECTED", LIGHT_GREEN)
    elif name == "choice_09":
        room(c); person(c, 15, 7, WHITE); person(c, 51, 7, BLUE, False, "left")
        c.put(42, 10, "[ PISMO ]", WHITE, RED); c.put(45, 12, "1.000.000$", LIGHT_GREEN, RED)
    elif name == "choice_10":
        sky(c); ground(c, 14)
        c.vline(26, 1, 17, "║", WHITE); c.vline(53, 1, 17, "║", WHITE)
        sign(c, 4, 4, "BUS", WHITE, BLUE); c.put(5, 11, "AUTOBUS", YELLOW, DARK_GRAY)
        c.put(34, 4, "|   |", WHITE, BLUE); c.put(34, 6, "|   |", WHITE, BLUE); c.put(34, 8, "|   |", WHITE, BLUE)
        c.put(59, 5, " ♣   ♣   ♣ ", LIGHT_GREEN, BLUE); c.put(61, 11, "P A R K", YELLOW, DARK_GRAY)
    elif name == "choice_11":
        bank(c)
    elif name == "epilog":
        c.fill(0, 0, WIDTH, ART_BOTTOM, BLUE, "░", LIGHT_BLUE)
        c.box(2, 2, 29, 14, WHITE, BROWN); c.put(5, 4, "NOVI PENTIUM", LIGHT_GREEN, BROWN)
        c.put(5, 7, "  ┌──────────┐", WHITE, BROWN); c.put(5, 8, "  │ 100 MHz  │", LIGHT_GREEN, BROWN); c.put(5, 9, "  └──────────┘", WHITE, BROWN)
        c.box(45, 2, 31, 14, YELLOW, CYAN); c.put(53, 4, "H A V A J I", YELLOW, CYAN)
        c.put(51, 8, " ♣    ☼    ♣ ", LIGHT_GREEN, CYAN); c.put(49, 13, "~~~~ MORE ~~~~", WHITE, CYAN)
        c.put(33, 7, "[$$$]", LIGHT_GREEN, BLACK); c.put(32, 9, "MILION!", YELLOW, BLACK)
    footer(c, scene.title, scene.caption)
    return c


def paint_s2(scene: Scene) -> Canvas:
    c = Canvas()
    name = scene.name
    if name in {"bedroom_initial", "bedroom_return"}:
        room(c, name == "bedroom_return")
    elif name == "stair_chase":
        c.fill(0, 0, WIDTH, ART_BOTTOM, DARK_GRAY, "░", LIGHT_GRAY)
        for row in range(4, 17, 3): c.put(5 + row * 2, row, "▄" * (28 - row), WHITE, DARK_GRAY)
        person(c, 13, 9, WHITE); person(c, 51, 3, WHITE, True, "left"); c.put(61, 4, "BEZIM!", YELLOW)
    elif name == "window_escape":
        room(c, True); c.fill(3, 2, 22, 10, BLACK); c.box(3, 2, 22, 10, WHITE, BLACK)
        c.put(7, 5, "*  *  *", WHITE); c.put(6, 8, "OTVOREN PROZOR", LIGHT_CYAN); person(c, 28, 7, WHITE, False, "left")
    elif name == "outside_home":
        apartment_building(c, True); c.put(1, 10, "< ZAPAD", YELLOW); c.put(67, 10, "ISTOK >", YELLOW)
    elif name in {"west_street", "dark_street"}:
        street(c, True, True); c.put(29, 16, "NEMA PROLAZA", LIGHT_RED, DARK_GRAY)
        if name == "dark_street": dumpster(c, 31, 9, True)
    elif name == "container_street":
        street(c, True); dumpster(c, 29, 8, True); c.put(30, 16, "PUT BLOKIRAN", YELLOW, DARK_GRAY)
    elif name in {"junction", "junction_after_butcher", "junction_after_shop", "junction_after_web"}:
        shopfronts(c, True)
        if name == "junction_after_web": c.put(36, 10, "*", LIGHT_RED)
    elif name == "butcher_shop":
        butcher(c)
    elif name == "shop":
        grocery(c); person(c, 62, 8, WHITE, False, "left")
    elif name == "alley_web":
        web(c)
    elif name == "confrontation":
        street(c, True, True); person(c, 18, 8, WHITE); person(c, 50, 7, WHITE, True, "left")
        c.put(34, 5, "NEMA BEZANJA!", LIGHT_RED); c.put(37, 13, "VS", YELLOW)
    footer(c, scene.title, scene.caption)
    return c


S1 = (
    Scene("svinja", "choice_01", "Weseli centar", "Ono pacov gmize oko solje. Sta ces da uradis?", "s1"),
    Scene("svinja", "choice_02", "Lift i komsija", "Debeli komsija te ceka sa bejzbolkom. Trazi svoje casopise.", "s1"),
    Scene("svinja", "choice_03", "Kamiondzija", "Kamion te je poprskao dok si citao GAMER. Sta ces da uradis?", "s1"),
    Scene("svinja", "choice_04", "23:15", "Neko zvoni na vrata kasno nocu. Ko bi to mogao da bude?", "s1"),
    Scene("svinja", "choice_05", "Bakica", "Bakica nikako ne moze da predje ulicu i stalno se vraca.", "s1"),
    Scene("svinja", "choice_06", "Prodavnica", "Na izlazu iz prodavnice slucajno si laktom udario neku zenu.", "s1"),
    Scene("svinja", "choice_07", "Soba u 12:30", "Sati je 12:30h. Radio i Pentium cekaju tvoju genijalnu odluku.", "s1"),
    Scene("svinja", "choice_08", "Svinjoland Net", "Veza je pukla u 21:00h, a RECONNECT vise ne radi.", "s1"),
    Scene("svinja", "choice_09", "Pismo", "Postar je doneo vest: ujka Sima ti je ostavio 1.000.000$.", "s1"),
    Scene("svinja", "choice_10", "Put do banke", "Autobus, peske ili preko parka? Izaberi put do banke.", "s1"),
    Scene("svinja", "choice_11", "Svinjolend banka", "Cuvar na ulazu te pita gde ides. Sta ces da mu odgovoris?", "s1"),
    Scene("svinja", "epilog", "Epilog", "Milion dolara, novi kompjuter i prvo pravo letovanje. MAY THE SVINJA BE WITH YOU!", "s1"),
)

S2 = (
    Scene("svinja2", "bedroom_initial", "Soba", "Opet si u svojoj sobi: Pentium, radio, orman, radni sto, vrata i prozor.", "s2"),
    Scene("svinja2", "stair_chase", "Potera u zgradi", "Debeli komsija je poceo da bezi niz stepenice. Pravi trenutak za akciju.", "s2"),
    Scene("svinja2", "window_escape", "Otvoren prozor", "Prozor je otvoren. Mozda mozes da sidjes i iznenadis komsiju.", "s2"),
    Scene("svinja2", "outside_home", "Ispred zgrade", "Komsiji nema traga. Odavde mozes samo na zapad ili istok.", "s2"),
    Scene("svinja2", "west_street", "Mracni corsokak", "Mala prljava ulica. Jedino mozes da se vratis odakle si dosao.", "s2"),
    Scene("svinja2", "container_street", "Prevrnuti kontejner", "Kontejner se prevrnuo i blokirao put. Ostaje ti pravac ka jugu.", "s2"),
    Scene("svinja2", "bedroom_return", "Povratak u sobu", "Opet ista soba, ali sada otvoreni prozor deluje kao izlaz.", "s2"),
    Scene("svinja2", "junction", "Centar grada", "Mesara, prodavnica ili corsokak. Gde ces sada?", "s2"),
    Scene("svinja2", "dark_street", "Sugava ulica", "Prevrnuti kontejner i dalje blokira put. Ovde sada jos vise smrdi.", "s2"),
    Scene("svinja2", "butcher_shop", "Mesara", "Miris sveze zaklanih svinja, velika satara, prodavac i izlaz na jugu.", "s2"),
    Scene("svinja2", "junction_after_butcher", "Posle mesare", "Nadam se da si uzeo sataru. Trebace ti.", "s2"),
    Scene("svinja2", "shop", "Prodavnica", "Prodavac je ovde, a sever vodi u drugi deo prodavnice.", "s2"),
    Scene("svinja2", "junction_after_shop", "Posle prodavnice", "Mesara, prodavnica, corsokak ili povratak u mracnu ulicu.", "s2"),
    Scene("svinja2", "alley_web", "Paukova mreza", "Ogromna paukova mreza blokira prolaz kroz corsokak.", "s2"),
    Scene("svinja2", "junction_after_web", "Povratak na raskrsnicu", "Postoji logicno resenje za mrezu. Mesara mozda krije odgovor.", "s2"),
    Scene("svinja2", "confrontation", "Zavrsni obracun", "Spalio si mrezu. Na kraju corsokaka ceka te debeli komsija.", "s2"),
)

S2_CONCEPT_INDEX = {
    "bedroom_initial": 0,
    "stair_chase": 1,
    "window_escape": 2,
    "outside_home": 3,
    "west_street": 4,
    "container_street": 5,
    "junction": 6,
    "dark_street": 7,
    "butcher_shop": 8,
    "junction_after_butcher": 9,
    "shop": 10,
    "junction_after_shop": 11,
    "alley_web": 12,
    "junction_after_web": 13,
    "confrontation": 14,
    "bedroom_return": 15,
}


def write_scene(root: Path, scene: Scene, canvas: Canvas, font: Path) -> dict[str, object]:
    directory = root / "analysis" / "assets" / scene.game / "screens"
    directory.mkdir(parents=True, exist_ok=True)
    stem = scene.name.lower()
    payload = canvas.payload()
    header = b"\xfd" + struct.pack("<HHH", 0xB800, 0, len(payload))
    dat_path = directory / f"{stem}.DAT"
    dat_path.write_bytes(header + payload + header + b"\x1a")
    screen = cells(payload)
    (directory / f"{stem}.txt").write_text(render_text(screen), encoding="utf-8")
    (directory / f"{stem}.ansi").write_text(render_ansi(screen), encoding="utf-8")
    render_png(screen, font).save(directory / f"{stem}.png")
    return {
        "id": scene.name,
        "title": scene.title,
        "caption": scene.caption,
        "source": "new_ai_concept_guided_cp437_reconstruction_from_executable_text",
        "dat": f"{stem}.DAT",
        "png": f"{stem}.png",
        "sha256": hashlib.sha256(dat_path.read_bytes()).hexdigest(),
        "columns": WIDTH,
        "rows": HEIGHT,
        "font_sha256": hashlib.sha256(font.read_bytes()).hexdigest(),
    }


def contact_sheet(directory: Path, entries: list[dict[str, object]], columns: int) -> None:
    rows = (len(entries) + columns - 1) // columns
    thumb_width, thumb_height, gap = 360, 200, 8
    sheet = Image.new(
        "RGB",
        (columns * thumb_width + (columns + 1) * gap, rows * thumb_height + (rows + 1) * gap),
        (32, 32, 32),
    )
    for index, entry in enumerate(entries):
        image = Image.open(directory / str(entry["png"])).convert("RGB")
        image = image.resize((thumb_width, thumb_height), Image.Resampling.NEAREST)
        x = gap + (index % columns) * (thumb_width + gap)
        y = gap + (index // columns) * (thumb_height + gap)
        sheet.paste(image, (x, y))
    sheet.save(directory / "contact-sheet.png")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    args = parser.parse_args()
    root = args.root.resolve()
    manifests: dict[str, list[dict[str, object]]] = {"svinja": [], "svinja2": []}
    concept_paths = {
        "svinja": root / "analysis" / "concepts" / "svinja1-scene-concepts.png",
        "svinja2": root / "analysis" / "concepts" / "svinja2-scene-concepts.png",
    }
    for index, scene in enumerate(S1):
        canvas = concept_canvas(concept_paths[scene.game], index, 3, 4)
        footer(canvas, scene.title, scene.caption)
        manifests[scene.game].append(write_scene(root, scene, canvas, args.font))
    for scene in S2:
        canvas = concept_canvas(concept_paths[scene.game], S2_CONCEPT_INDEX[scene.name], 4, 4)
        footer(canvas, scene.title, scene.caption)
        manifests[scene.game].append(write_scene(root, scene, canvas, args.font))
    for game, entries in manifests.items():
        directory = root / "analysis" / "assets" / game / "screens"
        path = directory / "manifest.json"
        path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        contact_sheet(directory, entries, 3 if game == "svinja" else 4)
        print(f"{game}: wrote {len(entries)} reconstructed VGA screens to {path.parent}")


if __name__ == "__main__":
    main()
