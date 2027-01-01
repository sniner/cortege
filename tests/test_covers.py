import io
from pathlib import Path

import pytest
from conftest import picture
from PIL import Image, features

from cortege.covers import CoverError, icon, thumbnail


def avif() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(out, "AVIF")
    return out.getvalue()


def overwritten(data: bytes) -> bytes:
    """With the data of the picture itself replaced."""
    begin = data.index(b"mdat") + 4
    return data[:begin] + b"\xff" * (len(data) - begin)


@pytest.mark.skipif(not features.check("avif"), reason="Pillow without AVIF")
def test_damaged_avif(tmp_path: Path) -> None:
    source = tmp_path / "cover.avif"
    source.write_bytes(avif())
    assert thumbnail(source, "good", 96, tmp_path).exists()
    for data in (avif()[:-10], overwritten(avif())):
        with pytest.raises(CoverError, match="not a picture"):
            icon(data)
        source.write_bytes(data)
        with pytest.raises(CoverError, match=r"cover\.avif"):
            thumbnail(source, "bad", 96, tmp_path)


def test_damaged_ppm() -> None:
    with pytest.raises(CoverError, match="not a picture"):
        icon(b"P6 4\x0f 4 255\n" + bytes(48))


def test_picture_that_is_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(CoverError, match="not a picture"):
        icon(picture())
