from pathlib import Path

from conftest import Library

from cortege import stations
from cortege.cli import main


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
