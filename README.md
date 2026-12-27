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

## Development

```
uv sync
uv run pytest
uv run basedpyright
uv run ruff check . && uv run ruff format --check .
```

## License

Apache License 2.0, see [LICENSE](LICENSE).
