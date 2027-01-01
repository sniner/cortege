# Installing cortege

cortege needs a library with a folder for each album, see [The music library](library.md),
and one of these:

- [Docker](#docker). Python and ffmpeg are already in the image
- [Unraid](#unraid), with a template for the container
- [uv](#without-docker), on Linux or macOS with Python and ffmpeg

## Docker

The image `ghcr.io/sniner/cortege` is available for amd64 and arm64. The file
[compose.yaml](../examples/compose.yaml) is a complete example for Docker Compose:

```
curl -O https://raw.githubusercontent.com/sniner/cortege/main/examples/compose.yaml
mkdir data cache
```

Enter your own values in it:

- **The user** the container runs as. It has to be able to write to the folders of the
  music, and the folders `data` and `cache` have to belong to it. `ls -ln` in a folder of
  your music shows the numbers of the owner and the group.
- **The folder of the music,** on the left side of `/mnt/music:/music`.
- **The name and the password** of the [first account](accounts.md). It is an admin. Remove
  the two lines after the first start if the password should not stay in the file.
- **The time zone.** It decides when it is 4:00 and the library is read.

Start cortege with `docker compose up -d` and open <http://localhost:8480/studio/>. Then
press "Update library" in the settings, behind the gear at the top right. cortege writes a
file `album.toml` into every album folder and reads the library. It never changes the audio
files.

### If cortege may only read the music

Put `:ro` after the folder of the music: `/mnt/music:/music:ro`. "Update library" is then
not available, and this command writes the `album.toml` files instead. Use your own user and
folder in it, and run it again whenever you have added music:

```
docker run --rm --user 1000:1000 -v /mnt/music:/music ghcr.io/sniner/cortege describe
```

### Other commands

To run other commands in the container, put `docker compose exec` before them, for example
`docker compose exec cortege cortege user list`.

## Unraid

[cortege.xml](../examples/unraid/cortege.xml) is a template for the container. In a terminal
on the server:

```
curl -o /boot/config/plugins/dockerMan/templates-user/my-cortege.xml \
  https://raw.githubusercontent.com/sniner/cortege/main/examples/unraid/cortege.xml
```

Then choose it on the page Docker under "Add Container", in the list "Template". Check these
before you start it:

- **The user** is `99:100` in "Extra Parameters", which you see in the advanced view. Look
  at the owner of your music folders with `ls -ln`: if only the owner can write there, use
  that one, for example `1000:100`. The folders for the data and the cache have to belong to the
  same user.
- **The paths.** For the data, use the path of a pool, such as `/mnt/cache/…`, and not
  `/mnt/user`. The data is an SQLite database, and it should not be used through the file
  system behind `/mnt/user`. If all of your music is on one pool, use the path of the pool
  for it too. The other disks can then stay asleep.

After the start, open the studio and press "Update library" in the settings, as
[above](#docker). If you installed cortege with an older template, the music is
mounted read-only: edit the container, and set "Access Mode" of the path "Music" to
"Read/Write".

## Without Docker

cortege needs Python 3.12 or later and [ffmpeg](https://ffmpeg.org/). Install ffmpeg with
the package manager of your system, and cortege with [uv](https://docs.astral.sh/uv/):

```
uv tool install cortege
```

Add an account and start the service:

```
cortege user add ada --role admin
cortege --library /mnt/music serve
```

Then open <http://localhost:8480/studio/> and press "Update library" in the settings.

At the start, `cortege serve` tries out whether ffmpeg can do everything that cortege needs.
If not, it says what is missing and ends. It can only be reached from the same computer. To
reach it from others in your network, start it with `--host 0.0.0.0`.

## New versions

- Docker Compose: `docker compose pull`, then `docker compose up -d`
- Unraid: "Check for Updates" on the page Docker
- uv: `uv tool upgrade cortege`

The [changelog](../CHANGELOG.md) lists what is new. A channel goes on where it was when the
service was stopped.

## Where cortege keeps its files

| | In the container | Without Docker |
|---|---|---|
| Database, belongs in your backup | `/data` | `~/.local/share/cortege` |
| Scaled covers, can be deleted at any time | `/cache` | `~/.cache/cortege` |
| The last minute of sound of each channel | `/tmp` | the folder for temporary files, often `/tmp` |

While somebody listens, the sound is written to short files all the time, and old ones are
deleted. This takes only about 2 MB for each channel, but it never stops. On a server this
folder should therefore be in memory (`tmpfs`) and not on a disk, as it is in both examples.
To use another folder, set the environment variable `TMPDIR`.

## Options

These belong to `cortege serve`:

| Option | Variable | |
|---|---|---|
| `--host ADDRESS` | `CORTEGE_HOST` | the address of this computer at which cortege can be reached. Default `127.0.0.1`: only from this computer. `0.0.0.0`: at all its addresses, as in the container |
| `--port PORT` | `CORTEGE_PORT` | default 8480 |
| `--data DIR` | `CORTEGE_DATA` | folder for the database |
| `--cache DIR` | `CORTEGE_CACHE` | folder for scaled covers |
| `--proxy ADDRESS` | `CORTEGE_PROXY` | a reverse proxy on another computer, see [Listening away from home](internet.md) |
| `--scan-at HH:MM` | `CORTEGE_SCAN_AT` | when to read the library every day, default 04:00; `never` turns it off |
| `--jobs JOBS` | | files that are read at the same time, default 4 |

`--library DIR` (`CORTEGE_LIBRARY`) comes before the command: `cortege --library DIR serve`.
If you use `--data` with `serve`, use the same with `cortege user`, `cortege scan` and
`cortege import`.

`CORTEGE_ADMIN_NAME` and `CORTEGE_ADMIN_PASSWORD` add an account at the start, or
`CORTEGE_ADMIN_PASSWORD_FILE` with the path of a file that has the password in it. The
account is an admin. If there is an account of that name already, nothing is changed, not
even its password.
