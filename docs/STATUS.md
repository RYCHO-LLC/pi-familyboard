# Family Board: status and maintenance notes

Last updated 2026-12-06. Spec: `PROJECT_BRIEF.md`. Steps: `BUILD_PLAN.md`.

## Where things stand

| Phase | State |
|---|---|
| 0–3 Setup, calendars, views, editing, lists, power saver | Done, committed |
| 4.1–4.5 Signal agent (Claude Haiku) | Done, committed. Verified live from both phones |
| 5.1 Lock down | Done, committed (`b42afd0`) |
| 5.2 Night mode | Done, committed. 6 AM check passed |
| 5.3 Backups to the Mac | Done, committed (`8451344`) |
| 5.4 Photo screensaver | Done, committed. Checked with real photos |
| 5.5 Wall mount | Done |
| 6.1–6.10 More home screens: week, three screens, radar, countdown, traffic map, cameras, Nest thermostat (screen and Signal), emoji keyboard | Done, merged to `main` (6.8 SD-card playback dropped) |
| Security review (2026-12-06) | Done: see Security below |

**SSH is off** (closed 2026-12-06 after Phase 6; reopened by SD card 2026-12-09 for the Wi-Fi fix and closed again the same day; checked from the Mac: port 22 times out). Changes now need SSH reopened first (see Maintenance).

## Records
The cameras and the Pi have DHCP reservations on the router, so the ufw camera rules keep matching.

Backups arrive daily on the Mac (checked 2026-12-06).

## How the board behaves
- **Daytime:** 90% brightness. After 15 min untouched the power saver starts. If there are photos, it shows them (shuffled, 7 s each, crossfade). If not, the screen goes black and the backlight goes off (DDC brightness 0, so the HDMI signal stays on).
- **11 PM to 6 AM:** dims to 20% after 1 min untouched, and back to 90% on a touch. The power saver is always black, never photos.
- **Settings:**
  - `DAY`/`NIGHT` levels: `backend/app/screen.py`.
  - `DIM_MS`, `isNight`, `PHOTO_MS`, `SLEEP_MS`: `frontend/src/App.jsx`.
- **Calendars** sync every minute. **Weather** refreshes every 15 min, using a location rounded to about 1 km.

## Security and privacy (brief section 6)
- **Firewall:** ufw denies all inbound. The board (`127.0.0.1:8000`) and Signal (`127.0.0.1:8080`) listen on localhost only; rpcbind is off. SSH is off. Checked from the Mac 2026-12-06 (IPv4 and IPv6): only SSH answers; 8000, 8080, 1984, 5080, 8554, 8888, 8889 and Docker's 2375 are closed. Ping still answers, which is harmless.
- **Wyze exceptions (step 6.6, Ryan approved 2026-12-06):** the bridge runs with Docker host networking, so ports 5080, 1984, 8554, 8888, 8889 and 8189/udp listen on all of the Pi's addresses; ufw (default deny) is what blocks them from the LAN. ufw allows UDP from the board's four cameras' LAN addresses only (rules commented `wyze …`). If the router gives a camera a new address it goes offline on the board: they are pinned by DHCP reservations; if one changes anyway, replace its rule (`sudo ufw status numbered`, `sudo ufw delete N`, then `sudo ufw allow proto udp from NEW_IP comment 'wyze NAME'`).
- **Security review (2026-12-06):** no way in from the LAN or through Signal (spoofed senders, other groups, DMs and fake board replies are all ignored). Fixed: the Wyze bridge image is pinned by digest; Mac backups are private (`umask 077`, folder 700); backups now include the Nest token. Accepted risks: the Wyze bridge (host network, root, third-party) can reach the board's and Signal's localhost services, which have no password (the digest pin limits this to the reviewed build); `admin` is in the docker group, so it is effectively root.
- **Chromium policy** (`/etc/chromium/policies/managed/familyboard.json`): only `http://127.0.0.1:8000` is allowed. Safe Browsing, metrics, search suggestions, translate, spell check, sign-in and sync are off.
- **Secrets:** `.env` is 600, `backend/data/` is 700, and the database is 600, all owned by admin.
- **Data that leaves the Pi (all connections the Pi starts):**
  - Google Calendar and iCloud: the calendars they already hold.
  - Anthropic: only the Signal messages and the events used to answer them. Under the API terms it isn't used for training and is deleted after about 30 days. Ryan chose to keep it.
  - Signal: end-to-end encrypted.
  - Open-Meteo: the rounded location.
  - Radar (step 6.3): map squares for the region around home (about 350 miles across), from the Iowa Environmental Mesonet (NOAA radar and HRRR forecast) and OpenStreetMap. The backend fetches them; map squares are kept in `backend/data/tiles/`.
  - Traffic (step 6.5): home's location and the trip addresses in `TRAFFIC_TRIPS`, to Google's Routes API, only while Screen 2 is showing (at most every 5 minutes).
  - Traffic map (step 6.5b): the same Google request with live speeds along each route, at most every 30 minutes (30 a day).
  - Accidents and closures (step 6.5b): a box around home and the routes (no addresses) to TomTom's Traffic Incidents API, at most every 10 minutes while Screen 2 is showing (70 a day). TomTom takes its key in the URL, so those URLs are never logged.
  - Wyze cameras (step 6.6): docker-wyze-bridge signs in to Wyze's cloud with the WYZE_* login from `.env` and gets the camera list. All the board's cameras (Doorbell V2 and Cam V4s) currently send video straight to the Pi over the home network (TUTK); a V4 that a future firmware update locks out of that would switch to Wyze's cloud path (the same as the Wyze app). Nothing is recorded or saved on the Pi.
  - Nest thermostat (step 6.9): reads and changes go to Google's Smart Device Management API with the Nest sign-in token (`backend/data/nest_token.json`), at most about once a minute while Screen 2 is showing. Google already holds this data (it runs the Nest).
  - The Mac: backups.

## Maintenance (SSH is off)
- **Turn SSH back on without a keyboard:** power off, put the SD card in the Mac, copy `deploy/reopen-ssh.sh` to the `bootfs` volume and append ` systemd.run=/boot/firmware/reopen-ssh.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target` to the one line in `bootfs/cmdline.txt` (keep a copy first). On the next boot it opens SSH, cleans up `cmdline.txt`, deletes itself and reboots.
- **Turn SSH back on**, at the Pi's keyboard:
  ```bash
  sudo systemctl enable --now ssh
  ```
  ```bash
  sudo ufw allow from 192.168.0.0/16 to any port 22
  ```
  Then `sh deploy/deploy.sh` from the Mac works again. To close SSH afterwards, run `sudo ufw delete allow from 192.168.0.0/16 to any port 22` and `sudo systemctl disable --now ssh.socket ssh.service`.
- **Automatic updates** (2026-12-06): `unattended-upgrades` installs Debian (incl. security) and Raspberry Pi (Chromium, kernel, firmware) updates every morning (`apt-daily-upgrade.timer`), and reboots at 03:30 only when an update needs it; the board comes back by itself. Docker images are not auto-updated (pinned). Config: `/etc/apt/apt.conf.d/52familyboard-upgrades` and `20auto-upgrades`; log: `/var/log/unattended-upgrades/`.
- **Wi-Fi pinned to one router radio** (2026-12-09): the mesh router kept steering the Pi every ~5 minutes to a radio that never let it in, so the Pi dropped off the network, sometimes for hours (Signal, Nest and cameras all stopped; only a power cut fixed it). The Wi-Fi connection (`nmcli connection show` lists its name) is now locked to the BSSID of the strong radio next to it. If that router unit is replaced or moved, update or clear the pin: `sudo nmcli connection modify "<connection>" 802-11-wireless.bssid ""` (or the new unit's BSSID from `iw dev wlan0 scan`), then `sudo nmcli connection up "<connection>"`.
- **Self-heal** (2026-12-09, `deploy/health/`, installed with `sudo sh ~/familyboard/deploy/health/install.sh`): a root timer checks the router, the internet and the board every minute. After 3 bad minutes it resets Wi-Fi (or restarts the backend); after 10 it reboots, never within 20 minutes of a boot. Diary: `/var/log/familyboard-health.log` (an hourly OK line, every failure with a snapshot). The system journal is now kept on disk (`/etc/systemd/journald.conf.d/90-familyboard-persistent.conf`, max 200 MB), so `journalctl -b -1` shows the boot before a power cut.
- **SSH by IP:** the Mac may look up `pi-familyboard.local` as the Pi's IPv6 address, which ufw blocks for SSH. Use `ssh -i ~/.ssh/familyboard -o HostKeyAlias=pi-familyboard.local admin@<the Pi's IPv4 address>`.
- **Wi-Fi power saving is off** (2026-12-06), so the Pi doesn't drop off Wi-Fi: `/etc/NetworkManager/conf.d/wifi-powersave-off.conf` holds `[connection]` / `wifi.powersave = 2`. Check with `/usr/sbin/iw dev wlan0 get power_save` (should say off). On a fresh Pi, recreate that file with sudo and reboot.
- **Wyze camera bridge** (step 6.6), started once; it restarts itself after reboots:
  ```bash
  docker compose --env-file ~/familyboard/.env -f ~/familyboard/deploy/wyze/compose.yml up -d
  ```
  After changing a `WYZE_*` value in `.env`, run the same command again. Its own status page: `http://127.0.0.1:5080` from the Pi. Logs: `docker logs wyze --tail 50`.
  **Updating it:** the image is pinned to a digest. Change both the tag and the `@sha256:` digest in `deploy/wyze/compose.yml` (`docker pull` the new tag, then `docker image inspect <image>:<tag> --format '{{json .RepoDigests}}'`), deploy, and run the command above.
- **Restart the backend** (no sudo): `pkill -f "[u]vicorn app.main:app"`. systemd restarts it.
- **Reload the screen:** `pkill -f "/usr/lib/[c]hromium/chromium"`.
- **Signal container:**
  ```bash
  docker compose -f ~/familyboard/deploy/signal/compose.yml up -d
  ```
- **Add screensaver photos:**
  1. On the Mac, convert and resize:
     ```bash
     sips -s format jpeg -Z 1600 IN.HEIC --out OUT.jpg
     ```
  2. Copy the results to `~/familyboard/backend/data/photos/` on the Pi (needs SSH, or a USB stick).
  3. `.jpg`, `.png`, `.webp` and `.gif` are used. An empty folder means the plain black power saver.

## Backups (step 5.3)
- **On the Pi:** cron runs `deploy/backup/backup.sh` at :17 every hour and sends at most one backup a day. The log is `~/.familyboard-backup.log`; the date of the last success is in `~/.familyboard-backup-day`.
- **Contents:** a consistent SQLite snapshot, `google_token.json`, `nest_token.json` and the Signal data. **Not** `.env` and not photos.
- **On the Mac:** the `authorized_keys` entry for `familyboard-backup` may only run `deploy/backup/receive.sh`, which keeps the newest 14 in `backups/` (git-ignored, readable by Ryan's Mac account only).
- **Needs:** Remote Login on the Mac with "full disk access for remote users", and the Mac awake on the home network.
- **To restore:**
  1. Unpack the newest tarball into `~/familyboard/backend/data/` on a fresh Pi.
  2. Recreate `.env` from `.env.example`.
  3. Re-run the Signal container.

## Accounts and limits
- **Claude API key:** model `claude-haiku-5-5`, about 0.03¢ per message. Ryan set a $7/month spend limit in the Anthropic Console.
- **Google OAuth token:** the Google app was published ("In production") on 2026-12-06 and Ryan signed in again, so the token no longer expires weekly. It still stops working if Ryan changes his Google password, removes the app's access, or the board is unused for 6 months; then re-run `app.google_setup signin` on the Mac and copy `data/google_token.json` to the Pi.
- **Nest (step 6.9):** Google Device Access, $5 one-time fee paid by Ryan. Its own sign-in token (`data/nest_token.json`), separate from the calendar's; to redo it, run `.venv/bin/python -m app.google_setup nest` in `backend/` on the Mac and copy the token to the Pi. The Mac keeps both sign-in files (Google and Nest client secrets and tokens) in `backend/data/`. Google allows 10 reads and 10 changes a minute.
- **Signal:** the board is a linked device on Ryan's account, so its replies show under his name with the header `[Pi-Family Board]`. If the Pi is lost or replaced, remove it from Signal's linked devices. The thermostat can be asked and changed from the group (step 6.9b).
