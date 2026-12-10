# Build Plan

One step at a time. Each step has an owner and a "done when" check.
**You** = Ryan does it by hand (hardware, accounts, anything on the Pi itself). **Claude** = Claude Code does it in this repo, after you approve.
Claude Code ticks a box only after you confirm the "done when" check passed.

## Phase 0 — Hardware and setup

- [x] **0.1 Assemble** (You). Fit the Active Cooler on the Pi 5. Mount the Pi on the back of the SunFounder screen. Connect the Pi's micro HDMI port 0 (next to USB-C) to the screen's HDMI, the screen's USB-A touch cable to a Pi USB port, and the screen's USB-C power output to the Pi's USB-C input. Power the screen with its 12 V adapter.
  Done when: the Pi powers on from the screen alone.
- [x] **0.2 Flash the OS** (You, guided). Raspberry Pi Imager on the Mac: Raspberry Pi 5, latest Raspberry Pi OS (64-bit) with desktop. In OS customisation set hostname `pi-familyboard`, user `admin`, Wi-Fi, time zone, and enable SSH with a password for the build period.
  Done when: the Pi boots to the desktop on the screen.
- [x] **0.3 First-boot checks** (You run, Claude interprets). Update the OS; confirm 1280 x 800, touch works, `vcgencmd get_throttled` returns `throttled=0x0`, idle temperature is reasonable.
  Done when: you paste the outputs and Claude confirms power and display are healthy.
- [x] **0.4 Repo scaffold** (Claude). git init, folder layout (`backend/`, `frontend/`, `deploy/`, `docs/`), `.gitignore`, `.env.example`, README.
  Done when: you've looked over the layout.
- [x] **0.5 Deploy path** (Claude proposes, You approve). How code gets from the Mac to the Pi during the build (e.g. a script that rsyncs over SSH on the home LAN). Remote access stays off; this is LAN-only and is removed in Phase 5.
  Done when: a test file lands on the Pi with one command.

## Phase 1 — Board on the wall, read-only

- [x] **1.1 Backend skeleton** (Claude). FastAPI app, SQLite with migrations, `members` table seeded with Ryan and Julie, `/health` endpoint, tests.
- [x] **1.2 Front-end skeleton** (Claude). Vite + React + Motion, fixed 1280 x 800 layout, clock, Inter font, design tokens for member colors.
- [x] **1.3 Kiosk mode** (Claude writes, You install). systemd services for the backend; Chromium kiosk to `http://localhost` on boot; cursor hidden; no screen blanking during the day.
  Done when: rebooting the Pi lands on the board with no desktop visible.
- [x] **1.4 Weather** (Claude). Open-Meteo, cached, current + next hours.
- [x] **1.5 Google Calendar read-only** (Claude, You do the Google Cloud console and OAuth consent). Token stored outside git.
- [x] **1.6 iCloud CalDAV read-only** (Claude, You create the app-specific password at appleid.apple.com and put it in `.env`).
- [x] **1.7 Today view** (Claude). Today's events per person, member colors, live refresh.
  Done when: a real event from each calendar shows on the Pi.

## Phase 2 — Real calendar

- [x] **2.1 Day, week and month views** (Claude).
- [x] **2.2 Recurring events and time zones** (Claude), with tests for tricky cases.
- [x] **2.3 Create, edit, delete from the screen** (Claude), written back to the right remote calendar first.
- [x] **2.4 Spring transitions** (Claude), then You check smoothness on the Pi.
  Done when: view changes feel smooth on the Pi, not just on the Mac.

## Phase 3 — Lists

- [x] **3.1 Lists backend** (Claude). lists and list_items, API, tests.
- [x] **3.2 Shopping list card** (Claude). Replaces the Traffic card at the bottom right of the home screen: see items in two columns, add with the board's own English/Korean keyboard, check off, swipe to delete, clear done.
- [x] **3.3 Power saver** (Claude, You check on the screen). After 15 min untouched the screen turns off; a touch turns it back on without pressing anything underneath.

## Phase 4 — Signal agent

- [x] **4.1 Signal link** (Claude sets up the container, You scan the QR code in Signal > Settings > Linked devices on your phone).
  Done when: the Pi appears in your linked devices list.
- [x] **4.2 Message loop** (Claude). Receive, filter to the family group and allowlisted numbers, ignore `Board:` messages, log to agent_log.
- [x] **4.3 Claude parsing: add_items and add_event** (Claude, You put the API key in `.env` with a spend limit).
- [x] **4.4 Queries** (Claude). query_day and query_range in the agreed reply format.
- [x] **4.5 Edits and safety** (Claude). move, delete, complete, undo, clarify.
  Done when: Julie adds something from her phone and it shows on the board.

## Phase 5 — Lock down and polish

- [x] **5.1 Lock down** (Claude writes, You apply). ufw deny inbound, SSH off, secrets readable only by the service user, deploy script retired.
- [x] **5.2 Night mode** (Claude). Dim, sleep, wake on touch.
- [x] **5.3 Backups** (Claude). SQLite, Google token and Signal data pushed daily from the Pi to the Mac (`backups/`, newest 14).
- [x] **5.4 Photo screensaver** (Claude, optional).
- [x] **5.5 Wall mount** (You).

## Phase 6 — More home screens

Home stays in the middle. A two-finger swipe right-to-left brings in Screen 2; left-to-right brings in Screen 3.

- [x] **6.1 Compact week view** (Claude). No 24-hour grid: only hours with events get a row, shared across the week so times line up; a block grows with its length (1 hour = one unit, capped at 3) and its title; all-day titles wrap.
- [x] **6.2 Three screens, two-finger swipe** (Claude). Home in the middle, Screen 2 (traffic, weather, thermostat, countdown) to the right, Screen 3 (cameras) to the left, as placeholder cards. Back to Home after 2 min untouched and on wake.
  Done when: the two-finger swipe feels right on the Pi and one-finger swipes inside cards still work.
- [x] **6.3 Screen 2, top right: rain radar** (Claude). Map around home: NOAA radar now, then NOAA HRRR forecast every 15 min for 4 hours, as a loop. Tiles fetched by the backend (the kiosk has no internet).
- [x] **6.4 Screen 2, bottom right: countdown** (Claude, You approved the new `countdowns` table). Title, date and time typed on the board or picked from an upcoming event; "Has Arrived!" until a new one is set. Also set and asked by Signal (`set_countdown`, `query_countdown`, with undo).
- [x] **6.5 Screen 2, top left: traffic** (Claude; You enable the Routes API, make a restricted key with a daily cap, and fill in `.env`). Google Routes API: drive times from home for up to 3 trips, live traffic vs usual, colored; asks only while Screen 2 is showing.
- [x] **6.5b Traffic map** (Claude; You make a free TomTom key and add `TOMTOM_API_KEY` to `.env`). The traffic card becomes a map: each route colored by live speed (Google, every 30 min), drive-time pills, and accidents/closures on the routes (TomTom, every 10 min), with a count per trip.
- [x] **6.6 Screen 3: one Wyze camera live** (Claude writes the setup, You put the Wyze credentials in `.env`). docker-wyze-bridge on localhost only.
- [x] **6.7 Screen 3: four-camera grid** (Claude). Streams run only while Screen 3 is showing.
- [x] ~~**6.8 Screen 3: tap a camera for SD-card recordings**~~ Dropped (Ryan, 2026-12-06): not needed. Research found no working way on current Wyze firmware (only an unmerged go2rtc draft, tested on one Cam v3).
- [x] **6.9 Screen 2, top left: Nest thermostat** (Claude; You pay Google's $5 Device Access fee, make a Web OAuth client and a Device Access project, and sign in once). A 3rd-gen Nest Learning Thermostat (Display-3.4), so Google's official Device Access API: read temperature, humidity, mode and set point; set mode and set point. Scope change approved by Ryan 2026-12-06. (NoLongerEvil was dropped: it only fits 1st/2nd gen.)
- [x] **6.9b Thermostat by Signal** (Claude; nothing by hand). Two new intents, `query_thermostat` ("what's the temp inside?") and `set_thermostat` ("set it to 72", "up 2", "switch to cool", "turn it off"), with a `thermostat` field {mode, target, change}; undo puts back the previous mode and set point. Same limits as the screen (50–90°F, refuses in Eco/Off). Schema change approved by Ryan 2026-12-06.
- [x] **6.10 Emoji keyboard** (Claude, You install `fonts-noto-color-emoji` on the Pi). A 😀 key next to 한글/ABC opens an iPhone-style emoji grid (categories, frequently used); works in every on-screen input, and emoji show everywhere on the board.
