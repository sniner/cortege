"""The web service: the REST API, and the pages that use it."""

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from importlib import resources

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import catalog
from .access import Gate, Throttle, from_elsewhere
from .api import accounts, channels, library, live, playlists, sound
from .api.errors import add_error_handlers
from .meter import Meter
from .radio import Radio
from .scanner import Scanner
from .settings import Settings

API = """The API of a radio station. A program needs a token that can edit, made on the
page /account/, and sends it as `Authorization: Bearer <token>`.

A playlist is a graph without circles. Its nodes are tracks, or other playlists that are
played from start to end. The `track` of a node is the id of the album, a slash, and the
id of the track. The edges lead from `start` through the nodes to `end`; where several
leave a node, chance chooses one by their weight, up to 1. The ids of the nodes are free
to choose within the playlist. An empty playlist has the one edge from `start` to `end`.
"""
# hls.js hands the sound to the browser as a blob.
POLICY = (
    "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
    "frame-ancestors 'none'"
)


def create_app(settings: Settings) -> FastAPI:
    scanner = Scanner(settings.database, settings.library, settings.jobs)
    radio = Radio(settings.database, settings.library, scanner.start)
    meter = Meter(settings.database, settings.library, settings.jobs)

    def scanned() -> None:
        radio.refresh()
        meter.start()

    scanner.finished = scanned
    meter.measured = radio.refresh

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        settings.data.mkdir(parents=True, exist_ok=True)
        catalog.connect(settings.database).close()
        app.state.started = time.time()
        radio.start()
        await asyncio.to_thread(scanner.check)
        if settings.scan_on_start:
            scanner.start()
        daily = settings.scan_at and asyncio.create_task(scanner.daily(settings.scan_at))
        yield
        if daily:
            daily.cancel()
        # The channels first: what was played has to be stored in any case.
        await asyncio.to_thread(radio.stop)
        await asyncio.to_thread(meter.stop)

    gate = Gate(radio)
    app = FastAPI(
        title="cortege",
        description=API,
        lifespan=lifespan,
        openapi_url=None,
        dependencies=[Depends(gate)],
    )
    app.middleware("http")(secure)
    app.state.settings = settings
    app.state.radio = radio
    app.state.scanner = scanner
    app.state.meter = meter
    app.state.gate = gate
    app.state.throttle = Throttle()
    add_error_handlers(app)
    for part in (library, accounts, channels, live, playlists, sound):
        app.include_router(part.router)

    @app.get("/openapi.json", include_in_schema=False)
    def description() -> JSONResponse:
        return JSONResponse(app.openapi())

    pages = resources.files(__package__) / "web"
    app.mount("/", StaticFiles(directory=str(pages), html=True))
    return app


async def secure(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if from_elsewhere(request):
        response: Response = JSONResponse(
            {"detail": "this request comes from another web site"}, 403
        )
    else:
        response = await call_next(request)
    response.headers["Content-Security-Policy"] = POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Without this a browser may keep an old script next to a new page.
    response.headers.setdefault("Cache-Control", "no-cache")
    return response
