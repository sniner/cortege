"""The answers to exceptions that the routes do not handle themselves."""

from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .. import accounts, stations
from ..listen import NotPlayable
from ..playlist import PlaylistError

CODES: dict[type[Exception], int] = {
    accounts.AccountError: 422,
    accounts.NotFound: 404,
    accounts.Conflict: 409,
    stations.StationError: 422,
    stations.NotFound: 404,
    stations.Conflict: 409,
    PlaylistError: 422,
    NotPlayable: 404,
}


def add_error_handlers(app: FastAPI) -> None:
    for error, code in CODES.items():
        app.add_exception_handler(error, answer_with(code))


def answer_with(code: int) -> Callable[[Request, Exception], JSONResponse]:
    def answer(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, code)

    return answer
