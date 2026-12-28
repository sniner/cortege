import sqlite3

import pytest
from conftest import Library

from cortege import accounts
from cortege.accounts import Account, AccountError, Conflict, NotFound, Role

PASSWORD = "correct horse"


@pytest.fixture(autouse=True)
def cheap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(accounts, "COST", 2)


@pytest.fixture
def con(library: Library) -> sqlite3.Connection:
    return library.con


@pytest.fixture
def ada(con: sqlite3.Connection) -> Account:
    return accounts.add(con, "Ada", PASSWORD, Role.EDIT)


def signed_in(con: sqlite3.Connection, account: Account, device: str = "") -> str:
    found = accounts.log_in(con, account.name, PASSWORD, device)
    assert found is not None
    return found[0]


def test_password() -> None:
    stored = accounts.hash_password("Größe 12")
    assert "Größe" not in stored
    assert accounts.matches("Größe 12", stored)
    # As a Mac may send it, with the dots as characters of their own.
    assert accounts.matches("Gro\u0308ße 12", stored)
    assert not accounts.matches("Größe 13", stored)
    assert stored != accounts.hash_password("Größe 12")


def test_log_in(con: sqlite3.Connection, ada: Account) -> None:
    secret = signed_in(con, ada, "Firefox")
    found = accounts.session(con, secret)
    assert found and (found.account.name, found.device) == ("Ada", "Firefox")
    assert accounts.log_in(con, " ada ", PASSWORD, "")
    assert accounts.log_in(con, "Ada", "wrong", "") is None
    assert accounts.log_in(con, "Eve", PASSWORD, "") is None
    assert accounts.session(con, "wrong") is None
    stored = con.execute("SELECT * FROM session").fetchall()
    assert not any(secret in map(str, row) for row in stored)


def test_session_ends_when_it_is_not_used(
    con: sqlite3.Connection, ada: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = signed_in(con, ada)
    now = accounts.time.time()
    day = 86400
    monkeypatch.setattr(accounts.time, "time", lambda: now + 80 * day)
    assert accounts.session(con, secret)
    monkeypatch.setattr(accounts.time, "time", lambda: now + 160 * day)
    assert accounts.session(con, secret)
    monkeypatch.setattr(accounts.time, "time", lambda: now + 251 * day)
    assert accounts.session(con, secret) is None
    assert accounts.sessions(con, ada.id) == []


def test_new_password_ends_the_other_sessions(
    con: sqlite3.Connection, ada: Account
) -> None:
    here, there = signed_in(con, ada), signed_in(con, ada)
    session = accounts.session(con, here)
    assert session
    accounts.set_password(con, ada.id, "battery staple", keep=session.id)
    assert accounts.session(con, here)
    assert accounts.session(con, there) is None
    accounts.set_password(con, ada.id, "battery staple")
    assert accounts.session(con, here) is None


def test_lock(con: sqlite3.Connection, ada: Account) -> None:
    bob = accounts.add(con, "Bob", PASSWORD, Role.LISTEN)
    secret = signed_in(con, bob)
    token = accounts.add_token(con, bob.id, "VLC")
    assert accounts.token_account(con, token.secret) == accounts.account(con, bob.id)
    accounts.lock(con, bob.id)
    assert accounts.session(con, secret) is None
    assert accounts.log_in(con, "Bob", PASSWORD, "") is None
    assert accounts.token_account(con, token.secret) is None
    accounts.unlock(con, bob.id)
    assert accounts.token_account(con, token.secret)
    assert accounts.session(con, secret) is None, "has to sign in again"
    assert signed_in(con, bob)


def test_an_editor_is_left(con: sqlite3.Connection, ada: Account) -> None:
    accounts.add(con, "Bob", PASSWORD, Role.LISTEN)
    eve = accounts.add(con, "Eve", PASSWORD, Role.EDIT)
    accounts.lock(con, eve.id)
    with pytest.raises(Conflict, match="Ada is the only"):
        accounts.remove(con, ada.id)
    with pytest.raises(Conflict):
        accounts.lock(con, ada.id)
    with pytest.raises(Conflict):
        accounts.set_role(con, ada.id, Role.LISTEN)
    accounts.unlock(con, eve.id)
    accounts.set_role(con, ada.id, Role.LISTEN)
    accounts.remove(con, ada.id)
    accounts.set_role(con, eve.id, Role.EDIT)
    assert [a.name for a in accounts.accounts(con)] == ["Bob", "Eve"]


def test_removed_account_takes_its_sessions_and_tokens_along(
    con: sqlite3.Connection, ada: Account
) -> None:
    bob = accounts.add(con, "Bob", PASSWORD, Role.LISTEN)
    secret, token = signed_in(con, bob), accounts.add_token(con, bob.id, "VLC")
    accounts.remove(con, bob.id)
    assert accounts.session(con, secret) is None
    assert accounts.token_account(con, token.secret) is None


def test_tokens(con: sqlite3.Connection, ada: Account) -> None:
    bob = accounts.add(con, "Bob", PASSWORD, Role.LISTEN)
    token = accounts.add_token(con, ada.id, " Kitchen  radio ")
    assert (token.name, token.used) == ("Kitchen radio", None)
    with pytest.raises(Conflict):
        accounts.add_token(con, ada.id, "Kitchen radio")
    accounts.add_token(con, bob.id, "Kitchen radio")
    accounts.token_account(con, token.secret)
    assert accounts.tokens(con, ada.id)[0].used
    with pytest.raises(NotFound):
        accounts.delete_token(con, bob.id, token.id)
    accounts.delete_token(con, ada.id, token.id)
    assert accounts.token_account(con, token.secret) is None


@pytest.mark.parametrize(
    ("name", "password"),
    [("", PASSWORD), ("  ", PASSWORD), ("x" * 81, PASSWORD), ("a\x00b", PASSWORD),
     ("Bob", "short"), ("Bob", "x" * 1001)],
)  # fmt: skip
def test_what_is_refused(con: sqlite3.Connection, name: str, password: str) -> None:
    with pytest.raises(AccountError):
        accounts.add(con, name, password, Role.LISTEN)
