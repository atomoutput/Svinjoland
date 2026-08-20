# Visual reconstruction concept sheets

These two sheets are newly generated visual briefs, not original game assets.
They were produced with the built-in image generation tool and then converted
by `analysis/tools/build_reconstructed_screens.py` into deterministic 80x25
CP437/VGA text buffers. The browser consumes the generated text-mode screens,
not these full-color concept PNGs directly.

## Shared prompt direction

- Use case: `stylized-concept`
- Asset type: internal concept sheet for reconstructing missing DOS scene art
- Style reference: the recovered Svinjoland 3 contact sheet
- Style: crude late-1990s DOS CP437/ANSI art, rigid character-cell geometry,
  IBM VGA 16-color palette, black narrative strip, Serbian shareware energy
- Constraints: no photorealism, smooth painting, gradients, antialiasing,
  modern UI, 3D rendering, logos, or watermark

## `svinja1-scene-concepts.png`

Prompted as a 3x4 sequential sheet: rat beside the WC bowl; lift confrontation
with the neighbor; truck splash; 23:15 door visit; grandmother crossing;
grocery-store collision; noon bedroom; dial-up night; inheritance postman;
bus/road/park route choice; bank guard; rich tropical epilogue. Recurring
characters and locations were requested to remain visually coherent.

## `svinja2-scene-concepts.png`

Prompted as a 4x4 location sheet: messy bedroom; stair chase; window escape;
building exterior; dirty dead end; toppled container; town junction; dark
street; butcher interior; junction after butcher; grocery interior; junction
after shop; spider-web alley; junction after web; final confrontation; alternate
bedroom return. Large readable props and consistent geography were prioritized.
