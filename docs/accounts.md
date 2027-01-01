# Accounts

Without an account nothing can be seen or heard, except for channels that you open to
everyone. Add the first one on the computer where cortege runs. The command asks for the
password:

```
cortege user add ada --role admin
```

In a container, `cortege serve` can add it at the start, see
[Options](installation.md#options). If you start `cortege serve` with `--data`, use the same
`--data` here.

## Roles

Each role can also do what those before it can:

- `listen`, the default: the web player.
- `edit`: the studio with the playlists, the channels and the media library.
- `admin`: manage the accounts, open channels to everyone, and [update the
  library](library.md#describing-the-albums).

## Your own account

The name at the top right leads to the page of the account, where you change your password,
see on which devices you are signed in and sign out. You stay signed in on a device as long
as you use it at least once in 90 days.

## Managing accounts

An admin manages the accounts in the studio: the gear at the top right leads to the
settings, where you add, lock and delete accounts, change what they can do and give them new
passwords. The last admin cannot be locked or deleted.

The same on the command line:

- `cortege user list` shows the accounts, `cortege user remove ada` deletes one.
- `cortege user password ada` sets a new password. The account is signed out everywhere.
- `cortege user lock ada` signs an account out everywhere and refuses its password until
  `cortege user unlock ada`.

After five wrong passwords from the same internet address the next attempt has to wait 30
seconds, and the time doubles with each further one, up to an hour.

## Tokens

Players that cannot sign in need a token. Create one for each player on the page of your
account. Click the eye beside a token to see it, together with the finished addresses of all
channels. Such a token can only be used to listen. If you delete it, the player that uses it
stops after about ten seconds. If you change your password, your tokens stay valid.

A program that works with the API, or an [AI that makes playlists for you](ai-dj.md), needs
a token that can edit. It can do everything the role `edit` can, but not manage accounts.
Copy it when you create it, because it is not shown again. The program sends it in a header,
not in the address:

```
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/playlists
```

## Listening without an account

An admin can open single channels to everyone, see [Broadcasting to the
public](broadcasting.md).
