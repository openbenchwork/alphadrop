"""Command line interface for alphadrop."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import numpy as np

from . import __version__
from .core import COMPOSITE_FORMULA, composite_to_rgb, inspect_alpha, lossless_decode_alpha
from .errors import AlphaDropError


def _print_json(payload: Any, *, stream: Any) -> None:
    stream.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _parse_background(text: str) -> tuple[int, int, int]:
    parts = text.split(",")
    if len(parts) != 3:
        raise ValueError("background must have three comma-separated integers")
    values: list[int] = []
    for part in parts:
        try:
            value = int(part.strip())
        except ValueError:
            raise ValueError("background channels must be integers 0..255") from None
        if value < 0 or value > 255:
            raise ValueError("background channels must be integers 0..255")
        values.append(value)
    return values[0], values[1], values[2]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alphadrop", description=__doc__)
    parser.add_argument("--version", action="version", version=f"alphadrop {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect = subparsers.add_parser(
        "inspect", help="inspect alpha stats and default RGB conversion changes"
    )
    inspect.add_argument("image", help="image path or '-' for stdin bytes")
    inspect.add_argument(
        "--background",
        default="0,0,0",
        help="comma-separated R,G,B background for changed-pixel comparison",
    )

    decode = subparsers.add_parser(
        "decode", help="losslessly decode raw mode/channels/shape/values"
    )
    decode.add_argument("image", help="image path or '-' for stdin bytes")

    composite = subparsers.add_parser(
        "composite", help="explicit background composite to strict RGB"
    )
    composite.add_argument("image", help="image path or '-' for stdin bytes")
    composite.add_argument(
        "--background", default="0,0,0", help="comma-separated R,G,B (default 0,0,0)"
    )
    composite.add_argument("--out", default=None, help="optional output PNG path")
    return parser


def _read_bytes(path: str) -> bytes:
    if path == "-":
        return sys.stdin.buffer.read()
    with open(path, "rb") as handle:
        return handle.read()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        data = _read_bytes(args.image)
    except OSError as exc:
        _print_json(
            {"status": "error", "error": type(exc).__name__}, stream=sys.stderr
        )
        return 2
    try:
        if args.command == "inspect":
            background = _parse_background(args.background)
            report = inspect_alpha(data, background).to_dict()
            _print_json(report, stream=sys.stdout)
            return 0
        if args.command == "decode":
            decoded = lossless_decode_alpha(data).to_dict()
            _print_json(decoded, stream=sys.stdout)
            return 0
        if args.command == "composite":
            background = _parse_background(args.background)
            output = composite_to_rgb(data, background)
            array = np.asarray(output, dtype=np.uint8)
            if args.out:
                output.save(args.out, format="PNG")
            _print_json(
                {
                    "mode": output.mode,
                    "channels": 3,
                    "shape": list(array.shape),
                    "values": array.tolist(),
                    "background": list(background),
                    "formula": COMPOSITE_FORMULA,
                },
                stream=sys.stdout,
            )
            return 0
    except (AlphaDropError, ValueError) as exc:
        _print_json(
            {"status": "abstained", "error": type(exc).__name__},
            stream=sys.stderr,
        )
        return 2
    parser.error("unknown command")
    return 2
