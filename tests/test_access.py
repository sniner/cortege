import asyncio
import re
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import pytest
from conftest import PASSWORD, Library, sign_in
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

from cortege import accounts, stations
from cortege.access import COOKIE, Throttle
from cortege.accounts import Role
from cortege.api import live
from cortege.api.accounts import device_name
from cortege.api.live import while_allowed
from cortege.service import create_app
from cortege.settings import Settings


@pytest.fixture
def client(library: Library, tmp_path: Path) -> Iterator[TestClient]:
    """Two channels, and nobody is signed in."""
    library.add("Band/One", "a", ["A1", "A2"])
    library.scan()
    for name in ("Evening", "Morning"):
        playlist = stations.save_playlist(library.con, name, stations.in_order(["a/1"]))
        stations.put_on_air(library.con, playlist)
    settings = Settings(library.root, library.data, tmp_path / "cache", None, False)
    with TestClient(create_app(settings)) as client:
        yield client


def routes(client: TestClient) -> list[tuple[str, str]]:
    app = client.app
    assert isinstance(app, FastAPI)
    values = {"channel": "evening", "listener": "12345678", "name": "1.m4s", "id": "99"}
    found = []
    described = set(app.openapi()["paths"])
    for route in iter_route_contexts(app.routes):
        if route.path and route.methods:
            path = route.path
            described.discard(path)
            for name in re.findall(r"{(\w+)}", path):
                path = path.replace(f"{{{name}}}", values.get(name, "1"))
            found += [(method, path) for method in sorted(route.methods)]
    assert not described, "these were not found"
    return found


ANYONE = {("GET", "/api/me"), ("POST", "/api/login"), ("POST", "/api/logout")}
ACCOUNT = {
    ("PUT", "/api/account/password"),
    ("GET", "/api/account/sessions"),
    ("DELETE", "/api/account/sessions/99"),
    ("GET", "/api/account/tokens"),
    ("POST", "/api/account/tokens"),
    ("DELETE", "/api/account/tokens/99"),
}
LISTENERS = {
    ("GET", "/api/channels"),
    ("GET", "/api/channels/evening"),
    ("GET", "/api/playlists/99/icon/1"),
    ("PUT", "/api/channels/evening/listeners/12345678"),
    ("DELETE", "/api/channels/evening/listeners/12345678"),
    ("GET", "/api/covers/1/1"),
    ("GET", "/live/evening.mp3"),
    ("GET", "/live/evening/index.m3u8"),
    ("GET", "/live/evening/1.m4s"),
}
ADMIN = {
    ("PUT", "/api/channels/evening/open"),
    ("GET", "/api/accounts"),
    ("POST", "/api/accounts"),
    ("PATCH", "/api/accounts/99"),
    ("DELETE", "/api/accounts/99"),
    ("POST", "/api/library/update"),
    ("POST", "/api/library/scan/allow-missing"),
}
# These would go on, or start ffmpeg.
STREAMS = {("GET", "/live/evening.mp3"), ("GET", "/live/evening/index.m3u8")}


def open_channel(client: TestClient, library: Library, open: bool) -> None:
    if not accounts.any_accounts(library.con):
        accounts.add(library.con, "Ada", PASSWORD, Role.ADMIN)
    client.post("/api/login", json={"name": "Ada", "password": PASSWORD})
    assert client.put("/api/channels/evening/open", json={"on": open}).status_code == 204
    assert client.get("/api/channels").json()[0]["open"] is open
    client.post("/api/logout")


def test_nothing_without_an_account(client: TestClient) -> None:
    found = routes(client)
    assert len(found) > 30 and set(found) > ANYONE | LISTENERS | ACCOUNT
    for method, path in set(found) - ANYONE:
        assert client.request(method, path).status_code == 401, (method, path)
    assert ("GET", "/openapi.json") in found
    for path in ("/docs", "/redoc"):
        assert client.get(path).status_code == 404


def test_listeners_can_only_listen(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Bob", Role.LISTEN)
    for method, path in set(routes(client)) - ANYONE - STREAMS:
        status = client.request(method, path).status_code
        allowed = (method, path) in LISTENERS | ACCOUNT
        assert (status == 403) != allowed, (method, path)
    assert [c["id"] for c in client.get("/api/channels").json()] == ["evening", "morning"]


def test_editors_do_not_manage(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Eve", Role.EDIT)
    found = set(routes(client))
    assert found > ADMIN
    for method, path in found - ANYONE - STREAMS:
        status = client.request(method, path).status_code
        assert (status == 403) == ((method, path) in ADMIN), (method, path)


def test_open_channel(library: Library, client: TestClient) -> None:
    open_channel(client, library, True)
    for method, path in LISTENERS - STREAMS:
        assert client.request(method, path).status_code != 401, (method, path)
        other = path.replace("evening", "morning")
        if other != path:
            assert client.request(method, other).status_code == 401, (method, other)
    assert client.get("/api/playlists").status_code == 401
    assert [c["id"] for c in client.get("/api/channels").json()] == ["evening"]
    open_channel(client, library, False)
    assert client.get("/api/channels/evening").status_code == 401


def test_sign_in_and_out(library: Library, client: TestClient) -> None:
    assert client.get("/api/me").json() == {"me": None, "empty": True}
    sign_in(client, library, "Ada", Role.ADMIN)
    assert client.get("/api/me").json()["me"] == {"name": "Ada", "role": "admin"}
    assert client.get("/api/playlists").status_code == 200
    secret = client.cookies[COOKIE]
    assert client.post("/api/logout").status_code == 204
    assert client.get("/api/me").json() == {"me": None, "empty": False}
    # The session has ended, not only the cookie is gone.
    client.cookies.set(COOKIE, secret)
    assert client.get("/api/playlists").status_code == 401


def test_cookie(library: Library, client: TestClient) -> None:
    accounts.add(library.con, "Ada", PASSWORD, Role.ADMIN)
    login = {"name": "Ada", "password": PASSWORD}
    cookie = client.post("/api/login", json=login).headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Secure" not in cookie
    cookie = client.post("https://testserver/api/login", json=login).headers["set-cookie"]
    assert "Secure" in cookie


def test_new_password(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Bob", Role.LISTEN)
    other = accounts.log_in(library.con, "Bob", PASSWORD, "Firefox on Linux")
    assert other
    here, there = client.get("/api/account/sessions").json()
    assert here["current"] != there["current"]
    change = {"current": "wrong", "new": "battery staple"}
    address = "/api/account/password"
    assert client.put(address, json=change).status_code == 422
    change["current"] = PASSWORD
    assert client.put(address, json=change | {"new": "short"}).status_code == 422
    assert client.put(address, json=change).status_code == 204
    [left] = client.get("/api/account/sessions").json()
    assert left["current"]
    assert accounts.session(library.con, other[0]) is None
    assert accounts.log_in(library.con, "Bob", "battery staple", "")


def test_sessions_of_others_stay(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Bob", Role.LISTEN)
    ada = accounts.add(library.con, "Ada", PASSWORD, Role.ADMIN)
    found = accounts.log_in(library.con, "Ada", PASSWORD, "")
    assert found
    [session] = accounts.sessions(library.con, ada.id)
    client.delete(f"/api/account/sessions/{session.id}")
    assert accounts.session(library.con, found[0])


@pytest.mark.parametrize(
    ("agent", "name"),
    [
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1",
            "Safari on iPhone",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0",
            "Edge on Windows",
        ),
        ("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Firefox/140.0", "Firefox on Linux"),
        ("curl/8.7.1", "Unknown device"),
    ],
)
def test_device_name(agent: str, name: str) -> None:
    assert device_name(agent) == name


def test_token_is_only_for_streams(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Bob", Role.LISTEN)
    token = client.post("/api/account/tokens", json={"name": "VLC"}).json()
    assert client.post("/api/account/tokens", json={"name": "VLC"}).status_code == 409
    client.post("/api/logout")
    query = {"token": token["secret"]}
    for method, path in set(routes(client)) - ANYONE - STREAMS:
        # There is no such segment.
        expected = 404 if path.startswith("/live/") else 401
        status = client.request(method, path, params=query).status_code
        assert status == expected, (method, path)
        if expected == 404:
            wrong = client.request(method, path, params={"token": "wrong"})
            assert wrong.status_code == 401
    bob = accounts.find(library.con, "Bob")
    [stored] = accounts.tokens(library.con, bob.id)
    assert stored.used
    accounts.delete_token(library.con, bob.id, stored.id)
    assert client.get("/live/evening/1.m4s", params=query).status_code == 401


def test_accounts(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Ada", Role.ADMIN)
    new = {"name": "Bob", "password": PASSWORD}
    bob = client.post("/api/accounts", json=new).json()
    assert (bob["role"], bob["locked"], bob["used"], bob["own"]) == (
        "listen",
        False,
        None,
        False,
    )
    assert client.post("/api/accounts", json=new).status_code == 409
    assert "password" not in client.get("/api/accounts").text
    address = f"/api/accounts/{bob['id']}"
    assert client.patch(address, json={"role": "edit"}).json()["role"] == "edit"
    assert client.patch(address, json={"locked": True}).json()["locked"]
    # One part is refused, so nothing is changed.
    refused = client.patch(address, json={"role": "listen", "password": "short"})
    assert refused.status_code == 422
    assert client.get("/api/accounts").json()[1]["role"] == "edit"
    [ada] = [a for a in client.get("/api/accounts").json() if a["own"]]
    for change in ({"role": "listen"}, {"locked": True}):
        assert client.patch(f"/api/accounts/{ada['id']}", json=change).status_code == 409
    assert client.delete(f"/api/accounts/{ada['id']}").status_code == 409
    assert client.delete(address).status_code == 204
    assert client.patch(address, json={"locked": False}).status_code == 404


def test_token_for_editing(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Ada", Role.ADMIN)
    make = "/api/account/tokens"
    token = client.post(make, json={"name": "AI", "role": "edit"}).json()
    [listed] = client.get(make).json()
    assert token["secret"] and listed["secret"] is None
    [stored] = library.con.execute("SELECT secret FROM token").fetchone()
    assert stored != token["secret"]
    assert client.post(make, json={"name": "x", "role": "admin"}).status_code == 422
    client.post("/api/logout")

    bearer = {"Authorization": f"Bearer {token['secret']}"}
    for method, path in set(routes(client)) - ANYONE - STREAMS:
        status = client.request(method, path, headers=bearer).status_code
        refused = (method, path) in ADMIN | ACCOUNT
        assert (status == 403) == refused and status != 401, (method, path)
    assert client.get("/api/me", headers=bearer).json()["me"]["name"] == "Ada"
    new = client.post("/api/playlists", json={"name": "By AI"}, headers=bearer)
    assert new.status_code == 201
    # Not in an address, where it would be written to logs, and not its hash.
    query = {"token": token["secret"]}
    assert client.get("/live/evening/1.m4s", params=query).status_code == 401
    for wrong in (stored, "wrong", ""):
        headers = {"Authorization": f"Bearer {wrong}"}
        assert client.get("/api/playlists", headers=headers).status_code == 401

    # It can never do more than its account.
    accounts.add(library.con, "Eve", PASSWORD, Role.ADMIN)
    ada = accounts.find(library.con, "Ada")
    accounts.set_role(library.con, ada.id, Role.LISTEN)
    assert client.get("/api/playlists", headers=bearer).status_code == 403
    with pytest.raises(accounts.AccountError):
        accounts.add_token(library.con, ada.id, "y", Role.EDIT)
    accounts.lock(library.con, ada.id)
    assert client.get("/api/channels", headers=bearer).status_code == 401


def test_token_for_listening_is_not_for_programs(
    library: Library, client: TestClient
) -> None:
    ada = accounts.add(library.con, "Ada", PASSWORD, Role.ADMIN)
    token = accounts.add_token(library.con, ada.id, "VLC")
    headers = {"Authorization": f"Bearer {token.secret}"}
    assert client.get("/api/channels", headers=headers).status_code == 401
    # The password for a proxy does not get in the way of the login.
    login = {"name": "Ada", "password": PASSWORD}
    basic = {"Authorization": "Basic eDp5"}
    assert client.post("/api/login", json=login, headers=basic).status_code == 200
    assert client.get("/api/playlists", headers=basic).status_code == 200


def test_locked_account(library: Library, client: TestClient) -> None:
    sign_in(client, library, "Ada", Role.ADMIN)
    client.post("/api/logout")
    sign_in(client, library, "Eve", Role.ADMIN)
    accounts.lock(library.con, accounts.find(library.con, "Eve").id)
    assert client.get("/api/playlists").status_code == 401
    wrong = client.post("/api/login", json={"name": "Eve", "password": "wrong"})
    right = client.post("/api/login", json={"name": "Eve", "password": PASSWORD})
    assert wrong.status_code == right.status_code == 401
    assert wrong.json() == right.json()


def test_waiting_after_failures(library: Library, client: TestClient) -> None:
    accounts.add(library.con, "Ada", PASSWORD, Role.ADMIN)
    for _ in range(5):
        login = client.post("/api/login", json={"name": "Ada", "password": "wrong"})
        assert login.status_code == 401
    login = client.post("/api/login", json={"name": "Ada", "password": PASSWORD})
    assert login.status_code == 429
    assert login.json()["detail"] == "too many attempts, try again in 30 seconds"
    assert login.headers["retry-after"] == "30"


def test_throttle() -> None:
    now = 0.0
    throttle = Throttle(lambda: now)

    def attempt(address: str) -> float:
        return throttle.attempt(address, "ada")

    assert [attempt("192.0.2.1") for _ in range(5)] == [0] * 5
    waits = []
    for _ in range(9):
        waits.append(attempt("192.0.2.1"))
        now += waits[-1]
        assert attempt("192.0.2.1") == 0
    assert waits == [30, 60, 120, 240, 480, 960, 1920, 3600, 3600]
    assert attempt("192.0.2.2") == 0, "another address does not wait"
    throttle.success("192.0.2.1", "ada")
    assert [attempt("192.0.2.1") for _ in range(6)] == [0] * 5 + [30]
    # A home has a whole network of IPv6 addresses.
    for i in range(5):
        assert attempt(f"2001:db8::{i}") == 0
    assert attempt("2001:db8::99") == 30
    now += 86400
    assert [attempt("2001:db8::1") for _ in range(5)] == [0] * 5


def test_success_with_one_account_keeps_the_failures_with_others() -> None:
    now = 0.0
    throttle = Throttle(lambda: now)
    waits = []
    for _ in range(8):
        assert throttle.attempt("192.0.2.1", "ada") == 0
        waits.append(throttle.attempt("192.0.2.1", "eve"))
        now += waits[-1]
        if waits[-1]:
            assert throttle.attempt("192.0.2.1", "eve") == 0
        throttle.success("192.0.2.1", "eve")
        # Right after that, the next attempt does not have to wait.
    assert waits == [0, 0, 0, 0, 30, 60, 120, 240]


def test_own_login_does_not_help_to_guess(library: Library, client: TestClient) -> None:
    for name in ("Ada", "Eve"):
        accounts.add(library.con, name, PASSWORD, Role.LISTEN)

    def log_in(name: str, password: str) -> int:
        login = {"name": name, "password": password}
        return client.post("/api/login", json=login).status_code

    # Own mistakes are forgotten, however the name is written.
    assert [log_in("Eve", "wrong") for _ in range(4)] == [401] * 4
    assert log_in("EVE", PASSWORD) == 200
    assert [log_in("Ada", "guess") for _ in range(4)] == [401] * 4
    assert log_in("Eve", PASSWORD) == 200
    assert [log_in("Ada", "guess") for _ in range(2)] == [401, 429]
    assert log_in("Eve", PASSWORD) == 429


@pytest.mark.parametrize(
    ("headers", "refused"),
    [
        ({}, False),
        ({"Origin": "http://testserver"}, False),
        ({"Origin": "http://example.com"}, True),
        ({"Origin": "null"}, True),
        ({"Sec-Fetch-Site": "same-origin", "Origin": "https://radio.example.com"}, False),
        ({"Sec-Fetch-Site": "same-site"}, True),
        ({"Sec-Fetch-Site": "cross-site"}, True),
    ],
)
def test_requests_from_other_sites(
    library: Library, client: TestClient, headers: dict[str, str], refused: bool
) -> None:
    sign_in(client, library, "Ada", Role.ADMIN)
    copy = client.post("/api/playlists/1/copy", headers=headers)
    assert copy.status_code == (403 if refused else 201)
    assert client.get("/api/playlists", headers=headers).status_code == 200


def test_stream_ends_with_the_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "CHECK_EVERY", -1.0)
    closed = False
    answers = iter([True, True, False])

    async def sound() -> AsyncGenerator[bytes]:
        nonlocal closed
        try:
            while True:
                yield b"x"
        finally:
            closed = True

    async def listen() -> int:
        return len([d async for d in while_allowed(sound(), lambda: next(answers))])

    assert asyncio.run(listen()) == 2
    assert closed
