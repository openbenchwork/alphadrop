# Findings — alphadrop v0.1.0

Evidence report: [`evidence.json`](evidence.json); automated gate result:
[`gate.json`](gate.json); pre-registered criteria: [`../GATE.md`](../GATE.md).

## Bottom line

Real pinned Pillow (`13.0.0`) load/save/convert cases reproduce silent alpha loss: default
`convert("RGB")` on RGBA/LA/PA images with nonopaque alpha drops transparency and changes
pixels relative to an explicit background composite. `alphadrop`'s detector matches an
independent alpha-band oracle on every load case, lossless raw decode matches raw
channels/values/shapes exactly (including PA palette), the declared composite matches the
independent formula oracle exactly, and unsupported/animated/multipage/ambiguous inputs
abstain across all operations.

## Observed results

- Real Pillow load-conversion cases: **192** executed (96 alpha-loss defects + 96 opaque/
  RGB/L controls; PNG/TIFF/WebP; RGBA/LA/PA/RGB/L), **0** errors, **192** independent-oracle
  agreements, **0** oracle/detector pixel-stat mismatches.
- Alpha-loss findings: **96** cases, **1,152** nonopaque pixels, **96** semitransparent
  cases; default RGB conversion changed pixels vs explicit black-background composite on
  the defect patterns.
- Detector: recall **1.0** (96/96); **96** opaque/RGB/L controls; **0** false positives
  (**0.0** rate, threshold ≤0.02).
- Lossless decode: **192** exact decodes, **0** value/channel/shape/palette changes, **0**
  errors.
- Composite: **192** exact matches to declared formula
  `(src * alpha + bg * (255 - alpha) + 127) // 255` across four backgrounds, **0** channel
  changes, **0** errors.
- Abstention: **43** unsupported/animated/multipage/corrupt/ambiguous inputs all raised
  `UnsupportedImageError` or `AmbiguousImageError` on inspect/decode/composite; **0**
  incorrectly accepted.

## Limitations

- Deterministic finite synthetic suite; not a proof of all image pipelines/dataset loaders.
- Supported inputs are static single-frame RGBA/LA/PA/RGB/L; palette P, CMYK, CMYK-like,
  bilevel, integer/float modes, animated/multipage files, corrupt bytes, and malformed PA
  palettes abstain/raise.
- Composite uses the declared opaque-background integer formula; other policies (e.g.
  premultiplied/linear-light) are out of scope.
- Prior-art overlap (Pillow docs and general compositing support) is documented; no novelty
  is claimed. See [`../docs/prior-art.md`](../docs/prior-art.md).
