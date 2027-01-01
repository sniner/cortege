"""Accounts, their sessions and their tokens in the database."""

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
import unicodedata
from dataclasses import dataclass, replace
from enum import StrEnum

from . import catalog

MAX_NAME = 80  # characters
MIN_PASSWORD = 8
MAX_PASSWORD = 1000
SESSION_DAYS = 90  # since it was used last
USED_EVERY = 300  # seconds between two updates of when something was used

COST, BLOCK, PARALLEL = 2**16, 8, 1
# scrypt needs 64 MB for each password, and anyone can make the service check one.
_checks = threading.BoundedSemaphore(2)


class Role(StrEnum):
    LISTEN = "listen"
    EDIT = "edit"  # may also use the studio
    ADMIN = "admin"  # may also manage accounts, open channels and update the library


class AccountError(Exception):
    """An account or a token cannot be stored or changed; the message says why."""


class NotFound(AccountError):
    """There is no such account, session or token."""


class Conflict(AccountError):
    """The change does not go together with what is stored."""


@dataclass(frozen=True)
class Account:
    id: int
    name: str
    role: Role
    locked: bool
    created: float  # Unix time, as all times here
    used: float | None  # last use of a session or a token

    @property
    def edits(self) -> bool:
        return self.role in (Role.EDIT, Role.ADMIN)

    @property
    def manages(self) -> bool:
        return self.role is Role.ADMIN


@dataclass(frozen=True)
class Session:
    id: int
    account: Account
    device: str
    created: float
    used: float


@dataclass(frozen=True)
class Token:
    id: int
    name: str
    role: Role  # LISTEN or EDIT
    secret: str | None  # None: only known when the token is made
    created: float
    used: float | None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    found = _scrypt(password, salt, COST, BLOCK, PARALLEL)
    parts = (COST, BLOCK, PARALLEL, _text(salt), _text(found))
    return "scrypt$" + "$".join(map(str, parts))


def matches(password: str, stored: str) -> bool:
    _, cost, block, parallel, salt, wanted = stored.split("$")
    found = _scrypt(
        password,
        base64.b64decode(salt),
        int(cost),
        int(block),
        int(parallel),
    )
    return hmac.compare_digest(found, base64.b64decode(wanted))


def _scrypt(password: str, salt: bytes, cost: int, block: int, parallel: int) -> bytes:
    # The same letter can be typed as one character or as two.
    data = unicodedata.normalize("NFKC", password).encode()
    with _checks:
        return hashlib.scrypt(
            data,
            salt=salt,
            n=cost,
            r=block,
            p=parallel,
            maxmem=2 * 128 * cost * block + 2**20,
            dklen=32,
        )


def _text(data: bytes) -> str:
    return base64.b64encode(data).decode()


def check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"the password needs at least {MIN_PASSWORD} characters")
    if len(password) > MAX_PASSWORD:
        raise AccountError(f"the password is longer than {MAX_PASSWORD} characters")


def clean_name(name: str) -> str:
    name = " ".join(unicodedata.normalize("NFKC", name).split())
    if not name or len(name) > MAX_NAME or not name.isprintable():
        raise AccountError(f"a name has 1 to {MAX_NAME} characters")
    return name


def name_key(name: str) -> str:
    """Names that differ only in case are the same."""
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def _account(row: sqlite3.Row) -> Account:
    return Account(
        row["id"],
        row["name"],
        Role(row["role"]),
        bool(row["locked"]),
        row["created"],
        row["used"],
    )


def accounts(con: sqlite3.Connection) -> list[Account]:
    rows = con.execute("SELECT * FROM account ORDER BY key")
    return [_account(r) for r in rows]


def any_accounts(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM account LIMIT 1").fetchone() is not None


def account(con: sqlite3.Connection, id: int) -> Account:
    row = con.execute("SELECT * FROM account WHERE id = ?", [id]).fetchone()
    if row is None:
        raise NotFound("there is no such account")
    return _account(row)


def find(con: sqlite3.Connection, name: str) -> Account:
    row = con.execute("SELECT id FROM account WHERE key = ?", [name_key(name)]).fetchone()
    if row is None:
        raise NotFound(f"there is no account {name!r}")
    return account(con, row["id"])


def add(con: sqlite3.Connection, name: str, password: str, role: Role) -> Account:
    name = clean_name(name)
    check_password(password)
    try:
        cursor = con.execute(
            "INSERT INTO account (name, key, password, role, created) "
            "VALUES (?, ?, ?, ?, ?)",
            [name, name_key(name), hash_password(password), role, time.time()],
        )
    except sqlite3.IntegrityError:
        raise Conflict(f"there is an account {name!r} already") from None
    assert cursor.lastrowid is not None
    return account(con, cursor.lastrowid)


def set_password(
    con: sqlite3.Connection, id: int, password: str, *, keep: int | None = None
) -> None:
    """Ends all sessions of the account except keep. Its tokens stay valid."""
    check_password(password)
    hashed = hash_password(password)
    with catalog.transaction(con):
        if not con.execute(
            "UPDATE account SET password = ? WHERE id = ?", [hashed, id]
        ).rowcount:
            raise NotFound("there is no such account")
        con.execute("DELETE FROM session WHERE account = ? AND id IS NOT ?", [id, keep])


def set_role(con: sqlite3.Connection, id: int, role: Role) -> None:
    with catalog.transaction(con):
        if role is not Role.ADMIN:
            _keep_an_admin(con, id)
        if not con.execute(
            "UPDATE account SET role = ? WHERE id = ?", [role, id]
        ).rowcount:
            raise NotFound("there is no such account")


def lock(con: sqlite3.Connection, id: int) -> None:
    """End the sessions of the account and refuse new ones and its tokens."""
    with catalog.transaction(con):
        _keep_an_admin(con, id)
        con.execute("UPDATE account SET locked = 1 WHERE id = ?", [id])
        con.execute("DELETE FROM session WHERE account = ?", [id])


def unlock(con: sqlite3.Connection, id: int) -> None:
    if not con.execute("UPDATE account SET locked = 0 WHERE id = ?", [id]).rowcount:
        raise NotFound("there is no such account")


def remove(con: sqlite3.Connection, id: int) -> None:
    """Delete the account with its sessions and tokens."""
    with catalog.transaction(con):
        _keep_an_admin(con, id)
        con.execute("DELETE FROM account WHERE id = ?", [id])


def _keep_an_admin(con: sqlite3.Connection, id: int) -> None:
    """Raise Conflict if nobody could manage the accounts without this one."""
    changed = account(con, id)
    others = con.execute(
        "SELECT 1 FROM account WHERE role = ? AND NOT locked AND id != ? LIMIT 1",
        [Role.ADMIN, id],
    ).fetchone()
    if changed.manages and not changed.locked and others is None:
        raise Conflict(f"{changed.name} is the only admin, add another one first")


_nobody = ""


def log_in(
    con: sqlite3.Connection, name: str, password: str, device: str
) -> tuple[str, Account] | None:
    """Start a session and return its secret, or None if the name or the password is
    wrong or the account is locked."""
    global _nobody
    row = con.execute(
        "SELECT id, password, locked FROM account WHERE key = ?", [name_key(name)]
    ).fetchone()
    if row is None:
        # An answer without the time for the check would tell that there is no such name.
        _nobody = _nobody or hash_password(secrets.token_hex())
        matches(password[:MAX_PASSWORD], _nobody)
        return None
    if not matches(password[:MAX_PASSWORD], row["password"]) or row["locked"]:
        return None
    secret = secrets.token_urlsafe(32)
    now = time.time()
    with catalog.transaction(con):
        con.execute("DELETE FROM session WHERE used < ?", [now - SESSION_DAYS * 86400])
        # The account may have been changed while the password was checked.
        if not con.execute(
            "INSERT INTO session (account, hash, device, created, used) "
            "SELECT id, ?, ?, ?, ? FROM account "
            "WHERE id = ? AND password = ? AND NOT locked",
            [_hash(secret), device, now, now, row["id"], row["password"]],
        ).rowcount:
            return None
        con.execute("UPDATE account SET used = ? WHERE id = ?", [now, row["id"]])
    return secret, account(con, row["id"])


def has_password(con: sqlite3.Connection, id: int, password: str) -> bool:
    row = con.execute("SELECT password FROM account WHERE id = ?", [id]).fetchone()
    return row is not None and matches(password[:MAX_PASSWORD], row["password"])


def session(con: sqlite3.Connection, secret: str) -> Session | None:
    """The session, if it is still valid, and note that it was used."""
    now = time.time()
    row = con.execute(
        "SELECT s.* FROM session s JOIN account a ON a.id = s.account "
        "WHERE s.hash = ? AND s.used >= ? AND NOT a.locked",
        [_hash(secret), now - SESSION_DAYS * 86400],
    ).fetchone()
    if row is None:
        return None
    if now - row["used"] > USED_EVERY:
        _note_use(con, "session", row, now)
    return _session(row, account(con, row["account"]))


def sessions(con: sqlite3.Connection, id: int) -> list[Session]:
    """The sessions of an account, the one used last first."""
    owner = account(con, id)
    rows = con.execute(
        "SELECT * FROM session WHERE account = ? AND used >= ? ORDER BY used DESC, id",
        [id, time.time() - SESSION_DAYS * 86400],
    )
    return [_session(r, owner) for r in rows]


def _session(row: sqlite3.Row, owner: Account) -> Session:
    return Session(row["id"], owner, row["device"], row["created"], row["used"])


def end_session(con: sqlite3.Connection, id: int, session: int) -> None:
    con.execute("DELETE FROM session WHERE account = ? AND id = ?", [id, session])


def _note_use(con: sqlite3.Connection, table: str, row: sqlite3.Row, now: float) -> None:
    with catalog.transaction(con):
        con.execute(f"UPDATE {table} SET used = ? WHERE id = ?", [now, row["id"]])
        con.execute("UPDATE account SET used = ? WHERE id = ?", [now, row["account"]])


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def add_token(
    con: sqlite3.Connection, id: int, name: str, role: Role = Role.LISTEN
) -> Token:
    """Make a token. One for editing can only be read from what is returned here."""
    name = clean_name(name)
    if role is Role.ADMIN:
        raise AccountError("a token cannot manage accounts")
    if role is Role.EDIT and not account(con, id).edits:
        raise AccountError("this account may only listen, and so can its tokens")
    # The beginning tells people and scanners for secrets what they have found.
    secret = f"cortege-edit-{secrets.token_urlsafe(32)}"
    if role is Role.LISTEN:
        secret = secrets.token_urlsafe(24)
    try:
        cursor = con.execute(
            "INSERT INTO token (account, name, role, secret, created) "
            "VALUES (?, ?, ?, ?, ?)",
            [id, name, role, _stored(secret, role), time.time()],
        )
    except sqlite3.IntegrityError:
        account(con, id)
        raise Conflict(f"there is a token {name!r} already") from None
    row = con.execute("SELECT * FROM token WHERE id = ?", [cursor.lastrowid]).fetchone()
    return replace(_token(row), secret=secret)


def _stored(secret: str, role: Role) -> str:
    return secret if role is Role.LISTEN else _hash(secret)


def tokens(con: sqlite3.Connection, id: int) -> list[Token]:
    rows = con.execute(
        "SELECT * FROM token WHERE account = ? ORDER BY name COLLATE NOCASE", [id]
    )
    return [_token(r) for r in rows]


def _token(row: sqlite3.Row) -> Token:
    role = Role(row["role"])
    return Token(
        row["id"],
        row["name"],
        role,
        row["secret"] if role is Role.LISTEN else None,
        row["created"],
        row["used"],
    )


def delete_token(con: sqlite3.Connection, id: int, token: int) -> None:
    if not con.execute(
        "DELETE FROM token WHERE account = ? AND id = ?", [id, token]
    ).rowcount:
        raise NotFound("there is no such token")


def token_account(con: sqlite3.Connection, secret: str, role: Role) -> Account | None:
    """The account a token of this role belongs to, if both are valid, and note that it
    was used."""
    row = con.execute(
        "SELECT t.id, t.account, t.used FROM token t JOIN account a ON a.id = t.account "
        "WHERE t.secret = ? AND t.role = ? AND NOT a.locked",
        [_stored(secret, role), role],
    ).fetchone()
    if row is None:
        return None
    now = time.time()
    if now - (row["used"] or 0) > USED_EVERY:
        _note_use(con, "token", row, now)
    return account(con, row["account"])
