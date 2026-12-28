# alphadrop v0.1.0

**Status:** released 2026-12-28 as GitHub tag/release `v0.1.0`; not published to PyPI.

**Pre-registered release gate:** **passed** (`gate_passed: true`) — see [`GATE.md`](GATE.md)
and [`reports/gate.json`](reports/gate.json).

## What is included

- Python 3.12 package (pinned `Pillow==13.0.0` + `numpy==2.5.5`; no network at runtime) +
  CLI `alphadrop inspect|decode|composite` + Python API.
- `inspect_alpha` raw alpha-band inspection across RGBA/LA/PA/RGB/L, changed-pixel count vs
  explicit background composite, and alpha-loss detection.
- `lossless_decode_alpha` preserving exact mode/channels/raw values/shapes and PA palette.
- `composite_to_rgb` with declared integer formula
  `out_c = (src_c * alpha + bg_c * (255 - alpha) + 127) // 255` verified against an
  independent oracle.
- Fail-closed abstention on unsupported modes, animated/multipage images, corrupt/ambiguous
  inputs, and malformed PA palettes.
- Deterministic live Pillow evidence suite and automated gate (`experiments/check_gate.py`,
  `reports/evidence.json`, `reports/gate.json`) with freshness/tamper/missing tests.

## Gate result

| Criterion | Threshold | Observed |
|---|---|---|
| Real Pillow alpha/mode load-conversion cases + oracle | executed ≥ 160, errors = 0, agreements ≥ 160 | **192** executed, **0** errors, **192** agreements |
| Alpha-loss findings | cases ≥ 60, nonopaque pixels ≥ 500, semitransparent cases ≥ 20 | **96** cases, **1,152** nonopaque pixels, **96** semitransparent cases |
| Detector recall + opaque/RGB controls | recall = 1.0, controls ≥ 60, FP rate ≤ 0.02 | recall **1.0**, **96** controls, **0** false positives (rate **0.0**) |
| Lossless decode / composite / abstention | repair exact ≥ 60, value_channel_changed = 0; composite exact ≥ 60; abstain ≥ 25, incorrectly_accepted = 0 | **192** decode exact, **0** changes; **192** composite exact, **0** changes; **43** abstained, **0** incorrectly accepted |

All kill criteria untriggered: alpha loss reproduced, 0 preserving/composite pixel/channel/
shape changes, 0 unsupported/animated/multipage inputs accepted, required evidence present,
0 absolute-path hits.

## Verification

- `uv run ruff check .` — pass
- `uv run pytest -q` — **40 passed**
- `uv run python experiments/check_gate.py --check` — gate fresh and passed
- `uv build` — wheel and sdist built successfully
- Deterministic evidence/gate reports verified by repeated generation checksums and live-run
  test comparison.

GitHub Actions runs ruff, pytest (including live-evidence and gate tamper/freshness tests),
gate freshness check, and build; tags `v*` trigger CI.

## Prior art and limitations

- **No novelty claim.** Pillow documents that RGB conversion drops alpha and offers explicit
  compositing; image libraries generally support alpha-aware compositing. The proposal's
  bounded search found no standalone audit/guard with this real-Pillow alpha-band oracle,
  lossless raw decode, and declared-formula composite/abstention combination; see
  [`docs/prior-art.md`](docs/prior-art.md).
- Evidence is finite and deterministic (192 load cases, 192 decode checks, 192 composite
  checks, 43 abstention inputs); it is not proof of all image pipelines or dataset loaders.
- Supported inputs are static single-frame RGBA/LA/PA/RGB/L images; palette `P`, CMYK,
  high-bit-depth/F, animated/multipage, corrupt bytes, and malformed/ambiguous PA palettes
  abstain/raise rather than being guessed.
- The explicit composite is opaque-background blending with the declared integer
  round-half-up formula; consumers needing premultiplied/linear-light or other policies
  should implement them explicitly.
- Not published to PyPI; no upstream issue/PR filed.
