from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from alphadrop import (
    COMPOSITE_FORMULA,
    AmbiguousImageError,
    UnsupportedImageError,
    composite_to_rgb,
    inspect_alpha,
    lossless_decode_alpha,
)


def _rgba_defect() -> Image.Image:
    array = np.zeros((2, 2, 4), dtype=np.uint8)
    array[0, 0] = [200, 100, 50, 0]
    array[0, 1] = [200, 100, 50, 128]
    array[1, 0] = [10, 20, 30, 255]
    array[1, 1] = [40, 50, 60, 64]
    return Image.fromarray(array, mode="RGBA")


def _la_defect() -> Image.Image:
    array = np.zeros((2, 2, 2), dtype=np.uint8)
    array[0, 0] = [180, 0]
    array[0, 1] = [180, 128]
    array[1, 0] = [90, 255]
    array[1, 1] = [60, 64]
    return Image.fromarray(array, mode="LA")


def test_inspect_rgba_alpha_statistics_and_loss():
    report = inspect_alpha(_rgba_defect())
    assert report.mode == "RGBA"
    assert report.has_alpha is True
    assert report.channels == 4
    assert report.alpha_min == 0
    assert report.alpha_max == 255
    assert report.total_pixels == 4
    assert report.opaque_pixels == 1
    assert report.nonopaque_pixels == 3
    assert report.semitransparent_pixels == 2
    assert report.fully_transparent_pixels == 1
    assert report.default_rgb_changed_pixels == 3
    assert report.alpha_loss is True
    assert report["nonopaque_pixels"] == 3


def test_inspect_la_alpha_statistics():
    report = inspect_alpha(_la_defect())
    assert report.mode == "LA"
    assert report.has_alpha is True
    assert report.channels == 2
    assert report.nonopaque_pixels == 3
    assert report.semitransparent_pixels == 2
    assert report.fully_transparent_pixels == 1
    assert report.alpha_loss is True


def test_inspect_pa_alpha_statistics():
    pa = _rgba_defect().convert("PA")
    report = inspect_alpha(pa)
    assert report.mode == "PA"
    assert report.has_alpha is True
    assert report.channels == 2
    assert report.nonopaque_pixels == 3
    assert report.semitransparent_pixels == 2
    assert report.alpha_loss is True


def test_inspect_opaque_rgba_and_no_alpha_controls():
    opaque = Image.new("RGBA", (2, 2), (10, 20, 30, 255))
    report = inspect_alpha(opaque)
    assert report.has_alpha is True
    assert report.nonopaque_pixels == 0
    assert report.semitransparent_pixels == 0
    assert report.opaque_pixels == 4
    assert report.alpha_loss is False
    assert report.default_rgb_changed_pixels == 0

    for mode in ("RGB", "L"):
        control = Image.new(mode, (2, 2), 100 if mode == "L" else (10, 20, 30))
        control_report = inspect_alpha(control)
        assert control_report.has_alpha is False
        assert control_report.nonopaque_pixels == 0
        assert control_report.alpha_loss is False
        assert control_report.default_rgb_changed_pixels == 0


def test_lossless_decode_rgba_exact():
    image = _rgba_defect()
    decoded = lossless_decode_alpha(image)
    assert decoded.mode == "RGBA"
    assert decoded.channels == 4
    assert decoded.shape == (2, 2, 4)
    assert np.array_equal(decoded.values, np.asarray(image))
    assert decoded.palette is None
    payload = decoded.to_dict()
    assert payload["shape"] == [2, 2, 4]
    assert payload["values"][0][0][3] == 0


def test_lossless_decode_la_exact():
    image = _la_defect()
    decoded = lossless_decode_alpha(image)
    assert decoded.mode == "LA"
    assert decoded.channels == 2
    assert decoded.shape == (2, 2, 2)
    assert np.array_equal(decoded.values, np.asarray(image))


def test_lossless_decode_pa_exact_with_palette():
    pa = _rgba_defect().convert("PA")
    decoded = lossless_decode_alpha(pa)
    assert decoded.mode == "PA"
    assert decoded.channels == 2
    assert decoded.shape == (2, 2, 2)
    assert np.array_equal(decoded.values, np.asarray(pa))
    assert decoded.palette == tuple(pa.getpalette())


def test_lossless_decode_rgb_and_l_exact():
    rgb = Image.new("RGB", (2, 3), (1, 2, 3))
    decoded_rgb = lossless_decode_alpha(rgb)
    assert decoded_rgb.mode == "RGB"
    assert decoded_rgb.channels == 3
    assert decoded_rgb.shape == (3, 2, 3)
    assert np.array_equal(decoded_rgb.values, np.asarray(rgb))

    gray = Image.fromarray(np.array([[10, 20], [30, 40]], dtype=np.uint8), mode="L")
    decoded_l = lossless_decode_alpha(gray)
    assert decoded_l.mode == "L"
    assert decoded_l.channels == 1
    assert decoded_l.shape == (2, 2)
    assert np.array_equal(decoded_l.values, np.asarray(gray))


def test_composite_formula_rgba_exact():
    image = _rgba_defect()
    output = composite_to_rgb(image, (10, 20, 30))
    assert output.mode == "RGB"
    array = np.asarray(output)
    assert array.shape == (2, 2, 3)
    # Pixel (0,0): alpha 0 => background
    assert array[0, 0].tolist() == [10, 20, 30]
    # Pixel (1,0): alpha 255 => source
    assert array[1, 0].tolist() == [10, 20, 30]
    # Pixel (0,1): alpha 128 => (200*128 + 10*127 +127)//255 etc.
    expected_r = (200 * 128 + 10 * 127 + 127) // 255
    expected_g = (100 * 128 + 20 * 127 + 127) // 255
    expected_b = (50 * 128 + 30 * 127 + 127) // 255
    assert array[0, 1].tolist() == [expected_r, expected_g, expected_b]
    assert "255 - alpha" in COMPOSITE_FORMULA


def test_composite_la_and_pa_match_rgba_palette():
    la = _la_defect()
    out_la = np.asarray(composite_to_rgb(la, (0, 0, 0)))
    expected_la_r = (180 * 128 + 127) // 255
    assert out_la[0, 1].tolist() == [expected_la_r, expected_la_r, expected_la_r]
    assert out_la[0, 0].tolist() == [0, 0, 0]

    pa = _rgba_defect().convert("PA")
    out_pa = composite_to_rgb(pa, (255, 255, 255))
    raw = np.asarray(pa)
    palette = np.asarray(pa.getpalette(), dtype=np.uint8).reshape(-1, 3)
    rgb = palette[raw[..., 0].astype(int)]
    alpha = raw[..., 1].astype(int)[..., None]
    expected = (rgb.astype(int) * alpha + 255 * (255 - alpha) + 127) // 255
    assert np.array_equal(np.asarray(out_pa), expected.astype(np.uint8))


def test_composite_rgb_and_l_have_no_alpha_formula_effect():
    rgb = Image.new("RGB", (2, 2), (1, 2, 3))
    assert np.array_equal(
        np.asarray(composite_to_rgb(rgb, (200, 100, 50))), np.asarray(rgb)
    )
    gray = Image.new("L", (2, 2), 123)
    out = np.asarray(composite_to_rgb(gray, (200, 100, 50)))
    assert out.shape == (2, 2, 3)
    assert np.all(out == 123)


def test_source_bytes_and_path_loading(tmp_path):
    buffer = io.BytesIO()
    _rgba_defect().save(buffer, format="PNG")
    data = buffer.getvalue()
    assert inspect_alpha(data).nonopaque_pixels == 3
    path = tmp_path / "image.png"
    path.write_bytes(data)
    decoded = lossless_decode_alpha(path)
    assert decoded.mode == "RGBA"
    assert np.asarray(composite_to_rgb(path, (0, 0, 0))).shape == (2, 2, 3)


def test_invalid_background_rejected():
    image = _rgba_defect()
    for background in ((0, 0), (0, 0, 0, 0), (256, 0, 0), (-1, 0, 0), ("0", 0, 0)):
        with pytest.raises(ValueError):
            composite_to_rgb(image, background)
        with pytest.raises(ValueError):
            inspect_alpha(image, background)


def test_unsupported_modes_and_sources_raise():
    unsupported = [
        Image.new("P", (2, 2)),
        Image.new("CMYK", (2, 2)),
        Image.new("1", (2, 2)),
        Image.new("I;16", (2, 2)),
        Image.new("F", (2, 2)),
        None,
        42,
        {"not": "image"},
    ]
    for source in unsupported:
        with pytest.raises(UnsupportedImageError):
            inspect_alpha(source)
        with pytest.raises(UnsupportedImageError):
            lossless_decode_alpha(source)
        with pytest.raises(UnsupportedImageError):
            composite_to_rgb(source, (0, 0, 0))


def test_animated_and_multipage_images_raise():
    frames = [_rgba_defect(), _la_defect().convert("RGBA")]
    for fmt in ("WEBP", "PNG"):
        buffer = io.BytesIO()
        frames[0].save(
            buffer, format=fmt, save_all=True, append_images=frames[1:], loop=0
        )
        with pytest.raises(UnsupportedImageError):
            inspect_alpha(buffer.getvalue())
        with pytest.raises(UnsupportedImageError):
            lossless_decode_alpha(buffer.getvalue())
        with pytest.raises(UnsupportedImageError):
            composite_to_rgb(buffer.getvalue(), (0, 0, 0))
    tiff_buffer = io.BytesIO()
    frames[0].save(
        tiff_buffer, format="TIFF", save_all=True, append_images=frames[1:]
    )
    with pytest.raises(UnsupportedImageError):
        inspect_alpha(tiff_buffer.getvalue())


def test_corrupt_bytes_and_pa_without_palette_raise_ambiguous():
    for payload in (b"", b"not an image", b"\x89PNG\r\n\x1a\n"):
        with pytest.raises(AmbiguousImageError):
            inspect_alpha(payload)
        with pytest.raises(AmbiguousImageError):
            lossless_decode_alpha(payload)
        with pytest.raises(AmbiguousImageError):
            composite_to_rgb(payload, (0, 0, 0))
    empty_palette = Image.new("PA", (2, 2))
    with pytest.raises(AmbiguousImageError):
        inspect_alpha(empty_palette)
    with pytest.raises(AmbiguousImageError):
        composite_to_rgb(empty_palette, (0, 0, 0))
