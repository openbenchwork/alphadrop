"""alphadrop: detect Pillow alpha-dropping RGB conversions and preserve/composite alpha."""
from __future__ import annotations

from .core import (
    COMPOSITE_FORMULA,
    SUPPORTED_MODES,
    AlphaInspection,
    DecodedAlpha,
    composite_to_rgb,
    inspect_alpha,
    lossless_decode_alpha,
)
from .errors import AlphaDropError, AmbiguousImageError, UnsupportedImageError

__version__ = "0.1.0"

__all__ = [
    "COMPOSITE_FORMULA",
    "SUPPORTED_MODES",
    "AlphaDropError",
    "AlphaInspection",
    "AmbiguousImageError",
    "DecodedAlpha",
    "UnsupportedImageError",
    "__version__",
    "composite_to_rgb",
    "inspect_alpha",
    "lossless_decode_alpha",
]
