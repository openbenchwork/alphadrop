#!/usr/bin/env python3
"""Run deterministic real Pillow alpha/load-conversion evidence and write reports/evidence.json."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from alphadrop import (
    AmbiguousImageError,
    UnsupportedImageError,
    composite_to_rgb,
    inspect_alpha,
    lossless_decode_alpha,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "reports" / "evidence.json"
BACKGROUNDS = ((0, 0, 0), (255, 255, 255), (12, 34, 56), (200, 100, 50))
ALPHA_PATTERN = (0, 96, 192, 255)


# ---------------------------------------------------------------------------
# Deterministic synthetic images


def make_image(mode: str, variant: int, defect: bool) -> Image.Image:
    height, width = 4, 4
    alpha_value = ALPHA_PATTERN  # 0, 96, 192, 255
    if mode == "RGBA":
        array = np.zeros((height, width, 4), dtype=np.uint8)
        for y in range(height):
            for x in range(width):
                array[y, x, 0] = 32 + ((variant * 13 + x * 29 + y * 7) % 190)
                array[y, x, 1] = 24 + ((variant * 7 + x * 17 + y * 31) % 190)
                array[y, x, 2] = 40 + ((variant * 5 + x * 11 + y * 19) % 190)
                array[y, x, 3] = alpha_value[(x + y + variant) % 4] if defect else 255
        return Image.fromarray(array, mode="RGBA")
    if mode == "LA":
        array = np.zeros((height, width, 2), dtype=np.uint8)
        for y in range(height):
            for x in range(width):
                array[y, x, 0] = 40 + ((variant * 11 + x * 17 + y * 23) % 180)
                array[y, x, 1] = alpha_value[(x + y + variant) % 4] if defect else 255
        return Image.fromarray(array, mode="LA")
    if mode == "PA":
        rgba = make_image("RGBA", variant, defect)
        return rgba.convert("PA")
    if mode == "RGB":
        array = np.zeros((height, width, 3), dtype=np.uint8)
        for y in range(height):
            for x in range(width):
                array[y, x, 0] = 30 + ((variant * 13 + x * 29 + y * 7) % 190)
                array[y, x, 1] = 26 + ((variant * 7 + x * 17 + y * 31) % 190)
                array[y, x, 2] = 44 + ((variant * 5 + x * 11 + y * 19) % 190)
        return Image.fromarray(array, mode="RGB")
    if mode == "L":
        array = np.zeros((height, width), dtype=np.uint8)
        for y in range(height):
            for x in range(width):
                array[y, x] = 40 + ((variant * 11 + x * 17 + y * 23) % 180)
        return Image.fromarray(array, mode="L")
    raise ValueError(f"unsupported mode {mode}")


def save_load(image: Image.Image, fmt: str) -> tuple[bytes, Image.Image]:
    buffer = io.BytesIO()
    if fmt == "WEBP":
        image.save(buffer, format="WEBP", lossless=True)
    else:
        image.save(buffer, format=fmt)
    data = buffer.getvalue()
    loaded = Image.open(io.BytesIO(data))
    loaded.load()
    return data, loaded


# ---------------------------------------------------------------------------
# Independent alpha-band / composite oracle


def _oracle_raw(image: Image.Image) -> dict[str, Any]:
    mode = image.mode
    array = np.asarray(image)
    if mode == "RGBA":
        raw = np.array(array, dtype=np.uint8, copy=True)
        rgb = raw[..., :3].copy()
        alpha = raw[..., 3].copy()
        channels = 4
        palette = None
    elif mode == "LA":
        raw = np.array(array, dtype=np.uint8, copy=True)
        rgb = np.repeat(raw[..., 0][..., None], 3, axis=2)
        alpha = raw[..., 1].copy()
        channels = 2
        palette = None
    elif mode == "PA":
        raw = np.array(array, dtype=np.uint8, copy=True)
        pal_list = image.getpalette() or []
        palette = tuple(int(item) for item in pal_list)
        pal = np.asarray(pal_list, dtype=np.uint8).reshape(-1, 3)
        indices = raw[..., 0].astype(np.int64)
        rgb = pal[indices].copy()
        alpha = raw[..., 1].copy()
        channels = 2
    elif mode == "RGB":
        raw = np.array(array, dtype=np.uint8, copy=True)
        rgb = raw.copy()
        alpha = None
        channels = 3
        palette = None
    elif mode == "L":
        raw = np.array(array, dtype=np.uint8, copy=True)
        rgb = np.repeat(raw[..., None], 3, axis=2)
        alpha = None
        channels = 1
        palette = None
    else:
        raise ValueError(f"oracle unsupported mode {mode}")
    return {
        "mode": mode,
        "channels": channels,
        "shape": tuple(int(dim) for dim in raw.shape),
        "values": raw,
        "palette": palette,
        "rgb": rgb,
        "alpha": alpha,
    }


def oracle_snapshot(image: Image.Image) -> dict[str, Any]:
    raw = _oracle_raw(image)
    alpha = raw["alpha"]
    total = int(image.height * image.width)
    if alpha is None:
        has_alpha = False
        alpha_min = None
        alpha_max = None
        nonopaque = 0
        semitransparent = 0
        fully_transparent = 0
        opaque = total
    else:
        has_alpha = True
        alpha_min = int(alpha.min())
        alpha_max = int(alpha.max())
        nonopaque = int(np.count_nonzero(alpha < 255))
        semitransparent = int(np.count_nonzero((alpha > 0) & (alpha < 255)))
        fully_transparent = int(np.count_nonzero(alpha == 0))
        opaque = int(np.count_nonzero(alpha == 255))
    explicit = oracle_composite_array(raw, (0, 0, 0))
    default_rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    changed = int(np.any(default_rgb != explicit, axis=2).sum())
    return {
        "mode": raw["mode"],
        "channels": raw["channels"],
        "shape": raw["shape"],
        "values": raw["values"],
        "palette": raw["palette"],
        "has_alpha": has_alpha,
        "alpha_min": alpha_min,
        "alpha_max": alpha_max,
        "opaque_pixels": opaque,
        "nonopaque_pixels": nonopaque,
        "semitransparent_pixels": semitransparent,
        "fully_transparent_pixels": fully_transparent,
        "default_rgb_changed_pixels": changed,
        "alpha_loss": has_alpha and nonopaque > 0,
    }


def oracle_composite_array(
    raw: dict[str, Any], background: tuple[int, int, int]
) -> np.ndarray:
    alpha = raw["alpha"]
    rgb = raw["rgb"]
    if alpha is None:
        return np.array(rgb, dtype=np.uint8, copy=True)
    src = rgb.astype(np.int64)
    a = alpha.astype(np.int64)[..., None]
    bg = np.asarray(background, dtype=np.int64)
    blended = (src * a + bg * (255 - a) + 127) // 255
    return blended.astype(np.uint8)


# ---------------------------------------------------------------------------
# Case builders


DEFECT_SPECS = (
    ("PNG", "RGBA", 24),
    ("TIFF", "RGBA", 16),
    ("WEBP", "RGBA", 16),
    ("PNG", "LA", 16),
    ("TIFF", "LA", 8),
    ("TIFF", "PA", 16),
)
CONTROL_SPECS = (
    ("PNG", "RGBA", 12),
    ("TIFF", "RGBA", 8),
    ("WEBP", "RGBA", 10),
    ("PNG", "LA", 8),
    ("TIFF", "LA", 4),
    ("TIFF", "PA", 10),
    ("PNG", "RGB", 12),
    ("TIFF", "RGB", 8),
    ("WEBP", "RGB", 12),
    ("PNG", "L", 6),
    ("TIFF", "L", 6),
)


def _append_load_case(
    rows: dict[str, list[dict[str, Any]]],
    case_id: str,
    role: str,
    fmt: str,
    mode: str,
    variant: int,
    defect: bool,
    background: tuple[int, int, int],
) -> None:
    errors: list[str] = []
    load_row: dict[str, Any] = {
        "id": case_id,
        "role": role,
        "format": fmt,
        "mode": mode,
        "mode_loaded": mode,
        "expected_alpha_loss": defect,
        "oracle_alpha_loss": False,
        "detector_alpha_loss": False,
        "oracle_has_alpha": False,
        "detector_has_alpha": False,
        "oracle_nonopaque_pixels": 0,
        "detector_nonopaque_pixels": 0,
        "oracle_semitransparent_pixels": 0,
        "detector_semitransparent_pixels": 0,
        "oracle_changed_pixels": 0,
        "detector_changed_pixels": 0,
        "error": None,
    }
    repair_row: dict[str, Any] = {
        "id": f"repair_{case_id}",
        "role": role,
        "decode_ok": False,
        "value_channel_changed": 0,
        "error": None,
    }
    composite_row: dict[str, Any] = {
        "id": f"composite_{case_id}",
        "role": role,
        "background": list(background),
        "composite_ok": False,
        "value_channel_changed": 0,
        "error": None,
    }
    loaded: Image.Image | None = None
    try:
        source = make_image(mode, variant, defect)
        _, loaded = save_load(source, fmt)
        oracle = oracle_snapshot(loaded)
        inspection = inspect_alpha(loaded)
        load_row.update(
            {
                "mode_loaded": loaded.mode,
                "oracle_alpha_loss": bool(oracle["alpha_loss"]),
                "detector_alpha_loss": bool(inspection.alpha_loss),
                "oracle_has_alpha": bool(oracle["has_alpha"]),
                "detector_has_alpha": bool(inspection.has_alpha),
                "oracle_nonopaque_pixels": int(oracle["nonopaque_pixels"]),
                "detector_nonopaque_pixels": int(inspection.nonopaque_pixels),
                "oracle_semitransparent_pixels": int(oracle["semitransparent_pixels"]),
                "detector_semitransparent_pixels": int(inspection.semitransparent_pixels),
                "oracle_changed_pixels": int(oracle["default_rgb_changed_pixels"]),
                "detector_changed_pixels": int(inspection.default_rgb_changed_pixels),
            }
        )
        try:
            decoded = lossless_decode_alpha(loaded)
            expected_values = oracle["values"]
            expected_shape = oracle["shape"]
            expected_channels = oracle["channels"]
            expected_palette = oracle["palette"]
            changed = 0
            if decoded.mode != oracle["mode"]:
                changed += 1
            if decoded.channels != expected_channels:
                changed += 1
            if tuple(decoded.shape) != expected_shape:
                changed += 1
            if tuple(decoded.values.shape) != expected_shape:
                changed += int(max(1, expected_values.size))
            else:
                changed += int(np.count_nonzero(decoded.values != expected_values))
            if decoded.palette != expected_palette:
                changed += 1
            repair_row["decode_ok"] = changed == 0
            repair_row["value_channel_changed"] = int(changed)
        except Exception as exc:
            repair_row["error"] = f"decode:{type(exc).__name__}"
        try:
            composited = composite_to_rgb(loaded, background)
            actual = np.asarray(composited, dtype=np.uint8)
            oracle_raw = _oracle_raw(loaded)
            expected = oracle_composite_array(oracle_raw, background)
            changed = 0
            if composited.mode != "RGB":
                changed += 1
            if actual.shape != expected.shape:
                changed += int(max(1, expected.size))
            else:
                changed += int(np.count_nonzero(actual != expected))
            composite_row["composite_ok"] = changed == 0
            composite_row["value_channel_changed"] = int(changed)
        except Exception as exc:
            composite_row["error"] = f"composite:{type(exc).__name__}"
    except Exception as exc:
        message = f"load:{type(exc).__name__}"
        errors.append(message)
        load_row["error"] = message
        repair_row["error"] = repair_row["error"] or message
        composite_row["error"] = composite_row["error"] or message
    finally:
        if loaded is not None:
            loaded.close()
    rows["load_cases"].append(load_row)
    rows["repair_cases"].append(repair_row)
    rows["composite_cases"].append(composite_row)


def _make_animation_bytes(index: int, fmt: str) -> bytes:
    frames = []
    for frame_index in range(2):
        frame = make_image("RGBA", index * 2 + frame_index, True)
        frames.append(frame)
    buffer = io.BytesIO()
    if fmt == "WEBP":
        frames[0].save(
            buffer,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=50,
            loop=0,
        )
    elif fmt == "PNG":
        frames[0].save(
            buffer,
            format="PNG",
            save_all=True,
            append_images=frames[1:],
            duration=50,
            loop=0,
        )
    elif fmt == "TIFF":
        frames[0].save(
            buffer,
            format="TIFF",
            save_all=True,
            append_images=frames[1:],
        )
    return buffer.getvalue()


def _abstain_sources() -> list[tuple[str, str, Any]]:
    cases: list[tuple[str, str, Any]] = []
    for index in range(4):
        cases.append((f"animated_webp_{index}", "animated", _make_animation_bytes(index, "WEBP")))
    for index in range(4):
        cases.append((f"animated_png_{index}", "animated", _make_animation_bytes(index, "PNG")))
    for index in range(6):
        if index % 2 == 0:
            data = _make_animation_bytes(index, "TIFF")
        else:
            frame = make_image("RGB", index, False)
            buffer = io.BytesIO()
            frame.save(buffer, format="TIFF", save_all=True, append_images=[make_image("RGB", index + 1, False)])
            data = buffer.getvalue()
        cases.append((f"multipage_tiff_{index}", "multipage", data))
    for index in range(5):
        rgba = make_image("RGBA", index, True)
        palette_image = rgba.convert("P", palette=Image.Palette.ADAPTIVE)
        cases.append((f"unsupported_palette_{index}", "unsupported_mode", palette_image))
    for index in range(3):
        cases.append(
            (
                f"unsupported_cmyk_{index}",
                "unsupported_mode",
                Image.new("CMYK", (3, 3), (10 + index, 20, 30, 40)),
            )
        )
    for index in range(2):
        cases.append(
            (f"unsupported_bilevel_{index}", "unsupported_mode", Image.new("1", (3, 3), index % 2))
        )
    for index in range(2):
        cases.append(
            (
                f"unsupported_int16_{index}",
                "unsupported_mode",
                Image.new("I;16", (3, 3), 100 + index),
            )
        )
    for index in range(2):
        cases.append(
            (f"unsupported_float_{index}", "unsupported_mode", Image.new("F", (3, 3), 1.5 + index))
        )
    for index, payload in enumerate(
        (
            b"",
            b"not an image",
            b"\x89PNG\r\n\x1a\n",
            b"GIF89a",
            bytes(range(32)),
        )
    ):
        cases.append((f"corrupt_bytes_{index}", "malformed", payload))
    png_buffer = io.BytesIO()
    make_image("RGBA", 0, True).save(png_buffer, format="PNG")
    png_data = png_buffer.getvalue()
    cases.append(("truncated_png_0", "malformed", png_data[:20]))
    cases.append(("truncated_png_1", "malformed", png_data[: len(png_data) // 2]))
    cases.append(("truncated_png_2", "malformed", png_data[: max(8, len(png_data) // 3)]))
    for index in range(2):
        cases.append(
            (f"unsupported_pa_no_palette_{index}", "ambiguous", Image.new("PA", (3, 3)))
        )
    for index, source in enumerate(
        (None, 42, {"not": "image"}, ["not", "image"], object())
    ):
        cases.append((f"unsupported_source_{index}", "unsupported_source", source))
    return cases


def _run_abstain_cases() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for case_id, case_type, source in _abstain_sources():
        accepted = False
        exception_types: set[str] = set()
        errors: list[str] = []
        operations = (
            lambda src: inspect_alpha(src),
            lambda src: lossless_decode_alpha(src),
            lambda src: composite_to_rgb(src, (0, 0, 0)),
        )
        for operation in operations:
            try:
                operation(source)
                accepted = True
            except (UnsupportedImageError, AmbiguousImageError) as exc:
                exception_types.add(type(exc).__name__)
            except Exception as exc:
                exception_types.add(type(exc).__name__)
                errors.append(f"unexpected:{type(exc).__name__}")
        rows.append(
            {
                "id": case_id,
                "case_type": case_type,
                "accepted": accepted,
                "exception_types": sorted(exception_types),
                "error": ";".join(sorted(set(errors))) if errors else None,
            }
        )
    return rows


def build_evidence() -> dict[str, Any]:
    rows: dict[str, list[dict[str, Any]]] = {
        "load_cases": [],
        "repair_cases": [],
        "composite_cases": [],
    }
    variant = 0
    for fmt, mode, count in DEFECT_SPECS:
        for index in range(count):
            background = BACKGROUNDS[variant % len(BACKGROUNDS)]
            _append_load_case(
                rows,
                f"defect_{fmt.lower()}_{mode.lower()}_{index:02d}",
                "defect",
                fmt,
                mode,
                variant,
                True,
                background,
            )
            variant += 1
    for fmt, mode, count in CONTROL_SPECS:
        for index in range(count):
            background = BACKGROUNDS[variant % len(BACKGROUNDS)]
            _append_load_case(
                rows,
                f"control_{fmt.lower()}_{mode.lower()}_{index:02d}",
                "control",
                fmt,
                mode,
                variant,
                False,
                background,
            )
            variant += 1
    abstain_rows = _run_abstain_cases()
    return {
        "schema_version": 1,
        "suite": "alphadrop-v0.1.0",
        "load_cases": rows["load_cases"],
        "repair_cases": rows["repair_cases"],
        "composite_cases": rows["composite_cases"],
        "abstain_cases": abstain_rows,
    }


def render_evidence(evidence: dict[str, Any]) -> str:
    return json.dumps(evidence, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    evidence = build_evidence()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_evidence(evidence), encoding="utf-8")
    print(
        f"wrote evidence: load_cases={len(evidence['load_cases'])}, "
        f"repair_cases={len(evidence['repair_cases'])}, "
        f"composite_cases={len(evidence['composite_cases'])}, "
        f"abstain_cases={len(evidence['abstain_cases'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
