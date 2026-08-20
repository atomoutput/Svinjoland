#!/usr/bin/env python3
"""Capture representative frames from the recovered Svinjoland 3 credits.

This emulates the unpacked 16-bit MZ in Unicorn, supplies a BIOS 8x8 font,
fast-forwards long repeated animation phases, and saves the program's actual
320x200 indexed VGA framebuffer. It does not execute DOS code on the host.

Dependencies: ``python3 -m pip install unicorn pillow``
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import struct
from pathlib import Path

from PIL import Image
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_HOOK_INSN, UC_HOOK_INTR, UC_MODE_16, Uc
from unicorn.x86_const import (
    UC_X86_INS_OUT,
    UC_X86_REG_AX,
    UC_X86_REG_BP,
    UC_X86_REG_CS,
    UC_X86_REG_CX,
    UC_X86_REG_DS,
    UC_X86_REG_DX,
    UC_X86_REG_ES,
    UC_X86_REG_IP,
    UC_X86_REG_SP,
    UC_X86_REG_SS,
)


LOAD_SEGMENT = 0x1000
PSP_SEGMENT = LOAD_SEGMENT - 0x10
VGA_ADDRESS = 0xA0000
PROGRAM_ADDRESS = LOAD_SEGMENT * 16
FRAMES_PER_PHASE = 8


def load_psf_font(path: Path) -> bytes:
    data = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    if data[:2] != b"\x36\x04" or data[3] != 8:
        raise ValueError(f"{path}: expected a PSF1 font with eight-byte glyphs")
    glyphs = data[4:]
    if len(glyphs) < 1_024:
        raise ValueError(f"{path}: font has fewer than 128 glyphs")
    return glyphs[:1_024]


def mz_load(machine: Uc, data: bytes) -> tuple[int, int, int, int]:
    (
        _magic, _last, _pages, relocations, header_paragraphs,
        _min, _max, ss, sp, _checksum, ip, cs, relocation_offset, _overlay,
    ) = struct.unpack_from("<14H", data)
    machine.mem_write(PROGRAM_ADDRESS, data[header_paragraphs * 16:])
    for index in range(relocations):
        offset, segment = struct.unpack_from("<HH", data, relocation_offset + index * 4)
        address = (LOAD_SEGMENT + segment) * 16 + offset
        value = int.from_bytes(machine.mem_read(address, 2), "little")
        machine.mem_write(address, ((value + LOAD_SEGMENT) & 0xFFFF).to_bytes(2, "little"))
    return cs, ip, ss, sp


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("-o", "--output-dir", required=True, type=Path)
    parser.add_argument(
        "--font",
        type=Path,
        default=Path("/usr/share/consolefonts/Lat2-VGA8.psf.gz"),
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    executable = args.executable.read_bytes()
    machine = Uc(UC_ARCH_X86, UC_MODE_16)
    machine.mem_map(0, 0x200000)
    cs, ip, ss, sp = mz_load(machine, executable)
    machine.mem_write(0xF0000, load_psf_font(args.font))
    for register, value in (
        (UC_X86_REG_CS, LOAD_SEGMENT + cs),
        (UC_X86_REG_IP, ip),
        (UC_X86_REG_SS, LOAD_SEGMENT + ss),
        (UC_X86_REG_SP, sp),
        (UC_X86_REG_DS, PSP_SEGMENT),
        (UC_X86_REG_ES, PSP_SEGMENT),
    ):
        machine.reg_write(register, value)

    source_image = executable[struct.unpack_from("<H", executable, 8)[0] * 16:]
    original_palette = source_image[0x4AC:0x7AC]
    if len(original_palette) != 768 or max(original_palette) > 63:
        raise ValueError("recovered executable does not contain the expected VGA DAC palette")

    manifest: list[dict[str, object]] = []
    phase_counts: dict[str, int] = {}

    def word(offset: int) -> int:
        return int.from_bytes(machine.mem_read(PROGRAM_ADDRESS + offset, 2), "little")

    def set_word(offset: int, value: int) -> None:
        machine.mem_write(PROGRAM_ADDRESS + offset, value.to_bytes(2, "little"))

    def save_frame(name: str, palette_fade: int = 0) -> None:
        pixels = bytes(machine.mem_read(VGA_ADDRESS, 320 * 200))
        palette = [max(value - palette_fade, 0) * 255 // 63 for value in original_palette]
        image = Image.frombytes("P", (320, 200), pixels)
        image.putpalette(palette)
        filename = f"{len(manifest) + 1:02d}-{name}.png"
        image.save(args.output_dir / filename)
        manifest.append({
            "file": filename,
            "phase": name,
            "counter": word(1),
            "palette_fade": palette_fade,
            "framebuffer_sha256": hashlib.sha256(pixels).hexdigest(),
        })

    def skip_vsync(emulator: Uc, _address: int, _size: int, _user: object) -> None:
        # Jump directly to RET, bypassing polling of VGA status port 03DA.
        emulator.reg_write(UC_X86_REG_IP, 0x0AC3)

    def first_phase(emulator: Uc, _address: int, _size: int, _user: object) -> None:
        counter = word(1)
        if counter < 0x00A0:
            set_word(1, 0x009F)
            return
        phase_counts["credits"] = phase_counts.get("credits", 0) + 1
        if phase_counts["credits"] == FRAMES_PER_PHASE:
            save_frame("credits")
            set_word(1, 0x013F)

    def phase_hook(name: str, final_counter: int):
        def hook(emulator: Uc, _address: int, _size: int, _user: object) -> None:
            phase_counts[name] = phase_counts.get(name, 0) + 1
            if phase_counts[name] == FRAMES_PER_PHASE:
                save_frame(name)
                set_word(1, final_counter)
        return hook

    fade_targets = iter((0, 16, 32, 48, 63))
    next_fade = next(fade_targets)

    def fade_hook(emulator: Uc, _address: int, _size: int, _user: object) -> None:
        nonlocal next_fade
        current = machine.mem_read(PROGRAM_ADDRESS, 1)[0]
        if current == next_fade:
            save_frame(f"fade-{current:02d}", current)
            try:
                following = next(fade_targets)
            except StopIteration:
                return
            # The program increments this byte immediately after the hook.
            machine.mem_write(PROGRAM_ADDRESS, bytes((following - 1,)))
            next_fade = following

    finished = {"value": False}

    def interrupt(emulator: Uc, number: int, _user: object) -> None:
        ax = emulator.reg_read(UC_X86_REG_AX)
        if number == 0x10 and ax == 0x1130:
            emulator.reg_write(UC_X86_REG_ES, 0xF000)
            emulator.reg_write(UC_X86_REG_BP, 0)
            emulator.reg_write(UC_X86_REG_CX, 8)
            emulator.reg_write(UC_X86_REG_DX, 24)
        elif number == 0x21 and (ax >> 8) == 0x4C:
            finished["value"] = True
            emulator.emu_stop()

    def ignore_port_output(
        _emulator: Uc, _port: int, _size: int, _value: int, _user: object
    ) -> None:
        pass

    hooks = (
        (0x0AB4, skip_vsync),
        (0x0820, first_phase),
        (0x0876, phase_hook("created-by", 0x01B8)),
        (0x08C6, phase_hook("programmed-by", 0x0230)),
        (0x0916, phase_hook("scenario-by", 0x02A8)),
        (0x0966, phase_hook("graphics-by", 0x0320)),
        (0x09CE, phase_hook("names", 0x0398)),
        (0x0A06, phase_hook("thanks", 0x04B0)),
        (0x0A17, fade_hook),
    )
    for offset, callback in hooks:
        address = PROGRAM_ADDRESS + offset
        machine.hook_add(UC_HOOK_CODE, callback, None, address, address)
    machine.hook_add(UC_HOOK_INTR, interrupt)
    machine.hook_add(UC_HOOK_INSN, ignore_port_output, None, 1, 0, UC_X86_INS_OUT)

    machine.emu_start(PROGRAM_ADDRESS + ip, 0)
    if not finished["value"]:
        raise RuntimeError("credits program did not terminate via DOS INT 21h/4Ch")
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"captured {len(manifest)} frames in {args.output_dir}")


if __name__ == "__main__":
    main()
