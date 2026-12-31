# Development

## The API

The web player and the studio use a REST API below `/api/`, and so can your own programs. It
is described at `/openapi.json` for accounts that can edit. A program needs a token that can
edit, see [Tokens](accounts.md#tokens):

```
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/playlists
```

## Working on cortege

```
uv sync
uv run pytest
uv run basedpyright
uv run ruff check . && uv run ruff format --check .
```
