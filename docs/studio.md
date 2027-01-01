# The studio

The studio is at `/studio/`, for example <http://localhost:8480/studio/>. You need an
account with the role `edit` or `admin`, see [Accounts](accounts.md).

- [On air](#on-air): the channels
- [The library](#the-library): albums and tracks
- [Playlists](#playlists): make, edit and divide them

What makes a good playlist is described in [Making good playlists](playlists.md).

## On air

Every playlist has a switch "On air". When it is on, the playlist is a channel of its own
that your listeners can choose. Any number of playlists can be on air at the same time. A
channel plays its playlist over and over, whether anybody listens or not.

The page On air has a card for every channel. It shows what the channel is playing and how
many people were listening during the last 24 hours. "Timeline" lists the tracks that were
played and those that come next. At the top of the page you see how long cortege has been
running.

Click a card to open its playlist beside the page. The track that is playing now is shown
there in orange. If it belongs to a [playlist inside this
one](#a-playlist-inside-another-one), the inner playlist is opened.

"Listen" on a card plays the channel in a bar at the bottom of the page. "Pause" there keeps
the bar, so that you can go on listening later. "Stop", there or on the card, closes it.

"Insert file…" plays an audio file from your computer once, for example an announcement. It
comes after the current track, or after the next one if the current track is about to end.
Its volume is adjusted to that of the music. Listeners see the title from the tags of the
file, or the name of the file if it has none. Until it begins you can remove it again. The
file is deleted from the server after a day.

Under "Sharing" you find the addresses of the channel for other players, such as VLC. An
admin can also open the channel to everyone there, see [Broadcasting to the
public](broadcasting.md).

### From one track to the next

Many tracks fade out at the end. The next one begins as soon as a track has become quiet, at
most 8 seconds before the end of its file. If a track ends abruptly, the next one follows at
once. Silence between two tracks is left out. cortege adds no fades of its own.

Some tracks begin so quietly that it sounds like a pause. Such a track begins up to 2 seconds
earlier, while the one before is still heard.

For this, cortege has to [measure the files](library.md#measuring-the-tracks) once. Until a
file has been measured, it is played to its end.

If two tracks also follow each other on their album, nothing is changed between them. They
run into each other as on the album, or have the same pause between them. An inserted file
never overlaps with the music.

The volume is set by the [ReplayGain tags](library.md#the-volume) of the files, so that all
tracks are about equally loud. For several tracks of an album in a row, the value for the
whole album is used. The volume then does not jump from one to the next.

If the file of a track is missing, the channel goes on with the next track.

## The library

The library is shown as albums with their covers or as a list of tracks. The switch between
the two is beside the search field and shows how many of each were found. You can search for
artists, albums and tracks, and filter by genre, by year of release or by artist. If a track
has a genre or a year of its own, the filters use that and not the one of its album. The
search ignores case and accents, and the beginning of a word is enough: `beeth` finds
Beethoven.

The page of an album shows how often each track was played, when last and on which channel.
If a track is in a playlist, the name of the playlist is below it, here and in the list of
tracks. Click the name to open the playlist at this track.

How albums get into the library is described in [The music library](library.md).

## Playlists

On the page Playlists you create a playlist, or click one to open it. It stays open at the
side while you search and browse in the library. Drag tracks or whole albums into it, or use
their + button. To see the album of a track in the playlist, double-click the track while the
library is open. On a touchscreen, press and hold it.

Your changes are only in your browser until you press "Save". If the playlist is on air, the
channel uses the saved version as soon as the current track is over. To rename the open
playlist, click its name.

A playlist and its channel are shown with the covers of four albums in it. To use a picture
of your own instead, click the picture beside the name of the open playlist. The × at its
corner removes it again.

### Notes

With "Notes" above the tracks you write down what the playlist is for, what you like to have
in it and what you would rather keep out. This helps you when you come back to it months
later, and an [AI as DJ](ai-dj.md), which can read it through the API. The symbol on the
button has lines if something is written there.

The notes are saved on their own, not with the "Save" of the playlist. Everyone who can edit
playlists can read and change them, listeners cannot see them. A playlist inside another one
has its own notes.

### Branches

Every track has its cover on a line. Between two tracks there is a symbol for a new branch.
Drop a track on it, or click it and then choose a track. The playlist can then go two ways
at this point: through the new track, or past it.

A branch ends where its line joins the others again. To let it end earlier or later, drag
the symbol at that point onto another track.

The circle at the beginning of a branch shows how often it is chosen. Click the circle to
change its factor, a number up to 1: a branch with the factor 0.5 is chosen half as often as
one with 1. To put a track at the beginning of a branch, drop it on the circle. This also
works for a way that has no tracks yet.

"Simulate" goes through the playlist once, as a channel does, with chance deciding at every
branch. It shows which tracks are played this time and how long that takes.

### Trying out tracks and transitions

The ▶ button plays a single track, and only you hear it. If you are listening to a channel
in the studio, that is silent in the meantime.

The ▶▶ button plays the end of a track and the beginning of the next one, 15 seconds of
each, exactly as they are heard on the channel. Where the playlist branches, several tracks
can be the next one. There, each branch has its own ▶▶ button beside its percentage. Next to
a playlist inside the open one there is no such button.

With "Transitions" above the tracks you choose how much two tracks overlap. With "tight",
the next one begins early, while the one before can still be heard clearly. With "loose", it
begins late, when almost nothing is left to hear. With "off", every file is played to its
end and nothing overlaps. The setting takes effect at once, without "Save". If a playlist is
part of another one, the setting of the outer one is used.

### Tracks to check

A yellow track in the open playlist is worth a look. The reason is shown when you point at
it:

- The track before or after it is by the same artist. This is not marked if the two also
  follow each other on their album.
- The song is in the playlist more than once, perhaps from different albums. This is not
  marked if the songs are on different branches, so that only one of them is played.
- There are 5 seconds or more of silence in the middle of it, often before a hidden track.
  The page of its album shows where the silence is.
- The file is missing.

Above the tracks you see how many such places there are, for example "3 to check". Click it
to go from one to the next. A playlist inside the open one is not checked; open it to see
its yellow tracks.

The gray line at the bottom of a track shows how large the share of its artist in the
playlist is. It appears if there are three or more tracks by this artist. The longer it is,
the larger the share; at 15% or more it goes across the whole track.

### Finding your way in a long playlist

To find a track in the open playlist, type a part of its title, artist or album into the
field above the tracks. The first match is selected while you type, and Enter goes on to the
next one. A playlist inside the open one is not searched.

If the playlist is longer than the window, a bar at its right shows all of it, with a frame
around the part you see. Click or drag in the bar to get to another place. Each track is a
small block, and branches are in columns of their own. In a very long playlist a block
stands for several tracks and has the color of the most important one: orange is on air,
white (dark in the light design) is a match of the search, yellow is worth a look, and green
is a playlist.

### Moving and removing tracks

To move a track over a long distance, drag it onto the bar at the right. Move the pointer up
or down there, and the list scrolls with it. When you see the right place, move the pointer
back into the list and drop the track.

To move or remove several tracks at once, select them: Shift-click selects everything from
the track you clicked before, Cmd-click (Ctrl-click on Windows and Linux) adds one track or
takes it out. Then drag one of them, or press Delete. If the playlist branches within your
selection, select all branches at that place: then they stay branches and keep their
factors. If one is missing, the tracks are put one after the other. The text at the pointer
tells you what will happen, for example "5 tracks with their branches".

To move a track to another playlist, drag it onto the card of that playlist on the page
Playlists. The track is put at the end there, and that playlist is saved at once. Then save
the open playlist too, otherwise the track is in both.

There is one exception: if you have changed the other playlist before and not saved it, it
is not saved now either. Open it and save it yourself.

### A playlist inside another one

A playlist can be part of another one. Drag its card from the page Playlists into the open
playlist, like a track. When it is its turn, it is played once from its start to its end. It
can also be on a branch.

Click the inner playlist to open it. The name of the outer one is then above it, and a click
there leads back. The same playlist can be part of several others, and a change to it
applies to all of them.

On the page Playlists, a playlist that is part of another one has no card of its own.
Instead, the card of the outer one shows the number of its parts, for example "19
playlists". Click it to see them in the order they are played. You can open and duplicate
them there, drag them into other playlists, and drop tracks on them.

### Copying a playlist

"Duplicate", the symbol with two sheets on the card of a playlist, makes a copy of its saved
version and opens it, for example to try something without changing the original. It has the
same notes and is not on air. If there are other playlists inside it, these are not copied:
the original and the copy use the same ones, and a change to them applies to both.

### Keeping a version in a file

The symbol with the arrow on the card of a playlist exports its saved version to a file, with
the playlists inside it. "Export all" at the top of the page puts all of your playlists into
one file. Do this before you try something you may want to take back, or before an AI works on
a playlist: cortege itself keeps no older versions.

"Import" brings the playlists back from such a file. What is here already as in the file stays
as it is. If a playlist is different now, you are asked first:

- "Replace" brings back the version in the file. If the playlist is on air, its channel goes
  on with that version after the current track.
- "Keep both" gives the one from the file another name, such as "Evening copy".

The file has the tracks and branches, the notes, the transitions and the picture. It does not
have the music, and not whether a playlist was on air. A track that is no longer in the library
is marked as missing. The file is only for the library it comes from, because the tracks have
other ids in another one.

It is a text file with a line for each track, so you can keep it in Git and compare versions.
A script gets it with a [token](accounts.md#tokens) that can edit, here with all playlists:

```
curl -s -H "Authorization: Bearer $CORTEGE_TOKEN" http://localhost:8480/api/playlists/export > playlists.json
```

This does not replace a [backup of the database](installation.md#where-cortege-keeps-its-files), which also has the
accounts and the statistics.

### Making a playlist from an M3U file

You can also make a playlist from an M3U file, or a text file with one path per line,
absolute or relative to the library:

```
cortege --library /mnt/music import evening.m3u --channel Evening
```

The playlist gets the name of the file, or that given with `--name`. `--channel` puts it on
air at once, on a channel of this name. If there is a playlist of the same name already,
`--replace` replaces its tracks.

cortege has to know the library before you can import anything. If `cortege serve` has not
run yet, run `cortege scan` first.
