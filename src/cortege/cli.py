"""Command line interface."""

import argparse
import contextlib
import getpass
import ipaddress
import logging
import os
import shlex
import shutil
import sqlite3
import sys
from collections.abc import Callable
from datetime import datetime, time
from pathlib import Path

import uvicorn
from threnody import LibraryError, resolve_only

from . import accounts, catalog, ffmpeg, stations
from .albumfile import NAME
from .describe import Change, describe, files
from .playlist import PlaylistError
from .scan import ScanRefused, scan
from .service import Settings, create_app
from .service import verdict as scan_verdict

log = logging.getLogger("cortege")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cortege",
        description="A radio station for your own music library.",
        epilog="The environment variables CORTEGE_LIBRARY, CORTEGE_DATA, CORTEGE_CACHE, "
        "CORTEGE_HOST, CORTEGE_PORT, CORTEGE_PROXY and CORTEGE_SCAN_AT take the place of "
        "the options with these names.",
    )
    parser.add_argument(
        "--library",
        type=Path,
        default=os.environ.get("CORTEGE_LIBRARY") or None,
        metavar="DIR",
        help="the music library: a folder per artist with a folder per album in it; "
        "needed by every command except 'user'",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="log only problems")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    p = commands.add_parser(
        "describe",
        help=f"write an {NAME} for every album",
        description=(
            f"Write an {NAME} into every album folder that has none, with the titles, "
            "names, dates and genres from the tags of the audio files. In an existing "
            f"{NAME}, only new and renamed files are entered; everything else stays "
            "as it is. Audio files are never changed."
        ),
    )
    p.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="show what would be written, write nothing",
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        metavar="DIR",
        help="write the files below DIR instead of into the library",
    )
    p.add_argument(
        "--only",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="only this folder of the library (relative to it); may be repeated",
    )
    p.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=4,
        help="files read in parallel (default: 4)",
    )
    p = commands.add_parser(
        "scan",
        help="read the library into the database",
        description=(
            f"Read the {NAME} files into the database, and length and format of new "
            "and changed audio files. `cortege serve` does the same on its own; this "
            "command is for a library in which many albums were removed."
        ),
    )
    add_data(p)
    p.add_argument(
        "--allow-missing",
        action="store_true",
        help="accept any number of albums that are gone from the library",
    )
    p = commands.add_parser(
        "import",
        help="make a playlist from a list of files",
        description=(
            "Make a playlist from an M3U file or a text file with one path per line. "
            "The paths are absolute or relative to the library. The tracks are played "
            "in the order of the file."
        ),
    )
    p.add_argument("file", type=Path, metavar="FILE", help="the list, in UTF-8")
    p.add_argument(
        "--name", metavar="NAME", help="name of the playlist (default: that of FILE)"
    )
    p.add_argument(
        "--channel",
        metavar="NAME",
        help="play it on this channel, which is created if there is none of that name",
    )
    p.add_argument(
        "--replace",
        action="store_true",
        help="replace the tracks of an existing playlist of that name",
    )
    p.add_argument(
        "--skip-missing",
        action="store_true",
        help="leave out files that are not in the library",
    )
    add_data_folder(p)
    p = commands.add_parser(
        "serve",
        help="run the web service",
        description=(
            "Run the web service with the channels and the media library. It reads the "
            "library when it starts and once a day. The accounts for it are added with "
            "`cortege user add`. By default it can only be reached from this computer."
        ),
        epilog=(
            "The environment variables CORTEGE_ADMIN_NAME and CORTEGE_ADMIN_PASSWORD, or "
            "CORTEGE_ADMIN_PASSWORD_FILE for a file with the password, name an account "
            "with the role admin. It is added at the start if there is none of that name."
        ),
    )
    add_data(p)
    p.add_argument(
        "--cache",
        type=Path,
        default=os.environ.get("CORTEGE_CACHE") or home("XDG_CACHE_HOME", ".cache"),
        metavar="DIR",
        help="folder for scaled covers, can be deleted at any time (default: %(default)s)",
    )
    p.add_argument(
        "--host",
        default=os.environ.get("CORTEGE_HOST") or "127.0.0.1",
        help="address to listen on (default: %(default)s)",
    )
    p.add_argument(
        "--port",
        type=int,
        default=os.environ.get("CORTEGE_PORT") or 8480,
        help="port to listen on (default: %(default)s)",
    )
    p.add_argument(
        "--proxy",
        type=network,
        action="append",
        metavar="ADDRESS",
        help="address or network of a reverse proxy on another computer, which has to "
        "send X-Forwarded-For and X-Forwarded-Proto; may be repeated "
        "(in CORTEGE_PROXY: separated by spaces)",
    )
    p.add_argument(
        "--scan-at",
        type=clock_time,
        default=os.environ.get("CORTEGE_SCAN_AT") or "04:00",
        metavar="HH:MM",
        help="when to read the library every day, or 'never' (default: %(default)s)",
    )
    add_user_commands(
        commands.add_parser(
            "user",
            help="manage the accounts",
            description="Manage the accounts for the web service.",
        )
    )
    args = parser.parse_args(argv)
    if args.library is None and args.command != "user":
        parser.error(f"{args.command} needs the music library, name it with --library")
    if args.command == "serve" and args.proxy is None:
        try:
            args.proxy = [network(a) for a in os.environ.get("CORTEGE_PROXY", "").split()]
        except argparse.ArgumentTypeError as e:
            parser.error(f"CORTEGE_PROXY: {e}")
    return args


def add_user_commands(parser: argparse.ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="action", required=True, metavar="ACTION")

    def command(name: str, help: str, more: str = "") -> argparse.ArgumentParser:
        text = f"{help[0].upper()}{help[1:]}."
        p = commands.add_parser(name, help=help, description=f"{text} {more}".strip())
        if name != "list":
            p.add_argument("name", metavar="NAME", help="name of the account")
        add_data_folder(p)
        return p

    asks = "The password is asked for, or read from the standard input if that is no terminal."
    p = command("add", "add an account", asks)
    p.add_argument(
        "--role",
        choices=list(accounts.Role),
        default=accounts.Role.LISTEN,
        help="'listen' for the web player only, 'edit' also for the studio, 'admin' also "
        "for managing accounts (default: %(default)s)",
    )
    command("list", "list the accounts")
    command(
        "password",
        "set a new password",
        f"This signs the account out everywhere; its tokens stay valid. {asks}",
    )
    command(
        "lock",
        "lock an account",
        "This signs the account out everywhere and makes its tokens invalid until it is "
        "unlocked.",
    )
    command("unlock", "unlock an account")
    command("remove", "delete an account and its tokens")


def add_data_folder(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data",
        type=Path,
        default=os.environ.get("CORTEGE_DATA") or home("XDG_DATA_HOME", ".local/share"),
        metavar="DIR",
        help="folder for the database (default: %(default)s)",
    )


def add_data(parser: argparse.ArgumentParser) -> None:
    add_data_folder(parser)
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=4,
        help="files read in parallel (default: 4)",
    )


def home(variable: str, default: str) -> Path:
    base = os.environ.get(variable)
    return (Path(base) if base else Path.home() / default) / "cortege"


def network(text: str) -> str:
    try:
        return str(ipaddress.ip_network(text))
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not an address such as 192.0.2.7 or a network such as 192.0.2.0/24"
        ) from None


def clock_time(text: str) -> time | None:
    if text == "never":
        return None
    try:
        return time.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a time such as 04:00"
        ) from None


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    level = logging.WARNING if args.quiet else logging.INFO
    logging.basicConfig(level=level, format="%(message)s", stream=sys.stderr)
    if args.command != "user" and not args.library.is_dir():
        log.error("%s: no such directory, check that the share is mounted", args.library)
        return 2
    commands = {
        "describe": run_describe,
        "scan": run_scan,
        "import": run_import,
        "serve": run_serve,
        "user": run_user,
    }
    try:
        return commands[args.command](args)
    except (OSError, sqlite3.Error, catalog.CatalogError) as e:
        log.error("%s", e)
        return 2


def run_scan(args: argparse.Namespace) -> int:
    args.data.mkdir(parents=True, exist_ok=True)
    last = ""

    def progress(step: str, done: int, total: int) -> None:
        nonlocal last
        if step != last:
            log.info("%s%s", step, f", {total:,} in all" if total else "")
            last = step

    with contextlib.closing(catalog.connect(args.data / catalog.NAME)) as con:
        try:
            result = scan(
                con,
                args.library,
                allow_missing=args.allow_missing,
                jobs=max(1, args.jobs),
                progress=progress,
            )
        except ScanRefused as e:
            log.error("%s", e)
            return 2
    for where, what in result.problems:
        log.warning("%s: %s", where, what)
    print(scan_verdict(result))
    return 1 if result.problems else 0


def run_import(args: argparse.Namespace) -> int:
    name = args.name or args.file.stem
    try:
        lines = args.file.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        log.error("%s is not UTF-8 text, convert it first", args.file)
        return 2
    args.data.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(catalog.connect(args.data / catalog.NAME)) as con:
        if not catalog.totals(con).tracks:
            log.error("the library has not been read yet, run `cortege scan` first")
            return 2
        tracks, unknown = stations.find_paths(con, args.library, lines)
        for path in unknown:
            log.warning("not in the library: %s", path)
        if unknown and not args.skip_missing:
            log.error(
                "%d of %d files are not in the library, nothing was imported; correct "
                "the paths or leave the files out with --skip-missing",
                len(unknown),
                len(unknown) + len(tracks),
            )
            return 2
        try:
            with catalog.transaction(con):
                playlist = stations.save_playlist(
                    con, name, stations.in_order(tracks), replace=args.replace
                )
                if args.channel:
                    known = {c.id: c for c in stations.channels(con, all=True)}
                    if channel := known.get(stations.slug(args.channel)):
                        stations.change_channel(con, channel.id, channel.name, playlist)
                    else:
                        stations.add_channel(con, args.channel, playlist)
        except stations.Conflict as e:
            log.error("%s; choose another --name, or use --replace", e)
            return 2
        except stations.StationError as e:
            log.error("%s", e)
            return 2
        except PlaylistError as e:
            log.error("%s: %s", args.file, e)
            return 2
    text = f"playlist {name}: {files(len(tracks))}"
    print(f"{text}, played on channel {args.channel}" if args.channel else text)
    return 0


def run_user(args: argparse.Namespace) -> int:
    path: Path = args.data / catalog.NAME
    if args.action == "add":
        args.data.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        log.error(
            "there is no database in %s; give the --data of `cortege serve`", args.data
        )
        return 2
    actions: dict[str, Callable[[sqlite3.Connection, argparse.Namespace], str]] = {
        "add": add_user,
        "list": list_users,
        "password": set_password,
        "lock": lock_user,
        "unlock": unlock_user,
        "remove": remove_user,
    }
    with contextlib.closing(catalog.connect(path)) as con:
        try:
            print(actions[args.action](con, args))
        except accounts.AccountError as e:
            log.error("%s", e)
            return 2
    return 0


def add_user(con: sqlite3.Connection, args: argparse.Namespace) -> str:
    # Before the password is typed.
    with contextlib.suppress(accounts.NotFound):
        accounts.find(con, args.name)
        raise accounts.Conflict(
            f"there is an account {args.name!r} already; use `cortege user password` "
            "to give it a new password"
        )
    added = accounts.add(con, args.name, ask_password(), accounts.Role(args.role))
    return f"account {added.name} added in {args.data}, its role is {added.role}"


def list_users(con: sqlite3.Connection, _: argparse.Namespace) -> str:
    found = accounts.accounts(con)
    if not found:
        return "no accounts yet; add one with `cortege user add NAME --role admin`"
    width = max(len(a.name) for a in found)
    return "\n".join(
        f"{a.name:{width}}  {a.role:6}  {'locked' if a.locked else '':6}  {last_used(a)}"
        for a in found
    )


def last_used(account: accounts.Account) -> str:
    if account.used is None:
        return "never used"
    return f"last used {datetime.fromtimestamp(account.used):%Y-%m-%d %H:%M}"


def set_password(con: sqlite3.Connection, args: argparse.Namespace) -> str:
    account = accounts.find(con, args.name)
    accounts.set_password(con, account.id, ask_password())
    text = f"new password for {account.name}, signed out everywhere"
    if account.locked:
        text += f"; still locked, run `cortege user unlock {shlex.quote(account.name)}`"
    return text


def lock_user(con: sqlite3.Connection, args: argparse.Namespace) -> str:
    account = accounts.find(con, args.name)
    accounts.lock(con, account.id)
    return f"{account.name} is locked"


def unlock_user(con: sqlite3.Connection, args: argparse.Namespace) -> str:
    account = accounts.find(con, args.name)
    accounts.unlock(con, account.id)
    return f"{account.name} is not locked"


def remove_user(con: sqlite3.Connection, args: argparse.Namespace) -> str:
    account = accounts.find(con, args.name)
    accounts.remove(con, account.id)
    return f"account {account.name} deleted"


def ask_password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("Password: ")
    accounts.check_password(password)
    if getpass.getpass("Again: ") != password:
        raise accounts.AccountError("the two passwords differ, nothing was changed")
    return password


def add_admin(con: sqlite3.Connection) -> None:
    """Add the account that the environment names, unless it exists. For containers, in
    which it is hard to run a command."""
    name = os.environ.get("CORTEGE_ADMIN_NAME", "")
    password = os.environ.get("CORTEGE_ADMIN_PASSWORD", "")
    if not password and (file := os.environ.get("CORTEGE_ADMIN_PASSWORD_FILE")):
        password = Path(file).read_text(encoding="utf-8").rstrip("\r\n")
    if not name and not password:
        return
    if not name or not password:
        raise accounts.AccountError(
            f"the {'password' if name else 'name'} is missing; set both or none"
        )
    try:
        accounts.find(con, name)
    except accounts.NotFound:
        added = accounts.add(con, name, password, accounts.Role.ADMIN)
        log.info("account %s added, its role is %s", added.name, added.role)


def run_serve(args: argparse.Namespace) -> int:
    settings = Settings(
        library=args.library,
        data=args.data,
        cache=args.cache,
        scan_at=args.scan_at,
        jobs=max(1, args.jobs),
    )
    if (program := shutil.which("ffmpeg")) is None:
        log.error("ffmpeg is not installed; cortege needs it to play the channels")
        return 2
    if problems := ffmpeg.problems():
        for problem in problems:
            log.error("%s", problem)
        log.error(
            "%s is too old, or was built without parts that cortege needs; install "
            "another one, or put it before this one in the PATH",
            program,
        )
        return 2
    args.data.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(catalog.connect(settings.database)) as con:
        try:
            add_admin(con)
        except accounts.AccountError as e:
            log.error("CORTEGE_ADMIN_NAME, CORTEGE_ADMIN_PASSWORD: %s", e)
            return 2
        if not accounts.any_accounts(con):
            log.warning(
                "there is no account yet, so nobody can sign in; add one with "
                "`cortege user add NAME --role admin --data %s`",
                shlex.quote(str(args.data.resolve())),
            )
    log.info("http://%s:%s/", args.host, args.port)
    uvicorn.run(
        create_app(settings),
        host=args.host,
        port=args.port,
        log_level="warning",
        # Without the address of the visitor, failed logins would count for everyone.
        forwarded_allow_ips=["127.0.0.1", "::1", *args.proxy],
        # A listener of an MP3 stream would never end the connection.
        timeout_graceful_shutdown=2,
    )
    return 0


def run_describe(args: argparse.Namespace) -> int:
    library: Path = args.library
    try:
        only = resolve_only(library, args.only)
    except LibraryError as e:
        log.error("--only %s", e)
        return 2
    changes = describe(library, only=only, jobs=max(1, args.jobs))
    failed = 0
    for change in changes:
        report(change)
        if change.writes and not args.dry_run:
            failed += not write(change, args.output or library)
    print(verdict(changes, args.dry_run, failed))
    return 1 if failed or any(c.problems for c in changes) else 0


def report(change: Change) -> None:
    for problem in change.problems:
        log.warning("%s: %s", change.folder, problem)
    if change.new and change.file:
        log.info("new: %s, %s", change.folder, files(len(change.file.album.tracks)))
    for old, new in change.renamed:
        log.info("renamed: %s: %s, was %s", change.folder, new, old)
    for name in change.added:
        log.info("added: %s: %s", change.folder, name)


def write(change: Change, target: Path) -> bool:
    assert change.file is not None
    path = target / change.folder / NAME
    try:
        if not path.parent.is_dir():
            path.parent.mkdir(parents=True)
        change.file.save(path)
    except OSError as e:
        log.error("%s: not written, %s", path, e.strerror or e)
        return False
    return True


def verdict(changes: list[Change], dry_run: bool, failed: int) -> str:
    new = sum(c.new for c in changes)
    completed = sum(c.writes and not c.new for c in changes)
    problems = sum(bool(c.problems) for c in changes)
    text = (
        f"{len(changes):,} album{'' if len(changes) == 1 else 's'}: {new:,} without {NAME} until now, "
        f"{completed:,} with new or renamed files, "
        f"{len(changes) - new - completed:,} unchanged"
    )
    if problems:
        text += f"; {problems:,} with problems, see the warnings above"
    if failed:
        text += f"; {failed:,} could not be written, see the errors above"
    return f"dry run, nothing written: {text}" if dry_run else text
