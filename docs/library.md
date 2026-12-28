# How to lay out the music library

cortege finds the albums by the folders of the library and takes everything else from the
tags of the audio files. The folder names only fill in what the tags do not say. Once an
album has its `album.toml`, neither its tags nor its folder name matter any more.

## What is required

A folder per artist, and in it a folder per album:

```
The Band/
    The Album/
        01 - First Song.flac
        02 - Second Song.flac
        cover.jpg
```

- Every folder with audio files is one album. Files at the top of the library, outside
  any folder, are not found.
- The artist folder is needed to recognize albums with several discs. If the tags name
  no artist, its name is used for one. For compilations it can be any name, such as
  `Various`.

Supported files are `.flac`, `.m4a`, `.mp3`, `.ogg`, `.opus`, `.wav`, `.aif`, `.aiff`,
`.dsf` and `.dff`.

### Albums with several discs

One folder per disc, named `CD 1`, `CD1`, `Disc 1` or `Disk 1`:

```
The Band/
    The Double Album/
        CD 1/
        CD 2/
```

Folders with other names are the discs of one album if there are at least two of them and
the tags of their files name the same album. Otherwise each is an album of its own, as in
a box set:

```
The Band/
    The Box/
        The First Album/
        The Second Album/
```

## What helps

The names of the album folders can follow this pattern. Every part but the title is
optional:

```
Artist – Album (Year) {musicbrainz-ID}
The Band – The Album (1972) {musicbrainz-00000000-0000-0000-0000-000000000000}
```

| Part | Used for |
|---|---|
| `Artist – ` | nothing; it is removed from the title. The separator is an en dash (`–`) with spaces around it |
| `Album` | the title, if the tags name no album |
| `(Year)` | the year of the first release, see below. `(1972-02-14)` and `1972 - Album` work as well |
| `{musicbrainz-ID}` | the MusicBrainz release id, if the tags have none |

Anything in square brackets, such as `[vinyl]`, is ignored.

### The artist

The artist of the album is the album artist in the tags. If they name none, it is the
artist with the most tracks, or `Various Artists` if nobody has at least a third of them.
The tracks of a compilation keep their own artists.

### The year

`date` in `album.toml` is the date the music was first released, so an album of 1984
belongs to 1984 even if yours is the remaster of 2008. The date of your edition goes
into `edition_date`.

The tags of a reissue often have only its own year. Put the year of the first release into
the folder name, `The Album (1984)`, or into the tag `ORIGINALDATE`. If the years in the
folder name and in the tags differ, the earliest is taken for `date` and the latest for
`edition_date`. If all of them have the year of the reissue, cortege cannot know better:
correct `date` in `album.toml`.

On a compilation, where the tracks have dates of their own, each track keeps its date.

### The cover

An image in the album folder named `cover`, `folder` or `front`, as `.jpg`, `.jpeg`,
`.png` or `.webp`. Without one of these, the only image in the folder is taken, or one
with the word `cover` or `front` in its name. After that, the same is tried in a
subfolder named `Artwork`, `Art`, `Covers`, `Cover` or `Scans`.
