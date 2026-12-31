# Listening away from home

There are two ways to reach cortege from outside:

- **A VPN such as [Tailscale](https://tailscale.com/) or WireGuard on every device.**
  Nothing is public, and cortege needs no further settings. This is enough if you listen
  alone, or if everybody who listens is in your VPN anyway.
- **A web server with HTTPS in front of cortege.** Your listeners only need the address and
  an account. The web player can be [installed as an app](listening.md#as-an-app).

Each listener outside your home takes about 0.3 Mbit/s of the upload speed of your internet
connection.

## A reverse proxy

Passwords must not be sent without encryption, so do not put cortege on the internet without
a web server that does HTTPS. For nginx, this is what matters:

```nginx
location / {
    proxy_pass http://127.0.0.1:8480;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    client_max_body_size 500m;
}
```

The addresses for other players contain a [token](accounts.md#tokens), and the web server
writes every address into its log. To keep the tokens out of it, turn the log off for
`/live/`. The [complete example](../examples/nginx/radio.example.org.conf) does this.

### If the web server runs on another computer

cortege has to know its address, or it cannot tell your listeners apart: start it with
`--proxy` and that address, for example `--proxy 192.0.2.7`, or set `CORTEGE_PROXY`.
Otherwise all visitors seem to have the same address, and after five wrong passwords of one
of them all have to wait.

Without Docker, there is one more thing to do. cortege then only accepts connections from
the computer it runs on, so the web server cannot reach it. With `--host` you give the
address of this computer at which cortege is to be reached, for example its address in your
home network or in Tailscale:

```
cortege --library /mnt/music serve --host 192.0.2.10 --proxy 192.0.2.7
```

Here, `192.0.2.10` is the computer with cortege and `192.0.2.7` the one with the web server.
With `--host 0.0.0.0`, cortege can be reached at all addresses of its computer.

## An example: NAS, Tailscale and nginx

The author's station is set up like this, with an Unraid server as the NAS:

```
listener ── HTTPS ──> small server on the internet: nginx, radio.example.org
                          │
                          │  Tailscale
                          ▼
                      NAS at home: cortege in a container, port 8480
```

No port of the router at home is open, and it does not matter whether the address of the
internet connection changes or can be reached from outside at all. The small server only
passes the music on, so it does not need to be fast.

1. **cortege on the NAS.** If yours runs Unraid too, use [this
   template](../examples/unraid/cortege.xml), see [Unraid](installation.md#unraid). On any
   other computer with Docker, use [compose.yaml](../examples/compose.yaml), see
   [Docker](installation.md#docker).
2. **Tailscale on both,** the NAS and the server. The server only has to reach port 8480 of
   the NAS. If others use it too, or if you want to be careful, allow only that in the
   access rules of Tailscale.
3. **The name.** `radio.example.org` in the DNS points to the server.
4. **nginx on the server** with [this
   configuration](../examples/nginx/radio.example.org.conf) and a certificate, for example
   from [Let's Encrypt](https://letsencrypt.org/). Replace the name and the Tailscale
   address of the NAS in it.
5. **`CORTEGE_PROXY` on the NAS.** If Tailscale runs on the NAS itself and cortege in a
   container, the container does not see the Tailscale address of the server, but the
   gateway of the Docker network. This is usually `172.17.0.1`. This command shows it:

   ```
   docker network inspect bridge --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'
   ```

   Docker Compose creates a network of its own, often named after the folder, such as
   `cortege_default`. Use its name instead of `bridge`.

To check the last step, enter a wrong password five times from outside, for example on the
phone without Wi-Fi. After that, you should still be able to sign in at home, with the same
address `radio.example.org`.
