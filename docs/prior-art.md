# Prior art and scope

No novelty is claimed for alpha-aware compositing or image I/O; this document records the
bounded prior-art review from the proposal and the narrow implementation scope.

## Known prior art / documentation

- **Pillow docs** document image modes (`RGBA`, `LA`, `PA`, `RGB`, `L`, `P`, etc.) and that
  converting to `RGB` drops alpha; Pillow also offers explicit `Image.alpha_composite` on
  RGBA images and compositing via `paste(..., mask=alpha)`.
- **Image libraries generally** (Pillow, OpenCV, scikit-image, ImageMagick, etc.) support
  explicit background compositing or alpha-preserving channels; default RGB conversion
  dropping alpha is well-known behavior, not a novel discovery.
- **Computer-vision dataset loaders** commonly convert masks/images to RGB, where hidden
  RGB under transparent pixels or semitransparency can affect training data if alpha is
  discarded silently.

## Bounded search result from the proposal

The proposal's bounded local search found **no standalone audit/guard** that:

1. loads real Pillow images across alpha-bearing modes/formats and compares default
   `convert("RGB")` against raw alpha bands and an explicit composite oracle,
2. reports exact alpha-loss stats (nonopaque/semitransparent pixels and changed pixels vs
   explicit composite), and
3. ships with a lossless raw decode plus declared-formula composite path that abstains on
   unsupported/animated/multipage/ambiguous inputs.

This is a bounded search, not an exhaustive claim. `alphadrop` is an independent small
reference implementation and deterministic test corpus for this specific audit/repair
workflow; it does not claim novelty for Pillow behavior or compositing in general.

## Non-goals

- Not a general image codec/format library or replacement for Pillow.
- Not claiming an upstream Pillow bug; alpha-dropping RGB conversion is documented behavior.
- Does not support palette `P`, animated, multipage, CMYK, high-bit-depth, or arbitrary
  metadata-preserving conversion; those abstain/raise.
- Does not prove all image pipelines/datasets are alpha-safe; evidence is finite and
  deterministic.
