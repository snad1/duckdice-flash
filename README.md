# DuckDice Flash on a server

A remote desktop on the server: a normal Chromium that you use through noVNC, exactly like your laptop browser.
You log in, install Violentmonkey and your own userscript, load your preset and start it yourself.
A small watcher reads your balance through DuckDice's public API and reports to Telegram. It never touches the page.

## Safety
- The browser profile in `data/` is your logged-in DuckDice session. Turn on 2FA and the withdrawal lock first.
- noVNC listens on `127.0.0.1:6080` only, never a public port. Host nginx serves it over HTTPS behind a login
  (see "Web access"), or use an SSH tunnel.
- Chromium runs with `--no-sandbox`. Docker's default seccomp and AppArmor block Chromium's own sandbox, so the
  container (non-root user, 3 GB cap) is the boundary. Use this browser for DuckDice only.
- Telegram can only warn you. Add a stop rule to the preset itself, "PROFIT: Balance Below or equal <floor> -> Stop",
  so DuckDice stops Flash in the middle of a run.

## Deploy with Coolify
1. New resource > Public Repository > `https://github.com/snad1/duckdice-flash`, branch `main`.
2. Build Pack: Docker Compose, Base Directory `/`, Docker Compose Location `/compose.yml`.
3. Environment variables: every key in `.env.example`. Change them in Coolify, not in a file on the server,
   then redeploy: the container reads only Coolify's values.
4. Webhooks > GitHub: set a secret. In GitHub, Settings > Webhooks: payload URL
   `https://<coolify>/webhooks/source/github/events/manual`, content type `application/json`, the same secret, push only.
5. Deploy once, then give the browser its data folder. Coolify binds `./data` to
   `/data/coolify/applications/<app-uuid>/data`, keeps it across deploys, and creates it owned by root:
   ```sh
   D=/data/coolify/applications/<app-uuid>/data
   curl -fsSLo $D/autobet-clicker.user.js \
     https://raw.githubusercontent.com/snad1/duckdice-flash/main/userscripts/autobet-clicker.user.js
   chown -R 1000:1000 $D && chmod 700 $D
   ```
   Restart the container. The folder holds the browser profile, so your DuckDice login survives every rebuild.
6. Every push to `main` rebuilds and restarts the container: Flash stops once, press START again.

GitHub Actions only runs the tests; Coolify does the deploy.

## Without Coolify
```sh
cp .env.example .env && chmod 600 .env && nano .env
mkdir -p data && cp userscripts/autobet-clicker.user.js data/ && chown -R 1000:1000 data && chmod 700 data
docker compose up -d --build
```

## First time in the browser
1. Open your noVNC address (see "Web access") and log in.
2. Enter `VNC_PASSWORD`.
3. Log in to DuckDice. If Cloudflare shows a checkbox, click it.
4. Install Violentmonkey from the Chrome Web Store. Open `chrome://extensions`, Violentmonkey > Details,
   turn on "Allow access to file URLs". Then open `file:///data/autobet-clicker.user.js` and click Install.
   (The server copy of `userscripts/autobet-clicker.user.js` lives in `data/`.)
5. Open Dice > FLASH, Load Preset, check bet, chance and rules, then press START on the script's panel.
6. Close the noVNC tab; the browser keeps running on the server. Send `/reset` so the change counts from now.

## Web access
Host nginx proxies `https://vnc.example.com` to `127.0.0.1:6080`, WebSocket included. The site has a
login (`auth_basic`, file `/etc/nginx/vnc.htpasswd`), a rate limit of 60 requests a minute per IP (burst 300),
and `noindex`. `/` opens `vnc.html` and connects on its own. Certbot provides the TLS certificate.

- Read the login on the server: `cat /root/vnc-login.txt`.
- New password:
  `printf 'snad:%s\n' "$(openssl passwd -apr1 'NEW-PASSWORD')" > /etc/nginx/vnc.htpasswd && systemctl reload nginx`
- Without the domain: `ssh -N -L 6080:127.0.0.1:6080 <server>`, then http://localhost:6080/vnc.html.

## Telegram control of the clicker
The clicker (v3.6) asks the watcher every 2 s for a command at `http://127.0.0.1:8765/clicker`, inside the
container only, and reports its state back. After `/reload` or `/restart` it is STOPPED until you send `/run`;
look at `/shot` first, since DuckDice may have dropped your preset. `/start` (sent by Telegram when a chat
opens) never starts betting. A command not picked up within 60 s is dropped.

### Auto-recover
A confirmed `/run` turns auto-recover on. The watcher restarts the browser and sends `/run` to the new
page by itself, with a Telegram message and a screenshot, when:
- the page stops reporting for 60 s (tab crashed with "Aw, Snap", blank or frozen), or
- the page is alive but the balance has not changed for `FLASH_STALL_MINUTES` (Flash stuck on FLASHING).
  This waits while the balance can't be read. A restarted page that stays silent for 120 s is tried again;
after 3 tries in 30 min it gives up and tells you.

It turns off on `/stop`, STOP on the panel, `/reload`, `/restart`, a reload by hand in noVNC, and any
container restart (a deploy never starts betting by itself). `/status` shows whether it is on.

To update the clicker: copy `userscripts/autobet-clicker.user.js` into the data folder, open
`file:///data/autobet-clicker.user.js` in the server browser and click Reinstall in Violentmonkey.

## Telegram
| Command | Does |
|---|---|
| `/status` | Balance, change since `/reset`, minutes since the balance last moved, clicker state |
| `/shot` | Screenshot of the server screen |
| `/run` | Start the clicker. Replies once the page confirms, then sends a screenshot: check the bet and preset |
| `/stop` | Stop the clicker. A Flash run already going finishes on its own |
| `/reset` | Count the change from the current balance |
| `/reload` | Restart the browser (frees its memory); your login and the clicker stay. Press START after |
| `/restart` | Restart the whole container: screen, browser and watcher |

The DuckDice tab grows in memory while Flash runs; at the cap the kernel kills it and bets stop.
Send `/reload` when the stall alert comes, or now and then as routine.

Alerts, each once until it clears: balance below `FLASH_FLOOR`, no balance change for `FLASH_STALL_MINUTES`,
balance can't be read. Plus an hourly update. The watcher reads the balance every 30 s.

## Logs and updates
Push to `main`; Coolify rebuilds. Logs are in Coolify, or `docker logs -f <container>` on the server.

## Tests
`pip install -r requirements.txt -r requirements-dev.txt`, then `APP_ENV=testing pytest -q`.
