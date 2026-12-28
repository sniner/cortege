import io
from pathlib import Path

import pytest
from conftest import Library

from cortege import accounts, stations
from cortege.cli import add_admin, main, parse_args


def test_import(library: Library, tmp_path: Path) -> None:
    library.add("Band/One", "a", ["A1", "A2"])
    library.scan()
    songs = tmp_path / "evening.m3u"
    songs.write_text("Band/One/02 A2.flac\nBand/One/01 A1.flac\n")
    command = ["--library", str(library.root), "import", str(songs)]
    command += ["--data", str(library.data), "--channel", "Evening"]
    assert main(command) == 0
    [channel] = stations.channels(library.con)
    playlist = stations.load_playlist(library.con, channel.playlist)
    assert [n.track for n in playlist.nodes.values()] == ["a/2", "a/1"]
    assert main(command) == 2, "the playlist is there already"
    assert main([*command, "--replace"]) == 0


def test_import_that_fails_stores_nothing(library: Library, tmp_path: Path) -> None:
    library.add("Band/One", "a")
    library.scan()
    songs = tmp_path / "evening.m3u"
    songs.write_text("Band/One/01 One.flac\n")
    command = ["--library", str(library.root), "import", str(songs)]
    # The address of a channel needs a letter or a digit.
    assert main([*command, "--data", str(library.data), "--channel", "!"]) == 2
    assert not library.con.execute("SELECT 1 FROM playlist").fetchone()


def test_user_commands(
    library: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def user(*args: str, password: str = "") -> int:
        monkeypatch.setattr("sys.stdin", io.StringIO(f"{password}\n"))
        return main(["user", *args, "--data", str(library.data)])

    assert user("add", "Ada", "--role", "admin", password="correct horse") == 0
    assert user("add", "ada", password="correct horse") == 2, "the name is in use"
    assert user("add", "Bob", password="short") == 2
    assert user("add", "Bob", password="battery staple") == 0
    assert accounts.log_in(library.con, "ADA", "correct horse", "")
    assert user("password", "Ada", password="another horse") == 0
    assert not accounts.log_in(library.con, "Ada", "correct horse", "")
    assert user("lock", "Ada") == 2, "nobody else is an admin"
    assert user("lock", "Bob") == 0
    capsys.readouterr()
    assert user("list") == 0
    ada, bob = capsys.readouterr().out.splitlines()
    assert ada.startswith("Ada  admin") and "last used" in ada
    assert bob.split() == ["Bob", "listen", "locked", "never", "used"]
    assert user("unlock", "Bob") == 0
    assert user("remove", "Bob") == 0
    assert [a.name for a in accounts.accounts(library.con)] == ["Ada"]


def test_user_commands_do_not_create_a_database(tmp_path: Path) -> None:
    assert main(["user", "list", "--data", str(tmp_path / "typo")]) == 2
    assert not (tmp_path / "typo").exists()


def test_library_is_needed_except_for_accounts(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit):
        main(["scan"])
    monkeypatch.setenv("CORTEGE_LIBRARY", "/not/mounted")
    assert main(["scan"]) == 2
    assert main(["user", "list", "--data", str(library.data)]) == 0


def test_admin_from_the_environment(
    library: Library, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    con = library.con
    add_admin(con)
    assert not accounts.any_accounts(con)
    monkeypatch.setenv("CORTEGE_ADMIN_NAME", "Ada")
    with pytest.raises(accounts.AccountError, match="password is missing"):
        add_admin(con)
    (tmp_path / "secret").write_text("correct horse\n")
    monkeypatch.setenv("CORTEGE_ADMIN_PASSWORD_FILE", str(tmp_path / "secret"))
    add_admin(con)
    [ada] = accounts.accounts(con)
    assert ada.manages and accounts.has_password(con, ada.id, "correct horse")

    accounts.set_password(con, ada.id, "battery staple")
    monkeypatch.setenv("CORTEGE_ADMIN_PASSWORD", "another horse")
    add_admin(con)
    assert accounts.has_password(con, ada.id, "battery staple"), "it stays as it is"


def test_options_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEGE_LIBRARY", "/music")
    monkeypatch.setenv("CORTEGE_DATA", "/data")
    monkeypatch.setenv("CORTEGE_PORT", "8000")
    monkeypatch.setenv("CORTEGE_PROXY", "192.0.2.7 198.51.100.0/24")
    monkeypatch.setenv("CORTEGE_SCAN_AT", "never")
    args = parse_args(["serve"])
    assert (args.library, args.data) == (Path("/music"), Path("/data"))
    assert (args.port, args.scan_at) == (8000, None)
    assert args.proxy == ["192.0.2.7/32", "198.51.100.0/24"]
    args = parse_args(["--library", "/other", "serve", "--port", "9000"])
    assert (args.library, args.port) == (Path("/other"), 9000), "an option counts more"
    assert parse_args(["user", "list"]).data == Path("/data")
    monkeypatch.setenv("CORTEGE_PROXY", "proxy.example.com")
    with pytest.raises(SystemExit):
        parse_args(["serve"])
