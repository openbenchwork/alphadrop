## 22. `alphadrop`

**Detect Pillow image conversions/loaders that silently discard alpha transparency when converting RGBA/LA/PA images to RGB, and provide a verified alpha-preserving decode/composite path.**

**AI/ML-related:** Yes — computer-vision dataset and synthetic-data ingestion.

### Problem and impact

Calling `.convert("RGB")` on RGBA/LA/PA images discards the alpha channel.
Transparent or semi-transparent pixels become opaque colors (typically black
or hidden RGB under zero alpha), silently changing object masks/background
pixels and training data. The repair detects non-opaque alpha channels before
conversion, preserves RGBA arrays losslessly, and offers an explicit
background-compositing/Premultiplied conversion policy verified against an
independent alpha oracle, abstaining on unsupported/palette/animated inputs.

### Closest prior art and gap

Pillow documents `convert("RGB")` dropping alpha; image libraries offer
explicit compositing. Bounded search found no standalone audit/guard that loads
real Pillow images, compares default RGB conversion against raw RGBA/LA/PA
arrays, reports exact alpha loss/semi-transparent pixels, and emits a verified
alpha-preserving or explicit-composite path with abstention.

### MVP

- Generate deterministic PNG/TIFF/WebP images in RGBA/LA/PA/RGB/L modes with
  opaque, fully transparent and semi-transparent pixel patterns; load/save
  with pinned Pillow.
- Independent alpha oracle inspects raw alpha bands, detects non-opaque pixels
  dropped by `.convert("RGB")`, and measures changed colors against explicit
  background compositing.
- Provide `inspect_alpha`, `lossless_decode_alpha` preserving original mode/
  channels/values, and `composite_to_rgb(image, background)` with declared
  compositing formula verified exactly; reject/abstain unsupported/animated/
  multipage/ambiguous inputs.
- CLI `alphadrop inspect|decode|composite`; deterministic reports.

### Pre-registered release gate

| Success criterion | Automated verification |
|---|---|
| Execute at least 160 real Pillow alpha/mode load-conversion cases with independent alpha-band oracle | `loads.executed >= 160` and `loads.errors == 0` and `oracle.agreements >= 160` |
| Reproduce at least 60 cases where RGB conversion silently drops non-opaque alpha, covering at least 500 non-opaque pixels and 20 with semitransparent pixels | `findings.alpha_loss_cases >= 60` and `findings.nonopaque_pixels >= 500` and `findings.semitransparent_cases >= 20` |
| Detect all alpha-loss cases with false alarms <=2% on at least 60 opaque/RGB controls | `detector.recall == 1.0` and `controls.total >= 60` and `controls.false_positive_rate <= 0.02` |
| Alpha-preserving decode matches raw values/channels/shapes on at least 60 affected cases, explicit composite matches oracle exactly, and at least 25 unsupported/animated cases abstain | `repair.exact >= 60` and `repair.value_channel_changed == 0` and `composite.exact >= 60` and `abstain.incorrectly_accepted == 0` |

**Kill criteria.** Kill if no alpha loss is reproduced with pinned Pillow; if
any preserving/composite repair changes a supported pixel/channel/shape; or if
an unsupported/animated/multipage input receives a definitive decode.

### Machine fit

CPU-only pinned Pillow + NumPy on tiny synthetic images; no model weights, GPU,
paid APIs, or network at runtime.
