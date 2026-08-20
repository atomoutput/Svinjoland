#!/usr/bin/env python3
"""Extract QuickBASIC game literals and branch sites from a DOS MZ executable.

The Svinja binaries keep their string literals as a four-byte descriptor
(`length`, `near pointer`) followed by the literal bytes.  Their first linked
module starts with a small `bl<module name>` header and contains the original
game code.  This script deliberately limits code-reference analysis to that
module so Microsoft runtime-library data does not swamp the results.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from capstone import CS_ARCH_X86, CS_GRP_CALL, CS_GRP_JUMP, CS_GRP_RET, CS_MODE_16, Cs
from capstone.x86 import X86_OP_IMM


@dataclass
class MZHeader:
    last_page_bytes: int
    pages: int
    relocation_count: int
    header_paragraphs: int
    min_extra_paragraphs: int
    max_extra_paragraphs: int
    initial_ss: int
    initial_sp: int
    initial_ip: int
    initial_cs: int
    relocation_table_offset: int
    overlay: int

    @property
    def header_bytes(self) -> int:
        return self.header_paragraphs * 16

    @property
    def entry_image_offset(self) -> int:
        return self.initial_cs * 16 + self.initial_ip


@dataclass
class LiteralReference:
    code_offset: int
    instruction: str
    nearby_call: str | None


@dataclass
class Literal:
    descriptor_memory_offset: int
    pointer: int
    length: int
    descriptor_file_offset: int
    data_file_offset: int
    text: str
    references: list[LiteralReference]


def read_mz(data: bytes) -> MZHeader:
    if data[:2] != b"MZ" or len(data) < 28:
        raise ValueError("not a DOS MZ executable")
    fields = struct.unpack_from("<14H", data)
    return MZHeader(
        last_page_bytes=fields[1],
        pages=fields[2],
        relocation_count=fields[3],
        header_paragraphs=fields[4],
        min_extra_paragraphs=fields[5],
        max_extra_paragraphs=fields[6],
        initial_ss=fields[7],
        initial_sp=fields[8],
        initial_ip=fields[10],
        initial_cs=fields[11],
        relocation_table_offset=fields[12],
        overlay=fields[13],
    )


def module_info(image: bytes) -> dict[str, Any]:
    if len(image) < 0x30 or image[:2] != b"bl":
        raise ValueError("the first load module is not a QuickBASIC 'bl' module")
    code_end, code_start = struct.unpack_from("<HH", image, 0x0C)
    if not (0x20 <= code_start < code_end <= len(image)):
        raise ValueError("invalid QuickBASIC module code range")
    return {
        "signature": "bl",
        "name": image[2:12].rstrip(b"\0 ").decode("cp437", errors="replace"),
        "code_start": code_start,
        "code_end": code_end,
        "code_size": code_end - code_start,
    }


def instructions(image: bytes, start: int, end: int) -> list[Any]:
    md = Cs(CS_ARCH_X86, CS_MODE_16)
    md.detail = True
    # QuickBASIC places small jump tables and inline constants between code
    # runs.  Keep decoding after those bytes; otherwise Capstone stops at the
    # first non-instruction and misses most of the module.
    md.skipdata = True
    return list(md.disasm(image[start:end], start))


def reachable_instructions(image: bytes, start: int, end: int) -> list[Any]:
    """Recursively decode reachable near control flow, skipping inline tables."""
    md = Cs(CS_ARCH_X86, CS_MODE_16)
    md.detail = True
    pending = [start]
    decoded: dict[int, Any] = {}

    while pending:
        address = pending.pop()
        while start <= address < end and address not in decoded:
            one = list(md.disasm(image[address:min(address + 16, end)], address, count=1))
            if not one:
                break
            insn = one[0]
            decoded[address] = insn
            fallthrough = insn.address + insn.size

            if insn.group(CS_GRP_CALL):
                # Follow only near calls. Far calls are QuickBASIC runtime APIs.
                if insn.mnemonic == "call" and insn.operands:
                    target = insn.operands[-1]
                    if target.type == X86_OP_IMM and start <= target.imm < end:
                        pending.append(target.imm)
                address = fallthrough
                continue

            if insn.group(CS_GRP_JUMP):
                if insn.operands:
                    target = insn.operands[-1]
                    if target.type == X86_OP_IMM and start <= target.imm < end:
                        pending.append(target.imm)
                if insn.mnemonic in {"jmp", "ljmp"}:
                    break
                address = fallthrough
                continue

            if insn.group(CS_GRP_RET):
                break
            address = fallthrough

    return [decoded[address] for address in sorted(decoded)]


def immediate_references(insns: list[Any]) -> dict[int, list[LiteralReference]]:
    refs: dict[int, list[LiteralReference]] = defaultdict(list)
    for index, insn in enumerate(insns):
        if insn.mnemonic != "mov" or len(insn.operands) != 2:
            continue
        operand = insn.operands[1]
        if operand.type != X86_OP_IMM:
            continue
        value = operand.imm & 0xFFFF
        nearby_call = None
        for following in insns[index + 1:index + 5]:
            if following.address - insn.address > 20:
                break
            if following.mnemonic in {"call", "lcall"}:
                nearby_call = f"{following.mnemonic} {following.op_str}".strip()
                break
            if following.mnemonic.startswith("j") or following.mnemonic in {"ret", "retf"}:
                break
        refs[value].append(
            LiteralReference(
                code_offset=insn.address,
                instruction=f"{insn.mnemonic} {insn.op_str}".strip(),
                nearby_call=nearby_call,
            )
        )
    return refs


def is_literal_bytes(value: bytes) -> bool:
    if not value or b"\0" in value:
        return False
    allowed_controls = {9, 10, 13}
    if any(byte < 0x20 and byte not in allowed_controls for byte in value):
        return False
    # Avoid accepting small chunks of machine code that happen to be printable.
    visible = sum(byte >= 0x20 for byte in value)
    meaningful = sum(
        (0x30 <= byte <= 0x39)
        or (0x41 <= byte <= 0x5A)
        or (0x61 <= byte <= 0x7A)
        or byte >= 0x80
        for byte in value
    )
    return visible / len(value) >= 0.90 and (meaningful >= 1 or value.strip(b" "))


def extract_seed_literals(data: bytes, refs: dict[int, list[LiteralReference]]) -> list[Literal]:
    found: list[Literal] = []
    seen: set[tuple[int, int]] = set()
    for pos in range(0, len(data) - 5):
        length, pointer = struct.unpack_from("<HH", data, pos)
        # Compiled code passes the address of the two-word descriptor.  The
        # second descriptor word points four bytes beyond that address, to the
        # inline character data.
        descriptor_memory_offset = (pointer - 4) & 0xFFFF
        if descriptor_memory_offset not in refs or not (1 <= length <= 1024):
            continue
        end = pos + 4 + length
        if end > len(data):
            continue
        raw = data[pos + 4:end]
        if not is_literal_bytes(raw):
            continue
        key = (pointer, pos)
        if key in seen:
            continue
        seen.add(key)
        found.append(
            Literal(
                descriptor_memory_offset=descriptor_memory_offset,
                pointer=pointer,
                length=length,
                descriptor_file_offset=pos,
                data_file_offset=pos + 4,
                text=raw.decode("cp437", errors="replace"),
                references=refs[descriptor_memory_offset],
            )
        )
    found.sort(key=lambda item: item.data_file_offset)
    return found


def exact_references(
    image: bytes,
    code_start: int,
    code_end: int,
    descriptor_memory_offset: int,
) -> list[LiteralReference]:
    """Find literal loads without depending on a linear disassembly staying synced."""
    encoded = struct.pack("<H", descriptor_memory_offset)
    found: list[LiteralReference] = []
    md = Cs(CS_ARCH_X86, CS_MODE_16)
    for offset in range(code_start, code_end - 3):
        opcode = image[offset]
        # MOV r16, imm16. QuickBASIC normally follows this with PUSH r16.
        if not (0xB8 <= opcode <= 0xBF and image[offset + 1:offset + 3] == encoded):
            continue
        context = list(md.disasm(image[offset:min(offset + 32, code_end)], offset))
        if not context:
            continue
        first = context[0]
        nearby_call = None
        for item in context[1:6]:
            if item.address - first.address > 20:
                break
            if item.mnemonic in {"call", "lcall"}:
                nearby_call = f"{item.mnemonic} {item.op_str}".strip()
                break
            if item.mnemonic.startswith("j") or item.mnemonic in {"ret", "retf"}:
                break
        found.append(
            LiteralReference(
                code_offset=offset,
                instruction=f"{first.mnemonic} {first.op_str}".strip(),
                nearby_call=nearby_call,
            )
        )
    return found


def extract_literals_for_base(
    data: bytes,
    image: bytes,
    code_start: int,
    code_end: int,
    storage_file_base: int,
) -> list[Literal]:
    """Recover every valid descriptor in the dominant QuickBASIC string area."""
    found: list[Literal] = []
    for pos in range(0, len(data) - 5):
        length, pointer = struct.unpack_from("<HH", data, pos)
        if not (0 <= length <= 1024):
            continue
        if pos + 4 - pointer != storage_file_base:
            continue
        end = pos + 4 + length
        if end > len(data):
            continue
        raw = data[pos + 4:end]
        if raw and not is_literal_bytes(raw):
            continue
        descriptor_memory_offset = (pointer - 4) & 0xFFFF
        found.append(
            Literal(
                descriptor_memory_offset=descriptor_memory_offset,
                pointer=pointer,
                length=length,
                descriptor_file_offset=pos,
                data_file_offset=pos + 4,
                text=raw.decode("cp437", errors="replace"),
                references=exact_references(
                    image,
                    code_start,
                    code_end,
                    descriptor_memory_offset,
                ),
            )
        )
    found.sort(key=lambda item: item.data_file_offset)
    return found


def branch_sites(insns: list[Any], literal_by_pointer: dict[int, list[Literal]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, insn in enumerate(insns):
        if insn.mnemonic not in {"cmp", "test"}:
            continue
        following = insns[index + 1:index + 4]
        jump = next((item for item in following if item.mnemonic.startswith("j")), None)
        if jump is None or jump.mnemonic in {"jmp", "ljmp"}:
            continue

        # Prompts are often followed by color/layout calls and an input call
        # before the comparison, so retain a wider backward context.
        context_start = max(0, index - 120)
        nearby: list[dict[str, Any]] = []
        for context_insn in insns[context_start:index + 1]:
            if context_insn.mnemonic != "mov" or len(context_insn.operands) != 2:
                continue
            operand = context_insn.operands[1]
            if operand.type != X86_OP_IMM:
                continue
            pointer = operand.imm & 0xFFFF
            for literal in literal_by_pointer.get(pointer, []):
                if not literal.text:
                    continue
                nearby.append({
                    "pointer": pointer,
                    "text": literal.text,
                    "reference_code_offset": context_insn.address,
                })

        result.append({
            "code_offset": insn.address,
            "comparison": f"{insn.mnemonic} {insn.op_str}".strip(),
            "jump": f"{jump.mnemonic} {jump.op_str}".strip(),
            "jump_offset": jump.address,
            "nearby_literals": nearby[-8:],
        })
    return result


def serializable_header(header: MZHeader) -> dict[str, Any]:
    value = asdict(header)
    value["header_bytes"] = header.header_bytes
    value["entry_image_offset"] = header.entry_image_offset
    return value


def render_listing(insns: list[Any], literals: list[Literal]) -> str:
    annotations: dict[int, list[str]] = defaultdict(list)
    for literal in literals:
        escaped = literal.text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")
        if len(escaped) > 120:
            escaped = escaped[:117] + "..."
        for reference in literal.references:
            annotations[reference.code_offset].append(
                f'literal descriptor 0x{literal.descriptor_memory_offset:04x}: "{escaped}"'
            )

    lines: list[str] = []
    for insn in insns:
        for annotation in annotations.get(insn.address, []):
            lines.append(f"; {annotation}")
        raw = " ".join(f"{byte:02x}" for byte in insn.bytes)
        operation = f"{insn.mnemonic} {insn.op_str}".rstrip()
        lines.append(f"{insn.address:04x}  {raw:<23} {operation}")
    return "\n".join(lines) + "\n"


def analyze(path: Path) -> tuple[dict[str, Any], str]:
    data = path.read_bytes()
    header = read_mz(data)
    image = data[header.header_bytes:]
    module = module_info(image)
    linear_insns = instructions(image, module["code_start"], module["code_end"])
    refs = immediate_references(linear_insns)
    insns = reachable_instructions(image, module["code_start"], module["code_end"])
    seed_literals = extract_seed_literals(data, refs)
    # A QuickBASIC literal pointer is a near pointer into one DGROUP segment.
    # Therefore `file offset of bytes - near pointer` is constant for every
    # genuine literal in this module.  Keeping the dominant base removes rare
    # machine-code coincidences without relying on language-specific text.
    bases: dict[int, int] = defaultdict(int)
    for literal in seed_literals:
        bases[literal.data_file_offset - literal.pointer] += 1
    literal_storage_file_base = max(bases, key=bases.get) if bases else None
    literals = []
    if literal_storage_file_base is not None:
        literals = extract_literals_for_base(
            data,
            image,
            module["code_start"],
            module["code_end"],
            literal_storage_file_base,
        )
    literal_by_pointer: dict[int, list[Literal]] = defaultdict(list)
    for literal in literals:
        literal_by_pointer[literal.descriptor_memory_offset].append(literal)

    result = {
        "source": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "mz": serializable_header(header),
        "quickbasic_module": module,
        "reachable_instruction_count": len(insns),
        "literal_storage_file_base": literal_storage_file_base,
        "literal_count": len(literals),
        "literals": [asdict(item) for item in literals],
        "branch_site_count": 0,
        "branch_sites": branch_sites(insns, literal_by_pointer),
    }
    return result, render_listing(insns, literals)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("-a", "--assembly-output", type=Path)
    args = parser.parse_args()

    result, listing = analyze(args.executable)
    result["branch_site_count"] = len(result["branch_sites"])
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    if args.assembly_output:
        args.assembly_output.parent.mkdir(parents=True, exist_ok=True)
        args.assembly_output.write_text(listing, encoding="utf-8")


if __name__ == "__main__":
    main()
