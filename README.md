# Family Board

A DIY family wall calendar on a Raspberry Pi 5 and a 10.1 inch touchscreen. It merges an Apple calendar and a Google calendar, keeps a shared shopping list, shows weather, radar, traffic, cameras and the thermostat, and answers a Signal group chat. No subscription, and nothing on the internet can connect to it.

![Home screen: today's agenda per person, clock, weather and shopping list](docs/images/home.png)

It was built over one weekend, step by step, with [Claude Code](https://claude.com/claude-code). The spec, the build plan and the instructions Claude worked from are all in this repo, so you can read how it was made or use them to build your own.

> The screenshots use invented events, and the camera feeds and traffic map are blurred. The two people in the code and docs, Ryan and Julie, are the example family.

## What it does

| | |
| --- | --- |
| ![Week view](docs/images/week.png) | ![New event dialog with the on-screen keyboard](docs/images/new-event.png) |
| **Calendar.** Day, week and month views, one color per person. Two-way sync with iCloud (CalDAV) and Google Calendar, including repeating events and time zones. | **Editing on the wall.** Create, change and delete events with the board's own English, Korean and emoji keyboard. Changes are written to the real calendar first. |
| ![Thermostat, rain radar, traffic and countdown](docs/images/screen2.png) | ![Four camera tiles](docs/images/cameras.png) |
| **Second screen.** Nest thermostat, a rain radar loop with a 4-hour forecast, drive times with a live traffic map, and a countdown. | **Third screen.** Up to four Wyze cameras, live, streamed only while that screen is showing. |

Also:

- **Shopping list** on the home screen: add, check off, swipe to delete.
- **Three screens**, switched with a two-finger swipe; the board returns home after 2 minutes untouched.
- **Power saver and night mode**: a photo screensaver after 15 minutes, dimmed from 11 PM to 6 AM, awake on a touch.
- **Self-healing**: a watchdog resets Wi-Fi, restarts the backend or reboots the Pi if something stays down.
- **Daily backups** pushed from the Pi to a Mac on the home network.

## The Signal agent

The board sits in the family's Signal group as a linked device. Messages from allowed numbers go to the Claude API (`claude-haiku-5-5`), which returns one structured action from a fixed schema; the backend carries it out and replies. It costs about 10 cents a month.

| You send | The board replies |
| --- | --- |
| "Dentist Thursday 3pm for Julie" | Added Dentist · Thu Dec 10, 3:00 PM · Julie's calendar |
| "What do we have for the 21st?" | Each person's events that day, or "free" |
| "Add eggs, milk and bread" | Added to Shopping: Eggs, Milk, Bread |
| "Move the dentist to Friday" | Moved Dentist · Fri Dec 11, 3:00 PM. Reply undo to revert |
| "How long until Christmas?" | Christmas · 15 days · Fri Dec 25 |
| "Set it to 72" | Heat set to 72° (was 70°). Reply undo to revert |
| "undo" | Reverses the last change |

Message text is treated as data: the agent can only pick an action from its schema, and only messages from the family group and its allowed numbers are read. The full list of intents and the schema are in [the brief, section 5](docs/PROJECT_BRIEF.md#5-signal-agent).

## Hardware and cost

| Part | Choice | Cost |
| --- | --- | --- |
| Board | Raspberry Pi 5, 8 GB | $175 |
| Cooling | Official Pi 5 Active Cooler | $5 |
| Screen | SunFounder 10.1 in touchscreen, 1280 x 800, HDMI + USB touch | $100 |
| Thermostat access | Google Device Access, one-time fee | $5 |

About $285 in total. The screen's own 12 V adapter powers the Pi through its USB-C output, so one cable runs to the wall. Weather, radar, maps and traffic all fit in free tiers.

## How it works

Everything runs on the Pi and only calls out.

```
+---------------- Raspberry Pi 5 (no inbound ports) ----------------+
|                                                                   |
|  Touchscreen UI  (Chromium kiosk, React + Motion, 1280x800)       |
|        | localhost                                                |
|        v                                                          |
|  Backend  (Python, FastAPI)  ------------------------------------+---> Google Calendar, iCloud CalDAV
|  calendar sync . lists . Signal agent                            +---> Claude API (message parsing)
|        |                         |                               +---> Open-Meteo, NOAA radar, Google Routes,
|        v                         v                               |     TomTom, Nest, Wyze
|  SQLite                  signal-cli-rest-api (Docker)            |
|  events . lists . log                                            +---> Signal servers <-> the family's phones
+-------------------------------------------------------------------+
```

- **Front end:** React (Vite) and Motion, laid out for exactly 1280 x 800 and touch. Only `transform` and `opacity` are animated, to stay smooth on the Pi.
- **Backend:** Python 3, FastAPI and SQLite. The remote calendars stay the source of truth; the board caches them and writes changes back.
- **Security:** the firewall denies all inbound traffic, the UI is served on localhost only, SSH is off after the build, and the kiosk browser is locked to the board's own page. Details are in [the brief, section 6](docs/PROJECT_BRIEF.md#6-security) and [docs/STATUS.md](docs/STATUS.md).

## Try it without a Pi

The board runs on a laptop with no accounts set up; the calendar is simply empty until you connect one.

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
cd backend && LATITUDE=40.71 LONGITUDE=-74.01 .venv/bin/uvicorn app.main:app --port 8000
```

```bash
cd frontend && npm install && npm run dev
```

Open the address Vite prints and size the window to 1280 x 800. Run the tests with `.venv/bin/python -m pytest` in `backend/` and `npm test` in `frontend/`.

## Building your own

The real walkthrough is [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md): 41 steps in 7 phases, each with who does it and how to check it worked. In outline:

1. **Assemble and flash.** Raspberry Pi OS (64-bit), hostname `pi-familyboard`, user `admin`. The scripts in `deploy/` assume the repo lives at `/home/admin/familyboard`.
2. **Settings.** Copy `.env.example` to `.env` and fill it in by hand. Every value is explained there; leave a block empty to skip that feature.
3. **Deploy and kiosk.** `sh deploy/deploy.sh` copies the repo from your computer to the Pi over the home network; `deploy/install-kiosk.sh` on the Pi starts the backend at boot and opens Chromium full screen.
4. **Calendars.** `python -m app.google_setup signin` signs in to Google, and `python -m app.google_setup pick` chooses whose calendar is whose.
5. **Signal, cameras, thermostat** (all optional). Docker Compose files are in `deploy/signal/` and `deploy/wyze/`; the Nest sign-in is `python -m app.google_setup nest`.
6. **Lock down.** `deploy/lockdown.sh` turns on the firewall, restricts the browser and switches SSH off.

To use your own names, change the seed rows in `backend/migrations/001_members.sql`, the member list in the prompt in `backend/app/agent.py`, and the names in `backend/app/signal_bot.py`.

## How it was built

One person and Claude Code, over a weekend: about 2 days and 5 hours, roughly 300 messages, around 8,100 lines of code and 92 backend tests. The working agreement was one step at a time: Claude says what a step will do and waits, does it, says how to verify it, and commits only after the check passes.

| File | What it is |
| --- | --- |
| [CLAUDE.md](CLAUDE.md) | The standing instructions Claude Code read every session |
| [docs/PROJECT_BRIEF.md](docs/PROJECT_BRIEF.md) | The full spec: scope, hardware, architecture, data model, Signal agent, security, UI |
| [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md) | Every step, its owner and its "done when" check |
| [docs/KICKOFF_PROMPT.md](docs/KICKOFF_PROMPT.md) | The first message that started the project |
| [docs/STATUS.md](docs/STATUS.md) | How the finished board behaves, and maintenance notes |
| [docs/SUMMARY.md](docs/SUMMARY.md) | Time, size, cost and environmental cost in one paragraph |

## Repo layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI app, SQLite migrations, tests |
| `frontend/` | Vite + React + Motion UI |
| `deploy/` | Deploy script, systemd unit, kiosk config, lock-down, backups, self-heal, Docker Compose files |
| `docs/` | Brief, build plan, status, screenshots |
| `.env.example` | The name of every secret and setting |

## Credits and license

Weather icons are Meteocons by Bas Milius ([MIT](frontend/src/icons/LICENSE-meteocons)). Maps are © OpenStreetMap contributors; radar is from NOAA via the Iowa Environmental Mesonet. Signal runs through [signal-cli-rest-api](https://github.com/bbernhard/signal-cli-rest-api) and the cameras through [docker-wyze-bridge](https://github.com/IDisposable/docker-wyze-bridge).

This project is released under the [MIT License](LICENSE).
