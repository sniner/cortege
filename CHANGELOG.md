# Changelog

Format: [Keep a Changelog](https://keepachangelog.com)

## [Unreleased]

### Added

- **`cortege user`**: adds, lists, locks and deletes accounts for the web service, and sets their
  passwords. An account may only listen or also edit

### Changed

- **Database**: it is converted at the first start, and cortege 0.1.0 cannot open it afterwards. Make
  a copy of `cortege.db` before the upgrade if you may want to go back

### Fixed

- **`cortege import`**: works again; it always stopped with "cannot start a transaction within a
  transaction"

## [0.1.0] - 2026-12-28

### Added

- **`cortege describe`**: writes an `album.toml` for every album of the music library, with the
  titles, names, dates and genres from the tags of the audio files. How the library has to be laid
  out is described in [docs/library.md](https://github.com/sniner/cortege/blob/v0.1.0/docs/library.md)
- **`cortege serve`**: shows the music library in the browser, with covers, a search for artists,
  albums and tracks, and a choice by genre and year. There is no login yet, so by default it can
  only be reached from the same computer
- **`cortege scan`**: reads the library into the database without the web service
- **Channels**: `cortege serve` plays playlists as radio channels, as HLS and as MP3 with titles, and
  has a web player that shows what they play now and what was played last. Needs ffmpeg
- **Studio**: the pages for running the channels, below `/studio/`. They show what every channel
  plays, played and is going to play and how many people listened during the last day, and hold the
  media library, which counts how often each track was played. Channels can have icons
- **Playlist editor**: put playlists together beside the media library, with branches that chance
  chooses by weight, and find tracks in them while you type. A channel goes on with the saved
  version after the current track
- **Playlists of a track**: the media library shows which playlists a track is in, and a click on
  one of them opens it at the track
- **Announcements**: "Insert file…" on the card of a channel plays an audio file from your computer
  once, after the current track
- **State of the service**: the page On air shows the version and since when the service has been
  running
- **On air**: every playlist has a switch that makes it a channel of its own
- **Playlists in playlists**: a playlist can be part of another one, so a long one can be split into
  parts that are edited on their own
- **Duplicate**: a button on the card of a playlist makes a copy of it and opens the copy
- **`cortege import`**: makes a playlist from an M3U or text file and puts it on a channel
