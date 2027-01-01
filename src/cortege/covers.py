"""Covers in the sizes the web pages need."""

import base64
import binascii
import io
import logging
import os
import re
import tempfile
from pathlib import Path

import mutagen.flac
import mutagen.id3
import mutagen.mp4
from mutagen._vorbis import VCommentDict
from PIL import Image, ImageOps
from threnody import TagError, open_audio

SIZES = (96, 320, 800)
ICON = 512
FRONT = 3  # the picture type of a front cover, the same in ID3 and FLAC
KEY_RE = re.compile(r"[0-9a-zA-Z_-]+")
# What Pillow raises for a picture that is damaged or too large. Mostly it is an OSError,
# but the readers for AVIF, PPM and TIFF have others.
UNREADABLE = (
    OSError,
    RuntimeError,
    SyntaxError,
    ValueError,
    Image.DecompressionBombError,
)

log = logging.getLogger(__name__)


class CoverError(Exception):
    """There is no usable picture; the message says why."""


def pictures(path: Path) -> list[tuple[int, bytes]]:
    """Return type and content of the pictures in an audio file."""
    try:
        audio = open_audio(path)
    except TagError as e:
        raise CoverError(str(e)) from e
    if isinstance(audio, mutagen.flac.FLAC):
        return [(p.type, p.data) for p in audio.pictures]
    return tagged(audio.tags)


def tagged(tags: object) -> list[tuple[int, bytes]]:
    """The same for the tags of a file, whatever the format."""
    if isinstance(tags, mutagen.mp4.MP4Tags):
        return [(FRONT, bytes(data)) for data in tags.get("covr") or []]
    if isinstance(tags, mutagen.id3.ID3):
        # The frame classes are made at run time, a type checker does not know them.
        return [(int(f.type), f.data) for f in tags.getall("APIC")]  # pyright: ignore
    if not isinstance(tags, VCommentDict):
        return []
    found = []
    for text in tags.get("metadata_block_picture") or []:
        try:
            picture = mutagen.flac.Picture(base64.b64decode(text))
        except (binascii.Error, mutagen.flac.error):
            continue
        found.append((picture.type, picture.data))
    return found


def embedded(path: Path) -> bytes:
    """Return the front cover in an audio file, or else its first picture."""
    found = pictures(path)
    if not found:
        raise CoverError("no picture in the file")
    return next((data for kind, data in found if kind == FRONT), found[0][1])


def has_embedded(path: Path) -> bool:
    try:
        return bool(pictures(path))
    except (CoverError, OSError):
        return False


def thumbnail(source: Path, key: str, size: int, cache: Path) -> Path:
    """Return source as a JPEG file of at most size by size pixels.

    source is an image or an audio file with a picture in it. key has to change with
    the picture; an existing file with this key and size is returned as it is.
    """
    if not KEY_RE.fullmatch(key):
        raise CoverError(f"{key!r} is not a valid key")
    target = cache / "covers" / key[:2] / f"{key}-{size}.jpg"
    if target.exists():
        return target
    try:
        with Image.open(open_source(source)) as image:
            # Lets the JPEG decoder skip detail that is not needed.
            image.draft("RGB", (size, size))
            small = ImageOps.exif_transpose(image).convert("RGB")
            small.thumbnail((size, size), Image.Resampling.LANCZOS)
    except UNREADABLE as e:
        raise CoverError(f"{source.name}: {e}") from e
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            small.save(f, "JPEG", quality=85, optimize=True, progressive=True)
        Path(name).replace(target)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return target


def icon(data: bytes) -> bytes:
    """Return a picture as a square PNG, cut at the longer sides."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            whole = ImageOps.exif_transpose(image).convert("RGBA")
            small = ImageOps.fit(whole, (ICON, ICON), Image.Resampling.LANCZOS)
    except UNREADABLE as e:
        raise CoverError("this is not a picture that can be read") from e
    out = io.BytesIO()
    small.save(out, "PNG", optimize=True)
    return out.getvalue()


def is_icon(data: bytes) -> bool:
    """Whether this is a picture as icon() returns it."""
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            image.load()
            return image.size == (ICON, ICON)
    except UNREADABLE:
        return False


def open_source(source: Path) -> Path | io.BytesIO:
    is_image = source.suffix.lower() in Image.registered_extensions()
    return source if is_image else io.BytesIO(embedded(source))
