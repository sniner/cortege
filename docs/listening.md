# Listening

- [The web player](#the-web-player)
- [As an app](#as-an-app)
- [Other players](#other-players)

## The web player

The web player is at the address of cortege itself, for example <http://localhost:8480/>. It
shows the channels and what they play now. A click on a channel plays it and shows it large.
The button with the four squares leads back to the channels, while the music goes on.

The button at the bottom right lists the tracks that were played before. The tracks to come
are not shown.

"Pause" turns off the sound, and the page goes on showing what the channel plays. "Stop"
also leads back to the list of channels. As with any radio, the channel goes on in the
meantime: when you press "Play" again, you hear what is on at that moment.

## As an app

The web player can be installed, so it has an icon of its own and fills the whole screen.
This needs an address with HTTPS, see [Listening away from home](internet.md).

- iPhone and iPad: open the web player in Safari and choose "Add to Home Screen" in the
  share menu. You may have to sign in once more in the app.
- Android: choose "Install app" or "Add to Home screen" in the menu of Chrome.
- Computer: Chrome, Edge and Brave show a button for it in the address bar. An arrow in the
  title bar of the app hides that bar, which leaves more room for the player.

The app always loads the current version from cortege. It cannot play without a connection.

## Other players

You can also listen with VLC, an internet radio, a media center or any other player that can
open a stream. Every channel has two addresses for this. For a playlist with the name
"Evening" they are:

- `/live/evening/index.m3u8?token=...`: HLS with AAC, 256 kbit/s
- `/live/evening.mp3?token=...`: MP3, 192 kbit/s, with artist and title

If the name has several words, there are hyphens between them. The addresses do not change
when you rename the playlist later or switch it off and on again.

If your player can use HLS, take that, because the quality is higher. MP3 works almost
everywhere.

The token takes the place of the login. Create one for each player on the page of your
account, which also has the finished addresses to copy, see [Tokens](accounts.md#tokens). A
channel that is open to everyone needs none.
