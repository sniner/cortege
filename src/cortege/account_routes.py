"""The part of the REST API for signing in and for one's own account."""

import contextlib
import math
import re
import sqlite3
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import accounts, catalog
from .access import COOKIE, Access, Caller, OwnSession, Throttle, Visitor, allow
from .accounts import Account, Role, Session, Token

# The service decides when a session ends; browsers allow no more than this.
COOKIE_AGE = 400 * 86400  # seconds
# The first that is found counts: most browsers also name those they descend from.
BROWSERS = (
    ("Edge", r"Edg"),
    ("Opera", r"OPR/"),
    ("Firefox", r"Firefox/|FxiOS/"),
    ("Chrome", r"Chrome/|CriOS/"),
    ("Safari", r"Safari/"),
)
SYSTEMS = (
    ("iPhone", r"iPhone"),
    ("iPad", r"iPad"),
    ("Android", r"Android"),
    ("Windows", r"Windows"),
    ("Mac", r"Macintosh"),
    ("Linux", r"Linux"),
)


class Login(BaseModel):
    name: str = Field(max_length=200)
    password: str = Field(max_length=accounts.MAX_PASSWORD)


class Me(BaseModel):
    name: str
    role: Role


class Welcome(BaseModel):
    me: Me | None  # None: not signed in
    empty: bool  # there are no accounts yet


class NewPassword(BaseModel):
    current: str = Field(max_length=accounts.MAX_PASSWORD)
    new: str


class SessionItem(BaseModel):
    id: int
    device: str
    used: float  # Unix time
    current: bool  # the one this request belongs to


class NewToken(BaseModel):
    name: str = Field(max_length=200)
    role: Role = Role.LISTEN


class TokenItem(BaseModel):
    id: int
    name: str
    role: Role
    secret: str | None  # of a token for editing only in the answer that made it
    created: float  # Unix time
    used: float | None


class AccountItem(BaseModel):
    id: int
    name: str
    role: Role
    locked: bool
    created: float  # Unix time
    used: float | None
    own: bool  # the account that sends the request


class NewAccount(BaseModel):
    name: str = Field(max_length=200)
    password: str
    role: Role = Role.LISTEN


class ChangedAccount(BaseModel):
    """What is left out stays as it is."""

    role: Role | None = None
    locked: bool | None = None
    password: str | None = None


def account_routes(app: FastAPI, database: Path) -> None:
    throttle = Throttle()

    def connect() -> contextlib.closing[sqlite3.Connection]:
        return contextlib.closing(catalog.connect(database))

    def guarded[T](
        request: Request, name: str, check: Callable[[], T | None]
    ) -> T | None:
        """Check the password of an account, unless there were too many wrong ones from
        the address."""
        address = request.client.host if request.client else ""
        key = accounts.name_key(name)
        if wait := throttle.attempt(address, key):
            raise HTTPException(
                429,
                f"too many attempts, try again in {in_words(wait)}",
                {"Retry-After": str(math.ceil(wait))},
            )
        if found := check():
            throttle.success(address, key)
        return found

    @app.exception_handler(accounts.AccountError)
    def refused(_: Request, e: accounts.AccountError) -> JSONResponse:
        codes = {accounts.NotFound: 404, accounts.Conflict: 409}
        return JSONResponse({"detail": str(e)}, codes.get(type(e), 422))

    @app.get("/api/me")
    @allow(Access.ANYONE)
    def me(caller: Caller) -> Welcome:
        if caller:
            return Welcome(me=who(caller), empty=False)
        with connect() as con:
            return Welcome(me=None, empty=not accounts.any_accounts(con))

    @app.post("/api/login")
    @allow(Access.ANYONE)
    def log_in(request: Request, response: Response, login: Login) -> Me:
        device = device_name(request.headers.get("user-agent", ""))
        with connect() as con:
            found = guarded(
                request,
                login.name,
                lambda: accounts.log_in(con, login.name, login.password, device),
            )
        if found is None:
            raise HTTPException(401, "the name or the password is wrong")
        secret, account = found
        response.set_cookie(
            COOKIE,
            secret,
            max_age=COOKIE_AGE,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
        )
        return who(account)

    @app.post("/api/logout", status_code=204)
    @allow(Access.ANYONE)
    def log_out(visitor: Visitor, response: Response) -> None:
        if visitor:
            with connect() as con:
                accounts.end_session(con, visitor.account.id, visitor.id)
        response.delete_cookie(COOKIE)

    @app.put("/api/account/password", status_code=204)
    @allow(Access.ACCOUNT)
    def change_password(request: Request, own: OwnSession, change: NewPassword) -> None:
        """Signs the account out on all other devices."""
        id = own.account.id
        with connect() as con:
            if not guarded(
                request,
                own.account.name,
                lambda: accounts.has_password(con, id, change.current),
            ):
                # Not 401: whoever sends this is signed in.
                raise HTTPException(422, "the current password is wrong")
            accounts.set_password(con, id, change.new, keep=own.id)

    @app.get("/api/account/sessions")
    @allow(Access.ACCOUNT)
    def sessions(own: OwnSession) -> list[SessionItem]:
        with connect() as con:
            return [
                SessionItem(id=s.id, device=s.device, used=s.used, current=s.id == own.id)
                for s in accounts.sessions(con, own.account.id)
            ]

    @app.delete("/api/account/sessions/{id}", status_code=204)
    @allow(Access.ACCOUNT)
    def end_session(own: OwnSession, id: int) -> None:
        with connect() as con:
            accounts.end_session(con, own.account.id, id)

    @app.get("/api/account/tokens")
    @allow(Access.ACCOUNT)
    def tokens(own: OwnSession, response: Response) -> list[TokenItem]:
        response.headers["Cache-Control"] = "no-store"
        with connect() as con:
            return [token_item(t) for t in accounts.tokens(con, own.account.id)]

    @app.post("/api/account/tokens", status_code=201)
    @allow(Access.ACCOUNT)
    def add_token(own: OwnSession, new: NewToken) -> TokenItem:
        with connect() as con:
            return token_item(accounts.add_token(con, own.account.id, new.name, new.role))

    @app.delete("/api/account/tokens/{id}", status_code=204)
    @allow(Access.ACCOUNT)
    def delete_token(own: OwnSession, id: int) -> None:
        with connect() as con:
            accounts.delete_token(con, own.account.id, id)

    @app.get("/api/accounts")
    @allow(Access.ADMIN)
    def all_accounts(own: OwnSession) -> list[AccountItem]:
        with connect() as con:
            return [account_item(a, own) for a in accounts.accounts(con)]

    @app.post("/api/accounts", status_code=201)
    @allow(Access.ADMIN)
    def add_account(own: OwnSession, new: NewAccount) -> AccountItem:
        with connect() as con:
            return account_item(accounts.add(con, new.name, new.password, new.role), own)

    @app.patch("/api/accounts/{id}")
    @allow(Access.ADMIN)
    def change_account(own: OwnSession, id: int, change: ChangedAccount) -> AccountItem:
        with connect() as con, catalog.transaction(con):
            if change.role is not None:
                accounts.set_role(con, id, change.role)
            if change.password is not None:
                accounts.set_password(con, id, change.password)
            if change.locked is not None:
                (accounts.lock if change.locked else accounts.unlock)(con, id)
            return account_item(accounts.account(con, id), own)

    @app.delete("/api/accounts/{id}", status_code=204)
    @allow(Access.ADMIN)
    def remove_account(id: int) -> None:
        with connect() as con:
            accounts.remove(con, id)


def account_item(account: Account, own: Session) -> AccountItem:
    return AccountItem(
        id=account.id,
        name=account.name,
        role=account.role,
        locked=account.locked,
        created=account.created,
        used=account.used,
        own=account.id == own.account.id,
    )


def token_item(token: Token) -> TokenItem:
    return TokenItem(
        id=token.id,
        name=token.name,
        role=token.role,
        secret=token.secret,
        created=token.created,
        used=token.used,
    )


def who(account: Account) -> Me:
    return Me(name=account.name, role=account.role)


def in_words(seconds: float) -> str:
    if seconds <= 90:
        return f"{math.ceil(seconds)} seconds"
    return f"{math.ceil(seconds / 60)} minutes"


def device_name(agent: str) -> str:
    """What a user knows the browser by, for example Safari on iPhone."""

    def first(names: tuple[tuple[str, str], ...]) -> str | None:
        return next((name for name, sign in names if re.search(sign, agent)), None)

    parts = [part for part in (first(BROWSERS), first(SYSTEMS)) if part]
    return " on ".join(parts) or "Unknown device"
