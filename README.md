# <img src="src/cortege/web/icon.svg" alt="" width="40" height="40"> cortege

> [!NOTE]
> Work in progress. You can browse your music library, but there is no radio to listen to
> yet.

A radio station for your own music library. Each channel plays one or more
playlists in a loop, around the clock, and you listen in the browser, on the
phone or with any player that can open a stream.

A playlist is more than a fixed order of tracks. A track can have several
successors, each with a weight, and chance decides which one follows. A branch
can hold several tracks before it joins the others again, so tracks that belong
together stay together. The same playlist sounds different on every round.

Planned:

- a graphical playlist editor
- a dashboard with the current and the next track of every channel and the number
  of listeners over time
- play counts in the media library
- a REST API with login, and a player that can be installed as an app
- a Docker image

## Describing the library

cortege takes titles, artists, dates and covers from a file named `album.toml` in every
album folder. `cortege describe` writes these files from the tags of the audio files:

```
cortege --library /mnt/music describe --dry-run
cortege --library /mnt/music describe
```

The library needs a folder per artist and in it a folder per album.
[How to lay out the music library](docs/library.md) describes this in detail, and what
cortege reads from the folder names. Audio files are never changed.

```toml
format = 1
id = "3dh5ve63"
title = "The Album"
artist = "The Band"
date = "1984-02-14"
edition_date = "2008"
genres = ["Rock", "Folk Rock"]
cover = "cover.jpg"

[[tracks]]
id = "1"
file = "01 - First Song.flac"
title = "First Song"
composer = "Jane Doe"

[[tracks]]
id = "2"
file = "02 - Second Song.flac"
title = "Second Song"
artist = ["The Band", "A Guest"]
```

From then on the file counts and not the tags. You can edit it: comments and
everything else you change stay when cortege writes to the file. Only the ids must stay
as they are, because playlists refer to them. A track can have its own `artist`, `date`
and `genres` where they differ from those of the album, and `composer`, `performer`,
`conductor` and `disc`.

Run the command again after adding albums or tracks. It enters new files and leaves
existing entries alone. If you rename an audio file, its entry keeps its id as long as
the disc and track number in the tags are the same.

`date` is the date the music was first released, `edition_date` that of a later edition,
such as a remaster. See [The year](docs/library.md#the-year) for where they come from.

- `-n`, `--dry-run`: show what would be written, write nothing
- `-o DIR`, `--output DIR`: write the files below DIR instead of into the library
- `--only DIR`: only this folder of the library, may be repeated

Exit code 0 means that everything is described, 1 that there were problems (listed as
warnings), 2 that the command did not start.

## The media library

`cortege serve` shows the library in the browser, at http://127.0.0.1:8480/ unless you
choose another port:

```
cortege --library /mnt/music serve
```

You can search for artists, albums and tracks, and choose albums by genre, by year of
release or by artist. The search ignores case and accents and finds the beginnings of
words.

> [!WARNING]
> There is no login yet. By default the service can only be reached from the same
> computer. With another `--host`, everyone who can reach the port can browse the library.

The library is read when the service starts, once a day and when you press "Read library
again". Files in it are never changed. The first time takes a few minutes, because length
and format come from the audio files; after that only new and changed files are read. New
albums need an `album.toml`, see above. The page lists the folders that have none.

If you rename or move an album folder, cortege recognizes the album by its `album.toml`.
An album that is gone from the library is no longer shown, but it is not forgotten: when
it is back, it is the same album as before. If many albums are gone at once, nothing is
changed, because then a disk or a network share is probably missing. If you did remove
them, run `cortege --library /mnt/music scan --allow-missing`.

- `--host ADDRESS`, `--port PORT`: where to listen, default 127.0.0.1 and 8480
- `--data DIR`: folder for the database, default `~/.local/share/cortege`
- `--cache DIR`: folder for scaled covers, default `~/.cache/cortege`. You can delete it
  at any time.
- `--scan-at HH:MM`: when to read the library every day, default 04:00; `never` turns
  it off

The pages use a REST API below `/api/`, described at `/openapi.json`.

## Development

```
uv sync
uv run pytest
uv run basedpyright
uv run ruff check . && uv run ruff format --check .
```

## License

Apache License 2.0, see [LICENSE](LICENSE).
