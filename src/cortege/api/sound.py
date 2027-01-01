"""Listening to tracks in the studio, outside of a channel."""

import re
from collections.abc import Generator
from itertools import chain
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from ..listen import Excerpt, excerpt
from ..segue import Blending
from .dependencies import AppSettings, Database

RANGE_RE = re.compile(r"bytes=(?=.*\d)(\d*)-(\d*)")

router = APIRouter()


@router.get("/api/albums/{album}/tracks/{track}/audio")
def sound(
    con: Database, settings: AppSettings, request: Request, album: str, track: str
) -> Response:
    """A track on its own as WAV, with the volume it has in a channel."""
    return wav(request, excerpt(con, settings.library, [f"{album}/{track}"]))


@router.get("/api/transition")
def change(
    con: Database,
    settings: AppSettings,
    request: Request,
    one: str,
    two: str,
    seconds: Annotated[float, Query(ge=1, le=60)] = 15,
    blend: Blending = Blending.NORMAL,
) -> Response:
    """The change from one track to another as in a channel: the last seconds of the
    one and the first of the other, as WAV. A track is named as in a playlist, and
    blend is that of the playlist."""
    sound = excerpt(con, settings.library, [one, two], seconds, blend)
    return wav(request, sound)


def wav(request: Request, sound: Excerpt) -> Response:
    """The part of the file that the browser wants."""
    first, end, status = 0, sound.size, 200
    if found := RANGE_RE.fullmatch(request.headers.get("range", "")):
        begin, last = found.groups()
        first = int(begin) if begin else max(sound.size - int(last), 0)
        end = min(int(last) + 1, sound.size) if begin and last else sound.size
        status = 206
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    if first >= end:
        headers["Content-Range"] = f"bytes */{sound.size}"
        return Response(status_code=416, headers=headers)
    if status == 206:
        headers["Content-Range"] = f"bytes {first}-{end - 1}/{sound.size}"
    headers["Content-Length"] = str(end - first)
    return Sound(sound.read(first, end), status, headers)


class Sound(StreamingResponse):
    """Stops the decoder as soon as the browser wants no more, which it does often."""

    def __init__(
        self, data: Generator[bytes], status: int, headers: dict[str, str]
    ) -> None:
        begin = next(data)  # raises NotPlayable while there is no response yet
        super().__init__(chain([begin], data), status, headers, "audio/wav")
        self._data = data

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._data.close()
