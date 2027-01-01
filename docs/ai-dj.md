# An AI as DJ

Putting together a good playlist of 150 tracks takes an evening. An AI can do most of that
work: you tell it what you want to hear, it searches your library for suitable tracks, puts
them in order and saves the playlist in cortege. You then listen to it in the studio and
change what you do not like.

cortege itself contains no AI and sends nothing to anybody. You use the AI of your choice
and decide what it may do.

## What it can do for you

For example, you can ask:

- "Make a playlist for a quiet evening, about eight hours, mostly singers with a guitar.
  Nothing sad."
- "Look through my playlist Evening. What does not belong there?"
- "Add alternatives in ten places of Evening, so that it does not always sound the same."
- "My playlist Rock has 900 tracks. Divide it into parts and put these together into one
  playlist."
- "Which albums in my library are in none of my playlists, although they would go well with
  Evening?"

## Setting it up

You need an AI that can run commands on your computer, such as Claude Code, Codex or Gemini
CLI. If yours can only chat, there is [another way](#if-your-ai-can-only-chat).

1. **Create a token.** On the page of your account, enter a name such as "DJ", choose "Can
   edit" and copy the token. It is shown only once. Your account needs the role `edit` or
   `admin` for this.
2. **Copy the instructions.** Put [AGENTS.md](../examples/ai-dj/AGENTS.md) into an empty
   folder. It tells the AI how to use the API, how to build a playlist and what it may do
   without asking you. Enter the address of your cortege and what you like. What each
   playlist is for belongs in its [notes](studio.md#notes). Codex and Claude Code read this file by themselves. For Gemini CLI,
   rename it to `GEMINI.md`. Claude Code ignores it if there is a `CLAUDE.md` in the same
   folder or in one above; rename it to `CLAUDE.md` then.
3. **Start the AI in this folder.** Before that, put the token into an environment variable,
   so that it is neither in the chat nor in a file. In bash or zsh, enter this, paste the
   token and press Enter:

   ```
   read -rs CORTEGE_TOKEN && export CORTEGE_TOKEN
   ```

Ask for something small first, such as "Which playlists do I have, and what do you think
they are for?"

## How to get good playlists

The AI knows a lot about music, but nothing about you:

- **Say what the playlist is for.** "For cooking with friends" helps more than "pop". Write it
  into the [notes](studio.md#notes) of the playlist: then every AI finds it there, and you do
  not have to say it again.
- **Say what you cannot stand, and why.** "No screaming" helps with every track, "not this
  song" only with one.
- **Tell it afterwards what was wrong,** and let it add that to the notes of the playlist, or
  to its instructions if it is true of all playlists. It then knows it the next time.

## What to look out for

- **The AI does not hear the music.** It knows many songs from texts about them, but it can
  be wrong, above all with unknown bands. Listen to the playlist before you put it on air,
  at least to the transitions with ▶▶.
- **With this token, the AI can change and delete playlists,** and put them on air or take
  them off. It cannot manage accounts, change your password or open a channel to everyone.
  cortege keeps no older versions of a playlist, so [export it to a
  file](studio.md#keeping-a-version-in-a-file) first if it is important to you.
- **What the AI reads goes to its provider,** unless it runs on your own computer: the
  titles in your library, your playlists and the notes on them, and how often each track was
  played.
- **When you no longer need it,** delete the token on the page of your account.

## Large libraries: threnody

Through the API, the AI finds tracks by title, artist, album, genre and year. For other
questions, such as "Which composers and musicians are on many of my albums?", it would need
a great number of requests.

[threnody](https://github.com/sniner/threnody) is made for this. It writes what the tags say
about your library into an SQLite database, which the AI can search in one step. cortege
uses it to read the tags, but you can also use it on its own:

```
uv tool install threnody
threnody --db music.db scan /mnt/music
```

Put `music.db` into the folder of the AI. The instructions already say what it is for. Run
the scan again when you have added music. It only reads the library.

## If your AI can only chat

Give it a list of your tracks as a file, and let it choose from that. With the database of
threnody, this writes all tracks of a genre to a file:

```
sqlite3 music.db "SELECT a.folder || '/' || t.file FROM track t
  JOIN album a ON a.id = t.album_id JOIN track_genre g ON g.track_id = t.id
  JOIN genre ON genre.id = g.genre_id WHERE genre.name = 'Folk'" > folk.txt
```

Ask for an answer with one path per line, exactly as in the file. Save it as `evening.txt`
and import it:

```
cortege --library /mnt/music import evening.txt
```

Such a playlist has no branches, but you can add them in the studio.
