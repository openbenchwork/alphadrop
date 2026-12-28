# alphadrop

**Detect Pillow `convert("RGB")` alpha loss on RGBA/LA/PA images and provide verified
alpha-preserving decode and explicit background compositing.**

> **Status: v0.1.0.** Pre-registered release gate **passed** — see [`GATE.md`](GATE.md) and
> [`reports/gate.json`](reports/gate.json). Apache-2.0; CPU-only; Python 3.12; pinned
> `Pillow==13.0.0` + `numpy==2.5.5`; no network at runtime.

`PIL.Image.convert("RGB")` on RGBA/LA/PA images drops the alpha channel: transparent and
semitransparent pixels become opaque colors (often hidden RGB under zero alpha). `alphadrop`
inspects raw alpha bands, measures default RGB conversion changes against an explicit
background composite, preserves original mode/channels/raw values/shapes losslessly, and
abstains on unsupported/animated/multipage/ambiguous inputs.

## Install

```bash
uv sync --extra dev
```

## CLI

```bash
# Inspect alpha statistics and changed-pixel count vs explicit composite:
uv run alphadrop inspect image.png
uv run alphadrop inspect image.png --background 255,255,255

# Losslessly decode raw mode/channels/shape/values as JSON:
uv run alphadrop decode image.png

# Explicit background composite to RGB (deterministic JSON; optional PNG output):
uv run alphadrop composite image.png --background 0,0,0 --out out.png
```

`inspect` emits deterministic JSON (`mode`, `width`, `height`, `has_alpha`, `channels`,
`alpha_min/max`, `opaque_pixels`, `nonopaque_pixels`, `semitransparent_pixels`,
`fully_transparent_pixels`, `default_rgb_changed_pixels`, `alpha_loss`). `decode` emits
`mode`, `channels`, `shape`, raw `values`, and PA `palette`. `composite` emits `mode: "RGB"`,
`channels: 3`, `shape`, `values`, `background`, and the declared `formula`. Errors/abstentions
exit `2` with deterministic error JSON on stderr.

## Python API

```python
import numpy as np
from PIL import Image
from alphadrop import composite_to_rgb, inspect_alpha, lossless_decode_alpha

image = Image.new("RGBA", (4, 4), (200, 100, 50, 128))

report = inspect_alpha(image)
assert report.alpha_loss and report.nonopaque_pixels == 16

decoded = lossless_decode_alpha(image)
assert decoded.mode == "RGBA" and decoded.channels == 4
assert decoded.shape == (4, 4, 4)
assert np.array_equal(decoded.values, np.asarray(image))

rgb = composite_to_rgb(image, (0, 0, 0))
assert rgb.mode == "RGB"
```

- **Supported static single-frame modes:** `RGBA`, `LA`, `PA`, `RGB`, `L`. Sources may be a
  `PIL.Image.Image`, PNG/TIFF/WebP bytes, or a path.
- **`inspect_alpha(source, background=(0,0,0))`** reports alpha statistics and compares
  default `image.convert("RGB")` with the explicit composite to count changed pixels.
  `alpha_loss` is true for images with non-opaque alpha (`alpha < 255`), which default RGB
  conversion would drop. `RGB`/`L` and fully opaque images are non-loss controls.
- **`lossless_decode_alpha(source)`** returns `DecodedAlpha(mode, channels, shape, values,
  palette)` preserving raw channels/values/shape exactly (including PA palette and alpha).
- **`composite_to_rgb(source, background)`** returns an RGB Pillow image using the declared
  integer formula for each channel with source channel `src_c`, alpha `a` in 0..255, and
  declared opaque background `bg_c`:

  ```text
  out_c = (src_c * a + bg_c * (255 - a) + 127) // 255
  ```

  For `LA`, luminance feeds all three RGB source channels; for `PA`, palette RGB feeds RGB
  and raw PA alpha feeds `a`. For `RGB`/`L` (no alpha), RGB is unchanged / luminance is
  replicated and `background` is ignored.
- **Abstention:** unsupported modes (`P`, `CMYK`, `1`, `I;16`, `F`, etc.), animated or
  multipage images (WebP/PNG/TIFF `n_frames > 1`), corrupt bytes/files, PA images with
  missing/malformed/out-of-range palettes, zero dimensions, and unsupported source objects
  raise `UnsupportedImageError` or `AmbiguousImageError` rather than returning a definitive
  result. Modes are checked before decoding/conversion; unsupported palette images are not
  auto-converted.

## Gate and evidence

Pre-registered criteria live verbatim in [`GATE.md`](GATE.md). `experiments/run_evidence.py`
generates deterministic tiny PNG/TIFF/WebP fixtures in RGBA/LA/PA/RGB/L modes (opaque,
fully transparent, semitransparent patterns), saves/loads them with real pinned Pillow,
executes `convert("RGB")`, and writes `reports/evidence.json`. `experiments/check_gate.py`
recomputes criteria/kills from rows and writes deterministic, path-free `reports/gate.json`.

```bash
make gate        # regenerate evidence from real runs and recompute the gate
make gate-check  # verify reports/gate.json is fresh and passing (fail closed)
```

Current v0.1.0 observed results:

| Criterion | Threshold | Observed |
|---|---|---|
| Real Pillow load-conversion cases + alpha oracle | executed ≥160, errors = 0, agreements ≥160 | 192 executed, 0 errors, 192 agreements |
| Alpha-loss findings | cases ≥60, nonopaque pixels ≥500, semitransparent cases ≥20 | 96 cases, 1,152 nonopaque pixels, 96 semitransparent cases |
| Detector recall / opaque-RGB controls | recall = 1.0, controls ≥60, FP rate ≤0.02 | recall 1.0, 96 controls, 0 FP (rate 0.0) |
| Lossless decode / composite / abstain | repair exact ≥60, value_changed = 0; composite exact ≥60; abstain ≥25, incorrectly_accepted = 0 | 192 decode exact, 0 changes; 192 composite exact, 0 changes; 43 abstained, 0 incorrectly accepted |

## Development

```bash
uv sync --extra dev
uv run ruff check .
uv run pytest -q
uv run python experiments/check_gate.py --check
uv build
```

See [`docs/design.md`](docs/design.md), [`docs/prior-art.md`](docs/prior-art.md),
[`CHANGELOG.md`](CHANGELOG.md), and [`RELEASE_NOTES.md`](RELEASE_NOTES.md).

## License

Apache-2.0.
