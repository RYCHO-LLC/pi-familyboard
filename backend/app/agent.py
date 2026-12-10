"""Signal agent (step 4.3): one family message -> one action (brief section 5) -> do it -> a "Board:" reply.

Claude only fills in the action schema below; the board decides what each intent may do, so message
text can never reach anything outside it (brief section 6). This step handles add_items and add_event;
step 4.4 answers questions; step 4.5 moves, deletes, checks off, removes, clears and undoes. Every change
stores what reverses it in agent_log.undo.
"""
import json
import logging
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import anthropic

from app import countdowns, edit, lists, nest, today, weather

log = logging.getLogger("uvicorn.error")
MODEL = "claude-haiku-5-5"  # simple extraction; about 0.03 cents a message
INTENTS = ["add_event", "query_day", "query_range", "move_event", "delete_event", "add_items",
           "query_list", "complete_items", "remove_items", "clear_list", "set_countdown", "query_countdown",
           "query_thermostat", "set_thermostat", "undo", "clarify"]

_str = {"type": ["string", "null"]}
# The action schema from the brief, section 5. Strict: every field present, null when unused.
SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "member": {"anyOf": [{"type": "string", "enum": ["ryan", "julie", "family"]}, {"type": "null"}]},
        "date_from": _str,
        "date_to": _str,
        "event": {
            "anyOf": [{"type": "null"}, {
                "type": "object",
                "properties": {"title": {"type": "string"}, "start": {"type": "string"}, "end": {"type": "string"},
                               "all_day": {"type": "boolean"}, "location": _str},
                "required": ["title", "start", "end", "all_day", "location"],
                "additionalProperties": False,
            }],
        },
        "target_event_id": _str,
        "list": {"anyOf": [{"type": "string", "enum": ["shopping", "todo", "family"]}, {"type": "null"}]},
        "items": {"type": "array", "items": {"type": "string"}},
        "clarify_question": _str,
        "search": _str,
        "thermostat": {  # step 6.9b
            "anyOf": [{"type": "null"}, {
                "type": "object",
                "properties": {"mode": {"anyOf": [{"type": "string", "enum": ["heat", "cool", "off"]}, {"type": "null"}]},
                               "target": {"type": ["integer", "null"]}, "change": {"type": ["integer", "null"]}},
                "required": ["mode", "target", "change"],
                "additionalProperties": False,
            }],
        },
    },
    "required": ["intent", "member", "date_from", "date_to", "event", "target_event_id", "list", "items",
                 "clarify_question", "search", "thermostat"],
    "additionalProperties": False,
}

# Fixed text, so it's cached between messages; everything that changes goes in the user turn.
SYSTEM = """You read one message from a family's Signal group and turn it into one action for their kitchen wall calendar board. Fill in the JSON schema; use null (or an empty list) for fields the intent doesn't use.

Members: Ryan, Julie, and Family (shared events for everyone). "member" is whose calendar an event goes on: the person the message names ("for Julie", "Julie's calendar"), "family"/"us"/"we" for everyone, otherwise the sender.

add_items: things to buy or do. "list" is shopping unless they say to-do or family list. Split into separate short items in the language they wrote ("Add eggs, milk and bread" -> ["eggs", "milk", "bread"]; "우유 사야해" -> ["우유"]).

add_event: a short title without the person's name or the date. Times are local wall-clock "YYYY-MM-DDTHH:MM" with no offset. No end given: one hour after the start. No time given: an all-day event with start and end as "YYYY-MM-DD" dates, end being the day after the last day. Put a place in "location", else null.

Dates: "the 21st" is the next 21st from today (today counts). A weekday name is the next such day after today; "today" and "tomorrow" mean what they say. Never put an event in the past.

query_day: a question about one day ("What's on tomorrow?", "What do we have for the 21st?"); "date_from" is that day.

query_range: a question about several days ("Anything this weekend?", "What's Julie got next week?"); "date_from" and "date_to" are the first and last day, both included. "This weekend" is the coming Saturday and Sunday (today and tomorrow if today is Saturday). "Next week" is next Monday to Sunday. "This week" is today to Sunday.

"When is ..." / "When's the next ...": intent query_range with "search" set to the name or event to look for, as it would appear in a calendar title ("When is Alex Rivera's birthday?" -> "Alex Rivera"; "When's swim class?" -> "swim"). Leave the dates null unless they give some. Otherwise "search" is null.

For both: "member" is the one person they ask about ("What's Julie got"), else null for everyone. Dates are "YYYY-MM-DD".

query_list: a question about what's on a list ("What's on the shopping list?"); set "list".

clarify: when you can't tell what they want, or an event's day is missing, set intent "clarify" and ask one short question in "clarify_question", in the language they wrote.

move_event / delete_event: "search" is the event's name as it would appear in its calendar title ("Move the dentist to Friday" -> "dentist"). "date_from" is the day the event is on now, only if they say it ("cancel tomorrow's dentist"), else null. For move_event, "event" is the new time: "start" is "YYYY-MM-DDTHH:MM" when they give a new day and time, "YYYY-MM-DD" when only the day changes, "HH:MM" when only the time changes; "end" is the new end in the same form, or "" to keep the length; "title" is the event's name; "all_day" false; "location" null. For delete_event, "event" is null.

complete_items: things they bought or did ("Got the milk" -> ["milk"]); they get checked off. remove_items: things to take off a list without buying them ("Remove eggs", "Take bananas off the list"). clear_list: empty a whole list ("Clear the shopping list", "Reset the list"). Set "list" for all three (shopping unless they say otherwise).

set_countdown: the board's countdown ("Countdown to Christmas, Dec 25", "Count down to the Disney trip March 3 at 8am", "Count down to Zoe's recital"). When they give a day: "event" with "title" (short, without the date) and "start" as "YYYY-MM-DDTHH:MM", or "YYYY-MM-DD" with no time; "end" "", "all_day" false, "location" null; "search" null. When they name something without a day, it's on the calendar: "search" is its name as it would appear in a calendar title, "event" null.

query_countdown: a question about the countdown ("How long until Christmas?", "What's the countdown?", "How many days left?").

query_thermostat: a question about the house's thermostat or indoor temperature ("What's the temp inside?", "Is the heat on?", "집 온도 몇도야?").

set_thermostat: change the thermostat. "thermostat" has "mode" (heat, cool or off) when they name one ("switch to cool", "turn the heat on" -> heat, "turn the thermostat off" -> off), else null; "target" when they give a temperature in °F ("set it to 72"), else null; "change" when they say how much warmer or cooler ("up 2" -> 2, "a degree cooler" -> -1, "warmer" alone -> 1), else null. Never fill both "target" and "change". For any other intent "thermostat" is null.

undo: "undo", "take that back", "never mind".

If the user turn shows an earlier exchange, the new message may be the answer to the board's question: combine the two into one complete action."""


def configured() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def parse(message: str, sender: str, now: datetime, client: anthropic.Anthropic | None = None,
          earlier: tuple[str, str] | None = None) -> dict:
    """The action Claude picks for `message`; `earlier` is (their last message, the board's question) when the
    board just asked something. Raises RuntimeError if Claude declines or the reply is unusable."""
    client = client or anthropic.Anthropic()
    context = f"Today is {now:%A, %B} {now.day}, {now.year}; the time is {now:%-I:%M %p}. From: {sender}.\n"
    if earlier:
        context += f"Earlier they wrote: {earlier[0]}\nThe board asked: {earlier[1]}\n"
    context += f"Message: {message}"
    response = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": context}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if response.stop_reason != "end_turn":  # refusal, or cut off at max_tokens
        raise RuntimeError(f"no action ({response.stop_reason})")
    text = next(b.text for b in response.content if b.type == "text")
    action = json.loads(text)
    if action.get("intent") not in INTENTS:
        raise RuntimeError("unknown intent")
    return action


def _when(start: str, all_day: bool) -> str:
    if all_day:
        d = date.fromisoformat(start[:10])
        return f"{d:%a %b} {d.day} (all day)"
    t = datetime.fromisoformat(start)
    return f"{t:%a %b} {t.day}, {t.strftime('%-I:%M %p')}"


MAX_DAYS = 31  # a range question never lists more than a month


def _day(value: str | None, fallback: date) -> date:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return fallback


def _agenda(members: list[dict], only: str | None, show_free: bool) -> list[str]:
    """One line per member: "Julie: School Holiday (all day); 9:00 AM Eye doctor" (or "free")."""
    zone = ZoneInfo(edit.local_zone())
    lines = []
    for m in members:
        if only and m["name"].lower() != only:
            continue
        parts = [f"{' '.join(e['title'].split())} (all day)" if e["all_day"] else
                 f"{datetime.fromisoformat(e['start']).astimezone(zone).strftime('%-I:%M %p')} {' '.join(e['title'].split())}"
                 for e in m["events"]]
        if parts or show_free:
            lines.append(f"{m['name']}: {'; '.join(parts) or 'free'}")
    return lines


def _heading(d: date) -> str:
    return f"{d:%a, %b} {d.day}"


def answer_day(conn: sqlite3.Connection, day: date, only: str | None) -> str:
    """Brief section 5's reply: the resolved date first, then each member in order, free ones as free."""
    return "\n".join([f"Board: {_heading(day)}", *_agenda(today.events_on(conn, day), only, show_free=True)])


def answer_range(conn: sqlite3.Connection, first: date, last: date, only: str | None) -> str:
    """Same format grouped by day; only days and people with something on, so a week stays short."""
    last = min(max(last, first), first + timedelta(days=MAX_DAYS - 1))
    lines = [f"Board: {_heading(first)} – {_heading(last)}"]
    d = first
    while d <= last:
        agenda = _agenda(today.events_on(conn, d), only, show_free=False)
        if agenda:
            lines += ["", _heading(d), *agenda]
        d += timedelta(days=1)
    if len(lines) == 1:
        lines.append(f"{only.capitalize()} has nothing on." if only else "Nothing on the calendar.")
    return "\n".join(lines)


SEARCH_DAYS = 365
MAX_FOUND = 3


def _owner(member: str) -> str:
    return "the Family calendar" if member == "Family" else f"{member}'s calendar"


def answer_search(conn: sqlite3.Connection, text: str, first: date, last: date | None, only: str | None) -> str:
    """The next few events whose title contains `text` (all its words, any case), soonest first;
    one line per event, so a yearly birthday answers with this year's date, or next year's once it has passed."""
    words = text.casefold().split()
    zone = ZoneInfo(edit.local_zone())
    found, seen = [], set()
    for e in today.events_between(conn, first, (last or first + timedelta(days=SEARCH_DAYS)) + timedelta(days=1)):
        series = (e["source_id"], e["uid"])
        if series in seen or not all(w in e["title"].casefold() for w in words) or (only and e["member"].lower() != only):
            continue
        seen.add(series)  # a repeating event (a birthday) shows only its next date: today's counts, else next year's
        found.append(e)
    if not found:
        return f'Board: I couldn\'t find "{text}" on the calendar in the next year.'
    lines = []
    for e in found[:MAX_FOUND]:
        start = datetime.fromisoformat(e["start"]).astimezone(zone).replace(tzinfo=None).isoformat() if not e["all_day"] else e["start"]
        lines.append(f"{' '.join(e['title'].split())} · {_when(start, e['all_day'])} · {_owner(e['member'])}")
    return "Board: " + "\n\n".join(lines)  # a blank line between matches


def answer_list(conn: sqlite3.Connection, kind: str) -> str:
    open_items = [i["text"] for i in lists.items(conn, kind) or [] if not i["done"]]
    name = {"todo": "To-dos"}.get(kind, kind.capitalize())
    if not open_items:
        return f"Board: {name} list is empty."
    return "\n".join([f"Board: {name} ({len(open_items)})", *(f"{n}. {t}" for n, t in enumerate(open_items, 1))])


def _tidy(text: str) -> str:
    return " ".join(text.split())


def title_case(text: str) -> str:
    """Each word starts with a capital (Ryan, step 4.5); the rest stays as typed, so "AV" and "McKay" survive."""
    return " ".join(w[:1].upper() + w[1:] for w in text.split())


def _kind(action: dict) -> str:
    return action.get("list") or "shopping"


def _list_name(kind: str) -> str:
    return {"todo": "To-dos"}.get(kind, kind.capitalize())


def _member(conn: sqlite3.Connection, name: str):
    return conn.execute("SELECT id FROM members WHERE name = ?", (name.capitalize(),)).fetchone()


# --- Lists ------------------------------------------------------------------------------------------

def _add_items(conn, action, sender):
    kind, added = _kind(action), []
    for item in action.get("items") or []:
        try:
            row = lists.add(conn, kind, item, sender)
        except ValueError:  # blank or over 80 characters: skip that one
            continue
        if row:
            added.append(row)
    if not added:
        return "Board: I didn't catch what to add. Could you say it again?", None
    return (f"Board: Added to {_list_name(kind)}: {', '.join(r['text'] for r in added)}",
            {"type": "items_delete", "ids": [r["id"] for r in added]})


def _check_off(conn, action):
    kind, done, missing = _kind(action), [], []
    for item in action.get("items") or []:
        row = lists.find(conn, kind, item, done=False)
        if row and row["id"] not in [d["id"] for d in done]:
            lists.set_done(conn, row["id"], True)
            done.append(row)
        else:
            missing.append(item)
    reply = f"Board: Checked off {', '.join(r['text'] for r in done)}" if done else "Board: I couldn't find that on the list."
    if done and missing:
        reply += f" (couldn't find {', '.join(missing)})"
    return reply, ({"type": "items_undone", "ids": [r["id"] for r in done]} if done else None)


def _remove(conn, action):
    kind, gone, missing = _kind(action), [], []
    for item in action.get("items") or []:
        row = lists.find(conn, kind, item)
        if row and row["id"] not in [g["id"] for g in gone]:
            lists.delete(conn, row["id"])
            gone.append(row)
        else:
            missing.append(item)
    if not gone:
        return "Board: I couldn't find that on the list.", None
    reply = f"Board: Removed from {_list_name(kind)}: {', '.join(r['text'] for r in gone)}"
    if missing:
        reply += f" (couldn't find {', '.join(missing)})"
    return reply, {"type": "items_restore", "kind": kind, "rows": gone}


def _clear(conn, action):
    kind = _kind(action)
    gone = lists.clear(conn, kind)
    if not gone:
        return f"Board: {_list_name(kind)} list is already empty.", None
    n = len(gone)
    return (f"Board: Cleared {_list_name(kind)} ({n} item{'s' if n != 1 else ''}). Reply undo to bring them back",
            {"type": "items_restore", "kind": kind, "rows": gone})


# --- Events -----------------------------------------------------------------------------------------

PENDING: dict[str, dict] = {}  # sender -> a move/delete waiting for "just this one or the whole series?"
PENDING_MINUTES = 10
# Whole words only, so "call" or "phone" never counts as an answer.
ONE = {"one", "just", "only", "이번", "이번만", "이것만", "하나만"}
ALL = {"all", "whole", "series", "every", "everything", "전부", "모두"}


def _local(e: dict) -> tuple[str, str]:
    """An event's start and end as the editor takes them: local "YYYY-MM-DDTHH:MM", or dates if all day."""
    if e["all_day"]:
        return e["start"][:10], e["end"][:10]
    zone = ZoneInfo(edit.local_zone())
    fmt = lambda v: datetime.fromisoformat(v).astimezone(zone).strftime("%Y-%m-%dT%H:%M")
    return fmt(e["start"]), fmt(e["end"])


def _label(e: dict) -> str:
    start, _ = _local(e)
    return f"{_tidy(e['title'])} · {_when(start, e['all_day'])}"


def find_events(conn, search: str, day: date | None, now: datetime) -> list[dict]:
    """Events (next date of each) whose title has every word of `search`, on `day` or in the next year."""
    first = day or now.date()
    last = first + timedelta(days=1 if day else SEARCH_DAYS)
    words = search.casefold().split()
    zone = ZoneInfo(edit.local_zone())
    found, seen = [], set()
    for e in today.events_between(conn, first, last):
        key = (e["source_id"], e["uid"])
        if key in seen or not words or not all(w in e["title"].casefold() for w in words):
            continue
        if not day and not e["all_day"] and datetime.fromisoformat(e["start"]) < now.replace(tzinfo=zone):
            continue  # already over today: "move the dentist" means the next one
        seen.add(key)
        found.append(e)
    return found


def _new_times(e: dict, new: dict) -> tuple[str, str]:
    """Where a moved event goes: a full new start, only a new day, or only a new time; the length is kept
    unless a new end is given. All-day events move by day."""
    old_start, old_end = _local(e)
    start, end = (new.get("start") or "").strip(), (new.get("end") or "").strip()
    if e["all_day"]:
        day = date.fromisoformat(start[:10])
        span = date.fromisoformat(old_end) - date.fromisoformat(old_start)
        return day.isoformat(), (day + span).isoformat()
    s0, e0 = datetime.fromisoformat(old_start), datetime.fromisoformat(old_end)
    if len(start) == 5:  # "HH:MM": same day, new time
        s1 = datetime.combine(s0.date(), datetime.strptime(start, "%H:%M").time())
    elif len(start) == 10:  # a new day, same time
        s1 = datetime.combine(date.fromisoformat(start), s0.time())
    else:
        s1 = datetime.fromisoformat(start)
    if len(end) == 5:
        e1 = datetime.combine(s1.date(), datetime.strptime(end, "%H:%M").time())
    elif len(end) > 10:
        e1 = datetime.fromisoformat(end)
    else:
        e1 = s1 + (e0 - s0)
    if e1 <= s1:
        e1 = s1 + (e0 - s0)
    return s1.strftime("%Y-%m-%dT%H:%M"), e1.strftime("%Y-%m-%dT%H:%M")


def _occurrence_after(e: dict, start: str) -> str | None:
    """How the board names this date of a series after a whole-series move (its new start), for undo."""
    if not e["recurring"]:
        return None
    if e["all_day"]:
        return start[:10]
    return datetime.fromisoformat(start).replace(tzinfo=ZoneInfo(edit.local_zone())).isoformat()


def change_event(conn, intent: str, e: dict, new: dict | None, scope: str) -> tuple[str, dict | None]:
    """Move or delete one found event (scope "one" date or "all" of a series); the reply and its undo."""
    old_start, old_end = _local(e)
    old = {"title": e["title"], "start": old_start, "end": old_end, "all_day": e["all_day"]}
    which = " (just this one)" if e["recurring"] and scope == "one" else " (the whole series)" if e["recurring"] else ""
    try:
        if intent == "delete_event":
            edit.delete(conn, e["source_id"], e["uid"], e["occurrence"], scope)
            if e["recurring"]:  # ponytail: a deleted repeating date isn't restored; asked first instead
                return f"Board: Deleted {_label(e)}{which}. This one can't be undone.", None
            return (f"Board: Deleted {_label(e)}. Reply undo to revert",
                    {"type": "event_create", "member_id": e["member_id"], "fields": old})
        start, end = _new_times(e, new or {})
        fields = {**old, "start": start, "end": end}
        edit.update(conn, e["source_id"], e["uid"], e["occurrence"], scope, e["member_id"], fields)
        occurrence = e["occurrence"] if scope == "one" else _occurrence_after(e, start)
        return (f"Board: Moved {_tidy(e['title'])} · {_when(start, e['all_day'])}{which}. Reply undo to revert",
                {"type": "event_update", "source_id": e["source_id"], "uid": e["uid"], "occurrence": occurrence,
                 "scope": scope, "member_id": e["member_id"], "fields": old})
    except edit.EditError as err:
        return f"Board: Couldn't change that: {err}", None


def _move_or_delete(conn, action, sender, now):
    search = (action.get("search") or (action.get("event") or {}).get("title") or "").strip()
    day = _day(action.get("date_from"), None) if action.get("date_from") else None
    found = [e for e in find_events(conn, search, day, now) if e["writable"]]
    if not found:
        return f'Board: I couldn\'t find "{search}" on a calendar I can change.', None
    if len(found) > 1:
        return "Board: Which one?\n\n" + "\n\n".join(_label(e) for e in found[:MAX_FOUND]), None
    e = found[0]
    if action["intent"] == "move_event" and not (action.get("event") or {}).get("start"):
        return f"Board: Move {_tidy(e['title'])} to when?", None
    if e["recurring"]:
        PENDING[sender] = {"intent": action["intent"], "event": e, "new": action.get("event"), "at": now}
        note = " (Deleting repeating events can't be undone.)" if action["intent"] == "delete_event" else ""
        return f"Board: {_tidy(e['title'])} repeats. Just this one ({_label(e).split(' · ')[1]}) or the whole series?{note}", None
    return change_event(conn, action["intent"], e, action.get("event"), "all")


def _add_event(conn, action, sender):
    ev = action.get("event") or {}
    name = (action.get("member") or sender).capitalize()
    row = _member(conn, name)
    if not row or not ev:
        return "Board: Whose calendar, and when?", None
    ev = {**ev, "title": title_case(ev.get("title") or "")}
    try:
        source_id, uid = edit.create(conn, row["id"], ev)
    except edit.EditError as e:
        return f"Board: Couldn't add that: {e}", None
    return (f"Board: Added {_tidy(ev['title'])} · {_when(ev['start'], ev['all_day'])} · {_owner(name)}",
            {"type": "event_delete", "source_id": source_id, "uid": uid} if uid else None)


# --- Countdown (step 6.4) ----------------------------------------------------------------------------

def _countdown_when(target: str) -> str:
    return _when(target, False) if not target.endswith("T00:00") else _when(target, True).replace(" (all day)", "")


def _set_countdown(conn, action, now):
    search = (action.get("search") or "").strip()
    ev = action.get("event") or {}
    if search:
        found = find_events(conn, search, None, now)
        if not found:
            return f'Board: I couldn\'t find "{search}" on the calendar. When is it?', None
        if len(found) > 1:
            return "Board: Which one?\n\n" + "\n\n".join(_label(e) for e in found[:MAX_FOUND]), None
        title, target = _tidy(found[0]["title"]), _local(found[0])[0]
    elif ev.get("title") and ev.get("start"):
        title, target = title_case(ev["title"]), ev["start"]
    else:
        return "Board: Count down to what, and when?", None
    if len(target) == 10:  # a day with no time: count to the start of it
        target += "T00:00"
    try:
        if datetime.fromisoformat(target) <= now:
            return f"Board: {_tidy(title)} is already past. When should I count down to?", None
        new, old = countdowns.put(conn, title, target)
    except ValueError:
        return "Board: Count down to what, and when?", None
    return (f"Board: Countdown set: {new['title']} · {_countdown_when(new['target'])} · "
            f"{countdowns.left(new['target'], now)} to go. Reply undo to revert",
            {"type": "countdown_restore", "old": old})


def _query_countdown(conn, now):
    c = countdowns.current(conn)
    if not c:
        return 'Board: No countdown set. Try "Countdown to Christmas, Dec 25".', None
    left = countdowns.left(c["target"], now)
    if not left:
        return f"Board: {c['title']} has arrived!", None
    return f"Board: {c['title']} · {left} · {_countdown_when(c['target'])}", None


# --- Thermostat (step 6.9b) -------------------------------------------------------------------------

def _setpoint(s: dict) -> int | None:
    return s["heat"] if s["mode"] == "heat" else s["cool"] if s["mode"] == "cool" else None


def _thermo_line(s: dict) -> str:
    """'Heat set to 70° · heating now', 'Off' or 'Eco'."""
    if s["mode"] == "off":
        return "Thermostat: Off"
    if s["eco"]:
        return "Thermostat: Eco"
    line = f"{s['mode'].capitalize()} set to {_setpoint(s)}°" if _setpoint(s) is not None else s["mode"].capitalize()
    return line + (f" · {s['hvac'].capitalize()} now" if s["hvac"] in ("heating", "cooling") else "")


def _query_thermostat():
    if not nest.configured():
        return "Board: The thermostat isn't connected.", None
    s = nest.get_state()
    parts = [f"Inside {s['inside']}°", f"{round(s['humidity'])}% humidity" if s["humidity"] is not None else None,
             _thermo_line(s)]
    w = weather.get_weather()
    if w:
        parts.append(f"Outside {round(w['temp_c'] * 9 / 5 + 32)}°")
    if not s["online"]:
        parts.append("(the Nest is offline; this may be old)")
    return "Board: " + " · ".join(p for p in parts if p), None


def _set_thermostat(action):
    if not nest.configured():
        return "Board: The thermostat isn't connected.", None
    t = action.get("thermostat") or {}
    mode, target, change = t.get("mode"), t.get("target"), t.get("change")
    if not (mode or target or change):
        return "Board: What should I set the thermostat to?", None
    before = nest.get_state(fresh=True)
    undo = {"type": "thermostat_restore", "mode": before["mode"], "target": _setpoint(before)}
    try:
        now = before
        if mode and mode != before["mode"]:
            now = nest.set_mode(mode)
        if target or change:
            base = _setpoint(now)
            if change and base is None:
                return "Board: " + ("Eco is on: turn it off on the Nest first." if now["eco"] else
                                    "The thermostat is off. Say heat or cool first."), (undo if now is not before else None)
            now = nest.set_target(target if target else base + change)
    except (nest.NestError, ValueError) as e:
        return f"Board: Couldn't change the thermostat: {e}", None
    was = _setpoint(before)
    line = _thermo_line(now).split(" · ")[0]
    if (target or change) and was is not None and now["mode"] == before["mode"]:
        line += f" (was {was}°)"
    if before["mode"] not in nest.MODES:  # e.g. Heat · Cool, which the board can't set back
        return f"Board: {line}", None
    return f"Board: {line}. Reply undo to revert", undo


# --- Undo -------------------------------------------------------------------------------------------

UNDO_HOURS = 24  # "undo" reaches back this far, never further


def reverse(conn, undo: dict) -> None:
    kind = undo["type"]
    if kind == "items_delete":
        for item_id in undo["ids"]:
            lists.delete(conn, item_id)
    elif kind == "items_undone":
        for item_id in undo["ids"]:
            lists.set_done(conn, item_id, False)
    elif kind == "items_restore":
        lists.restore(conn, undo["kind"], undo["rows"])
    elif kind == "event_delete":
        edit.delete(conn, undo["source_id"], undo["uid"], None, "all")
    elif kind == "event_create":
        edit.create(conn, undo["member_id"], undo["fields"])
    elif kind == "countdown_restore":
        old = undo["old"]
        countdowns.put(conn, old["title"], old["target"]) if old else countdowns.clear(conn)
    elif kind == "thermostat_restore":
        now = nest.get_state(fresh=True)
        if now["mode"] != undo["mode"]:
            now = nest.set_mode(undo["mode"])
        if undo["target"] is not None and _setpoint(now) != undo["target"]:
            nest.set_target(undo["target"])
    elif kind == "event_update":
        edit.update(conn, undo["source_id"], undo["uid"], undo["occurrence"], undo["scope"], undo["member_id"],
                    undo["fields"])


def _undo(conn):
    row = conn.execute(
        f"""SELECT id, result, undo FROM agent_log
            WHERE undo IS NOT NULL AND created_at > datetime('now', '-{UNDO_HOURS} hours') ORDER BY id DESC LIMIT 1"""
    ).fetchone()
    if not row:
        return "Board: There's nothing to undo.", None
    try:
        reverse(conn, json.loads(row["undo"]))
    except (edit.EditError, nest.NestError) as e:
        return f"Board: Couldn't undo that: {e}", None
    with conn:
        conn.execute("UPDATE agent_log SET undo = NULL WHERE id = ?", (row["id"],))
    what = row["result"].removeprefix(HEADER).removeprefix("Board:").strip().split("\nReply undo")[0]
    return f"Board: Undid: {what}", None


# --- Dispatch ---------------------------------------------------------------------------------------

def act(conn: sqlite3.Connection, action: dict, sender: str, now: datetime | None = None) -> tuple[str, dict | None]:
    """Do the action; (the "Board:" reply, what reverses it or None). `sender` is the member name."""
    now = now or datetime.now()
    intent = action["intent"]
    if intent == "add_items":
        return _add_items(conn, action, sender)
    if intent == "complete_items":
        return _check_off(conn, action)
    if intent == "remove_items":
        return _remove(conn, action)
    if intent == "clear_list":
        return _clear(conn, action)
    if intent == "add_event":
        return _add_event(conn, action, sender)
    if intent in ("move_event", "delete_event"):
        return _move_or_delete(conn, action, sender, now)
    if intent == "set_countdown":
        return _set_countdown(conn, action, now)
    if intent == "query_countdown":
        return _query_countdown(conn, now)
    if intent == "query_thermostat":
        return _query_thermostat()
    if intent == "set_thermostat":
        return _set_thermostat(action)
    if intent == "undo":
        return _undo(conn)
    if intent == "query_day":
        return answer_day(conn, _day(action.get("date_from"), now.date()), action.get("member")), None
    if intent == "query_range" and (action.get("search") or "").strip():
        first = _day(action.get("date_from"), now.date())
        last = _day(action.get("date_to"), first) if action.get("date_to") else None
        return answer_search(conn, action["search"].strip(), first, last, action.get("member")), None
    if intent == "query_range":
        first = _day(action.get("date_from"), now.date())
        return answer_range(conn, first, _day(action.get("date_to"), first), action.get("member")), None
    if intent == "query_list":
        return answer_list(conn, _kind(action)), None
    return f"Board: {action.get('clarify_question') or 'Could you say that another way?'}", None


def _series_answer(message: str) -> str | None:
    words = set(re.findall(r"\w+", message.casefold()))
    if words & ALL:
        return "all"
    if words & ONE:
        return "one"
    return None


def _earlier(conn, log_id: int, sender: str) -> tuple[str, str] | None:
    """(their previous message, the board's question) if the board asked them something in the last 10 minutes."""
    row = conn.execute(
        f"""SELECT a.message, a.result FROM agent_log a JOIN members m ON m.id = a.from_member
            WHERE m.name = ? AND a.id < ? AND a.created_at > datetime('now', '-{PENDING_MINUTES} minutes')
            ORDER BY a.id DESC LIMIT 1""",
        (sender, log_id),
    ).fetchone()
    return (row["message"], row["result"]) if row and (row["result"] or "").rstrip(")").rstrip(".").endswith("?") else None


HEADER = "[Pi-Family Board]"  # what replies start with in Signal (Ryan, step 4.5; was "Board:")


def layout(reply: str) -> str:
    """How a reply looks in Signal: the header on its own line, then each part on its own line."""
    body = reply.removeprefix("Board:").strip()
    return f"{HEADER}\n" + body.replace(" · ", "\n").replace(". Reply undo", "\nReply undo")


def handle(conn: sqlite3.Connection, log_id: int, message: str, sender: str, now: datetime | None = None,
           client: anthropic.Anthropic | None = None) -> str:
    """Parse, act, record the action, reply and undo in agent_log; the reply. Never raises."""
    action, undo = None, None
    try:
        now = now or datetime.now()
        pending = PENDING.pop(sender, None)
        scope = _series_answer(message) if pending and now - pending["at"] < timedelta(minutes=PENDING_MINUTES) else None
        if scope:  # the answer to "just this one or the whole series?"
            action = {"intent": pending["intent"], "scope": scope}
            reply, undo = change_event(conn, pending["intent"], pending["event"], pending["new"], scope)
        else:
            action = parse(message, sender, now, client, _earlier(conn, log_id, sender))
            reply, undo = act(conn, action, sender, now)
    except anthropic.APIError as e:  # network, rate limit after retries, bad key: the SDK already retried
        log.warning("Claude API: %s", e)
        reply = "Board: Sorry, I couldn't reach my brain just now. Try again in a minute."
    except Exception as e:  # declined, unusable reply, calendar server down
        log.warning("agent: %s", e)
        reply = "Board: Sorry, something went wrong with that one."
    reply = layout(reply)
    with conn:
        conn.execute("UPDATE agent_log SET parsed_action = ?, result = ?, undo = ? WHERE id = ?",
                     (json.dumps(action, ensure_ascii=False) if action else None, reply,
                      json.dumps(undo, ensure_ascii=False) if undo else None, log_id))
    return reply
