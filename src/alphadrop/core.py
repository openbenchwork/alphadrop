"""Alpha inspection, lossless raw decode, and explicit background compositing."""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .errors import AmbiguousImageError, UnsupportedImageError

SUPPORTED_MODES = ("RGBA", "LA", "PA", "RGB", "L")
COMPOSITE_FORMULA = "out_c = (src_c * alpha + bg_c * (255 - alpha) + 127) // 255"


@dataclass(frozen=True)
class AlphaInspection:
    mode: str
    width: int
    height: int
    has_alpha: bool
    channels: int
    alpha_min: int | None
    alpha_max: int | None
    total_pixels: int
    opaque_pixels: int
    nonopaque_pixels: int
    semitransparent_pixels: int
    fully_transparent_pixels: int
    default_rgb_changed_pixels: int
    alpha_loss: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "width": self.width,
            "height": self.height,
            "has_alpha": self.has_alpha,
            "channels": self.channels,
            "alpha_min": self.alpha_min,
            "alpha_max": self.alpha_max,
            "total_pixels": self.total_pixels,
            "opaque_pixels": self.opaque_pixels,
            "nonopaque_pixels": self.nonopaque_pixels,
            "semitransparent_pixels": self.semitransparent_pixels,
            "fully_transparent_pixels": self.fully_transparent_pixels,
            "default_rgb_changed_pixels": self.default_rgb_changed_pixels,
            "alpha_loss": self.alpha_loss,
        }

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]


@dataclass(frozen=True)
class DecodedAlpha:
    mode: str
    channels: int
    shape: tuple[int, ...]
    values: np.ndarray
    palette: tuple[int, ...] | None = None

    @property
    def array(self) -> np.ndarray:
        return self.values

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "channels": self.channels,
            "shape": list(self.shape),
            "values": self.values.tolist(),
            "palette": list(self.palette) if self.palette is not None else None,
        }


def _acquire(source: Any) -> tuple[Image.Image, bool]:
    if isinstance(source, Image.Image):
        return source, False
    owned = True
    try:
        if isinstance(source, (bytes, bytearray)):
            image = Image.open(io.BytesIO(bytes(source)))
        elif isinstance(source, (str, Path)):
            image = Image.open(source)
        else:
            raise UnsupportedImageError("unsupported image source type")
    except UnsupportedImageError:
        raise
    except Exception:
        raise AmbiguousImageError("could not open/decode image") from None
    try:
        image.load()
    except Exception:
        try:
            image.close()
        finally:
            pass
        raise AmbiguousImageError("could not load image data") from None
    return image, owned


def _validate_background(background: Any) -> tuple[int, int, int]:
    if not isinstance(background, (tuple, list)) or len(background) != 3:
        raise ValueError("background must be an (R, G, B) triple of integers 0..255")
    values: list[int] = []
    for item in background:
        if isinstance(item, (bool, np.bool_)) or not isinstance(item, (int, np.integer)):
            raise ValueError("background channels must be integers 0..255")
        value = int(item)
        if value < 0 or value > 255:
            raise ValueError("background channels must be integers 0..255")
        values.append(value)
    return values[0], values[1], values[2]


def _raw_array(image: Image.Image) -> np.ndarray:
    mode = image.mode
    array = np.asarray(image)
    expected_shape = {
        "RGBA": (image.height, image.width, 4),
        "LA": (image.height, image.width, 2),
        "PA": (image.height, image.width, 2),
        "RGB": (image.height, image.width, 3),
        "L": (image.height, image.width),
    }[mode]
    if tuple(array.shape) != expected_shape or array.dtype != np.uint8:
        raise AmbiguousImageError("image array shape/dtype disagrees with mode")
    return np.array(array, dtype=np.uint8, copy=True)


def _palette_rgb(image: Image.Image) -> np.ndarray:
    palette = image.getpalette()
    if not palette or len(palette) < 3 or len(palette) % 3 != 0:
        raise AmbiguousImageError("PA image has missing or malformed palette")
    return np.asarray(palette, dtype=np.uint8).reshape(-1, 3)


def _validate_supported(image: Image.Image) -> None:
    if not isinstance(image, Image.Image):
        raise UnsupportedImageError("unsupported image source type")
    n_frames = getattr(image, "n_frames", 1)
    if getattr(image, "is_animated", False) or not isinstance(n_frames, int) or n_frames != 1:
        raise UnsupportedImageError("animated or multipage images are not supported")
    if image.mode not in SUPPORTED_MODES:
        raise UnsupportedImageError(f"unsupported image mode: {image.mode}")
    if image.width <= 0 or image.height <= 0:
        raise AmbiguousImageError("image has zero dimensions")
    if image.mode == "PA":
        palette = _palette_rgb(image)
        array = np.asarray(image)
        if array.ndim != 3 or array.shape[2] != 2:
            raise AmbiguousImageError("PA image array shape disagrees with mode")
        if array.size and int(array[..., 0].max()) >= len(palette):
            raise AmbiguousImageError("PA palette index out of range")


def _components(image: Image.Image) -> tuple[np.ndarray, np.ndarray | None, np.ndarray]:
    array = _raw_array(image)
    mode = image.mode
    if mode == "RGBA":
        return array[..., :3].copy(), array[..., 3].copy(), array
    if mode == "LA":
        luminance = array[..., 0]
        return np.repeat(luminance[..., None], 3, axis=2), array[..., 1].copy(), array
    if mode == "PA":
        palette = _palette_rgb(image)
        indices = array[..., 0].astype(np.int64)
        if indices.size and int(indices.max()) >= len(palette):
            raise AmbiguousImageError("PA palette index out of range")
        return palette[indices].copy(), array[..., 1].copy(), array
    if mode == "RGB":
        return array.copy(), None, array
    if mode == "L":
        luminance = array
        return np.repeat(luminance[..., None], 3, axis=2), None, array
    raise UnsupportedImageError(f"unsupported image mode: {mode}")


def _composite_array(
    image: Image.Image, background: tuple[int, int, int]
) -> np.ndarray:
    source, alpha, _ = _components(image)
    if alpha is None:
        return source.astype(np.uint8, copy=True)
    bg = np.asarray(background, dtype=np.int64)
    src = source.astype(np.int64)
    a = alpha.astype(np.int64)[..., None]
    blended = (src * a + bg * (255 - a) + 127) // 255
    return np.clip(blended, 0, 255).astype(np.uint8)


def inspect_alpha(source: Any, background: tuple[int, int, int] = (0, 0, 0)) -> AlphaInspection:
    """Inspect raw alpha bands and default RGB conversion vs explicit composite."""
    bg = _validate_background(background)
    image, owned = _acquire(source)
    try:
        _validate_supported(image)
        _, alpha, _ = _components(image)
        height, width = image.height, image.width
        total_pixels = int(height * width)
        has_alpha = alpha is not None
        if alpha is not None:
            alpha_min: int | None = int(alpha.min())
            alpha_max: int | None = int(alpha.max())
            nonopaque = int(np.count_nonzero(alpha < 255))
            fully_transparent = int(np.count_nonzero(alpha == 0))
            semitransparent = int(np.count_nonzero((alpha > 0) & (alpha < 255)))
            opaque = int(np.count_nonzero(alpha == 255))
        else:
            alpha_min = None
            alpha_max = None
            nonopaque = 0
            fully_transparent = 0
            semitransparent = 0
            opaque = total_pixels
        default_rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        explicit = _composite_array(image, bg)
        changed_pixels = int(np.any(default_rgb != explicit, axis=2).sum())
        channels = 4 if image.mode == "RGBA" else (
            3 if image.mode == "RGB" else (2 if image.mode in ("LA", "PA") else 1)
        )
        return AlphaInspection(
            mode=image.mode,
            width=width,
            height=height,
            has_alpha=has_alpha,
            channels=channels,
            alpha_min=alpha_min,
            alpha_max=alpha_max,
            total_pixels=total_pixels,
            opaque_pixels=opaque,
            nonopaque_pixels=nonopaque,
            semitransparent_pixels=semitransparent,
            fully_transparent_pixels=fully_transparent,
            default_rgb_changed_pixels=changed_pixels,
            alpha_loss=has_alpha and nonopaque > 0,
        )
    finally:
        if owned:
            image.close()


def lossless_decode_alpha(source: Any) -> DecodedAlpha:
    """Decode raw channels/values/shape exactly for supported modes."""
    image, owned = _acquire(source)
    try:
        _validate_supported(image)
        array = _raw_array(image)
        channels = int(array.shape[2]) if array.ndim == 3 else 1
        palette = tuple(int(item) for item in image.getpalette()) if image.mode == "PA" else None
        return DecodedAlpha(
            mode=image.mode,
            channels=channels,
            shape=tuple(int(dim) for dim in array.shape),
            values=array.copy(),
            palette=palette,
        )
    finally:
        if owned:
            image.close()


def composite_to_rgb(source: Any, background: tuple[int, int, int] = (0, 0, 0)) -> Image.Image:
    """Composite RGBA/LA/PA over a declared opaque background to RGB.

    Formula for each RGB channel: ``(src * alpha + bg * (255 - alpha) + 127) // 255``.
    For RGB/L inputs (no alpha), RGB is returned directly / replicated luminance and the
    background is ignored.
    """
    bg = _validate_background(background)
    image, owned = _acquire(source)
    try:
        _validate_supported(image)
        result = _composite_array(image, bg)
        return Image.fromarray(result, mode="RGB")
    finally:
        if owned:
            image.close()
