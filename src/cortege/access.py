"""Who may do what: the check of every request."""

import contextlib
import ipaddress
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request

from . import accounts, catalog
from .accounts import Account, Role, Session
from .radio import Radio

COOKIE = "cortege"


class Access(Enum):
    """Who may use a route."""

    ANYONE = auto()
    LISTENER = auto()  # every account, and everyone while any channel is open
    CHANNEL = auto()  # every account, and everyone if the channel is open
    STREAM = auto()  # the same, and every token for listening
    ACCOUNT = auto()
    EDITOR = auto()  # accounts that can use the studio, admins included
    ADMIN = auto()


def allow[F: Callable[..., object]](access: Access) -> Callable[[F], F]:
    """Mark the function of a route. Without a mark the route is for editors."""

    def mark(function: F) -> F:
        setattr(function, "access", access)  # noqa: B010
        return function

    return mark


class Gate:
    """Checks every request to a route. Files of the web pages are not checked: they
    have no data in them.

    A browser sends the cookie of a session. A program sends a token for editing in the
    header Authorization; it can do what its account can, except for what belongs to an
    account or needs an admin. A token for listening is a part of the address, because
    players can send nothing else, and is only good for the streams.
    """

    def __init__(self, radio: Radio) -> None:
        self.radio = radio

    def __call__(self, request: Request) -> None:
        access = getattr(request.scope["endpoint"], "access", Access.EDITOR)
        state = request.state
        state.session = state.token = None
        # A browser may send a password for the proxy here, which is no business of ours.
        scheme, _, secret = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer":
            state.account = self._program(secret.strip())
            if access in (Access.ACCOUNT, Access.ADMIN):
                raise HTTPException(403, "this cannot be done with a token")
        else:
            state.session = self._session(request)
            state.account = state.session and state.session.account
        if access is Access.ANYONE:
            return
        if access is Access.STREAM and (token := self._token(request)):
            state.token = token
        elif state.account is None:
            if not self._open(access, request):
                raise HTTPException(401, "not signed in")
        elif access is Access.EDITOR and not state.account.edits:
            raise HTTPException(403, "this account may only listen")
        elif access is Access.ADMIN and not state.account.manages:
            raise HTTPException(403, "only an admin may do this")

    def _program(self, secret: str) -> Account:
        with contextlib.closing(catalog.connect(self.radio.database)) as con:
            found = accounts.token_account(con, secret, Role.EDIT)
        if found is None:
            raise HTTPException(401, "this is not a valid token for editing")
        return found

    def _session(self, request: Request) -> Session | None:
        if (secret := request.cookies.get(COOKIE)) is None:
            return None
        with contextlib.closing(catalog.connect(self.radio.database)) as con:
            return accounts.session(con, secret)

    def _token(self, request: Request) -> str | None:
        """The token in the address, if it is valid."""
        if (token := request.query_params.get("token")) is None:
            return None
        with contextlib.closing(catalog.connect(self.radio.database)) as con:
            return token if accounts.token_account(con, token, Role.LISTEN) else None

    def _open(self, access: Access, request: Request) -> bool:
        stations = self.radio.stations
        if access is Access.LISTENER:
            return any(s.channel.open for s in stations.values())
        if access in (Access.CHANNEL, Access.STREAM):
            station = stations.get(request.path_params["channel"])
            return station is not None and station.channel.open
        return False

    def lets_in(self, request: Request) -> bool:
        """Check a request again that is still being answered."""
        try:
            self(request)
        except HTTPException:
            return False
        return True


def signed_in(request: Request) -> Session | None:
    return request.state.session


def known_account(request: Request) -> Account | None:
    return request.state.account


def used_token(request: Request) -> str | None:
    return request.state.token


def own_session(request: Request) -> Session:
    if (session := signed_in(request)) is None:
        raise HTTPException(401, "not signed in")
    return session


Visitor = Annotated[Session | None, Depends(signed_in)]
Caller = Annotated[Account | None, Depends(known_account)]
UsedToken = Annotated[str | None, Depends(used_token)]
OwnSession = Annotated[Session, Depends(own_session)]


def from_elsewhere(request: Request) -> bool:
    """Whether another web site makes the browser send a request that changes something."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return False
    if site := request.headers.get("sec-fetch-site"):
        return site not in ("same-origin", "none")
    # Browsers send Sec-Fetch-Site only over HTTPS and to the same computer.
    if (origin := request.headers.get("origin")) is None:
        return False
    return urlsplit(origin).netloc != request.headers.get("host")


@dataclass
class _Failures:
    tries: list[tuple[float, str]] = field(default_factory=list)  # when, which account
    until: float = 0.0  # when the next attempt is allowed


class Throttle:
    """Makes an address wait after failed attempts, longer each time.

    Counted by address and not by account: otherwise anyone could keep the owner of an
    account from signing in.
    """

    FREE = 5  # attempts without waiting
    FIRST = 30.0  # seconds
    LONGEST = 3600.0
    FORGET = 86400.0

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failures: dict[str, _Failures] = {}
        self._lock = threading.Lock()

    def attempt(self, address: str, account: str) -> float:
        """Return how many seconds the address has to wait. If that is 0, the attempt
        counts as failed until success() is called, so that many at the same time do
        not get through."""
        now = self._clock()
        with self._lock:
            self._forget(now - self.FORGET)
            found = self._failures.setdefault(network(address), _Failures())
            if found.until > now:
                return found.until - now
            found.tries.append((now, account))
            if (more := len(found.tries) - self.FREE) >= 0:
                found.until = now + min(self.FIRST * 2**more, self.LONGEST)
            return 0.0

    def success(self, address: str, account: str) -> None:
        """Only the failures with this account are forgotten. Otherwise whoever has an
        account could try passwords for the others without waiting."""
        with self._lock:
            if found := self._failures.get(network(address)):
                found.tries = [t for t in found.tries if t[1] != account]
                # The wait began with this attempt, which has not failed after all.
                found.until = 0.0

    def _forget(self, before: float) -> None:
        for found in self._failures.values():
            found.tries = [t for t in found.tries if t[0] > before]
        self._failures = {k: f for k, f in self._failures.items() if f.tries}


def network(address: str) -> str:
    """The address, or for IPv6 the part that a visitor cannot choose."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)
