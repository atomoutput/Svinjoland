#!/usr/bin/env python3
"""Safely unpack Svinjoland 3's aPack-compressed Credits.dat.

The packed file contains a self-decompressing 16-bit DOS stub. This tool loads
that stub in Unicorn's real-mode x86 emulator, stops before the recovered game
code executes, compares runs at two load segments to recover relocation sites,
and writes a conventional MZ executable.

Dependency: ``python3 -m pip install unicorn``
"""

from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_16, Uc
from unicorn.x86_const import (
    UC_X86_REG_CS,
    UC_X86_REG_DS,
    UC_X86_REG_ES,
    UC_X86_REG_IP,
    UC_X86_REG_SP,
    UC_X86_REG_SS,
)


EXPECTED_SHA256 = "86220f190d82ec0e1e39e19794e324bf0d914033681208b23758b029d6292677"
# The depacker scans 0x0B7D bytes for relative-call fixups; the immediately
# following byte at offset 0x0B7D is the recovered program's final RET.
IMAGE_SIZE = 0x0B7E
FIRST_LOAD_SEGMENT = 0x1000
SECOND_LOAD_SEGMENT = 0x2000


def mz_header(data: bytes) -> tuple[int, ...]:
    if len(data) < 28 or data[:2] != b"MZ":
        raise ValueError("input is not a DOS MZ executable")
    return struct.unpack_from("<14H", data)


def emulate(data: bytes, load_segment: int) -> tuple[bytes, int, int, int, int]:
    (
        _magic, _last_page, _pages, relocation_count, header_paragraphs,
        _min_alloc, _max_alloc, initial_ss, initial_sp, _checksum,
        initial_ip, initial_cs, relocation_offset, _overlay,
    ) = mz_header(data)

    psp_segment = load_segment - 0x10
    emulator = Uc(UC_ARCH_X86, UC_MODE_16)
    emulator.mem_map(0, 0x300000)
    emulator.mem_write(load_segment * 16, data[header_paragraphs * 16:])

    for index in range(relocation_count):
        offset, segment = struct.unpack_from("<HH", data, relocation_offset + index * 4)
        address = (load_segment + segment) * 16 + offset
        value = int.from_bytes(emulator.mem_read(address, 2), "little")
        emulator.mem_write(address, ((value + load_segment) & 0xFFFF).to_bytes(2, "little"))

    for register, value in (
        (UC_X86_REG_CS, load_segment + initial_cs),
        (UC_X86_REG_IP, initial_ip),
        (UC_X86_REG_SS, load_segment + initial_ss),
        (UC_X86_REG_SP, initial_sp),
        (UC_X86_REG_DS, psp_segment),
        (UC_X86_REG_ES, psp_segment),
    ):
        emulator.reg_write(register, value)

    state = {"instructions": 0, "reached_original": False}

    def stop_at_original(machine: Uc, _address: int, _size: int, _user: object) -> None:
        state["instructions"] += 1
        cs = machine.reg_read(UC_X86_REG_CS)
        ip = machine.reg_read(UC_X86_REG_IP)
        # The stub initially runs at load:0000, then its copied depacker runs at
        # load+00BC:0003. Its final far jump returns to the original load segment.
        if state["instructions"] > 2_000 and cs == load_segment and ip >= 0x30:
            state["reached_original"] = True
            machine.emu_stop()

    emulator.hook_add(UC_HOOK_CODE, stop_at_original)
    emulator.emu_start(load_segment * 16 + initial_ip, 0, count=1_000_000)
    if not state["reached_original"]:
        raise RuntimeError("aPack stub did not reach the recovered entry point")

    image = bytes(emulator.mem_read(load_segment * 16, IMAGE_SIZE))
    return (
        image,
        emulator.reg_read(UC_X86_REG_CS) - load_segment,
        emulator.reg_read(UC_X86_REG_IP),
        emulator.reg_read(UC_X86_REG_SS) - load_segment,
        emulator.reg_read(UC_X86_REG_SP),
    )


def infer_relocations(first: bytes, second: bytes) -> list[int]:
    delta = SECOND_LOAD_SEGMENT - FIRST_LOAD_SEGMENT
    different = {index for index, pair in enumerate(zip(first, second)) if pair[0] != pair[1]}
    relocations: list[int] = []
    covered: set[int] = set()
    for offset in range(len(first) - 1):
        a = int.from_bytes(first[offset:offset + 2], "little")
        b = int.from_bytes(second[offset:offset + 2], "little")
        changed = {position for position in (offset, offset + 1) if position in different}
        if changed and ((b - a) & 0xFFFF) == delta and not (changed & covered):
            relocations.append(offset)
            covered.update(changed)
    if covered != different:
        raise RuntimeError(f"could not explain load-dependent bytes: {sorted(different - covered)}")
    return relocations


def build_mz(
    image: bytes,
    entry_cs: int,
    entry_ip: int,
    stack_ss: int,
    stack_sp: int,
    relocation_offsets: list[int],
) -> bytes:
    normalized = bytearray(image)
    for offset in relocation_offsets:
        value = int.from_bytes(normalized[offset:offset + 2], "little")
        normalized[offset:offset + 2] = ((value - FIRST_LOAD_SEGMENT) & 0xFFFF).to_bytes(2, "little")

    relocation_table = b"".join(struct.pack("<HH", offset, 0) for offset in relocation_offsets)
    header_size = ((28 + len(relocation_table) + 15) // 16) * 16
    total_size = header_size + len(normalized)
    pages, last_page = divmod(total_size, 512)
    if last_page:
        pages += 1

    image_paragraphs = (len(normalized) + 15) // 16
    stack_end_paragraphs = stack_ss + (stack_sp + 15) // 16
    min_alloc = max(0, stack_end_paragraphs - image_paragraphs)
    header = struct.pack(
        "<14H",
        0x5A4D,
        last_page,
        pages,
        len(relocation_offsets),
        header_size // 16,
        min_alloc,
        0xFFFF,
        stack_ss,
        stack_sp,
        0,
        entry_ip,
        entry_cs,
        0x1C,
        0,
    )
    return header + relocation_table + bytes(header_size - len(header) - len(relocation_table)) + normalized


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    packed = args.input.read_bytes()
    digest = hashlib.sha256(packed).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError(f"unexpected input SHA-256: {digest}")

    first = emulate(packed, FIRST_LOAD_SEGMENT)
    second = emulate(packed, SECOND_LOAD_SEGMENT)
    if first[1:] != second[1:]:
        raise RuntimeError("entry or stack registers changed with the load segment")
    relocations = infer_relocations(first[0], second[0])
    unpacked = build_mz(first[0], *first[1:], relocations)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(unpacked)
    print(
        f"wrote {args.output}: {len(unpacked)} bytes, "
        f"entry {first[1]:04x}:{first[2]:04x}, stack {first[3]:04x}:{first[4]:04x}, "
        f"relocations {len(relocations)}, sha256 {hashlib.sha256(unpacked).hexdigest()}"
    )


if __name__ == "__main__":
    main()
