#!/usr/bin/env python3
"""Build engine-neutral behavior datasets from the annotated DOS listings.

The output deliberately separates proven dispatch facts from inferred scene
labels. Command aliases, comparison offsets, jump destinations, literal text,
and reachable scene entries are derived mechanically from the listings.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any


INSTRUCTION = re.compile(
    r"^([0-9a-f]{4})\s+(?:[0-9a-f]{2}\s+)+\s*(\S+)(?:\s+(.*))?$"
)
HEX_TARGET = re.compile(r"0x([0-9a-f]+)")
OPTION_TEXT = re.compile(r"║\s*([123])\s*-\s*(.*?)\s*║")
ORIGINAL_EXECUTABLES = {
    "svinja": Path("Svinja/SVINJA.EXE"),
    "svinja2": Path("Svinja2/SVINJA2.EXE"),
    "svinja3": Path("Svinja3/Svinja3.exe"),
}


@dataclass(frozen=True)
class SceneSpec:
    id: str
    label: str
    entry: int
    dispatch_start: int
    dispatch_end: int
    art: str | None = None


SVINJA2_SCENES = (
    SceneSpec("bedroom_initial", "Bedroom (initial)", 0x1B77, 0x1D37, 0x1F2E, "BEDROOM_INITIAL.DAT"),
    SceneSpec("stair_chase", "Apartment stairs/chase", 0x223E, 0x23D7, 0x253E, "STAIR_CHASE.DAT"),
    SceneSpec("window_escape", "Window escape", 0x2604, 0x27A6, 0x28B3, "WINDOW_ESCAPE.DAT"),
    SceneSpec("outside_home", "Outside the building", 0x29E2, 0x2B84, 0x2C5B, "OUTSIDE_HOME.DAT"),
    SceneSpec("west_street", "Street west of home", 0x2C89, 0x2E2B, 0x2F14, "WEST_STREET.DAT"),
    SceneSpec("container_street", "Street by the container", 0x2F42, 0x30E4, 0x31BB, "CONTAINER_STREET.DAT"),
    SceneSpec("bedroom_return", "Bedroom (return)", 0x32CF, 0x347A, 0x3671, "BEDROOM_RETURN.DAT"),
    SceneSpec("junction", "Shop/butcher/alley junction", 0x3A07, 0x3BA0, 0x3C89, "JUNCTION.DAT"),
    SceneSpec("dark_street", "Dark street", 0x3CA0, 0x3E27, 0x3EFE, "DARK_STREET.DAT"),
    SceneSpec("butcher_shop", "Butcher shop", 0x3F2C, 0x40CE, 0x41FF, "BUTCHER_SHOP.DAT"),
    SceneSpec("junction_after_butcher", "Junction after butcher", 0x42EA, 0x448C, 0x4575, "JUNCTION_AFTER_BUTCHER.DAT"),
    SceneSpec("shop", "Shop", 0x45A3, 0x474E, 0x485B, "SHOP.DAT"),
    SceneSpec("junction_after_shop", "Junction after shop", 0x4A6E, 0x4C10, 0x4CF9, "JUNCTION_AFTER_SHOP.DAT"),
    SceneSpec("alley_web", "Dead end with spider web", 0x4D27, 0x4ED2, 0x5015, "ALLEY_WEB.DAT"),
    SceneSpec("junction_after_web", "Junction after web", 0x502C, 0x51D7, 0x52C0, "JUNCTION_AFTER_WEB.DAT"),
    SceneSpec("confrontation", "Final confrontation", 0x52EE, 0x54A2, 0x55F7, "CONFRONTATION.DAT"),
)


SVINJA3_SCENES = (
    SceneSpec("bedroom", "Bedroom", 0x1012, 0x10CF, 0x13F4, "SOBA.DAT"),
    SceneSpec("landing", "Apartment landing and lift", 0x1C20, 0x1CCB, 0x1F1F, "OUTSAJD.DAT"),
    SceneSpec("neighbor_room", "Neighbour's room", 0x1FF0, 0x2098, 0x21D5, "KOSMIJA.DAT"),
    SceneSpec("building_front", "Building exterior", 0x24BE, 0x2569, 0x26E9, "ZGRADA.DAT"),
    SceneSpec("street", "Street", 0x26EE, 0x2799, 0x2914, "STR.DAT"),
    SceneSpec("park", "Svinjoland park", 0x2C54, 0x2CFF, 0x2F34, "PAAK.DAT"),
    SceneSpec("bridge", "Park bridge", 0x3536, 0x35E1, 0x377B, "PAAK2.DAT"),
    SceneSpec("cafe_exterior", "Cafe exterior", 0x39B8, 0x3A63, 0x3C98, "CAFE.DAT"),
    SceneSpec("bar", "Cafe/bar interior", 0x46D2, 0x477D, 0x4B83, "BAA.DAT"),
    SceneSpec("toilet", "Cafe toilet", 0x547A, 0x5525, 0x573B, "WECE.DAT"),
    SceneSpec("container", "Container area", 0x5CF0, 0x5D9B, 0x5EB9, "KONT.DAT"),
)


SVINJA3_SPECIAL_ENTRIES: dict[int, str] = {}

TERMINATING_CALLS = {
    "svinja3": {"0x71d, 0x2045"},
}

SPECIAL_ACTION_BEHAVIORS = {
    "svinja3": {0x6CC7: "game_over_interaction"},
}

SPECIAL_ACTION_RANGES = {
    "svinja3": {0x6CC7: (0x6CC7, 0x6E3A)},
}

SVINJA3_CREDIT_ASSETS = [
    f"credits/{index:02d}-{name}.png"
    for index, name in enumerate(
        (
            "credits", "created-by", "programmed-by", "scenario-by",
            "graphics-by", "names", "thanks",
        ),
        1,
    )
]


class Listing:
    def __init__(self, path: Path, terminating_calls: set[str] | None = None):
        instructions: list[tuple[int, str, str]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            match = INSTRUCTION.match(line)
            if match:
                instructions.append(
                    (int(match.group(1), 16), match.group(2), match.group(3) or "")
                )
        self.by_address = {address: (mnemonic, operands) for address, mnemonic, operands in instructions}
        self.addresses = sorted(self.by_address)
        self.next_address = {
            address: self.addresses[index + 1]
            for index, address in enumerate(self.addresses[:-1])
        }
        self.terminating_calls = terminating_calls or set()

    @staticmethod
    def target(operands: str) -> int | None:
        match = HEX_TARGET.search(operands)
        return int(match.group(1), 16) if match else None

    def addresses_from(self, start: int, count: int) -> list[int]:
        return [address for address in self.addresses if address >= start][:count]

    def semantic_match_target(self, reference: int, game: str) -> int | None:
        sequence = self.addresses_from(reference, 14)
        conditional = next(
            (address for address in sequence if self.by_address[address][0] in ("je", "jne")),
            None,
        )
        if conditional is None:
            return None
        mnemonic, operands = self.by_address[conditional]
        if game == "svinja2" or mnemonic == "jne":
            following = self.next_address.get(conditional)
            if following is not None and self.by_address[following][0] == "jmp":
                return self.target(self.by_address[following][1])
            return self.target(operands)
        trampoline = self.target(operands)
        if trampoline is None:
            return None
        for address in self.addresses_from(trampoline, 6):
            if self.by_address[address][0] == "jmp":
                return self.target(self.by_address[address][1])
        return trampoline

    def edges(self, address: int) -> list[int]:
        mnemonic, operands = self.by_address[address]
        following = self.next_address.get(address)
        if mnemonic == "lcall" and operands in self.terminating_calls:
            return []
        if mnemonic == "jmp":
            target = self.target(operands)
            return [target] if target in self.by_address else []
        if mnemonic.startswith("j") or mnemonic.startswith("loop"):
            result: list[int] = []
            target = self.target(operands)
            if target in self.by_address:
                result.append(target)
            if following is not None:
                result.append(following)
            return result
        if mnemonic in ("ret", "retf", "iret", "hlt"):
            return []
        return [following] if following is not None else []

    def walk_until_entries(
        self, start: int, entries: dict[int, str], limit: int = 4_000
    ) -> tuple[set[str], set[int]]:
        queue = deque((start,))
        visited: set[int] = set()
        reached: set[str] = set()
        while queue and len(visited) < limit:
            address = queue.popleft()
            if address in visited or address not in self.by_address:
                continue
            visited.add(address)
            if address in entries:
                reached.add(entries[address])
                continue
            queue.extend(self.edges(address))
        return reached, visited


def comparison_references(export: dict[str, Any], comparator: str) -> list[dict[str, Any]]:
    result = []
    for literal in export["literals"]:
        for reference in literal["references"]:
            if comparator in (reference.get("nearby_call") or ""):
                result.append({
                    "code_offset": reference["code_offset"],
                    "text": literal["text"],
                })
    return sorted(result, key=lambda item: item["code_offset"])


def literal_reference_index(export: dict[str, Any]) -> dict[int, list[str]]:
    result: dict[int, list[str]] = defaultdict(list)
    for literal in export["literals"]:
        if not literal["text"]:
            continue
        for reference in literal["references"]:
            result[reference["code_offset"]].append(literal["text"])
    return result


def unique_in_code_order(index: dict[int, list[str]], addresses: set[int]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for address in sorted(addresses):
        for text in index.get(address, ()):
            if text not in seen:
                values.append(text)
                seen.add(text)
    return values


def builtin_for(aliases: list[str]) -> str | None:
    alias_set = set(aliases)
    if "RESTART" in alias_set:
        return "restart"
    if alias_set & {"KRAJ", "IZLAZ"}:
        return "quit"
    return None


def art_files(texts: list[str]) -> list[str]:
    result = []
    for text in texts:
        candidate = text.strip().lstrip("\\")
        if re.fullmatch(r"[A-Za-z0-9]+\.DAT", candidate, re.IGNORECASE):
            canonical = candidate.upper()
            if canonical not in result:
                result.append(canonical)
    return result


def display_literals(texts: list[str], input_values: set[str]) -> list[str]:
    hidden = {value for value in input_values if value}
    result = []
    for text in texts:
        stripped = text.strip()
        lowered = stripped.lower()
        if (
            not stripped
            or stripped == ">"
            or stripped in hidden
            or art_files([text])
            or lowered in {"mb", "credits.exe"}
            or lowered.startswith(("l10 ", "t255", "o2 ", "d4 f4", "cd\\", "cd svinja3", "ren credits"))
        ):
            continue
        result.append(text)
    return result


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_parser_game(
    root: Path,
    game: str,
    title: str,
    comparator: str,
    scenes: tuple[SceneSpec, ...],
    special_entries: dict[int, str] | None = None,
) -> dict[str, Any]:
    export = json.loads((root / "analysis" / f"{game}.json").read_text(encoding="utf-8"))
    listing = Listing(
        root / "analysis" / f"{game}.asm", TERMINATING_CALLS.get(game)
    )
    comparisons = comparison_references(export, comparator)
    for comparison in comparisons:
        comparison["target"] = listing.semantic_match_target(
            comparison["code_offset"], game
        )
    literal_index = literal_reference_index(export)
    scene_entries = {scene.entry: scene.id for scene in scenes}
    entries = dict(scene_entries)
    entries.update(special_entries or {})
    block_boundaries = set(entries)
    block_boundaries.update(
        comparison["target"]
        for comparison in comparisons
        if comparison["target"] is not None
    )
    accounted: set[int] = set()
    scene_output = []

    for scene in scenes:
        grouped: dict[int | None, list[dict[str, Any]]] = defaultdict(list)
        control_comparisons = []
        for comparison in comparisons:
            offset = comparison["code_offset"]
            if scene.dispatch_start <= offset < scene.dispatch_end:
                comparison = dict(comparison)
                accounted.add(offset)
                if comparison["text"]:
                    grouped[comparison["target"]].append(comparison)
                else:
                    control_comparisons.append({
                        "comparison_offset": f"0x{offset:04x}",
                        "target_offset": (
                            f"0x{comparison['target']:04x}"
                            if comparison["target"] is not None else None
                        ),
                        "kind": "parser_loop_control",
                    })

        actions = []
        for index, (target, records) in enumerate(
            sorted(grouped.items(), key=lambda item: item[1][0]["code_offset"]), 1
        ):
            aliases = [record["text"] for record in records]
            builtin = builtin_for(aliases)
            reached: set[str] = set()
            visited: set[int] = set()
            if target is not None:
                reached, visited = listing.walk_until_entries(target, entries)
            block_end = next(
                (boundary for boundary in sorted(block_boundaries) if target is not None and boundary > target),
                None,
            )
            local_addresses = {
                address for address in listing.addresses
                if target is not None
                and address >= target
                and (block_end is None or address < block_end)
            }
            local_comparisons = [
                comparison for comparison in comparisons
                if comparison["code_offset"] in local_addresses
                and comparison["code_offset"] not in {
                    record["code_offset"] for record in records
                }
            ]
            local_evidence = unique_in_code_order(literal_index, local_addresses)
            command_text = set(aliases)
            local_evidence = [
                text for text in local_evidence if text not in command_text
            ][:80]
            evidence_folded = "\n".join(local_evidence).upper()
            nested_values = {comparison["text"] for comparison in local_comparisons}
            if target in scene_entries:
                local_comparisons = []
                local_evidence = []
                evidence_folded = ""
                nested_values = set()
            special_behavior = SPECIAL_ACTION_BEHAVIORS.get(game, {}).get(target)
            if builtin:
                behavior = builtin
                reached = {scenes[0].id} if builtin == "restart" else set()
                local_evidence = []
            elif special_behavior:
                behavior = special_behavior
            elif (
                "GAME OVER" in evidence_folded
                or {"D", "d", "N", "n"}.issubset(nested_values)
            ):
                behavior = "game_over_interaction"
            elif any(marker in evidence_folded for marker in ("THE KRAJ", "CREDITS", "USPEO SI DA ZAVRSIS", "USPEO SI!")):
                behavior = "ending"
            elif local_comparisons or "PRITISNI 1" in evidence_folded:
                behavior = "nested_interaction"
            elif reached == {scene.id}:
                behavior = "stay"
            elif len(reached) == 1 and scene.id not in reached:
                behavior = "transition"
            elif reached:
                behavior = "conditional"
            else:
                behavior = "terminal_or_unresolved"
            if behavior == "ending" or special_behavior:
                evidence_addresses = visited
                special_range = SPECIAL_ACTION_RANGES.get(game, {}).get(target)
                if special_range:
                    evidence_addresses = {
                        address for address in listing.addresses
                        if special_range[0] <= address < special_range[1]
                    }
                    reached = set()
                local_evidence = [
                    text for text in unique_in_code_order(literal_index, evidence_addresses)
                    if text not in command_text
                ][:120]
            visited_input_values = {
                comparison["text"] for comparison in comparisons
                if comparison["code_offset"] in (
                    evidence_addresses
                    if (behavior == "ending" or special_behavior)
                    else visited
                )
            }
            sequence_art = art_files(local_evidence)
            if scene.art:
                sequence_art = [
                    art for art in sequence_art if art != scene.art.upper()
                ]
            if game == "svinja3" and behavior == "ending":
                sequence_art.extend(SVINJA3_CREDIT_ASSETS)
            actions.append({
                "id": f"action_{index:02d}",
                "aliases": aliases,
                "comparison_offsets": [f"0x{record['code_offset']:04x}" for record in records],
                "target_offset": f"0x{target:04x}" if target is not None else None,
                "behavior": behavior,
                "reachable_scenes": sorted(reached),
                "block_end_offset": f"0x{block_end:04x}" if block_end is not None else None,
                "nested_input_comparisons": [
                    {
                        "text": comparison["text"],
                        "comparison_offset": f"0x{comparison['code_offset']:04x}",
                        "target_offset": (
                            f"0x{comparison['target']:04x}"
                            if comparison["target"] is not None else None
                        ),
                    }
                    for comparison in local_comparisons
                ],
                "sequence_art": sequence_art,
                "evidence_literals": local_evidence,
                "display_literals": display_literals(
                    local_evidence,
                    visited_input_values
                    | {comparison["text"] for comparison in local_comparisons},
                ),
                "confidence": "exact_dispatch" if target is not None else "unresolved_dispatch",
            })
        alias_targets: dict[str, set[str | None]] = defaultdict(set)
        first_alias_offset: dict[str, int] = {}
        for action in actions:
            for alias, offset in zip(action["aliases"], action["comparison_offsets"]):
                alias_targets[alias].add(action["target_offset"])
                numeric_offset = int(offset, 16)
                first_alias_offset[alias] = min(
                    numeric_offset, first_alias_offset.get(alias, numeric_offset)
                )
        duplicate_aliases = sorted(
            alias for alias, targets in alias_targets.items() if len(targets) > 1
        )
        for action in actions:
            action["shadowed_aliases"] = [
                alias
                for alias, offset in zip(action["aliases"], action["comparison_offsets"])
                if alias in duplicate_aliases and int(offset, 16) > first_alias_offset[alias]
            ]
        scene_output.append({
            "id": scene.id,
            "label": scene.label,
            "label_confidence": "inferred_from_original_text_and_art",
            "entry_offset": f"0x{scene.entry:04x}",
            "dispatch_range": [f"0x{scene.dispatch_start:04x}", f"0x{scene.dispatch_end:04x}"],
            "art": scene.art,
            "art_provenance": (
                "reconstructed_from_executable_text_not_present_in_original_game"
                if game == "svinja2" else "recovered_from_original_game"
            ) if scene.art else None,
            "entry_literals": unique_in_code_order(
                literal_index,
                {
                    address for address in listing.addresses
                    if scene.entry <= address < scene.dispatch_start
                },
            )[:80],
            "control_comparisons": control_comparisons,
            "duplicate_aliases": duplicate_aliases,
            "duplicate_alias_semantics": (
                "first_comparison_wins; later comparison is unreachable"
                if duplicate_aliases else None
            ),
            "actions": actions,
        })

    non_scene = []
    for comparison in comparisons:
        if comparison["code_offset"] in accounted:
            continue
        target = comparison["target"]
        non_scene.append({
            "text": comparison["text"],
            "comparison_offset": f"0x{comparison['code_offset']:04x}",
            "target_offset": f"0x{target:04x}" if target is not None else None,
            "kind": "dialog_password_format_or_runtime_comparison",
        })

    result = {
        "format_version": 1,
        "game_id": game,
        "title": title,
        "interaction_model": "command_parser",
        "input_normalization_for_rewrite": ["trim", "uppercase", "collapse_internal_whitespace"],
        "source": {
            "original_executable": str(ORIGINAL_EXECUTABLES[game]),
            "original_executable_sha256": file_sha256(root / ORIGINAL_EXECUTABLES[game]),
            "analyzed_image_sha256": export["sha256"],
            "comparator": comparator,
            "comparison_count": len(comparisons),
        },
        "scenes": scene_output,
        "non_scene_comparisons": non_scene,
        "accounting": {
            "scene_command_comparisons": len(accounted),
            "non_scene_comparisons": len(non_scene),
            "total": len(accounted) + len(non_scene),
        },
    }
    if game == "svinja3":
        result["progression"] = {
            "model": "knowledge_gated",
            "persistent_state_variables": [],
            "knowledge_chain": [
                {
                    "value": "19799",
                    "learned_at": "container:ISPITAJ PATIKU",
                    "used_at": "park:POGLEDAJ ISPOD KLUPE",
                },
                {
                    "value": "DACETEMIKIWONAMAMAKA",
                    "learned_at": "park:POGLEDAJ ISPOD KLUPE:19799",
                    "used_at": "cafe_exterior:UDJI U CAFE:choice_2",
                },
            ],
            "ending_trigger": "toilet:ISPITAJ SOLJU",
            "ending_art": [
                "KR1.DAT", "KR2.DAT", "KR3.DAT", "KR4.DAT", "KR5.DAT",
                *SVINJA3_CREDIT_ASSETS,
            ],
            "game_over_art": "GOVER.DAT",
            "note": "The executable checks knowledge directly and does not gate passwords with inventory flags.",
        }
    elif game == "svinja2":
        result["visual_reconstruction"] = {
            "status": "new_art_not_present_in_original_game",
            "format": "80x25 CP437 VGA text buffer",
            "basis": "recovered Serbian scene descriptions and command-visible objects",
            "concept_source": "analysis/concepts/svinja2-scene-concepts.png",
        }
    return result


def choice_label(texts: list[str], number: int) -> str:
    for text in texts:
        match = OPTION_TEXT.search(text)
        if match and int(match.group(1)) == number:
            return match.group(2).strip()
    return f"Choice {number}"


def build_choice_game(root: Path) -> dict[str, Any]:
    export = json.loads((root / "analysis" / "svinja.json").read_text(encoding="utf-8"))
    listing = Listing(root / "analysis" / "svinja.asm")
    literal_index = literal_reference_index(export)
    branch_sites = export["branch_sites"]
    groups = [branch_sites[index:index + 3] for index in range(0, len(branch_sites), 3)]
    nodes = []

    for node_index, group in enumerate(groups):
        nearby: dict[int, str] = {}
        for site in group:
            for literal in site["nearby_literals"]:
                nearby[literal["reference_code_offset"]] = literal["text"]
        nearby_texts = [nearby[offset] for offset in sorted(nearby)]
        targets = []
        for site in group:
            following = listing.next_address[site["jump_offset"]]
            targets.append(listing.target(listing.by_address[following][1]))
        if any(target is None for target in targets):
            raise RuntimeError(f"could not recover all choice targets for node {node_index + 1}")
        next_cutoff = (
            min(
                literal["reference_code_offset"]
                for literal in groups[node_index + 1][0]["nearby_literals"]
            )
            if node_index + 1 < len(groups)
            else 0x10000
        )

        options = []
        for option_index, target in enumerate(targets, 1):
            assert target is not None
            higher_targets = [candidate for candidate in targets if candidate is not None and candidate > target]
            end = min(higher_targets + [next_cutoff])
            block_addresses = {address for address in listing.addresses if target <= address < end}
            narrative = unique_in_code_order(literal_index, block_addresses)
            game_over = any("G A M E   O V E R" in text for text in narrative)
            ending = any("EPILOG" in text for text in narrative)
            kind = "game_over" if game_over else ("ending" if ending else "continue")
            options.append({
                "value": option_index,
                "label": choice_label(nearby_texts, option_index),
                "target_offset": f"0x{target:04x}",
                "outcome": kind,
                "narrative": narrative,
                "next_node": (
                    f"choice_{node_index + 2:02d}"
                    if kind == "continue" and node_index + 1 < len(groups)
                    else None
                ),
                "sequence_art": ["EPILOG.DAT"] if kind == "ending" else [],
            })

        prompt_evidence = [
            text for text in nearby_texts
            if text.strip()
            and not OPTION_TEXT.search(text)
            and "════" not in text
            and "Izbor:" not in text
            and text.strip() != ">"
        ]
        nodes.append({
            "id": f"choice_{node_index + 1:02d}",
            "art": f"CHOICE_{node_index + 1:02d}.DAT",
            "art_provenance": "reconstructed_from_executable_text_not_present_in_original_game",
            "comparison_offsets": [f"0x{site['code_offset']:04x}" for site in group],
            "prompt_evidence": prompt_evidence,
            "options": options,
        })

    return {
        "format_version": 1,
        "game_id": "svinja",
        "title": "Svinjoland",
        "interaction_model": "numbered_choice",
        "source": {
            "original_executable": str(ORIGINAL_EXECUTABLES["svinja"]),
            "original_executable_sha256": file_sha256(root / ORIGINAL_EXECUTABLES["svinja"]),
            "analyzed_image_sha256": export["sha256"],
            "choice_comparison_count": len(branch_sites),
        },
        "start_node": "choice_01",
        "nodes": nodes,
        "visual_reconstruction": {
            "status": "new_art_not_present_in_original_game",
            "format": "80x25 CP437 VGA text buffer",
            "basis": "recovered Serbian choice prompts and continuation narratives",
            "concept_source": "analysis/concepts/svinja1-scene-concepts.png",
        },
        "accounting": {
            "nodes": len(nodes),
            "options": sum(len(node["options"]) for node in nodes),
            "game_over_options": sum(
                option["outcome"] == "game_over"
                for node in nodes for option in node["options"]
            ),
            "continuing_options": sum(
                option["outcome"] == "continue"
                for node in nodes for option in node["options"]
            ),
            "ending_options": sum(
                option["outcome"] == "ending"
                for node in nodes for option in node["options"]
            ),
        },
    }


def slug(text: str) -> str:
    value = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def validate(games: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    for game in games:
        if game["interaction_model"] == "numbered_choice":
            ids = {node["id"] for node in game["nodes"]}
            for node in game["nodes"]:
                if len(node["options"]) != 3:
                    problems.append(f"{game['game_id']}:{node['id']} does not have three options")
                for option in node["options"]:
                    if option["next_node"] and option["next_node"] not in ids:
                        problems.append(f"{game['game_id']}:{node['id']} has missing next node")
        else:
            if game["accounting"]["total"] != game["source"]["comparison_count"]:
                problems.append(f"{game['game_id']} comparison accounting mismatch")
            scene_ids = {scene["id"] for scene in game["scenes"]}
            if len(scene_ids) != len(game["scenes"]):
                problems.append(f"{game['game_id']} has duplicate scene IDs")
            for scene in game["scenes"]:
                for action in scene["actions"]:
                    if not action["aliases"]:
                        problems.append(f"{game['game_id']}:{scene['id']} has an action without aliases")
                    if len(action["aliases"]) != len(action["comparison_offsets"]):
                        problems.append(
                            f"{game['game_id']}:{scene['id']} alias/offset count mismatch"
                        )
                    if not set(action["shadowed_aliases"]).issubset(action["aliases"]):
                        problems.append(
                            f"{game['game_id']}:{scene['id']} has invalid shadowed aliases"
                        )
                    if action["confidence"] != "exact_dispatch":
                        problems.append(
                            f"{game['game_id']}:{scene['id']} has unresolved dispatch"
                        )
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("rewrite/games"))
    args = parser.parse_args()
    root = args.root.resolve()
    output = (root / args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)

    games = [
        build_choice_game(root),
        build_parser_game(
            root, "svinja2", "Svinjoland 2 — Nightmare Continues",
            "0x650, 0x27e6", SVINJA2_SCENES,
        ),
        build_parser_game(
            root, "svinja3", "Svinjoland 3 — Svinja Forever",
            "0x71d, 0x2530", SVINJA3_SCENES, SVINJA3_SPECIAL_ENTRIES,
        ),
    ]
    for game in games:
        path = output / f"{game['game_id']}.json"
        path.write_text(json.dumps(game, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    problems = validate(games)
    summary = {
        "format_version": 1,
        "games": [
            {
                "id": game["game_id"],
                "interaction_model": game["interaction_model"],
                "file": f"{game['game_id']}.json",
                "content_sha256": hashlib.sha256(
                    (output / f"{game['game_id']}.json").read_bytes()
                ).hexdigest(),
            }
            for game in games
        ],
        "validation": {"passed": not problems, "problems": problems},
    }
    (output / "manifest.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    if problems:
        raise SystemExit("\n".join(problems))
    print(f"wrote {len(games)} validated behavior datasets to {output}")


if __name__ == "__main__":
    main()
