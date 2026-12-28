# Changelog

Format: [Keep a Changelog](https://keepachangelog.com)

## [Unreleased]

### Added

- **`cortege describe`**: writes an `album.toml` for every album of the music library, with the
  titles, names, dates and genres from the tags of the audio files. How the library has to be laid
  out is described in [docs/library.md](docs/library.md)
- **`cortege serve`**: shows the music library in the browser, with covers, a search for artists,
  albums and tracks, and a choice by genre and year. There is no login yet, so by default it can
  only be reached from the same computer
- **`cortege scan`**: reads the library into the database without the web service
