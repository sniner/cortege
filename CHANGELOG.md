# Changelog

Format: [Keep a Changelog](https://keepachangelog.com)

## [0.6.0] - 2027-01-01

### Added

- **"Update library"** in the settings of the studio writes the `album.toml` files for new music and
  renamed files and then reads the library. Until now this was only possible with `cortege describe` on
  the command line. Only admins can use it, and cortege has to be able to write into the library. If it
  cannot, the button is disabled and the reason is shown
- **Removed albums**: if many albums are gone from the library at once, an admin can confirm in the
  settings that they were removed. Until now this needed `cortege scan --allow-missing`
- **Export and import of playlists**: on the page Playlists you can save a playlist with those inside it, or
  all of them, in a file and bring them back later, also after you have deleted them. The file is for the
  same library. In the API these are `GET /api/playlists/export` and `POST /api/playlists/import`
- **Notes on a playlist**: with the new button "Notes" you write down what a playlist is for, what belongs
  in it and what does not. An AI that works on your playlists can read them too: they are in the answers
  for playlists as `notes` and are changed with `PUT /api/playlists/{id}/notes`. The instructions in
  `examples/ai-dj/AGENTS.md` tell it to
- **Albums of a playlist**: double-click a track in the open playlist to see its album in the library
  beside it. On a touchscreen, press and hold the track

### Changed

- **Examples for Docker Compose and Unraid**: the library is no longer mounted read-only, because "Update
  library" writes into it. For a container you have already, remove `:ro` from the folder of the music,
  or on Unraid set its access mode to "Read/Write", and make sure that the user of the container may
  write there. Without this, everything else works as before
- **Transitions**: a track with a very quiet beginning sounded as if there were a pause before it. Now it
  begins up to 2 seconds earlier, while the track before is still heard. Nothing changes with "off" and
  for tracks that follow each other on their album
- **Renamed files** are also recognized by their title, so they stay in the playlists if their track
  numbers were changed or are missing

### Fixed

- **Listening in the studio**: "Stop" on the card of a channel only paused it, and the bar at the bottom
  stayed until the page was loaded again. Now it stops the channel, and the bar has such a button too
- **Names of playlists**: two playlists could have names that look the same, if one of them had been typed
  and the other one copied from a file name on a Mac, with umlauts or accents in them
- **Renamed files**: if the track numbers were changed as well, files could take the place of other tracks
  of the album, and playlists played the wrong music. A new file that has the number of a missing track but
  another title is now entered as a new track, and a note says so
- **`cortege describe`**: if a folder such as `CD 1` was added to an album folder that has audio files and
  an `album.toml` of its own, this `album.toml` was replaced by one with only the tracks of the new folder
  and another id. Now the new folder gets its own `album.toml` and the other one stays as it is
- **`cortege describe --only`** with such a folder did the same. This needs threnody 0.3.0
- **`cortege describe --only`** with a folder deeper inside an album that has an `album.toml`, such as
  `Box/Extras/CD 1`, could put the new files in the place of other tracks of the album. Playlists with
  these tracks then played the wrong music. Now the folder of the album is searched as a whole
- **`cortege describe`** left out an album if the name of any file in its folder was not valid UTF-8. Now
  it only does so if it is the name of an audio file. An image with such a name is not taken as the cover

## [0.5.1] - 2027-01-01

### Changed

- **API**: a `weight` above 1 is refused when a playlist is saved. The description has always named this
  limit, but it was not checked. Playlists that are stored with a larger one are played as before
- **Playlists**: the list of playlists loads faster, above all with long playlists

### Fixed

- **Channels**: if ffmpeg could not be started or the database could not be opened, even if only once,
  the HLS or MP3 stream of a channel was gone until the service was restarted. Now it is tried again
  after a second
- **Channels**: an unexpected error in one channel stopped all channels from taking over changes and from
  storing what they played. Now only that channel is affected
- **Volume**: new ReplayGain tags only had an effect from the next round of the playlist on, which can be
  days later. Now they apply from the next track on, once the library has been read again. The same is
  true of corrected titles in players that show those of the MP3 stream
- **MP3 streams**: when a channel was switched off, players stayed connected to it without any sound. Now
  the stream ends
- **Reading the library**: while the covers inside the audio files were checked, pages could hang, and
  saving a playlist failed if that took longer than 30 seconds. This happened mainly when a library
  without separate image files was read for the first time
- **Database**: after an error while something was being stored, such as a full disk, later changes could
  be lost without a message, and the log did not name the actual error
- **Listeners**: the statistics of a channel that was switched off went on with the last number of
  listeners. Now they go down to 0
- **Accounts**: whoever had an account could try any number of passwords for other accounts without having
  to wait, because every login of their own reset the count. Now a login only resets it for the same
  account
- **album.toml**: an `id` with a slash was accepted, but the album could neither be opened nor played. Now
  it is reported as a problem when the library is read
- **Pictures**: some damaged files, mainly AVIF, caused an internal error as the picture of a playlist or as
  a cover. Now they are treated like any other picture that cannot be read
- **Search**: text copied from a file name on a Mac was not found if it had umlauts or accents

## [0.5.0] - 2026-12-30

### Added

- **Web player**: a "Stop" button beside "Pause" leaves the channel and leads back to the list
- **Open playlist**: a bar at the right shows all tracks and branches at once, with the track on air
  in orange, matches of the search in white (dark in the light design), tracks to check in yellow and
  playlists in green. Click or drag in it to get to another place. It replaces the scroll bar and is
  there when the playlist is longer than the window
- **Open playlist**: to move a track over a long distance, drag it onto that bar. The list scrolls to
  the place beside the pointer, and the track can be dropped there. This also works for albums and
  for new branches

### Changed

- **Open playlist**: the part above the tracks has a new layout and a color of its own. The name, "On air"
  and "Save" are at the top, and below them is what helps to work in the list: undo, search, the
  tracks to check, "Simulate" and "Transitions". "Save" is orange when there is something to save
- **Open playlist**: it is wider beside the pages On air and Playlists, whose cards had a lot of empty
  space. Beside the library its width is the same as before
- **On air**: the cover of the current track is larger, and the picture of the channel is a small one
  beside its name
- **Playlists**: the symbols for duplicating and deleting have no frame until you point at them
- **Web player** and **On air**: the channels are sorted by name and no longer in the order in which
  they were first put on air
- **Playlists**: names with an umlaut or an accent are sorted like those without, `Übermut` before `Zoo`
- **Open playlist**: the track that plays now has a small transmitter in the corner of its cover. The
  symbol before it covered the whole picture

### Fixed

- **Open playlist**: when the first track of a branch was moved or removed, or the end of a branch was
  changed, the branch changed places with those beside it. A track dragged into another branch
  seemed to stay where it was
- **Open playlist**: after a click into the playlist, the arrow keys, Page Up, Page Down, Home and End
  scroll it and no longer the page on the left
- **Web player**: Safari went on loading the sound after "Pause", about 115 MB per hour
- **Web player**: near the end of a track, "Pause" already showed the next one, and "Play" the one
  before again. After a longer pause "Play" briefly showed the track that was paused
- **Web player**: on an iPhone, changing to another channel played a moment of the one before again
- **Web player as an app**: on an iPhone there was an empty strip at the bottom of the screen

## [0.4.2] - 2026-12-30

### Changed

- **On air**: a click on the card of a channel opens its playlist at the track that plays now, also
  when that is in a playlist inside the other one
- **Open playlist**: the whole row of the track that plays now is colored, not only its cover

## [0.4.1] - 2026-12-30

### Fixed

- **Transitions**: when there is nothing but a very faint noise after a silence at the end of a track,
  the track ends before the silence. The next one began too late, and the track was yellow because
  of a silence in the middle of it. The files are not measured again for this

## [0.4.0] - 2026-12-30

### Added

- **Loudness of the tracks**: after reading the library, the service measures once how loud each
  track is at its beginning and its end, and whether there is a long silence in it. The page On air
  and the settings show how far it is. A large library takes hours, and the database grows by about
  700 bytes per track
- **Open playlist**: a track with 5 seconds or more of silence in the middle of it is yellow, with
  the length and the place. The page of its album says it too
- **Open playlist**: "Transitions" sets how early the next track begins: `tight`, `normal`, `loose`, or
  `off` to play every file to its end as before. A copy of the playlist has the same setting
- **API**: `PUT /api/playlists/{id}/blend` changes that setting, and `/api/transition` takes it as
  `blend`
- **API**: a track has `silence`, the longest one between two sounds

### Changed

- **Channels**: the next track begins when the one before has faded away, up to 8 seconds before its
  end, and silence between two tracks is left out. This works as soon as the files have been
  measured. Tracks that follow each other on their album are played as they are there, and inserted
  files do not overlap with the music. The ▶▶ button plays the transition the same way, ▶ still plays
  the whole file
- **Open playlist**: the line above the tracks is shorter. The shortest and the longest duration are
  shown when you point at it

## [0.3.1] - 2026-12-29

### Added

- **PyPI**: cortege can be installed with `uv tool install cortege`. git is no longer needed. If you
  installed it from GitHub before, run `uv tool install --upgrade cortege` once to switch over

### Changed

- **`cortege serve`**: tries out at the start whether ffmpeg can do everything that cortege needs. If
  not, it says what is missing and ends. Before, it started, and the channels stayed silent

## [0.3.0] - 2026-12-29

### Added

- **Library**: a switch beside the search field shows albums or tracks, with the number of each that
  were found. The genre, the year and the order apply to tracks too, tracks can be browsed without
  a search, and the list goes on as you scroll instead of ending after the best 50. The browser
  remembers which of the two was used last
- **`GET /api/tracks`**: takes `genre`, `artist`, `from`, `to`, `sort` and `offset` like
  `/api/albums`, and `q` can be left out. Each track has its `year`
- **Open playlist**: tracks that are worth a look are yellow: the same artist twice in a row, a song
  that is in the playlist more than once, a missing file. "3 to check" goes from one to the next
- **Open playlist**: a gray line at the bottom of a track shows how much of the playlist is by its
  artist, from three tracks on
- **Open playlist**: the ▶▶ button of a track plays the transition to the next one, the last 15
  seconds of the one and the first 15 of the other. Where branches begin, each has its own
- **Open playlist**: several tracks can be moved or removed at once, also to another playlist.
  Shift-click selects a range, Cmd-click or Ctrl-click single tracks. Branches go along with their
  factors if all of them are selected
- **Playlists**: every playlist can have a picture of its own, on air or not. Open it and click the
  picture beside its name, the × at the corner removes it. A duplicate starts without it. Every
  format that the browser can show is possible, also SVG
- **API**: tracks have their `position` on the album, and the tracks of a channel say whether their
  file is `missing`. `/api/transition` returns the transition from one track to another as WAV
- **Moving a track to another playlist**: drag it from the open playlist onto another one on the
  page Playlists. It is put at the end there
- **Library**: the + button of a track that is in the open playlist already is a tick. A click adds
  the track once more, and a message says how often it is in there

### Changed

- **Channels**: a channel without a picture of its own shows four covers from its playlist instead of
  its first letter. The picture is chosen at the open playlist, no longer on the page On air.
  Pictures that were chosen before are kept
- **API**: the picture is set with `PUT /api/playlists/{id}/icon` and removed with `DELETE`;
  `PUT /api/channels/{channel}/icon` is gone. Playlists have an `icon`, channels have `covers`
- **API**: `/api/albums/{album}/tracks/{track}/audio` returns the track as WAV with the volume it has
  in a channel, instead of the original file
- **Database**: it is converted at the first start, after which older versions of cortege can no
  longer open it. Make a copy of `cortege.db` before the update if you may want to go back
- **`cortege describe`**: the artist of an album is also taken from the tag `ALBUM ARTIST`, and the
  year of FLAC, Ogg and Opus files from `YEAR` if there is no `DATE`. `--only` finds a folder in
  upper or lower case and with accents in any Unicode form, and refuses one outside the library
- **Listening to a track**: its ▶ button becomes ■ while it is playing. A track whose file is
  missing has none
- **Open playlist**: narrow tracks no longer show their length, which leaves more room for the title.
  Point at the track to see it
- **Playlists**: a playlist that is part of another one no longer has a card of its own. It is in
  the card of the other one, which shows its parts in the order they are played after a click on
  their number. A part that is opened there has the way back above its name
- **Playlists**: the buttons to duplicate and delete a playlist are symbols now

### Fixed

- **`cortege describe`**: titles of tracks and albums were cut off at a semicolon, "Moderato; Allegro"
  became "Moderato". Existing `album.toml` files are not changed, correct `title` there
- **Damaged audio files**: some kinds of damage stopped `cortege scan` and `cortege describe`. Such a
  file is reported like any other that cannot be read
- **Library**: the search and the filters were lost on the way to another page and back. "Library" in
  the menu leads back to them now, and a second click shows all albums
- **Library**: a search typed on the page of an album had no visible effect. It shows the results now
- **Library**: after going back in the browser, the search field could be empty although the list was
  that of a search
- **Open playlist**: removing the track before some branches changed their factors
- **Open playlist**: with a click on one playlist and right after it on another, the one that took
  longer to load was open in the end. It is always the last one now
- **Open playlist**: an album that was still loading was added to another playlist if that had been
  opened in the meantime
- **Open playlist**: after the menu of the right mouse button, a track could stick to the pointer
- **Open playlist**: "only in this branch" could make other branches more likely
- **Timeline of a channel**: tracks whose file is missing are marked there as well, and no longer
  lose their mark in the open playlist
- **Player of the studio**: on a phone, the cover was on top of the text, and the slider left no room
  for the title
- **Listening to a track**: in Safari, the slider led to the wrong place in FLAC files. On an iPhone
  the volume was not that of the channel
- **"Insert file…"**: some damaged Ogg and Opus files caused an error. AIFF files keep their title
- **Open playlist**: in a narrow window "on air" covered the title of the track that is playing. It is
  a symbol on the cover now

## [0.2.5] - 2026-12-29

### Fixed

- **Web player as an app**: on an iPhone the background now reaches to the top of the screen. The app
  has to be removed from the Home Screen and added again for this
- **Web player**: Safari added dots to the letter in the icon of the channel

## [0.2.4] - 2026-12-29

### Changed

- **Web player**: the channel being heard always fits the window, so nothing has to be scrolled. The
  background has the colours of the cover, also on a phone. What was played before is no longer
  below the player: a button beside "Play" opens the list. The way back to the
  channels is now a symbol
- **Web player as an app**: Chrome, Edge and Brave on a computer can hide the title bar of the app

## [0.2.3] - 2026-12-28

### Added

- **Web player as an app**: it can be installed on a phone or a computer if cortege has an address
  with HTTPS. See "As an app" in the README
- **No connection**: if cortege cannot be reached, a page says so and offers to try again

## [0.2.2] - 2026-12-28

### Changed

- **Web player**: it shows either the channels or, after a click on one, only that channel with a
  large cover. "Channels" at the top and the back button lead back to the others while the music goes
  on, and a bar at the bottom shows what is playing. In a wide window the covers are larger, and the
  last played tracks are beside the cover

## [0.2.1] - 2026-12-28

### Added

- **Mark for open channels**: a transmitter after the name of a channel on the page On air shows that
  everyone can listen to it without an account

### Fixed

- **On air**: the card of a channel shows how many people are listening now. Before, it only had the
  highest number of the last 24 hours, which was easy to mistake for it

## [0.2.0] - 2026-12-28

### Added

- **Docker image**: `ghcr.io/sniner/cortege`, for amd64 and arm64. See "Using the Docker image" in
  the README
- **Options as environment variables**: `CORTEGE_LIBRARY`, `CORTEGE_DATA` and others, listed by
  `cortege --help`
- **Login**: the web player and the studio need an account now. After five wrong passwords the next
  attempts have to wait, longer each time
- **Settings**: the gear in the studio leads to a page where admins add, lock and delete accounts
- **Open channels**: under "Sharing" on the card of a channel an admin can let everyone listen to it
  without an account
- **Tokens**: players that cannot sign in, such as VLC, play a channel with a token in the address.
  Everyone manages their own on the page of the account: create, name, show and delete them, and copy
  the finished addresses
- **Tokens that can edit**: a program or an AI can work on the playlists over the API without your
  password. Such a token cannot manage accounts and is shown only once, when it is created
- **`cortege user`**: adds, lists, locks and deletes accounts, and sets their passwords. The role
  says whether an account can only listen, also use the studio, or also manage the accounts. Add the
  first one with `cortege user add NAME --role admin`; until then nobody can sign in
- **First account from the environment**: `cortege serve` adds the account named by
  `CORTEGE_ADMIN_NAME` and `CORTEGE_ADMIN_PASSWORD` (or `CORTEGE_ADMIN_PASSWORD_FILE`) if there is
  none of that name, for example in a container
- **Page of the account**: change your password, see on which devices you are signed in, and sign out
- **`--proxy`** for `cortege serve`: the address of a reverse proxy on another computer. See
  "On the internet" in the README

### Changed

- **Streams**: `/live/` needs a login or a token. Players such as VLC need a new address, which you
  can copy on the page of your account
- **API**: `/api/` needs a login or a token that can edit
- **"Read library again"** and the notes about the last reading are in the settings of the studio. At
  the end of the media library they were out of reach, because more albums are loaded on the way
- **Database**: it is converted at the first start, and cortege 0.1.0 cannot open it afterwards. Make
  a copy of `cortege.db` before the upgrade if you may want to go back

### Fixed

- **`cortege describe`**: a compilation without an album artist in the tags gets the artist "Various
  Artists" and no longer that of one of its tracks. Existing `album.toml` files are not changed:
  correct `artist` there, and give the tracks without an `artist` of their own the old one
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
