# Svinjoland reverse-engineering handoff

## Result

The three supplied files are 16-bit DOS MZ programs compiled to native x86 with
Microsoft QuickBASIC and compressed with Microsoft EXEPACK. They are not Windows
PE executables. The EXEPACK layer has been removed without modifying the
originals, the game-owned QuickBASIC modules have been separated from the
runtime, and their reachable code, literals, literal references, and direct
compare/jump sites have been exported.

| Game | Packed bytes | Unpacked bytes | Unpacked relocations | Game code range | Literals | Literal references | Direct compare/jump sites |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Svinjoland | 70,682 | 75,536 | 1,116 | `0x0030..0x52e2` | 341 | 637 | 33 |
| Svinjoland 2 | 109,734 | 143,792 | 2,170 | `0x0030..0xbc12` | 511 | 1,305 | 24 |
| Svinjoland 3 | 110,008 | 140,288 | 3,315 | `0x0030..0x9322` | 374 | 714 | 16 |

“Direct compare/jump sites” does not include the many command decisions made by
calling the QuickBASIC string-comparison routine and then branching on its
result. Those calls and their command literals are annotated in the assembly
exports.

## Chain of custody

The supplied files remain untouched.

| File | SHA-256 |
| --- | --- |
| `Svinja/SVINJA.EXE` | `2bb0bf31b33da8b8f321de218c35e5e1d9b7872dbe3a74d0c29c798d463b4dc3` |
| `Svinja2/SVINJA2.EXE` | `abf9f12fbd471fa0ae5ba688109b843170b3964090cf09173c85846ea0f0b63c` |
| `Svinja3/Svinja3.exe` | `4cbd4842becae5f9577e27ae3a14581e8bc113c66c93fc561abe370667bd14bf` |

The unpacked analysis copies are:

| File | SHA-256 |
| --- | --- |
| `analysis/unpacked/SVINJA.EXE` | `e4c56a3406065c824c4215dee1029d1c96f92669cefca96fa9548d364f96228f` |
| `analysis/unpacked/SVINJA2.EXE` | `fa8003adf14d143ef1a8c92149294a9a12f6228c1da60a939b6a22275b478211` |
| `analysis/unpacked/SVINJA3.EXE` | `ee4b73edce502e6ff1ed45bafd18561ea373f25a1d0186bd0021e705a4aad1f2` |
| `analysis/unpacked/CREDITS.EXE` | `5e245d34d45581ca6b92a85a553e9ef11b5cab6939cfd85b79d989d91cf567c6` |

The files were unpacked with `w4kfu/unEXEPACK` at commit
`db26f9e2d23af37e6508436b62cb98cbbb86a275`. Its decoded `RB` header values
restore the programs' original entry points, stacks, image sizes, and relocation
tables.

The complete release was subsequently recovered from the Internet Archive item
[Svinjolend triologija](https://archive.org/details/svinja-3) into
`archive_original/Svinjoland/`. All 40 files in the archived `Svinjoland` tree
match the MD5 values in `analysis/archive_metadata.json`; the three archived
executables also match the originally supplied executables byte for byte.

Format/tool references: [w4kfu/unEXEPACK source and format notes](https://github.com/w4kfu/unEXEPACK),
[David Fifield's EXEPACK implementation and stub documentation](https://www.bamsoftware.com/software/exepack/),
and the archived [Microsoft EXEPACK documentation](https://msarchive.pcjs.org/mspl13/msdos/encyclopedia/section4/).

## Recovered behavior

### Svinjoland

The first game identifies itself as “THE ULTIMATE SERBIAN QBASIC TEXT-BASED
ADVENTURE by TABA.” It is a mostly linear, numbered-choice adventure. The intro
explicitly says that choices are numbers 1 through 3 and that only one path is
correct. The code reads a numeric answer and compares it with `1`, `2`, and `3`,
with bad values looping or reaching death text. It asks for the player's name,
uses it in later output, contains chapters and an epilogue, and renders its logo
and borders entirely as embedded CP437 text.

The two dominant literal consumers are:

- `0x02db:0x4342`: print a literal followed by normal line handling (580 uses,
  including the shared empty-string descriptor used for blank lines).
- `0x02db:0x433d`: print/compose a literal without the same line handling (15 uses).

The complete narrative is recoverable from `svinja.json`; `svinja.asm` preserves
the exact ordering, decisions, delays, screen/color calls, and text uses.

### Svinjoland 2 — Nightmare Continues

The second game is a command-parser adventure dated 21 May 1999. It starts in
the player's room, accepts commands and synonyms such as `UZMI ORMAN`,
`ISPITAJ RADIO`, `ZAPAD`, `IDI NA ZAPAD`, `PRICAJ SA PRODAVCEM`, `RESTART`,
`KRAJ`, and `IZLAZ`, and later moves through an alley and butcher shop toward a
confrontation with the neighbour. The game requires uppercase input by telling
the player to enable Caps Lock; the rewrite should normalize case instead.

Important runtime anchors are:

- `0x0650:0x236c`: text/ASCII-art output (917 annotated uses, including blank
  lines through the shared empty-string descriptor).
- `0x0650:0x27e6`: exact string comparison used by the command parser (331 uses).
- `0x0650:0x0a81`: DOS shell command; used to rename `sl2.sys` to `DA.GIF` and
  restore the name later.

`ime.dat` is opened in two modes around game-code offsets `0x18c7` and `0x197c`;
the surrounding logic indicates it is used to persist and reload the player
name/state.

### Svinjoland 3

The third game keeps the command-parser design and expands it into room-based
navigation. The recovered commands include movement (`SEVER`, `ISTOK`, `ZAPAD`,
`JUG` and `IDI NA ...`), global actions (`UZMI`, `ISPITAJ`, `PRICAJ`, `RESTART`,
`IZLAZ`, `KRAJ`, `POGLEDAJ OKO SEBE`), and many room-specific synonyms. The
recovered areas include the bedroom, lift/building, outside/park/bridge, cafe,
toilet, container area, and an in-game “Svinjoland Operating System” sequence.

Important runtime anchors are:

- `0x071d:0x20b6`: narrative/UI output (267 annotated uses).
- `0x071d:0x2530`: exact command comparison (309 uses, including comparisons
  against the shared empty-string descriptor).
- `0x071d:0x0be2`: strongly inferred QuickBASIC binary graphics load; every
  annotated argument is a room-art `.DAT` name (93 uses).
- `0x071d:0x0cb5`: DOS shell command. It changes to the `SVINJA3` directory and
  temporarily renames `Credits.dat` to `Credits.exe` for execution.

The complete winning path is now resolved. The puzzle chain is knowledge-only:
`ISPITAJ PATIKU` reveals `19799`; entering that below the park bench reveals
`DACETEMIKIWONAMAMAKA`; that password admits the player to the cafe; examining
the toilet bowl finds the missing magazines. The final handler at `0x59c2`
shows the victory text, loads `KR1.DAT` through `KR5.DAT`, runs the separate
credits executable, and terminates at runtime exit call `0x071d:0x2045`.
There are no gameplay inventory/prerequisite variables: the direct writes at
`0x5b01` and `0x5b0c` occur only after victory while setting up the finale.

## Recovered external files and formats

The original external files are no longer missing. They reveal that the third
game's “graphics” are colored DOS text screens, not opaque bitmap resources:

- Svinjoland 2's `SL2.SYS` is an intact 320x200 GIF89a intro image. The code's
  rename to `DA.GIF` is only an extension disguise. `IME.DAT` contains the
  initial name `ACA` followed by CR/LF, confirming it as the player-name file.
- Svinjoland 3's `pigzl.dat` is another intact 320x200 GIF89a image.
- Each of the 25 uppercase Svinjoland 3 `.DAT` scene files is 4,015 bytes: a
  QuickBASIC `BSAVE` header for `B800:0000`, exactly 4,000 bytes of 80x25 color
  text video memory, then a repeated header and DOS EOF byte. Every two-byte
  cell contains the original CP437 character and VGA color/blink attribute.
- `Credits.dat` is the recovered separate DOS MZ credits program. It is only
  1,138 bytes and is compressed with aPack; Svinjoland 3 temporarily renames it
  to `Credits.exe` before running it. Its embedded depacker has been emulated at
  two load addresses to reconstruct a normal 2,974-byte MZ with one relocation,
  entry `0000:07AE`, and stack `00B8:0200`.
- The remaining recovered material includes all three Windows icons, DOS PIF
  launch descriptors, both text readmes, and Svinjoland 3 installer-project data
  in `irunin.dat`. That installer data states that the original game expected
  `C:\SVINJA3`, which explains its hard-coded directory change.

`analysis/tools/decode_bsave_text.py` converts every saved text screen to three
forms: an exact 80x25 Unicode/CP437 text grid, ANSI color text, and a 720x400 PNG
preview. The grid and attribute interpretation are lossless. PNG previews use
The previews now use the monochrome IBM VGA 8×16 CP437 bitmap strike, rendered
as exact 9×16 VGA text cells. Codes C0-DF receive the hardware-compatible
ninth-column duplication used to join box-drawing characters; no antialiasing
or outline-font substitution is involved.

### Reconstructed artwork for games 1 and 2

The first two executables contain narrative text and a recovered Svinjoland 2
intro GIF, but no location-screen files comparable to Svinjoland 3's 4,000-byte
BSAVE buffers. New scene illustrations live under
`analysis/assets/svinja/screens/` and `analysis/assets/svinja2/screens/`. They
are AI-concept-guided compositions rebuilt as deterministic 80x25 CP437 text
buffers by `analysis/tools/build_reconstructed_screens.py`. They are not
original assets and are labeled as reconstructed throughout the rewrite data
and browser interface. The concept sheets used as visual briefs are preserved
under `analysis/concepts/`.

### Separate credits animation

The unpacked credits are a small handwritten VGA mode 13h animation, not another
QuickBASIC module. It obtains the BIOS 8x8 font with `INT 10h, AX=1130h`, installs
a 256-color palette, renders into a 64,000-byte off-screen buffer, adds a
pseudorandom star field, applies a three-pass four-neighbour blur, draws seven
credit phases, copies the buffer to `A000:0000`, fades the 768 DAC values over 64
frames, restores text mode 3, and exits through `INT 21h, AH=4Ch`.

The exact recovered credit text is: “CREDITS”, “Created by: TABA and BioHazard”,
“Programmed by: TABA”, “Scenario by: TABA and BioHazard”, “Graphics by: TZN”,
and “I svim ostalima koji su pomogli stvaranje ove bolesne igre... FALA :)”.
Representative emulated frames and fade stages are in
`analysis/assets/svinja3/credits/`.

## Analysis artifacts

- `svinja.json`, `svinja2.json`, `svinja3.json`: machine-readable MZ/module
  metadata, every recovered CP437 literal decoded to Unicode, exact descriptor
  and file offsets, all literal load sites, nearby runtime calls, and direct
  branch candidates.
- `svinja.asm`, `svinja2.asm`, `svinja3.asm`: recursively decoded game-module
  assembly. Runtime-library bodies are excluded. Literal text is attached as a
  comment at every use site.
- `unpacked/`: relocation-restored executables suitable for Ghidra's “Old-style
  DOS Executable (MZ)” loader (`x86:LE:16:Real Mode`).
- `tools/extract_quickbasic.py`: reproducible extractor/listing generator.
- `archive_metadata.json`: Internet Archive provenance and published hashes.
- `assets/svinja3/screens/`: decoded `.txt`, `.ansi`, and `.png` versions of all
  25 scene screens, plus `manifest.json` and a visual `contact-sheet.png`.
- `unpacked/CREDITS.EXE`: relocation-restored conventional MZ for the separate
  aPack-compressed credits program.
- `assets/svinja3/credits/`: 12 emulated VGA frames covering every credits phase
  and palette fade, with a manifest and contact sheet.
- `assets/svinja2/intro.gif` and `assets/svinja3/pigzl.gif`: byte-identical copies
  of the disguised GIFs under useful extensions.
- `assets/svinja*/icon.ico` and `icon.png`: preserved icons and PNG previews.
- `tools/unpack_apack_credits.py` and `tools/capture_credits.py`: safe CPU-emulated
  credits unpacking and framebuffer capture; DOS code is never run as host code.

Example regeneration command:

```sh
python3 analysis/tools/extract_quickbasic.py \
  analysis/unpacked/SVINJA3.EXE \
  -o analysis/svinja3.json \
  -a analysis/svinja3.asm

python3 analysis/tools/decode_bsave_text.py \
  archive_original/Svinjoland/Svinja3/*.DAT \
  -o analysis/assets/svinja3/screens

python3 analysis/tools/unpack_apack_credits.py \
  archive_original/Svinjoland/Svinja3/Credits.dat \
  analysis/unpacked/CREDITS.EXE

python3 analysis/tools/capture_credits.py \
  analysis/unpacked/CREDITS.EXE \
  -o analysis/assets/svinja3/credits
```

The extractor uses a structural invariant rather than Serbian-language guesses:
for every genuine QuickBASIC literal, `file_offset_of_text - near_pointer` is
constant inside the module's DGROUP. The recovered bases are `0xcb60`, `0x16990`,
and `0x184d0` respectively.

## Recommended rewrite boundary

Use one small, data-driven adventure engine with two interaction modes:

1. A numbered-choice node runner for the first game.
2. A room/command rule engine for games two and three.

Keep content outside engine code. A practical schema needs rooms/nodes, displayed
paragraph IDs, accepted command aliases, prerequisites, inventory/state changes,
next room/node, death/ending outcomes, optional sound cues, and optional art IDs.
Preserve the recovered original text as one locale and add edited Serbian and
other translations separately. Normalize whitespace and input case only in the
engine; retain the raw strings in the preservation dataset.

The first implementation milestone should reproduce every original transition
using the recovered text and art. Modern graphics, audio, accessibility, save
games, and rewritten prose can then be layered on without changing the verified
game graph. Preserve source asset filenames as IDs, but make path handling
case-insensitive because DOS treated `IZLAZ.DAT` and `izlaz.dat` equivalently.

## Confidence and remaining work

- High confidence: file format, EXEPACK decoding, QuickBASIC identification,
  literal bytes, literal/code references, command vocabulary, external-file
  references, all recovered distribution hashes, and the 25 screen formats.
- Medium/high confidence: runtime-call roles inferred from arguments and repeated
  use patterns. The output and comparison calls are especially clear.
- The explicit room/node graphs and a tested Svinjoland 3 winning playthrough
  now exist under `rewrite/`. Remaining behavior-identical work is primarily
  timing, sound, startup/name persistence, exact rendering, and live comparison
  against the DOS originals—not missing story content or unresolved navigation.
