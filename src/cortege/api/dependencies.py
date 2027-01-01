"""What the routes get from the service."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from .. import catalog
from ..access import Gate, Throttle
from ..meter import Meter
from ..radio import Radio, Station
from ..scanner import Scanner
from ..settings import Settings


# These are async because FastAPI would run other functions in a thread.
async def settings(request: Request) -> Settings:
    return request.app.state.settings


async def radio(request: Request) -> Radio:
    return request.app.state.radio


async def scanner(request: Request) -> Scanner:
    return request.app.state.scanner


async def meter(request: Request) -> Meter:
    return request.app.state.meter


async def gate(request: Request) -> Gate:
    return request.app.state.gate


async def throttle(request: Request) -> Throttle:
    return request.app.state.throttle


AppSettings = Annotated[Settings, Depends(settings)]
AppRadio = Annotated[Radio, Depends(radio)]
AppScanner = Annotated[Scanner, Depends(scanner)]
AppMeter = Annotated[Meter, Depends(meter)]
AppGate = Annotated[Gate, Depends(gate)]
AppThrottle = Annotated[Throttle, Depends(throttle)]


def database(settings: AppSettings) -> Iterator[sqlite3.Connection]:
    # The request may be handled in one thread and closed in another.
    con = catalog.connect(settings.database, any_thread=True)
    try:
        yield con
    finally:
        con.close()


Database = Annotated[sqlite3.Connection, Depends(database)]


def station(radio: AppRadio, channel: str) -> Station:
    if (found := radio.stations.get(channel)) is None:
        raise HTTPException(404, "no such channel")
    return found


OnAir = Annotated[Station, Depends(station)]
