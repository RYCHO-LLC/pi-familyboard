import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from app import agent, db, edit, lists

NOW = datetime(2026, 12, 4, 22, 30)


def action(**fields):
    base = {"intent": "clarify", "member": None, "date_from": None, "date_to": None, "event": None,
            "target_event_id": None, "list": None, "items": [], "clarify_question": None, "search": None, "thermostat": None}
    return {**base, **fields}


class FakeClaude:
    """Stands in for anthropic.Anthropic(): returns one canned action, records the request."""
    def __init__(self, result, stop_reason="end_turn"):
        self.requests = []
        reply = SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=json.dumps(result))])
        self.messages = SimpleNamespace(create=lambda **kw: self.requests.append(kw) or reply)


def say(*args):
    return agent.act(*args)[0]


@pytest.fixture
def conn(tmp_path):
    return db.connect(str(tmp_path / "board.db"))


def test_add_items_goes_on_the_list(conn):
    reply = say(conn, action(intent="add_items", list="shopping", items=["eggs", "우유", " "]), "Julie")
    assert reply == "Board: Added to Shopping: Eggs, 우유"
    assert [(i["text"], i["added_by"]) for i in lists.items(conn, "shopping")] == [("Eggs", "Julie"), ("우유", "Julie")]


def test_add_event_on_the_named_persons_calendar(conn, monkeypatch):
    made = []
    monkeypatch.setattr(edit, "create", lambda c, member_id, f: made.append((member_id, f)) or (9, "new-uid"))
    ev = {"title": "Eye doctor", "start": "2026-12-21T09:00", "end": "2026-12-21T10:00", "all_day": False, "location": None}
    reply = say(conn, action(intent="add_event", member="julie", event=ev), "Ryan")
    assert reply == "Board: Added Eye Doctor · Mon Dec 21, 9:00 AM · Julie's calendar"
    assert made == [(2, {**ev, "title": "Eye Doctor"})]  # Julie is member 2, even though Ryan sent it
    trip = {"title": "Trip", "start": "2026-12-26", "end": "2026-12-29", "all_day": True, "location": None}
    assert say(conn, action(intent="add_event", member=None, event=trip), "Ryan").endswith("Sat Dec 26 (all day) · Ryan's calendar")


def test_calendar_errors_and_other_intents_get_a_plain_reply(conn, monkeypatch):
    def refuse(*a):
        raise edit.EditError("that person has no calendar the board can write to")
    monkeypatch.setattr(edit, "create", refuse)
    ev = {"title": "x", "start": "2026-12-21", "end": "2026-12-22", "all_day": True, "location": None}
    assert "no calendar" in say(conn, action(intent="add_event", member="family", event=ev), "Ryan")
    assert say(conn, action(intent="clarify", clarify_question="Whose calendar?"), "Ryan") == "Board: Whose calendar?"


def test_handle_logs_the_action_and_reply(conn):
    cur = conn.execute("INSERT INTO agent_log (from_member, message) VALUES (2, 'Add milk')")
    fake = FakeClaude(action(intent="add_items", list="shopping", items=["milk"]))
    assert agent.handle(conn, cur.lastrowid, "Add milk", "Julie", NOW, fake) == "[Pi-Family Board]\nAdded to Shopping: Milk"
    request = fake.requests[0]
    assert request["model"] == "claude-haiku-5-5"
    assert "Friday, December 4, 2026" in request["messages"][0]["content"]  # today, for "the 21st" etc.
    row = conn.execute("SELECT parsed_action, result FROM agent_log").fetchone()
    assert json.loads(row["parsed_action"])["items"] == ["milk"] and row["result"].startswith("[Pi-Family Board]\nAdded")


def test_a_declined_message_gets_an_apology_not_a_crash(conn):
    cur = conn.execute("INSERT INTO agent_log (from_member, message) VALUES (1, 'x')")
    reply = agent.handle(conn, cur.lastrowid, "x", "Ryan", NOW, FakeClaude(action(), stop_reason="refusal"))
    assert reply.startswith("[Pi-Family Board]\nSorry")


# --- Questions (step 4.4) -------------------------------------------------------------------------

def _cal(conn, rows):
    """Put events straight into the cache: (member_id, title, start, end, all_day)."""
    with conn:
        for i, member in enumerate({r[0] for r in rows}):
            conn.execute("INSERT INTO calendar_sources (id, member_id, provider, remote_id, writable) VALUES (?, ?, 'google', ?, 1)",
                         (member, member, f"cal{member}"))
        for n, (member, title, start, end, all_day) in enumerate(rows):
            conn.execute('INSERT INTO events (source_id, remote_uid, title, start, "end", all_day) VALUES (?, ?, ?, ?, ?, ?)',
                         (member, f"e{n}", title, start, end, all_day))


@pytest.fixture
def ny(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")


def test_one_day_lists_everyone_in_order(conn, ny):
    _cal(conn, [(2, "Eye doctor", "2026-12-21T09:00:00-05:00", "2026-12-21T10:00:00-05:00", 0),
                (2, "School Holiday", "2026-12-21", "2026-12-22", 1),
                (3, "Soccer", "2026-12-21T18:00:00-05:00", "2026-12-21T19:00:00-05:00", 0)])
    reply = say(conn, action(intent="query_day", date_from="2026-12-21"), "Ryan", NOW)
    assert reply == ("Board: Mon, Dec 21\n"
                     "Ryan: free\n"
                     "Julie: School Holiday (all day); 9:00 AM Eye doctor\n"
                     "Family: 6:00 PM Soccer")
    only = say(conn, action(intent="query_day", member="julie", date_from="2026-12-21"), "Ryan", NOW)
    assert only.splitlines()[1:] == ["Julie: School Holiday (all day); 9:00 AM Eye doctor"]


def test_a_range_shows_only_busy_days(conn, ny):
    _cal(conn, [(1, "Dinner with the Smiths", "2026-12-05T19:00:00-05:00", "2026-12-05T20:00:00-05:00", 0)])
    reply = say(conn, action(intent="query_range", date_from="2026-12-05", date_to="2026-12-06"), "Julie", NOW)
    assert reply == "Board: Sat, Dec 5 – Sun, Dec 6\n\nSat, Dec 5\nRyan: 7:00 PM Dinner with the Smiths"
    empty = say(conn, action(intent="query_range", member="julie", date_from="2026-12-05", date_to="2026-12-06"), "Ryan", NOW)
    assert empty == "Board: Sat, Dec 5 – Sun, Dec 6\nJulie has nothing on."


def test_shopping_list_question(conn):
    assert say(conn, action(intent="query_list", list="shopping"), "Ryan", NOW) == "Board: Shopping list is empty."
    lists.add(conn, "shopping", "eggs", "Julie")
    done = lists.add(conn, "shopping", "milk", "Julie")
    lists.set_done(conn, done["id"], True)
    lists.add(conn, "shopping", "감자", "Ryan")
    assert say(conn, action(intent="query_list", list="shopping"), "Ryan", NOW) == "Board: Shopping (2)\n1. Eggs\n2. 감자"


def test_search_by_name_finds_the_next_matches(conn, ny):
    _cal(conn, [(2, "⟡ Alex Rivera & Sam Park", "2027-03-14", "2027-03-15", 1),
                (1, "Swim class", "2026-12-09T18:00:00-05:00", "2026-12-09T19:00:00-05:00", 0),
                (1, "swim class", "2026-12-16T18:00:00-05:00", "2026-12-16T19:00:00-05:00", 0)])
    ask = lambda text, **kw: say(conn, action(intent="query_range", search=text, **kw), "Ryan", NOW)
    assert ask("alex rivera") == "Board: ⟡ Alex Rivera & Sam Park · Sun Mar 14 (all day) · Julie's calendar"
    assert ask("Swim") == ("Board: Swim class · Wed Dec 9, 6:00 PM · Ryan's calendar\n\n"
                           "swim class · Wed Dec 16, 6:00 PM · Ryan's calendar")
    assert ask("dentist") == 'Board: I couldn\'t find "dentist" on the calendar in the next year.'
    assert "couldn't find" in ask("swim", member="julie")


def test_a_yearly_birthday_shows_only_its_next_date(conn, ny):
    with conn:
        conn.execute("INSERT INTO calendar_sources (id, member_id, provider, remote_id, writable) VALUES (2, 2, 'google', 'j', 1)")
        conn.execute('''INSERT INTO events (source_id, remote_uid, title, start, "end", all_day, rrule)
                        VALUES (2, 'bday', 'Alex Rivera birthday', '2020-12-04', '2020-12-05', 1, 'RRULE:FREQ=YEARLY')''')
    ask = lambda now: say(conn, action(intent="query_range", search="Alex Rivera"), "Ryan", now)
    assert ask(NOW) == "Board: Alex Rivera birthday · Fri Dec 4 (all day) · Julie's calendar"  # today: this year's
    assert ask(datetime(2026, 12, 5, 9)) == "Board: Alex Rivera birthday · Sat Dec 4 (all day) · Julie's calendar"  # passed: 2027


def test_replies_put_each_part_on_its_own_line():
    assert agent.layout("Board: Added Dentist · Mon Dec 21, 9:00 AM · Julie's calendar") == (
        "[Pi-Family Board]\nAdded Dentist\nMon Dec 21, 9:00 AM\nJulie's calendar")
    assert agent.layout("Board: Moved Dentist · Fri Dec 11, 4:00 PM. Reply undo to revert") == (
        "[Pi-Family Board]\nMoved Dentist\nFri Dec 11, 4:00 PM\nReply undo to revert")
    assert agent.layout("Board: Mon, Dec 21\nRyan: free").startswith("[Pi-Family Board]\nMon, Dec 21\nRyan: free")


# --- Changes and undo (step 4.5) ------------------------------------------------------------------

def logged(conn, message, member_id=1):
    with conn:
        return conn.execute("INSERT INTO agent_log (from_member, message) VALUES (?, ?)", (member_id, message)).lastrowid


def run(conn, message, act_as, now=NOW, member_id=1, sender="Ryan"):
    """One message through handle(), with Claude answering `act_as`."""
    return agent.handle(conn, logged(conn, message, member_id), message, sender, now, FakeClaude(act_as))


def shopping(conn):
    return [(i["text"], i["done"]) for i in lists.items(conn, "shopping")]


def test_list_changes_and_their_undo(conn):
    for t in ("eggs", "Bananas", "감자"):
        lists.add(conn, "shopping", t, "Julie")
    assert run(conn, "Got the bananas", action(intent="complete_items", list="shopping", items=["bananas"])) == (
        "[Pi-Family Board]\nChecked off Bananas")
    assert run(conn, "Take eggs off", action(intent="remove_items", list="shopping", items=["eggs", "kiwi"])) == (
        "[Pi-Family Board]\nRemoved from Shopping: Eggs (couldn't find kiwi)")
    assert shopping(conn) == [("감자", False), ("Bananas", True)]
    assert run(conn, "undo", action(intent="undo")) == "[Pi-Family Board]\nUndid: Removed from Shopping: Eggs (couldn't find kiwi)"
    assert run(conn, "undo", action(intent="undo")) == "[Pi-Family Board]\nUndid: Checked off Bananas"
    assert sorted(shopping(conn)) == [("Bananas", False), ("Eggs", False), ("감자", False)]

    reply = run(conn, "Reset the list", action(intent="clear_list", list="shopping"))
    assert reply == "[Pi-Family Board]\nCleared Shopping (3 items)\nReply undo to bring them back" and shopping(conn) == []
    run(conn, "undo", action(intent="undo"))
    assert sorted(shopping(conn)) == [("Bananas", False), ("Eggs", False), ("감자", False)]
    assert run(conn, "undo", action(intent="undo")) == "[Pi-Family Board]\nThere's nothing to undo."


@pytest.fixture
def calls(monkeypatch):
    """Fake calendar writes: record them instead of calling Google / iCloud."""
    seen = []
    monkeypatch.setattr(edit, "update", lambda *a: seen.append(("update", *a[1:])))
    monkeypatch.setattr(edit, "delete", lambda *a: seen.append(("delete", *a[1:])))
    monkeypatch.setattr(edit, "create", lambda *a: seen.append(("create", *a[1:])) or (1, "new"))
    return seen


def test_move_keeps_the_length_and_undo_moves_it_back(conn, ny, calls):
    _cal(conn, [(1, "Dentist", "2026-12-09T15:00:00-05:00", "2026-12-09T16:00:00-05:00", 0)])
    move = action(intent="move_event", search="dentist",
                  event={"title": "Dentist", "start": "2026-12-11", "end": "", "all_day": False, "location": None})
    assert run(conn, "Move the dentist to Friday", move) == (
        "[Pi-Family Board]\nMoved Dentist\nFri Dec 11, 3:00 PM\nReply undo to revert")
    assert calls[-1] == ("update", 1, "e0", None, "all", 1,
                         {"title": "Dentist", "start": "2026-12-11T15:00", "end": "2026-12-11T16:00", "all_day": False})
    run(conn, "undo", action(intent="undo"))
    assert calls[-1][-1] == {"title": "Dentist", "start": "2026-12-09T15:00", "end": "2026-12-09T16:00", "all_day": False}


def test_only_a_new_time(conn, ny, calls):
    _cal(conn, [(1, "Dentist", "2026-12-09T15:00:00-05:00", "2026-12-09T16:30:00-05:00", 0)])
    move = action(intent="move_event", search="dentist",
                  event={"title": "Dentist", "start": "16:00", "end": "", "all_day": False, "location": None})
    run(conn, "Move the dentist to 4pm", move)
    assert calls[-1][-1]["start"] == "2026-12-09T16:00" and calls[-1][-1]["end"] == "2026-12-09T17:30"


def test_delete_then_undo_recreates_it(conn, ny, calls):
    _cal(conn, [(1, "Dinner with the Smiths", "2026-12-05T19:00:00-05:00", "2026-12-05T20:00:00-05:00", 0)])
    assert run(conn, "Cancel dinner", action(intent="delete_event", search="dinner smiths")) == (
        "[Pi-Family Board]\nDeleted Dinner with the Smiths\nSat Dec 5, 7:00 PM\nReply undo to revert")
    assert calls[-1] == ("delete", 1, "e0", None, "all")
    run(conn, "undo", action(intent="undo"))
    assert calls[-1] == ("create", 1, {"title": "Dinner with the Smiths", "start": "2026-12-05T19:00",
                                       "end": "2026-12-05T20:00", "all_day": False})


def test_two_matches_ask_which_one_and_unknowns_say_so(conn, ny, calls):
    _cal(conn, [(1, "Dentist", "2026-12-09T15:00:00-05:00", "2026-12-09T16:00:00-05:00", 0),
                (1, "Dentist", "2026-12-16T15:00:00-05:00", "2026-12-16T16:00:00-05:00", 0)])
    reply = run(conn, "Cancel the dentist", action(intent="delete_event", search="dentist"))
    assert reply == "[Pi-Family Board]\nWhich one?\n\nDentist\nWed Dec 9, 3:00 PM\n\nDentist\nWed Dec 16, 3:00 PM"
    assert "couldn't find" in run(conn, "Cancel yoga", action(intent="delete_event", search="yoga"))
    assert calls == []


def test_a_repeating_event_asks_first(conn, ny, calls):
    with conn:
        conn.execute("INSERT INTO calendar_sources (id, member_id, provider, remote_id, writable) VALUES (1, 1, 'google', 'r', 1)")
        conn.execute("""INSERT INTO events (source_id, remote_uid, title, start, "end", all_day, rrule, timezone)
                        VALUES (1, 'swim', 'Swim class', '2026-07-08T18:00:00-04:00', '2026-07-08T19:00:00-04:00', 0,
                                'RRULE:FREQ=WEEKLY', 'America/New_York')""")
    delete = action(intent="delete_event", search="swim")
    assert run(conn, "Cancel swim", delete) == ("[Pi-Family Board]\nSwim class repeats. Just this one (Wed Dec 9, 6:00 PM) "
                                               "or the whole series? (Deleting repeating events can't be undone.)")
    assert calls == []
    assert run(conn, "just this one", action()) == "[Pi-Family Board]\nDeleted Swim class\nWed Dec 9, 6:00 PM (just this one). This one can't be undone."
    assert calls[-1] == ("delete", 1, "swim", "2026-12-09T18:00:00-05:00", "one")


def test_series_answers_are_whole_words():
    assert agent._series_answer("the whole series") == "all"
    assert agent._series_answer("Just this one") == "one"
    assert agent._series_answer("이번만") == "one"
    for not_an_answer in ("call mom", "my phone died", "done", "감사합니다", "small eggs"):
        assert agent._series_answer(not_an_answer) is None


def test_a_follow_up_answer_gets_the_question_as_context(conn):
    run(conn, "Add dentist", action(intent="clarify", clarify_question="Which day is the dentist?"))
    fake = FakeClaude(action(intent="clarify", clarify_question="ok"))
    agent.handle(conn, logged(conn, "Friday 3pm"), "Friday 3pm", "Ryan", NOW, fake)
    content = fake.requests[0]["messages"][0]["content"]
    assert "Earlier they wrote: Add dentist\nThe board asked: [Pi-Family Board]\nWhich day is the dentist?" in content


def test_event_titles_get_each_word_capitalized():
    assert agent.title_case("eye doctor  appointment") == "Eye Doctor Appointment"
    assert agent.title_case("AV slides with McKay") == "AV Slides With McKay"
    assert agent.title_case("치과 dentist") == "치과 Dentist"


# --- Countdown (step 6.4) ---------------------------------------------------------------------------

def countdown(title, start):
    return action(intent="set_countdown", event={"title": title, "start": start, "end": "", "all_day": False, "location": None})


def test_set_query_and_undo_a_countdown(conn):
    assert run(conn, "Countdown to Christmas", countdown("christmas", "2026-12-25")) == (
        "[Pi-Family Board]\nCountdown set: Christmas\nFri Dec 25\n21 days to go\nReply undo to revert")
    assert run(conn, "Count down to disney", countdown("disney trip", "2027-03-03T08:00")).startswith(
        "[Pi-Family Board]\nCountdown set: Disney Trip\nWed Mar 3, 8:00 AM\n89 days to go")
    assert run(conn, "How long?", action(intent="query_countdown")) == (
        "[Pi-Family Board]\nDisney Trip\n89 days\nWed Mar 3, 8:00 AM")
    run(conn, "undo", action(intent="undo"))
    assert agent.countdowns.current(conn) == {"title": "Christmas", "target": "2026-12-25T00:00"}
    run(conn, "undo", action(intent="undo"))
    assert agent.countdowns.current(conn) is None
    assert "No countdown set" in run(conn, "How long?", action(intent="query_countdown"))
    # The past is refused; nothing changes.
    assert "already past" in run(conn, "Countdown to yesterday", countdown("x", "2026-12-03"))
    assert agent.countdowns.current(conn) is None


def test_countdown_to_a_calendar_event(conn, ny):
    _cal(conn, [(2, "Zoe's  recital", "2026-12-12T18:30:00-05:00", "2026-12-12T20:00:00-05:00", 0),
                (1, "Dentist", "2026-12-09T15:00:00-05:00", "2026-12-09T16:00:00-05:00", 0),
                (1, "Dentist", "2026-12-16T15:00:00-05:00", "2026-12-16T16:00:00-05:00", 0)])
    reply = run(conn, "Count down to Zoe's recital", action(intent="set_countdown", search="recital"))
    assert reply.startswith("[Pi-Family Board]\nCountdown set: Zoe's recital\nSat Dec 12, 6:30 PM\n8 days to go")
    assert run(conn, "Count down to the dentist", action(intent="set_countdown", search="dentist")).startswith(
        "[Pi-Family Board]\nWhich one?")
    assert "couldn't find" in run(conn, "Count down to yoga", action(intent="set_countdown", search="yoga"))
    assert agent.countdowns.current(conn)["title"] == "Zoe's recital"


def test_time_left_reads_like_the_card():
    left, now = agent.countdowns.left, datetime(2026, 12, 5, 22, 0)
    assert left("2026-12-25T00:00", now) == "20 days"
    assert left("2026-12-07T08:00", now) == "2 days"
    assert left("2026-12-06T21:00", now) == "23 hours, 0 minutes"
    assert left("2026-12-05T23:01", now) == "1 hour, 1 minute"
    assert left("2026-12-05T22:00", now) == ""


class FakeNest:
    """Stands in for the Nest: heat at 70, 68 inside."""
    def __init__(self, monkeypatch, **state):
        self.s = {"name": "Thermostat", "online": True, "inside": 68, "humidity": 41.0, "mode": "heat", "eco": False,
                  "hvac": "heating", "heat": 70, "cool": None, **state}
        self.sent = []
        monkeypatch.setattr(agent.nest, "configured", lambda: True)
        monkeypatch.setattr(agent.nest, "get_state", lambda fresh=False: dict(self.s))
        monkeypatch.setattr(agent.nest, "set_mode", self.set_mode)
        monkeypatch.setattr(agent.nest, "set_target", self.set_target)
        monkeypatch.setattr(agent.weather, "get_weather", lambda: {"temp_c": 1.0})

    def set_mode(self, m):
        self.sent.append(("mode", m))
        self.s.update(mode=m, heat=70 if m == "heat" else None, cool=74 if m == "cool" else None)
        return dict(self.s)

    def set_target(self, f):
        if self.s["mode"] not in ("heat", "cool"):
            raise agent.nest.NestError("Pick Heat or Cool first")
        self.sent.append(("target", f))
        self.s[self.s["mode"]] = f
        return dict(self.s)


def thermo(**t):
    return action(intent="set_thermostat", thermostat={"mode": None, "target": None, "change": None, **t})


def test_thermostat_question(conn, monkeypatch):
    FakeNest(monkeypatch)
    reply = agent.layout(say(conn, action(intent="query_thermostat"), "Ryan"))
    assert reply == "[Pi-Family Board]\nInside 68°\n41% humidity\nHeat set to 70°\nHeating now\nOutside 34°"


def test_thermostat_target_change_and_undo(conn, monkeypatch):
    n = FakeNest(monkeypatch)
    reply, undo = agent.act(conn, thermo(change=2), "Julie")
    assert reply == "Board: Heat set to 72° (was 70°). Reply undo to revert"
    assert agent.act(conn, thermo(target=68), "Julie")[0].startswith("Board: Heat set to 68° (was 72°)")
    agent.reverse(conn, undo)
    assert n.s["heat"] == 70 and n.sent[-1] == ("target", 70)


def test_thermostat_mode_and_undo(conn, monkeypatch):
    n = FakeNest(monkeypatch)
    reply, undo = agent.act(conn, thermo(mode="off"), "Ryan")
    assert reply == "Board: Thermostat: Off. Reply undo to revert"
    agent.reverse(conn, undo)
    assert n.s["mode"] == "heat" and n.s["heat"] == 70


def test_thermostat_refuses_plainly(conn, monkeypatch):
    FakeNest(monkeypatch, mode="off", heat=None, hvac="off")
    assert say(conn, thermo(change=1), "Ryan") == "Board: The thermostat is off. Say heat or cool first."
    assert say(conn, thermo(target=72), "Ryan") == "Board: Couldn't change the thermostat: Pick Heat or Cool first"
    monkeypatch.setattr(agent.nest, "configured", lambda: False)
    assert say(conn, action(intent="query_thermostat"), "Ryan") == "Board: The thermostat isn't connected."
