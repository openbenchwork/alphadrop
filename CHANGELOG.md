# Changelog

## [0.1.0] - 2026-12-28

First public release (GitHub tag/release `v0.1.0`; not published to PyPI).

### Added

- `inspect_alpha` with raw alpha-band statistics (`nonopaque_pixels`,
  `semitransparent_pixels`, `fully_transparent_pixels`, `opaque_pixels`), default RGB
  changed-pixel count vs explicit composite, and `alpha_loss` detection.
- `lossless_decode_alpha` preserving original mode/channels/raw values/shapes (and PA
  palette) exactly.
- `composite_to_rgb` with declared integer formula
  `out_c = (src_c * alpha + bg_c * (255 - alpha) + 127) // 255` over explicit backgrounds.
- Validation/abstention (`UnsupportedImageError`/`AmbiguousImageError`) for unsupported
  modes (P, CMYK, 1, I;16, F), animated/multipage WebP/PNG/TIFF, corrupt bytes/files, PA
  without valid palette, and unsupported source objects.
- CLI `alphadrop inspect|decode|composite` with deterministic JSON output and optional
  composite PNG output.
- Pre-registered release gate (`GATE.md`, `experiments/check_gate.py`, `reports/gate.json`)
  recomputing observed values from deterministic real-run evidence rows
  (`reports/evidence.json`) with evidence hashes, path-free checks, and kill criteria.
- CI workflow running ruff, pytest, gate freshness check, and package build on main/tags.

### Verification

- 192 real Pillow load-conversion cases, 0 errors, 192 independent-oracle agreements.
- 96 alpha-loss cases, 1,152 nonopaque pixels, 96 semitransparent cases.
- Detector recall 1.0; 96 opaque/RGB/L controls with 0 false positives (0.0).
- 192 lossless decode exact (0 value/channel changes), 192 composite exact (0 changes),
  43 unsupported/animated/multipage/ambiguous inputs abstained (0 incorrectly accepted).
- Local checks: ruff pass, pytest 40 passed, gate fresh/passed, `uv build` succeeds.
