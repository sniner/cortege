# The music library

cortege finds the albums by the folders of the library. Titles, artists, dates and covers
come from a file named `album.toml` in every album folder, which cortege writes
from the tags of the audio files. **The audio files are never changed.**

- [How to lay out the folders](#how-to-lay-out-the-folders)
- [Names, years and covers](#names-years-and-covers)
- [Describing the albums](#describing-the-albums)
- [New, moved and missing albums](#new-moved-and-missing-albums)
- [Measuring the tracks](#measuring-the-tracks)
- [The volume](#the-volume)

## How to lay out the folders

Every album needs a folder of its own. Where these folders are in the library does not
matter. A common way is a folder for each artist, with the albums in it:

```
The Band/
    The Album/
        01 - First Song.flac
        02 - Second Song.flac
        cover.jpg
```

- Every folder with audio files is one album. Files at the top of the library, outside any
  folder, are not found.
- The artist comes from the tags. Only if they name none, the name of the topmost folder is
  used.
- Albums with a folder for each disc have to be inside another folder, see below.

Supported files are `.flac`, `.m4a`, `.mp3`, `.ogg`, `.opus`, `.wav`, `.aif`, `.aiff`,
`.dsf` and `.dff`.

### Albums with several discs

If all files of the album are in one folder, there is nothing to do. If each disc has a
folder of its own, name these `CD 1`, `CD1`, `Disc 1` or `Disk 1`:

```
The Band/
    The Double Album/
        CD 1/
        CD 2/
```

The folder of the album must not be directly in the library, but inside another one, such as
that of the artist. Otherwise cortege takes each disc for an album of its own. For
compilations, the outer folder can have any name, such as `Various`.

If the folders of the discs have other names, the tags decide: if the files in two or more
folders name the same album, the folders are the discs of that album. Otherwise each folder
is an album of its own, as in a box set:

```
The Band/
    The Box/
        The First Album/
        The Second Album/
```

## Names, years and covers

cortege takes these from the tags. The name of the folder is used where a tag is
missing, and to find the right [year](#the-year). Once an album has its `album.toml`,
neither its tags nor its folder name matter any more.

The names of the album folders can follow this pattern. Every part but the title is
optional:

```
Artist – Album (Year) {musicbrainz-ID}
The Band – The Album (1972) {musicbrainz-00000000-0000-0000-0000-000000000000}
```

| Part | Used for |
|---|---|
| `Artist – ` | not used, only removed from the title. The separator is an en dash (`–`) with spaces around it |
| `Album` | the title, if the tags name no album |
| `(Year)` | the year of the first release, see below. `(1972-02-14)` and `1972 - Album` work as well |
| `{musicbrainz-ID}` | the MusicBrainz release id, if the tags have none |

Anything in square brackets, such as `[vinyl]`, is ignored.

### The artist

The artist of the album is the album artist in the tags. If they name none, it is the artist
with the most tracks, or `Various Artists` if nobody has at least a third of them. The
tracks of a compilation keep their own artists.

### The year

`date` in `album.toml` is the date the music was first released, so an album of 1984 belongs
to 1984 even if yours is the remaster of 2008. The date of your edition goes into
`edition_date`.

The tags of a reissue often have only its own year. Put the year of the first release into
the folder name, `The Album (1984)`, or into the tag `ORIGINALDATE`. If the years in the
folder name and in the tags differ, the earliest is taken for `date` and the latest for
`edition_date`. If the year of the reissue is everywhere, cortege cannot find out the right
one. Correct `date` in `album.toml` then.

On a compilation, where the tracks have dates of their own, each track keeps its date.

### The cover

The cover is an image in the album folder named `cover`, `folder` or `front`, as `.jpg`,
`.jpeg`, `.png` or `.webp`. If there is none, cortege takes the only image in the folder, or
one with the word `cover` or `front` in its name. If the album folder has no suitable image,
cortege looks in the same way in a subfolder named `Artwork`, `Art`, `Covers`, `Cover` or
`Scans`.

## Describing the albums

In the settings of the studio, behind the gear, an admin can press "Update library". cortege
then writes a file like this into every album folder that has none:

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

From then on cortege reads this file and no longer the tags. You can edit it: your changes
and comments are kept when cortege adds new tracks later. Only the ids must stay
as they are, because the playlists find the tracks by them. A track can have its own
`artist`, `date` and `genres` where they differ from those of the album, and `composer`,
`performer`, `conductor` and `disc`.

Press "Update library" again whenever you have added albums or tracks, or renamed audio
files. Wait until all files are copied: what cortege has entered once, it does not read from
the tags again. It adds what is new to the `album.toml` files and does not change what is
there. Then it reads the library.

"Read library again" only reads the `album.toml` files and does not write any, and so does
cortege when it reads the library at night. Use it when you have edited an `album.toml`.

If "Update library" is not available, cortege cannot write into the library. The reason is
shown below the button, see also [Installing cortege](installation.md).

`date` is the date the music was first released, `edition_date` that of a later edition,
such as a remaster. [The year](#the-year) describes where cortege gets them from.

### On the command line

`cortege describe` writes the same files, for example if the service may only read the
library:

```
cortege --library /mnt/music describe --dry-run
cortege --library /mnt/music describe
```

The first command only shows what would be written. After the second one, press "Read library
again" in the studio, or wait until cortege does it at night.

- `-n`, `--dry-run`: show what would be written, write nothing
- `-o DIR`, `--output DIR`: write the files below DIR instead of into the library
- `--only DIR`: only this folder of the library, may be repeated. For a folder inside an
  album, such as `CD 1`, the whole album is searched

Exit code 0 means that everything is described, 1 that there were problems (listed as
warnings), 2 that the command did not start.

## New, moved and missing albums

cortege reads the library when the service starts, once a day at 4:00, and when you press
"Read library again" in the settings of the studio, behind the gear. The first time takes a
few minutes, because cortege has to open every audio file. After that only new and changed
files are read.

**New albums and tracks** have to be entered in an `album.toml` first, with "Update library",
see [Describing the albums](#describing-the-albums). The settings of the studio list the
folders that have none.

**If you rename or move an album folder,** cortege recognizes the album by its `album.toml`,
and the playlists go on as before. "Read library again" is enough for this.

**If you rename audio files,** press "Update library". cortege recognizes a track by its
title in the tags, or by its disc and track number if the title is similar or missing, and it
stays in your playlists. If a new file has the number of a missing track but another title,
it is entered as a new track, and the settings show a note.

**If you move a track to another album,** it is a new track there. Replace it in your
playlists.

**If an album is gone** from the library, it is no longer shown, and channels skip its
tracks. They stay in the playlists, and when the album is back, they are played again. If
many albums are gone at once, cortege changes nothing, because then a disk or a network
share is probably missing. If you really removed them, an admin can confirm it in the
settings of the studio. On the command line, that is
`cortege --library /mnt/music scan --allow-missing`.

## Measuring the tracks

After reading the library, the service measures how loud each track is at its beginning and
its end, and whether there is a long silence in it. cortege needs this to begin the next
track at the right moment. Until a track has been measured, it is played to its end.

Every file has to be decoded once for this. A large library takes hours: for 1,500 hours of
music on a NAS, expect two to three with the four files that are read at the same time by
default. Tracks that are on air come first, then those in other playlists. Everything works
in the meantime, and after a restart it goes on where it was. The page On air and the
settings show how far it is.

## The volume

Some recordings are much louder than others. ReplayGain tags in the audio files say how loud
each track and each album is, and cortege uses them to play all tracks about equally loud.
Files without the tags are all turned down by the same amount, so some of them are louder or
quieter than the rest.

cortege does not write these tags itself. A program that does is
[rsgain](https://github.com/complexlogic/rsgain). Unlike cortege, it changes your audio
files: it adds the tags to them, the music stays the same.

### Every folder is an album

This is the usual case. Save these settings as `cortege.ini`. They keep a track from being
distorted when it is made louder:

```ini
[Global]
ClipMode=a
MaxPeakLevel=-1.0
TruePeak=true
```

This command goes through the whole library and takes each folder as an album of its own.
`-m 4` works on four folders at the same time:

```
rsgain easy -m 4 -p ./cortege.ini /mnt/music
```

With `-S`, it skips albums that have the tags already. This is useful when you have added new
ones.

### Several folders are one album

If each disc of an album has a folder of its own, the command above takes each disc for an
album, and one disc can become louder than the other. This command measures all files below
a folder together, with the same settings:

```
find "/mnt/music/The Band/The Double Album" -type f \
  \( -name '*.flac' -o -name '*.mp3' -o -name '*.m4a' \) \
  -exec rsgain custom --album --clip-mode=a --max-peak=-1 --true-peak --tagmode=i {} +
```

Run it after the first one, for each of these albums. Then press "Read library again" in the
settings of the studio, so that cortege reads the new values.
