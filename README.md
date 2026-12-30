# <img src="https://raw.githubusercontent.com/sniner/cortege/main/src/cortege/web/icon.svg" alt="" width="40" height="40"> cortege

> [!NOTE]
> cortege is ready for everyday use and runs around the clock. It is still being developed:
> the [changelog](https://github.com/sniner/cortege/blob/main/CHANGELOG.md) lists what is
> new in each version.

A radio station for your own music library. Each channel plays one or more
playlists in a loop, around the clock, and you listen in the browser, on the
phone or with any player that can open a stream.

A playlist is more than a fixed order of tracks. A track can have several
successors, each with a weight, and chance decides which one follows. A branch
can hold several tracks before it joins the others again, so tracks that belong
together stay together. The same playlist sounds different on every round.

There are no gaps between the tracks: the next one begins while the one before fades
away. Tracks that follow each other on their album are played as they are there.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-playlist-dark.webp">
  <img src="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-playlist-light.webp" alt="The studio: albums of the library on the left, on the right a playlist with branches and how often each of them is chosen">
</picture>

## Installing

cortege needs Python 3.12 or later and [ffmpeg](https://ffmpeg.org/). With
[uv](https://docs.astral.sh/uv/):

```
uv tool install cortege
```

`uv tool upgrade cortege` installs a new version. Install ffmpeg with the package manager of
your system.

### Using the Docker image

`ghcr.io/sniner/cortege` has everything in it, for amd64 and arm64. For example with
Docker Compose:

```yaml
services:
  cortege:
    image: ghcr.io/sniner/cortege
    restart: unless-stopped
    user: "1000:1000"
    ports:
      - "8480:8480"
    volumes:
      - /mnt/music:/music:ro
      - ./data:/data
      - ./cache:/cache
    # The streams are written here all the time: keep it in memory, not on the disk
    tmpfs:
      - /tmp
    environment:
      TZ: Europe/Berlin
      CORTEGE_ADMIN_NAME: ada
      CORTEGE_ADMIN_PASSWORD: choose-a-password
```

- The folders `data` and `cache` have to exist and belong to the user the container runs
  as. This user also has to be able to read the music. On Unraid that is often `99:100`,
  but look at the owner of your files: if only the owner can read them, use that one.
- `/data` has the database and belongs in your backup. `/cache` can be deleted at any time.
- `/tmp` gets the short files of the streams, about 2 MB for each channel somebody listens
  to. Without `tmpfs` they are written to the disk.
- `TZ` decides when it is 4:00 and the library is read.
- The [first account](#accounts) is added at the start. Remove the two variables
  afterwards if the password should not stay in the file.

The options of the commands can be set as variables too: `CORTEGE_PROXY`,
`CORTEGE_SCAN_AT` and the others that `cortege --help` lists. Run other commands in the
container, for example `docker compose exec cortege cortege user list`.

The library needs an `album.toml` in every album folder, see the next section. To write
them, the container has to be able to change the library, so run this once without `:ro`:

```
docker run --rm --user 1000:1000 -v /mnt/music:/music ghcr.io/sniner/cortege describe
```

## Describing the library

cortege takes titles, artists, dates and covers from a file named `album.toml` in every
album folder. `cortege describe` writes these files from the tags of the audio files:

```
cortege --library /mnt/music describe --dry-run
cortege --library /mnt/music describe
```

The library needs a folder per artist and in it a folder per album.
[How to lay out the music library](https://github.com/sniner/cortege/blob/main/docs/library.md)
describes this in detail, and what cortege reads from the folder names. Audio files are
never changed.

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
such as a remaster. See
[The year](https://github.com/sniner/cortege/blob/main/docs/library.md#the-year) for where
they come from.

- `-n`, `--dry-run`: show what would be written, write nothing
- `-o DIR`, `--output DIR`: write the files below DIR instead of into the library
- `--only DIR`: only this folder of the library, may be repeated

Exit code 0 means that everything is described, 1 that there were problems (listed as
warnings), 2 that the command did not start.

## Channels

A channel plays a playlist over and over, whether anybody listens or not. `cortege serve`
runs the channels and has two web pages. When it starts, it tries out whether ffmpeg can do
everything that cortege needs. If not, it says what is missing and ends.

```
cortege --library /mnt/music serve
```

Before you can use them you need an account, see [Accounts](#accounts).

- http://127.0.0.1:8480/ is the web player for your listeners. It shows the channels and
  what they play now. A click on a channel plays it and shows it large. A button there
  opens a list of the tracks before, but not of what comes next. The button with the four
  squares leads back to the channels, while the music goes on.
  After "Pause" the page still shows what plays, but loads no sound. "Stop" leaves the
  channel.
- http://127.0.0.1:8480/studio/ is for you: the channels, the media library, and the
  playlists.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/player-dark.webp">
  <img src="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/player-light.webp" alt="The web player with the cover, title and artist of the current track">
</picture>

The page On air of the studio shows since when `cortege serve` has been running, and a
card for every channel: what it plays, how many people listened during the last day, and
under "Timeline" what it is going to play and has played.

Click the card of a channel to open its playlist beside the page, at the track that
plays now. If that is in a playlist inside the other one, the inner one is opened. The
track has the color of the switch "On air".

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-on-air-dark.webp">
  <img src="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-on-air-light.webp" alt="The page On air with four channels, their current tracks and a chart of the listeners of the last day">
</picture>

A playlist and its channel are shown with the covers of four albums in it. To use a picture
of your own instead, open the playlist and click the picture beside its name. The × at its
corner removes it again.

"Insert file…" plays an audio file from your computer once, for example an announcement.
It comes after the current track, or after the next one if the current track is about to
end. Its volume is adjusted to that of the music. Listeners see the title from the tags of
the file, or the name of the file if it has none. Until it begins you can remove it again.
The file is deleted from the server after a day.

Every playlist has a switch "On air". When it is on, the playlist is a channel of its own
that your listeners can choose. Any number of playlists can be on air at the same time.

Other players can use these addresses, with the name of the playlist in lower case. The
address stays when you rename the playlist or switch it off and on again.

- `/live/evening/index.m3u8?token=...`: HLS with AAC, 256 kbit/s
- `/live/evening.mp3?token=...`: MP3, 192 kbit/s, with titles for players such as VLC

The token takes the place of the login. You create it on the page of your account, which
also has the finished addresses to copy.

A track goes over into the next one: that begins when the first has faded away, up to 8
seconds before its end. A track that ends abruptly is followed by the next one at once.
Silence between them is left out. Nothing is faded in or out that is not so in the file.
For this the service has to measure the files first (see "The media library"); until
then they are played one after the other. How early the next track begins is a setting
of each playlist (see "Playlists").

Tracks that follow each other on their album are played as they are there, pauses
included. An inserted file, such as an announcement, does not overlap with the music.

The volume follows the ReplayGain tags of the files. Tracks of the same album that follow
each other use the album gain, so there is no jump where one runs into the next. A track
whose file is missing is skipped.

Sound is only encoded while somebody listens. The short files for HLS are written all the
time, about 2 MB per channel, and old ones are deleted. They are in the folder for temporary
files, which is `/tmp` on most Linux systems. On a server this folder should be in memory
(`tmpfs`), as in the [example for Docker](#using-the-docker-image). To use another folder, set
the environment variable `TMPDIR`.

## Accounts

Without an account nothing can be seen or heard, except for channels that you open to
everyone. Add the first one on the computer where cortege runs. The command asks for the
password:

```
cortege user add ada --role admin
```

If you start `cortege serve` with `--data`, use the same `--data` here. There are three
roles, each of which can also do what those before it can:

- `listen`, the default: the web player.
- `edit`: the studio with the playlists, the channels and the media library.
- `admin`: manage the accounts, and open channels to everyone.

The name at the top right leads to the page of the account, where you change your
password, see on which devices you are signed in and sign out. A device stays signed in
until it has not been used for 90 days.

- `cortege user list` shows the accounts, `cortege user remove ada` deletes one.
- `cortege user password ada` sets a new password. The account is signed out everywhere.
- `cortege user lock ada` signs an account out everywhere and refuses its password until
  `cortege user unlock ada`.

Players that cannot sign in need a token. Create one for each player on the page of your
account. The eye shows the token and the addresses of all channels with it. Such a token
can only be used to listen. Delete it, and a player that uses it stops after about ten
seconds. Your tokens stay valid when you change your password.

A program that works with the API, or an AI that helps with your playlists, needs a token
that can edit. It can do what the role `edit` can and never manages accounts. Copy it when
you create it, because it is not shown again. It is sent in a header, not in the address:

```
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/playlists
```

After five wrong passwords from the same internet address the next attempt has to wait
30 seconds, and the time doubles with each further one, up to an hour.

Accounts can also be managed in the studio: the gear at the top right leads to the
settings, where you add, lock and delete accounts, change what they can do and give them
new passwords. Only an admin sees them there. The last admin cannot be locked or
deleted.

To let everyone listen to a channel, an admin can unfold "Sharing" on its card and turn
on "Everyone can listen, without an account". Its streams need no token then, and a
transmitter after its name on the page On air shows that it is open. The other channels
stay hidden from people without an account.

Where it is hard to run a command, as in a container, `cortege serve` can add the first
account: set the environment variables `CORTEGE_ADMIN_NAME` and
`CORTEGE_ADMIN_PASSWORD`, or `CORTEGE_ADMIN_PASSWORD_FILE` with the path of a file that
has the password in it. The account is an admin. If there is an account of that name
already, it stays as it is, also its password.

### As an app

The web player can be installed, so it has an icon of its own and the whole screen. This
needs an address with HTTPS, see the next section.

- iPhone and iPad: open the web player in Safari and choose "Add to Home Screen" in the
  share menu. You may have to sign in once more in the app.
- Android: choose "Install app" or "Add to Home screen" in the menu of Chrome.
- Computer: Chrome, Edge and Brave show a button for it in the address bar. An arrow in the
  title bar of the app hides that bar, which leaves more room for the player.

The app always loads the current version from cortege. It cannot play without a
connection.

### On the internet

Passwords must not be sent without encryption, so put a reverse proxy with HTTPS before
cortege. For nginx:

```
location / {
    proxy_pass http://127.0.0.1:8480;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    client_max_body_size 500m;
}
```

The addresses for other players have the token in them, so it is in the log of the proxy
too, unless you turn the log off for `/live/`.

If the proxy runs on another computer, start cortege with a `--host` the proxy can reach
and with `--proxy` and the address of the proxy, for example `--proxy 192.0.2.7`.
Otherwise all visitors seem to have the address of the proxy, and the wrong passwords of
one make all of them wait.

## Playlists

Create a playlist in the studio under Playlists, or click one there to open it. It opens
beside the library and stays there while you search and browse. Drag tracks or whole
albums into it, or use their + button. The ▶ button plays a track on its own; a channel
you are listening to is silent in the meantime.

The ▶▶ button of a track in the playlist plays the transition to the next one: the last 15
seconds of the track and the first 15 of the one that follows. Where branches begin, it is
beside the share of each branch instead. There is none before or after a playlist inside
the open one. Volume and transition are those of the channel.

"Transitions" above the tracks sets how early the next track begins while one fades
away: early with "tight", late with "loose". With "off", every file is played to its end
and nothing overlaps. The setting is stored at once, without "Save", and a channel goes
on with the same tracks. In a playlist inside another one, that of the outer one counts.
Try it with the ▶▶ button.

Every track has its cover on a line. Between two tracks there is a symbol for a new
branch: drop a track on it, or click it and choose one. The circle at the beginning of a
branch shows how often it is chosen. Click the circle to change its factor, a number up
to 1: a branch with the factor 0.5 is chosen half as often as one with 1. Drop a track on
the circle to put it at the beginning of the branch, also when the branch is empty. To let
a branch end later or earlier, drag the symbol where it joins to another track.
"Simulate" lets chance choose one way through the branches, as the channel does, and
shows its tracks and duration.

If the playlist is longer than the window, a bar at its right shows all of it, with a frame
around the part you see. Click or drag in the bar to get to another place. Each track is a
small block, and branches are in columns of their own. In a very long playlist a block
stands for several tracks and has the color of the most important one: orange is on air,
white (dark in the light design) is a match of the search, yellow is worth a look, and
green is a playlist. To move a track over a long distance, drag it onto the bar and up or
down there. The list scrolls along; drag the track back into the list and drop it.

A long playlist is easier to handle in parts: make a playlist of each part and put them
one after the other into another playlist. To add a playlist to the open one, drag its
card from the page Playlists into it. It is played from its start to its end and can
have branches before, after and beside it like a track. Click it to open it; the way
back is above its name. The same playlist can be part of several others, and a change to
it applies to all of them.

On the page Playlists, a playlist that is part of another one has no card of its own.
Click "19 playlists", or whatever the number is, on the card of the other one to show its
parts in the order they are played. You can open, duplicate and drag them there.

"Duplicate", the symbol with two sheets on the card of a playlist, makes a copy of its
saved version and opens it, for example to try something without changing the original.
The copy is not on air. Playlists inside it are not copied: both have the same ones.

To find a track in the open playlist, type a part of its title, artist or album into the
field above the tracks. The first match is selected while you type, and Enter goes on to
the next one. The tracks of a playlist inside the open one are not searched.

A yellow track in the open playlist is worth a look. The reason is shown when you point at
it:

- The track before or after it is by the same artist. Tracks that follow each other on
  their album are left out.
- The song is in the playlist more than once, on this or another album. The same song on
  two branches of which only one is played does not count.
- There are 5 seconds or more of silence in the middle of it, often before a hidden track.
  That may be what you want; the page of its album says where the silence is, too.
- The file is missing.

"3 to check" above the tracks is the number of such places, and a click goes to the next
one. The tracks of a playlist inside the open one are not checked. The gray line at the
bottom of a track shows how much of the playlist is by its artist. It begins at three
tracks and is full at 15% of the playlist.

To move a track from the open playlist to another one, drag it onto the card of that one
on the page Playlists, or onto its row if it is a part. The track is put at the end there,
and that playlist is saved at once. Save the open one as well, otherwise the track stays in
both. If the other playlist has changes you have not saved yet, it is not saved either.

To move or remove several tracks at once, select them: Shift-click selects everything from
the track you clicked before, Cmd-click (Ctrl-click on Windows and Linux) adds one track or
takes it out. Then drag one of them, or press Delete. Branches that belong together stay
branches with their factors, if you selected all of them. Otherwise their tracks are put
one after the other. The text at the pointer tells you which it will be, for example "5
tracks with their branches".

To rename the open playlist, click its name. Changes are kept in the browser until you
save them. A channel that plays the playlist goes on with the saved version after the
current track.

You can also make a playlist from an M3U file, or a text file with one path per line,
absolute or relative to the library:

```
cortege --library /mnt/music import evening.m3u --channel Evening
```

The library has to be read first, by `cortege serve` or `cortege scan`. With `--replace`
the file replaces an existing playlist.

## The media library

The studio shows the library in the browser, as albums with their covers or as a list of
tracks. The switch between the two is beside the search field and shows how many of each
were found. You can search for artists, albums and tracks, and filter by genre, by year of
release or by artist. A track with a genre or a date of its own is found by that one, not
by that of its album. The search ignores case and accents and finds the beginnings of
words.

The page of an album shows how often each track was played, when last and on which
channel. A track that is in playlists has their names below it, here and in the list of
tracks. Click a name to open that playlist with the track selected.

The library is read when the service starts, once a day and when you press "Read library
again" in the settings of the studio, behind the gear. Files in it are never changed.
The first time takes a few minutes, because length, format and volume come from the
audio files; after that only new and changed files are read. New albums need an
`album.toml`, see above. The settings list the folders that have none.

After that, the service measures how loud each track is at its beginning and its end,
and whether there is a long silence in it. For this it has to decode every file once. A
large library takes hours: for 1,500 hours of music on a NAS, expect two to three with
the four files that are read in parallel by default. Tracks that are on air come first,
then those in other playlists. Everything works in the meantime, and after a restart it
goes on where it was. The page On air and the settings show how far it is.

If you rename or move an album folder, cortege recognizes the album by its `album.toml`.
An album that is gone from the library is no longer shown, but it is not forgotten: when
it is back, it is the same album as before. If many albums are gone at once, nothing is
changed, because then a disk or a network share is probably missing. If you did remove
them, run `cortege --library /mnt/music scan --allow-missing`.

All of these can also be set as environment variables, such as `CORTEGE_DATA` for `--data`.

- `--host ADDRESS`, `--port PORT`: where to listen, default 127.0.0.1 and 8480
- `--data DIR`: folder for the database, default `~/.local/share/cortege`
- `--cache DIR`: folder for scaled covers, default `~/.cache/cortege`. You can delete it
  at any time.
- `--scan-at HH:MM`: when to read the library every day, default 04:00; `never` turns
  it off

The pages use a REST API below `/api/`, described at `/openapi.json` for accounts that
can edit.

## Development

```
uv sync
uv run pytest
uv run basedpyright
uv run ruff check . && uv run ruff format --check .
```

## License

Apache License 2.0, see [LICENSE](https://github.com/sniner/cortege/blob/main/LICENSE).

The music in the screenshots, with its covers, comes from [archive.org](https://archive.org),
where the artists released it under [CC0](https://creativecommons.org/publicdomain/zero/1.0/).
The [list of the albums](https://github.com/sniner/cortege/blob/main/docs/assets/README.md)
has a link to each of them.
