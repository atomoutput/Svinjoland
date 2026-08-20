# Svinjoland rewrite data

This directory is the engine-neutral preservation layer recovered from the three original DOS executables. It is intended to be consumed by a new engine without copying executable code.

## What is ready

| Game | Recovered model | Coverage |
| --- | --- | --- |
| Svinjoland | 11 numbered-choice nodes, 33 options | 22 death outcomes, 10 continuations, 1 ending |
| Svinjoland 2 | 16 parser scenes, 118 semantic actions, 257 command aliases | All 331 string comparisons accounted for |
| Svinjoland 3 | 11 parser scenes, 86 semantic actions, 187 command aliases | All 309 string comparisons accounted for |

The parser datasets group spelling/synonym aliases by their exact original machine-code destination. They also preserve comparison offsets, handler offsets, locally referenced narrative text, restart/quit behavior, scene art filenames, death/replay prompts, numeric dialogue branches, and password comparisons.

Svinjoland 3's complete executable-backed winning path is represented, including its two-code knowledge chain, toilet-bowl ending handler, five `KR` finale screens, and recovered credits animation frames. The game does not maintain inventory flags for these puzzles; knowing and entering the codes is the original prerequisite.

The `behavior` field means:

- `stay`: handler returns to the same scene.
- `transition`: handler reaches one other named scene.
- `restart` or `quit`: global parser command.
- `game_over_interaction`: death sequence followed by the original D/N replay prompt.
- `nested_interaction`: a numeric choice, password, or other subprompt.
- `ending`: successful ending/credits path.

`reachable_scenes` is control-flow evidence, not a replacement for the exact handler. `evidence_literals` is deliberately local to the handler block so unrelated intro or runtime strings do not leak into an action.

## Files

- `games/svinja.json`, `games/svinja2.json`, and `games/svinja3.json`: recovered content and behavior.
- `games/manifest.json`: generated file hashes and validation result.
- `schema/game.schema.json`: shared JSON Schema contract.
- `../analysis/tools/build_rewrite_data.py`: reproducible extractor and validator.
- `../analysis/REVERSE_ENGINEERING.md`: executable, asset, toolchain, and provenance report.

Regenerate the datasets from the annotated disassemblies with:

```sh
python3 analysis/tools/build_rewrite_data.py --root . -o rewrite/games
```

The generator checks graph references, three-option choice nodes, unique scene IDs, nonempty command groups, and complete comparison accounting. A successful run rewrites the manifest with SHA-256 hashes.

## Playable browser build

`web/` contains a dependency-free reference engine and responsive interface. It runs all three games directly from the generated JSON, presents the recovered Svinjoland 2 scene narratives and Svinjoland 3 artwork, accepts parser commands without the original CAPS LOCK requirement, and implements the recovered numeric, password, death/replay, restart, quit, and ending flows.

Its presentation follows the games' original cultural and technical setting: the surrounding interface is entirely in Serbian, using a late-1990s Windows desktop/launcher and a DOS-style game console. Original dialogue, spellings, slang, and recovered VGA artwork remain unedited.

Svinjoland 1 and 2 did not contain location artwork equivalent to Svinjoland 3's
BSAVE screens. The browser build therefore includes newly reconstructed 80x25
CP437/VGA illustrations based on the executable-derived Serbian scene text and
visible objects. These screens are labeled `NOVA REKONSTRUISANA GRAFIKA` during
play and carry explicit `art_provenance` metadata; Svinjoland 3's recovered
screens remain labeled `ORIGINALNA GRAFIKA`.

Regenerate the reconstructed illustrations with:

```sh
python3 analysis/tools/build_reconstructed_screens.py --root .
```

From the repository root:

```sh
python3 -m http.server 8080
```

Then open `http://localhost:8080/rewrite/web/`. Run its automated tests with:

```sh
node --test rewrite/web/engine.test.mjs
```

## Preserved parser edge case

Svinjoland 2 compares `IDI U MESARU` and `UDJI U MESARU` twice in `junction_after_shop`, routing the first copies to the butcher and the later copies to the shop. Nothing mutates the input between those comparisons, so the first match always wins and the later pair is unreachable. The data records this with `duplicate_aliases`, `duplicate_alias_semantics`, and per-action `shadowed_aliases`. A faithful rewrite should route these phrases to the butcher; a compatibility/debug mode may expose the dead handler for study.

The scene labels are human-readable inferences. Offsets, strings, aliases, comparison totals, and dispatch destinations are the mechanically recovered facts. Text remains in its original Serbian/ASCII form so localization and editorial updates can be layered on top without damaging the preservation source.
