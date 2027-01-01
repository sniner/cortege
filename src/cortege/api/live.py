"""The streams of the channels."""

import asyncio
import contextlib
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from ..access import Access, UsedToken, allow
from ..sender import ICY_EVERY, with_token
from .channels import LISTENER
from .dependencies import AppGate, OnAir

CHECK_EVERY = 10.0  # seconds between two checks of the listener of an MP3 stream

router = APIRouter()


@router.get("/live/{channel}.mp3")
@allow(Access.STREAM)
async def mp3(station: OnAir, gate: AppGate, request: Request) -> StreamingResponse:
    headers = {"Cache-Control": "no-store", "icy-name": station.channel.id}
    if request.headers.get("icy-metadata") == "1":
        headers["icy-metaint"] = str(ICY_EVERY)
        sound = station.mp3.with_titles()
    else:
        sound = (data async for _, data in station.mp3.listen())
    sound = while_allowed(sound, lambda: gate.lets_in(request))
    return StreamingResponse(sound, media_type="audio/mpeg", headers=headers)


@router.get("/live/{channel}/index.m3u8")
@allow(Access.STREAM)
async def hls(
    station: OnAir,
    token: UsedToken,
    listener: Annotated[str | None, Query(pattern=LISTENER)] = None,
) -> Response:
    """The stream is over for a listener who has left: Safari would go on loading it
    while it is paused."""
    if listener and station.has_left(listener):
        text = station.hls.ending()
    else:
        text = await station.hls.playlist()
    if text is None:
        raise HTTPException(503, "the channel has nothing to play")
    if token:
        text = with_token(text, token)
    return Response(
        text,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/live/{channel}/{name}")
@allow(Access.STREAM)
def segment(station: OnAir, name: str) -> FileResponse:
    if (path := station.hls.file(name)) is None:
        raise HTTPException(404, "no such segment")
    return FileResponse(
        path, media_type="audio/mp4", headers={"Cache-Control": "max-age=60"}
    )


async def while_allowed(
    sound: AsyncGenerator[bytes], allowed: Callable[[], bool]
) -> AsyncIterator[bytes]:
    """End a stream when its listener is signed out or the account is locked."""
    check = time.monotonic() + CHECK_EVERY
    async with contextlib.aclosing(sound) as chunks:
        async for data in chunks:
            if time.monotonic() > check:
                if not await asyncio.to_thread(allowed):
                    return
                check = time.monotonic() + CHECK_EVERY
            yield data
