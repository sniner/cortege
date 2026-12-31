# Broadcasting to the public

cortege is made for a closed group. This page is for you if you want everyone to be able to
listen.

> [!IMPORTANT]
> In most countries you need licenses to play music to the public, for example from the
> collecting societies for authors and for performers and labels. They cost money for as
> long as you broadcast. Get them before you open a channel, unless you have all rights to
> the music or its license allows it, as CC0 does.

## Opening a channel

An admin can unfold "Sharing" on the card of a channel on the page On air and turn on
"Everyone can listen, without an account". The channel is then in the web player for
everybody, and its streams need no token. A transmitter after its name on the page On air
shows that it is open. The other channels stay hidden from people without an account.

## Many listeners

Each channel is encoded once for each format, no matter how many people listen. What grows
with their number is the traffic: a hundred listeners need about 26 Mbit/s of upload with
the web player, and 19 Mbit/s with MP3. This can be too much for your internet connection,
so check how much upload speed you have.

If it is not enough, [Icecast](https://icecast.org/) can help. It is a server for internet
radio, and you run it on a computer with a faster connection, for example a rented server.
It fetches the MP3 stream from cortege once and passes it on to everyone who listens there.
This is called a relay. In `icecast.xml`:

```xml
<relay>
    <server>192.0.2.10</server>
    <port>8480</port>
    <mount>/live/evening.mp3</mount>
    <local-mount>/evening.mp3</local-mount>
    <on-demand>1</on-demand>
    <relay-shoutcast-metadata>1</relay-shoutcast-metadata>
</relay>
```

- `server` and `port` are the address at which Icecast reaches cortege, for example through
  a VPN.
- `mount` is the address of the channel, which has to be open. `local-mount` is what it is
  called on Icecast: people listen at `http://icecast.example.org:8000/evening.mp3`.
- `on-demand` lets Icecast fetch the stream only while somebody listens.
- `relay-shoutcast-metadata` passes on the titles.

For cortege, Icecast is a single listener, so the page On air does not show how many people
listen there. Icecast has a status page for that. Covers are not passed on, only artist and
title.

It only works in this direction: Icecast has to fetch the stream. cortege cannot send it to
an Icecast or Shoutcast server.
