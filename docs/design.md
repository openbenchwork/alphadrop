# Design

`alphadrop` targets silent alpha loss from Pillow's default `convert("RGB")` on image modes
with transparency (`RGBA`, `LA`, `PA`). It separates three concerns: audit/inspection,
lossless raw decode, and declared-policy background compositing.

## Modules

- `src/alphadrop/core.py` — image acquisition/validation, raw alpha stats, lossless decode,
  composite formula, `inspect_alpha`, `lossless_decode_alpha`, `composite_to_rgb`.
- `src/alphadrop/errors.py` — `AlphaDropError`, `UnsupportedImageError`,
  `AmbiguousImageError`.
- `src/alphadrop/cli.py` — `alphadrop inspect|decode|composite`.
- `experiments/run_evidence.py` — deterministic real Pillow/NumPy evidence suite; writes
  `reports/evidence.json`.
- `experiments/check_gate.py` — recomputes criteria/kills from evidence rows and writes or
  checks `reports/gate.json`.

## Supported modes and validation

Supported static single-frame modes: `RGBA` (4 channels), `LA` (2), `PA` (2 raw channels:
palette index + alpha, plus palette), `RGB` (3), `L` (1).

Before any operation a source is opened (PIL Image, bytes, or path) and validated:

- `n_frames` must be 1 and `is_animated` false; otherwise `UnsupportedImageError`.
- Mode must be in the supported set; palette `P`, `CMYK`, `1`, `I;16`, `F`, etc. raise
  `UnsupportedImageError` (no implicit palette conversion).
- Width/height must be positive.
- `PA` must have a non-empty palette whose length is a multiple of 3 and all raw palette
  indices in range; missing/malformed palette raises `AmbiguousImageError`.
- Raw array shape and dtype (`uint8`) must match the mode; corrupt/truncated bytes fail
  during load as `AmbiguousImageError`.

## Alpha statistics and detection

For images with alpha, raw alpha band values `a` in 0..255 give:

- `nonopaque_pixels`: count(`a < 255`)
- `fully_transparent_pixels`: count(`a == 0`)
- `semitransparent_pixels`: count(`0 < a < 255`)
- `opaque_pixels`: count(`a == 255`)
- `alpha_loss`: `has_alpha and nonopaque_pixels > 0`, meaning default RGB conversion drops
  nonopaque alpha.

`default_rgb_changed_pixels` counts pixels where `image.convert("RGB")` differs from the
declared background composite (default background `(0,0,0)`, configurable in
`inspect_alpha`). For RGB/L and fully opaque controls, this count is 0 and `alpha_loss` is
false.

## Lossless decode

`lossless_decode_alpha` returns `DecodedAlpha(mode, channels, shape, values, palette)` with a
copied `uint8` NumPy array matching the raw mode representation (`RGBA` HxWx4, `LA`/`PA`
HxWx2, `RGB` HxWx3, `L` HxW) and the full PA palette when applicable. No pixel is converted,
normalized, or re-encoded.

## Composite formula

For alpha-bearing modes, let `src_c` be the palette/luminance/RGB source channel and `a` the
raw alpha in 0..255, with an explicit opaque background `bg = (R,G,B)`:

```text
out_c = (src_c * a + bg_c * (255 - a) + 127) // 255
```

All arithmetic is integer with round-half-up bias `127` and floor division; output is clamped
to 0..255 and returned as RGB. `LA` uses luminance for all three source channels; `PA` uses
palette RGB lookup by raw index plus raw alpha. For no-alpha modes, `RGB` is returned
unchanged and `L` is replicated into RGB; background is ignored. The same declared formula
is implemented independently by the evidence oracle, which verifies exact equality on every
supported load case.

## Deterministic evidence and gate

`experiments/run_evidence.py` deterministically builds 4x4 `uint8` patterns with alpha
values `[0, 96, 192, 255]` (defect modes) or all `255` (opaque controls), non-black hidden
RGB/luminance, and deterministic palettes for PA. It saves/loads real PNG/TIFF/WebP fixtures
with Pillow (WebP uses `lossless=True`), then records:

- 192 load cases: 96 alpha-loss defects (PNG/TIFF/WebP across RGBA, LA, PA) and 96
  opaque/RGB/L controls; independent oracle vs package inspector stats and alpha-loss flags.
- 192 lossless decode rows comparing `DecodedAlpha` fields/values/palette to raw arrays.
- 192 composite rows with cycling backgrounds `(0,0,0)`, `(255,255,255)`, `(12,34,56)`,
  `(200,100,50)`, comparing RGB output to independent formula oracle.
- 43 abstention inputs: animated WebP/PNG, multipage TIFF, unsupported static modes (P,
  CMYK, 1, I;16, F), corrupt/truncated bytes, PA without palette, unsupported source types;
  every operation (`inspect`, `decode`, `composite`) is invoked and must raise an
  allowed error.

Reports contain no timings, timestamps, absolute paths, or random state; repeated runs give
identical bytes. `experiments/check_gate.py` validates row shapes/types, recomputes all
criterion/kill values from rows, hashes evidence + GATE.md, verifies reports are path-free,
and `--check` fails closed on missing/corrupt/stale/tampered reports.
