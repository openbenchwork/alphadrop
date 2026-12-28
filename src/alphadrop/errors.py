"""Exception types for alphadrop."""
from __future__ import annotations


class AlphaDropError(ValueError):
    """Base error for alphadrop image validation/processing failures."""


class UnsupportedImageError(AlphaDropError):
    """Raised for unsupported modes, animated/multipage images, or source types."""


class AmbiguousImageError(AlphaDropError):
    """Raised for malformed/corrupt images or ambiguous palette/data state."""
