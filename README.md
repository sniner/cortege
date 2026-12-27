# cortege

> [!NOTE]
> Work in progress. There is no radio to listen to yet.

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
- a media library with search, covers and play history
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

## Development

```
uv sync
uv run pytest
uv run basedpyright
uv run ruff check . && uv run ruff format --check .
```

## License

Apache License 2.0, see [LICENSE](LICENSE).
