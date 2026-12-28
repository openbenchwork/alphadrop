from __future__ import annotations

import io
import json

from PIL import Image

from alphadrop import __version__, cli


def _png_bytes() -> bytes:
    image = Image.new("RGBA", (2, 2), (200, 100, 50, 128))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_cli_version(capsys):
    try:
        cli.main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    assert __version__ in capsys.readouterr().out


def test_cli_inspect_file(tmp_path, capsys):
    path = tmp_path / "image.png"
    path.write_bytes(_png_bytes())
    rc = cli.main(["inspect", str(path)])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "RGBA"
    assert report["nonopaque_pixels"] == 4
    assert report["semitransparent_pixels"] == 4
    assert report["alpha_loss"] is True


def test_cli_inspect_stdin_bytes(monkeypatch, capsys):
    class _Stdin:
        def __init__(self, data):
            self.buffer = io.BytesIO(data)

    monkeypatch.setattr("sys.stdin", _Stdin(_png_bytes()))
    rc = cli.main(["inspect", "-", "--background", "255,255,255"])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["default_rgb_changed_pixels"] == 4


def test_cli_decode_file(tmp_path, capsys):
    path = tmp_path / "image.png"
    path.write_bytes(_png_bytes())
    rc = cli.main(["decode", str(path)])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "RGBA"
    assert report["channels"] == 4
    assert report["shape"] == [2, 2, 4]
    assert report["values"][0][0] == [200, 100, 50, 128]


def test_cli_composite_and_out(tmp_path, capsys):
    source = tmp_path / "image.png"
    source.write_bytes(_png_bytes())
    target = tmp_path / "out.png"
    rc = cli.main(["composite", str(source), "--background", "0,0,0", "--out", str(target)])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "RGB"
    assert report["shape"] == [2, 2, 3]
    assert report["background"] == [0, 0, 0]
    expected = (200 * 128 + 127) // 255
    assert report["values"][0][0][0] == expected
    assert target.is_file()
    assert Image.open(target).mode == "RGB"


def test_cli_abstains_on_unsupported_image(tmp_path, capsys):
    path = tmp_path / "palette.png"
    Image.new("P", (2, 2)).save(path, format="PNG")
    rc = cli.main(["inspect", str(path)])
    assert rc == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["status"] == "abstained"
    assert error["error"] == "UnsupportedImageError"


def test_cli_invalid_background_and_missing_file(tmp_path, capsys):
    path = tmp_path / "image.png"
    path.write_bytes(_png_bytes())
    rc = cli.main(["composite", str(path), "--background", "1,2"])
    assert rc == 2
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"] == "ValueError"
    rc = cli.main(["inspect", str(tmp_path / "missing.png")])
    assert rc == 2
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"] == "FileNotFoundError"


def test_cli_corrupt_bytes_abstain(monkeypatch, capsys):
    class _Stdin:
        def __init__(self, data):
            self.buffer = io.BytesIO(data)

    monkeypatch.setattr("sys.stdin", _Stdin(b"not an image"))
    rc = cli.main(["decode", "-"])
    assert rc == 2
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"] == "AmbiguousImageError"
