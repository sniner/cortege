# <img src="https://raw.githubusercontent.com/sniner/cortege/main/src/cortege/web/icon.svg" alt="" width="40" height="40"> cortege

Your own radio station, with the music you already have. cortege runs on a computer at home,
plays your playlists around the clock, and your family, your friends or your club listen in
the browser, on the phone or with any player that can open a stream.

You decide what is played, and nobody has to choose a song: switch it on, and music is
playing. There is no subscription and no advertising, and only people with an account can
listen, unless you open a channel to everyone.

## What makes it different

A playlist in cortege can branch. After a track, one of several others can follow, and
chance decides which one; you set how often each of them is chosen. A branch can have
several tracks, so two songs that belong together are always played together. **You put the
playlist together once, and it sounds different on every round.**

## What it does

- **Any number of channels.** Every playlist has a switch "On air". Turn it on, and the
  playlist is a channel that plays day and night.
- **No gaps.** The next track begins while the one before fades away, and the ReplayGain
  tags of your files keep the volume even. If two tracks run into each other on their album,
  they do so here too.
- **Listening everywhere.** The web player can be installed as an app on the phone and goes
  on when the screen is locked. VLC, internet radios and other players get an address for
  HLS or MP3.
- **A studio in the browser.** Search your library, drag tracks and albums into a playlist,
  and listen to the transition between two tracks before anybody else does. cortege points
  out what is easy to miss: the same artist twice in a row, a song that is in the playlist
  twice, a long silence before a hidden track.
- **An AI as DJ, if you like.** Tell an AI such as Claude Code, Codex or Gemini CLI what you
  want to hear, and it makes the playlist from your library. You can change everything in
  the studio afterwards. See [An AI as
  DJ](https://github.com/sniner/cortege/blob/main/docs/ai-dj.md).
- **Accounts for your listeners.** You choose who only listens and who also works on the
  playlists.
- **Announcements.** Insert an audio file, and it is played after the current track.
- **Your audio files are never changed.** cortege adds one small text file to each album
  folder and works beside Plex, Jellyfin and others on the same library.

As with any radio station, your listeners choose a channel and cannot pick or skip single
songs. To play a certain album, use a music player such as Plex or Jellyfin.

## What it looks like

**The web player** is what your listeners see. They choose a channel, and it shows what is
playing. The button at the bottom right lists the tracks that were played before, in case
somebody asks "What was that just now?". The tracks to come are not shown.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/player-dark.webp">
  <img src="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/player-light.webp" alt="The web player with the cover, title and artist of the current track">
</picture>

**The studio** is where you make the playlists: your library on the left, the open playlist
on the right. This one branches after the first track. In two of three rounds it goes on
with "Roller Fever" and "Special Spatial", otherwise with "Blast Off", and then both ways
lead to the same track. "Space Walk" is another playlist that is played as a part of this
one. It is highlighted because it is on air now.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-playlist-dark.webp">
  <img src="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-playlist-light.webp" alt="The studio: albums of the library on the left, on the right a playlist with branches and how often each of them is chosen">
</picture>

**On air** shows all channels at a glance: what each one is playing, how many people are
listening, and how many there were in the last 24 hours.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-on-air-dark.webp">
  <img src="https://raw.githubusercontent.com/sniner/cortege/main/docs/assets/studio-on-air-light.webp" alt="The page On air with four channels, their current tracks and a chart of the listeners of the last day">
</picture>

## What you need

- Music as files (FLAC, MP3, M4A, Ogg, Opus and others), with a folder for each album
- A computer that is always on, such as a NAS or a small server, with Docker. Or Linux or
  macOS with Python 3.12 and [ffmpeg](https://ffmpeg.org/)
- For listening away from home: a way to reach that computer, such as a VPN or a web server
  with HTTPS

## Getting started

With Docker, in an empty folder:

```
curl -O https://raw.githubusercontent.com/sniner/cortege/main/examples/compose.yaml
mkdir data cache
```

1. Open `compose.yaml` and enter the folder of your music, the user it belongs to, and a
   name and a password for your account.
2. Let cortege write a file `album.toml` into every album folder. It contains the titles,
   artists and dates from the tags of your audio files. Use your own user and folder in this
   command:

   ```
   docker run --rm --user 1000:1000 -v /mnt/music:/music ghcr.io/sniner/cortege describe
   ```

3. Start it with `docker compose up -d`, and open <http://localhost:8480/studio/>. Reading
   the library takes a few minutes the first time.
4. Create a playlist, drag some albums into it, save it and turn on "On air". Your station
   is at <http://localhost:8480/>.

Without Docker, using [uv](https://docs.astral.sh/uv/):

```
uv tool install cortege
cortege --library /mnt/music describe
cortege user add ada --role admin
cortege --library /mnt/music serve
```

[Installing cortege](https://github.com/sniner/cortege/blob/main/docs/installation.md) has
the details, also for Unraid.

### An example from practice

The author's station runs as a container on an Unraid NAS at home. No port of the router is
open: a small server on the internet runs nginx with HTTPS and reaches the NAS through
[Tailscale](https://tailscale.com/). How this is set up, with the [template for
Unraid](https://github.com/sniner/cortege/blob/main/examples/unraid/cortege.xml) and the
[configuration of
nginx](https://github.com/sniner/cortege/blob/main/examples/nginx/radio.example.org.conf),
is described in [Listening away from
home](https://github.com/sniner/cortege/blob/main/docs/internet.md#an-example-nas-tailscale-and-nginx).

### When more people listen

cortege is made for a small group. For a larger audience, an [Icecast](https://icecast.org/)
server can fetch the stream of an open channel and pass it on to everyone who listens. See
[Broadcasting to the
public](https://github.com/sniner/cortege/blob/main/docs/broadcasting.md), and first the
[note on the law](#music-and-the-law) below.

## Documentation

- [Installing cortege](https://github.com/sniner/cortege/blob/main/docs/installation.md):
  Docker, Unraid, uv, all options, what belongs in the backup
- [The music library](https://github.com/sniner/cortege/blob/main/docs/library.md): how the
  folders have to look, `album.toml`, new and moved albums
- [Making good playlists](https://github.com/sniner/cortege/blob/main/docs/playlists.md):
  how long, how to divide them, and what to do with branches
- [An AI as DJ](https://github.com/sniner/cortege/blob/main/docs/ai-dj.md): let an AI make
  playlists for you, with a file of instructions for it
- [The studio](https://github.com/sniner/cortege/blob/main/docs/studio.md): everything you
  can do there
- [Listening](https://github.com/sniner/cortege/blob/main/docs/listening.md): the web
  player, the app, other players
- [Accounts](https://github.com/sniner/cortege/blob/main/docs/accounts.md): roles,
  passwords, tokens for players and programs
- [Listening away from home](https://github.com/sniner/cortege/blob/main/docs/internet.md):
  HTTPS, reverse proxy, Tailscale
- [Broadcasting to the
  public](https://github.com/sniner/cortege/blob/main/docs/broadcasting.md): open channels,
  Icecast
- [Development](https://github.com/sniner/cortege/blob/main/docs/development.md): the API,
  running the tests
- [Changelog](https://github.com/sniner/cortege/blob/main/CHANGELOG.md): what is new in each
  version. cortege is ready for everyday use and still being developed

## Music and the law

Buying music does not include the right to broadcast it. As soon as the public can listen,
you need licenses in most countries, for example from the collecting societies, and they
cost money for as long as you broadcast. What counts as public differs from country to
country. Family and close friends usually do not, but a club may, even if every member has
an account. Find out what applies where you live before you invite others or open a channel.
You are responsible for what your station plays, and for any license fees. cortege comes
without warranty, and its author is not liable for damages, see sections 7 and 8 of the
[license](https://github.com/sniner/cortege/blob/main/LICENSE).

## License

Apache License 2.0, see [LICENSE](https://github.com/sniner/cortege/blob/main/LICENSE).

The music in the screenshots, with its covers, comes from
[archive.org](https://archive.org), where the artists released it under
[CC0](https://creativecommons.org/publicdomain/zero/1.0/). The [list of the
albums](https://github.com/sniner/cortege/blob/main/docs/assets/README.md) has a link to
each of them.
