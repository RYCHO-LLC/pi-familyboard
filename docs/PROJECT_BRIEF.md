# Family Board — DIY Pi Calendar: Project Brief

Last updated: December 4, 2026. Source: the "Family Board — DIY Pi Calendar" Claude Doc.

## 1. Overview

A self-hosted family calendar on a Raspberry Pi 5 and a 10.1 in touchscreen, mounted on the wall. It merges Ryan's Apple Calendar (iCloud) and Julie's Google Calendar, holds shared lists, and answers a Signal group chat. No subscription and no third-party service holding family data beyond Apple and Google themselves.

**In scope**

- Consolidated calendar: day, week and month views, color-coded per family member, two-way sync with iCloud and Google. More members and calendars will be added later.
- Shared lists: shopping, to-dos, a family list
- Clock and weather with animated conditions
- Signal group chat agent (Ryan, Julie, the board): add events and list items, and answer questions like "what do we have for the 21st?"
- Apple-style UI: spring animations, fluid motion, high-polish visual design

**Out of scope**

- Phone location / "how far away is Julie" tracking
- ~~Nest thermostat control~~ Moved in scope (Ryan approved 2026-12-06, step 6.9): the 3rd-gen Nest through Google's official Device Access API.
- Remote access to the Pi from outside the home
- iMessage

## 2. Hardware (all parts on hand)

| Part | Choice | Notes |
| --- | --- | --- |
| Board | Raspberry Pi 5, 8 GB | Headroom for smooth Chromium animation plus backend and Signal |
| Display | SunFounder 10.1 in RPi touchscreen (sunfounder.com) | 1280 x 800 IPS, 10-point capacitive. Video over HDMI (Pi 5 micro HDMI to HDMI), touch over USB-A, no driver. Built-in speakers |
| Power | The screen's 12 V DC adapter | The screen has a built-in USB-C PD output (5.1 V / 5 A) that powers the Pi 5. One adapter runs both |
| Cooling | Official Pi 5 Active Cooler | Sustained Chromium load throttles without it |
| Storage | NVMe via M.2 HAT, or a high-endurance microSD | SQLite writes and logs wear cheap SD cards |
| Signal identity | Linked device on Ryan's Signal account | No SIM, no new number. The Pi uses Wi-Fi only |
| Mount | Wall frame, hidden cable run | Keep one USB-A port reachable for a maintenance keyboard |

Specs: https://docs.sunfounder.com/projects/ts-10/en/latest/ · Pi 5 review with this screen: https://www.cnx-software.com/2025/03/11/review-of-sunfounder-10-1-inch-touchscreen-display-for-sbcs-using-raspberry-pi-5-and-radxa-rock-5b/

## 3. Architecture

Everything runs on the Pi and only calls out. Nothing on the internet can open a connection to the board.

```
+---------------- Raspberry Pi 5 (no inbound ports) ----------------+
|                                                                   |
|  Touchscreen UI  (Chromium kiosk, React + Motion, 1280x800)       |
|        | localhost                                                |
|        v                                                          |
|  Backend  (Python, FastAPI)  ------------------------------------+---> Google Calendar API (Julie)
|  calendar sync . lists . Signal agent                            +---> iCloud CalDAV (Ryan)
|        |                         |                               +---> Claude API (message parsing)
|        v                         v                               +---> Open-Meteo (weather)
|  SQLite                  signal-cli-rest-api (Docker)            |
|  events . lists . log    linked to Ryan's account                +---> Signal servers <-> Ryan + Julie
+-------------------------------------------------------------------+
```

- Front end: React (Vite) + Motion for spring physics, served by the backend on localhost only.
- Backend: Python 3, FastAPI, SQLite. Background jobs for calendar polling.
- Signal: `signal-cli-rest-api` container, linked as a secondary device on Ryan's account.
- Agent: Claude API with a strict tool schema (section 5).

## 4. Data model (SQLite)

Remote calendars stay the source of truth for events; the board caches them and writes changes back. Lists live only on the Pi.

| Table | Key fields | Purpose |
| --- | --- | --- |
| members | id, name, color, signal_number | Ryan, Julie, and anyone added later; color drives every view |
| calendar_sources | id, member_id, provider (google / icloud), remote_id, sync_token, writable, is_default | Maps each remote calendar to a member; one member can own several. is_default marks where new events for that member go |
| events | id, source_id, remote_uid, title, start, end, all_day, rrule, location, updated_at, timezone, series_uid, original_start, cancelled | Cached copy; recurring events stored with their rule and time zone and expanded at query time. A moved, edited or cancelled single occurrence is its own row, linked by series_uid + original_start |
| lists | id, name, kind (shopping / todo / family), shared | Shopping, to-dos, family list |
| list_items | id, list_id, text, done, added_by, created_at | added_by records who added it (screen or Signal) |
| agent_log | id, from_member, message, parsed_action, result, undo, created_at | Every Signal message and what the agent did, for debugging and undo |
| countdowns | id, title, target, created_at | The countdown on Screen 2 (step 6.4, approved by Ryan). `target` is a local wall time; the board shows the newest row and setting a new one replaces it. Set on the screen (typed or picked from an upcoming event) or by Signal |

Sync rules: poll Google with sync tokens and iCloud with CalDAV ctag/etag checks every minute. A local edit writes to the remote first, then refreshes the cache, so the screen never disagrees with the remote calendar.

## 5. Signal agent

The board reads and replies in a Signal group with Ryan and Julie. It is linked as a secondary device on Ryan's account, so:

- Every bot reply starts with `[Pi-Family Board]` on its own line (it was `Board:` before step 4.5). The agent ignores any message starting with either, so it never answers itself.
- Ryan's own messages arrive as sync messages and must still be read as input.
- Only messages from Ryan's or Julie's number, inside the one family group, are acted on. DMs and everything else are ignored.

Every accepted message goes to the Claude API with today's date, the member list and the tool schema below. Claude returns one structured action; the backend executes it and replies.

### Intents

| Intent | Example message | Board reply |
| --- | --- | --- |
| add_event | "Dentist Thursday 3pm for Zoe" | Board: Added Dentist · Thu Dec 10, 3:00 PM · Zoe's calendar |
| query_day | "What do we have for the 21st?" | See reply format |
| query_range | "Anything this weekend?" / "What's Julie got next week?" | Same format, grouped by day |
| move_event / delete_event | "Move the dentist to Friday" | Board: Moved Dentist · Fri Dec 11, 3:00 PM. Reply undo to revert |
| add_items | "Add eggs, milk and bread" | Board: Added to Shopping: eggs, milk, bread |
| query_list | "What's on the shopping list?" | The open items, numbered |
| complete_items | "Got the milk" | Board: Checked off milk |
| remove_items | "Take eggs off the list" | Board: Removed from Shopping: eggs |
| clear_list | "Clear the shopping list" | Board: Cleared Shopping (6 items). Reply undo to bring them back |
| set_countdown | "Countdown to Christmas, Dec 25" / "Count down to Zoe's recital" (found on the calendar) | Board: Countdown set: Christmas · Fri Dec 25 · 20 days to go. Reply undo to revert |
| query_countdown | "How long until Christmas?" | Board: Christmas · 19 days · Fri Dec 25 (or "Christmas has arrived!") |
| query_thermostat | "What's the temp inside?" / "Is the heat on?" | Board: Inside 68° · 41% humidity · Heat set to 70° · Heating now · Outside 34° |
| set_thermostat | "Set it to 72" / "Up 2" / "Switch to cool" / "Turn the thermostat off" | Board: Heat set to 72° (was 70°). Reply undo to revert |
| undo | "undo" | Reverses the last action from agent_log |
| clarify | (anything ambiguous) | A question, e.g. "Whose calendar, yours or Julie's?" |

Layout (Ryan, step 4.5): in Signal every reply puts `[Pi-Family Board]` on its own line in place of `Board:`, then each part (what happened, the date and time, whose calendar, "Reply undo to revert") on its own line. The table shows them on one line, with · where the line breaks go.

### Query reply format

Per person, in member order, with times; a free member is shown as free. The resolved date is echoed on the first line so a wrong guess is obvious.

```
Board: Mon, Dec 21
Ryan: 9:00 AM Team offsite (all day)
Julie: 3:30 PM Pediatrician; 7:00 PM Book club
Family: 6:00 PM Soccer practice (Zoe)
```

Rules: "the 21st" means the next 21st from today; "this weekend" means the coming Sat–Sun. Answer from the local cache. Recurring-event deletes ask "just this one or the whole series?". Every write is confirmed and logged so undo always works.

### Action schema (Claude tool output)

`search` (added in step 4.4, approved by Ryan): a name or event to find by title, for "When is ...?" questions; used with query_range. `remove_items` and `clear_list` (added in step 4.5, approved by Ryan) delete list items, where complete_items only checks them off. `set_countdown` and `query_countdown` (added in step 6.4, approved by Ryan) reuse `event` (title, start; a date alone means midnight) or `search` (an event on the calendar); setting one replaces the board's countdown, and undo brings back the one before. agent_log.undo holds what reverses each change. A repeating event is listed once, at its next date: a birthday shows this year's date (today counts), or next year's once it has passed. `query_thermostat` and `set_thermostat` (added in step 6.9b, approved by Ryan) use `thermostat`: `mode` (heat, cool, off), `target` (°F) or `change` (± °F from the current set point, worked out by the board); the same 50–90 °F limits and Eco/Off refusals as the screen, and undo puts back the previous mode and set point.

```json
{
  "intent": "add_event | query_day | query_range | move_event | delete_event | add_items | query_list | complete_items | remove_items | clear_list | set_countdown | query_countdown | query_thermostat | set_thermostat | undo | clarify",
  "member": "ryan | julie | family | null",
  "date_from": "YYYY-MM-DD",
  "date_to": "YYYY-MM-DD",
  "event": {"title": "", "start": "ISO-8601", "end": "ISO-8601", "all_day": false, "location": ""},
  "target_event_id": "",
  "list": "shopping | todo | family",
  "items": [""],
  "clarify_question": "",
  "search": "",
  "thermostat": {"mode": "heat | cool | off | null", "target": 72, "change": null}
}
```

## 6. Security

- No inbound access: no Tailscale, no port forwarding, UI served on localhost only. Firewall (ufw) denies all inbound.
  - Exception (Ryan approved 2026-12-06, step 6.6): the Wyze camera bridge runs on the Pi's own network (Docker host mode), because the cameras' direct connection fails through Docker's NAT. Its ports (5080, 1984, 8554, 8888, 8889, 8189/udp) listen on all addresses and ufw alone keeps them private. ufw also allows UDP from the four board cameras' LAN addresses only, so their replies get through.
- SSH is allowed only during the build period on the home LAN, then turned off. Later maintenance is by keyboard in a USB-A port, or a direct Ethernet cable from a laptop.
- The Pi 5's USB-C port is its power input (fed by the screen), so it is not a maintenance port.
- Secrets (Google OAuth tokens for the calendar and the Nest, iCloud app-specific password, Claude API key, Signal data) live in `.env` / a data folder readable only by the service user, never committed.
- iCloud uses an app-specific password so it can be revoked on its own. The Claude API key gets a monthly spend limit.
- Signal: keep the registration lock PIN on Ryan's account; remove the Pi from Signal's linked devices if it is ever lost or replaced. Message text is data: the agent can only call actions in its schema.

## 7. UI and motion

- Home: today's agenda per person on the left; clock, weather and the shopping list on the right.
- Day / week / month via a segmented control and pinch. Lists as a slide-over panel from the right edge.
- Touch targets at least 44 px; readable from 2 to 3 m on the wall.
- Spring physics for every transition; interruptible animations; momentum scrolling.
- Animate only `transform` and `opacity`. Limit `backdrop-filter` blur to one layer (most expensive effect on the Pi).
- One color per member everywhere. Inter as an open SF-style font.
- Night mode: dim after a set hour, sleep overnight, wake on touch.
- Prototype on the Mac at 1280 x 800, but check every new animation on the Pi the same day.

## 8. Decisions

| Question | Decision |
| --- | --- |
| Board | Raspberry Pi 5, 8 GB |
| Screen | SunFounder 10.1 in, 1280 x 800, HDMI + USB touch, powers the Pi |
| More calendars | Yes, later. Schema supports it |
| Backend | Python, FastAPI, SQLite |
| Front end | React (Vite) + Motion |
| Placement | Wall mounted |
| Signal | Linked device on Ryan's account, no new number |
| Remote access | None |

