#!/usr/bin/env python3
"""Decode QuickBASIC BSAVE captures of an 80x25 DOS text-mode screen.

Svinjoland 3 stores each scene as:

    FD <segment:u16> <offset:u16> <length:u16> <BSAVE payload>

For these assets the address is B800:0000 and the payload is 4,000 bytes:
2,000 pairs of CP437 character byte and VGA text attribute byte. The files also
carry an eight-byte trailer consisting of a repeated header and DOS EOF (1A).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from PIL import Image, ImageFont


WIDTH = 80
HEIGHT = 25
CELL_WIDTH = 9
CELL_HEIGHT = 16
GLYPH_WIDTH = 8
DEFAULT_FONT = (
    Path(__file__).resolve().parents[1]
    / "assets"
    / "fonts"
    / "IBM VGA.8x16.otb"
)

DOS_PALETTE = (
    (0x00, 0x00, 0x00),
    (0x00, 0x00, 0xAA),
    (0x00, 0xAA, 0x00),
    (0x00, 0xAA, 0xAA),
    (0xAA, 0x00, 0x00),
    (0xAA, 0x00, 0xAA),
    (0xAA, 0x55, 0x00),
    (0xAA, 0xAA, 0xAA),
    (0x55, 0x55, 0x55),
    (0x55, 0x55, 0xFF),
    (0x55, 0xFF, 0x55),
    (0x55, 0xFF, 0xFF),
    (0xFF, 0x55, 0x55),
    (0xFF, 0x55, 0xFF),
    (0xFF, 0xFF, 0x55),
    (0xFF, 0xFF, 0xFF),
)

CONTROL_GLYPHS = {
    0: " ", 1: "☺", 2: "☻", 3: "♥", 4: "♦", 5: "♣", 6: "♠", 7: "•",
    8: "◘", 9: "○", 10: "◙", 11: "♂", 12: "♀", 13: "♪", 14: "♫", 15: "☼",
    16: "►", 17: "◄", 18: "↕", 19: "‼", 20: "¶", 21: "§", 22: "▬", 23: "↨",
    24: "↑", 25: "↓", 26: "→", 27: "←", 28: "∟", 29: "↔", 30: "▲", 31: "▼",
    127: "⌂",
}

ANSI_FG = (30, 34, 32, 36, 31, 35, 33, 37, 90, 94, 92, 96, 91, 95, 93, 97)
ANSI_BG = (40, 44, 42, 46, 41, 45, 43, 47)


def cp437_glyph(value: int) -> str:
    if value in CONTROL_GLYPHS:
        return CONTROL_GLYPHS[value]
    return bytes((value,)).decode("cp437")


def parse(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    if len(data) < 7 or data[0] != 0xFD:
        raise ValueError(f"{path}: not a QuickBASIC BSAVE file")
    segment, offset, length = struct.unpack_from("<HHH", data, 1)
    payload = data[7:7 + length]
    trailer = data[7 + length:]
    expected_trailer = data[:7] + b"\x1a"
    if trailer not in (b"", expected_trailer):
        raise ValueError(
            f"{path}: unexpected {len(trailer)}-byte trailer after {length}-byte payload"
        )
    if length != WIDTH * HEIGHT * 2:
        raise ValueError(f"{path}: expected a 4,000-byte 80x25 text buffer, found {length}")
    return segment, offset, payload


def cells(payload: bytes) -> list[tuple[int, int]]:
    """Keep the original character byte alongside its VGA attribute.

    Rendering from the byte—not its Unicode approximation—is necessary for
    VGA control glyphs and ninth-column line-graphics behavior.
    """
    return [(payload[i], payload[i + 1]) for i in range(0, len(payload), 2)]


def render_text(screen: list[tuple[int, int]]) -> str:
    rows = []
    for y in range(HEIGHT):
        rows.append("".join(cp437_glyph(value) for value, _ in screen[y * WIDTH:(y + 1) * WIDTH]))
    return "\n".join(rows) + "\n"


def render_ansi(screen: list[tuple[int, int]]) -> str:
    output: list[str] = []
    active: int | None = None
    for y in range(HEIGHT):
        for value, attribute in screen[y * WIDTH:(y + 1) * WIDTH]:
            if attribute != active:
                foreground = attribute & 0x0F
                background = (attribute >> 4) & 0x07
                blink = bool(attribute & 0x80)
                codes = ["0", str(ANSI_FG[foreground]), str(ANSI_BG[background])]
                if blink:
                    codes.append("5")
                output.append("\x1b[" + ";".join(codes) + "m")
                active = attribute
            output.append(cp437_glyph(value))
        output.append("\x1b[0m\n")
        active = None
    return "".join(output)


def bitmap_font_character(value: int) -> str:
    # The font deliberately maps C0/DEL code points to CP437's graphical
    # control glyphs. Printable bytes use their Unicode CP437 equivalents.
    if value < 32 or value == 127:
        return chr(value)
    return cp437_glyph(value)


def render_png(screen: list[tuple[int, int]], font_path: Path) -> Image.Image:
    image = Image.new("RGB", (WIDTH * CELL_WIDTH, HEIGHT * CELL_HEIGHT), DOS_PALETTE[0])
    font = ImageFont.truetype(str(font_path), CELL_HEIGHT)
    font_hash = hashlib.sha256(font_path.read_bytes()).hexdigest()

    for index, (value, attribute) in enumerate(screen):
        x = (index % WIDTH) * CELL_WIDTH
        y = (index // WIDTH) * CELL_HEIGHT
        foreground = attribute & 0x0F
        background = (attribute >> 4) & 0x07
        image.paste(DOS_PALETTE[background], (x, y, x + CELL_WIDTH, y + CELL_HEIGHT))

        glyph = font.getmask(bitmap_font_character(value), mode="1")
        if glyph.size != (GLYPH_WIDTH, CELL_HEIGHT):
            raise ValueError(
                f"{font_path}: CP437 byte {value:#04x} produced {glyph.size}, "
                f"expected {GLYPH_WIDTH}x{CELL_HEIGHT} (font {font_hash})"
            )
        mask = Image.frombytes("L", glyph.size, bytes(glyph))
        image.paste(
            DOS_PALETTE[foreground],
            (x, y, x + GLYPH_WIDTH, y + CELL_HEIGHT),
            mask,
        )

        # In 9-dot VGA text mode, character codes C0-DF have their eighth
        # bitmap column copied into the hardware-generated ninth column. This
        # joins box-drawing lines across adjacent cells without widening text.
        if 0xC0 <= value <= 0xDF:
            ninth_column = mask.crop((GLYPH_WIDTH - 1, 0, GLYPH_WIDTH, CELL_HEIGHT))
            image.paste(
                DOS_PALETTE[foreground],
                (x + GLYPH_WIDTH, y, x + CELL_WIDTH, y + CELL_HEIGHT),
                ninth_column,
            )
    return image


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("-o", "--output-dir", required=True, type=Path)
    parser.add_argument(
        "--font",
        type=Path,
        default=DEFAULT_FONT,
        help="8x16 monochrome CP437 OpenType bitmap font",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        manifest_font = str(args.font.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        manifest_font = str(args.font)

    manifest = []
    for path in args.inputs:
        segment, offset, payload = parse(path)
        screen = cells(payload)
        stem = path.stem.lower()
        (args.output_dir / f"{stem}.txt").write_text(render_text(screen), encoding="utf-8")
        (args.output_dir / f"{stem}.ansi").write_text(render_ansi(screen), encoding="utf-8")
        render_png(screen, args.font).save(args.output_dir / f"{stem}.png")
        attributes = sorted({attribute for _, attribute in screen})
        manifest.append({
            "source": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "segment": segment,
            "offset": offset,
            "payload_length": len(payload),
            "columns": WIDTH,
            "rows": HEIGHT,
            "attributes": attributes,
            "text": f"{stem}.txt",
            "ansi": f"{stem}.ansi",
            "preview": f"{stem}.png",
            "renderer": "IBM VGA 8x16 bitmap, 9-dot line-graphics mode",
            "font": manifest_font,
            "font_sha256": hashlib.sha256(args.font.read_bytes()).hexdigest(),
        })

    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
