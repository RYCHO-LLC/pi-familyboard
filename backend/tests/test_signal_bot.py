import base64

from app import db, signal_bot

RYAN, JULIE, STRANGER = "+14125550101", "+14125550102", "+14125550199"
GROUP = "abc123+/="  # internal id, as messages carry it


def data(sender, text, group=GROUP):
    msg = {"message": text}
    if group:
        msg["groupInfo"] = {"groupId": group, "type": "DELIVER"}
    return {"envelope": {"sourceNumber": sender, "dataMessage": msg}, "account": RYAN}


def sent(text, group=GROUP):  # Ryan typing on his phone arrives as a sync copy
    return {"envelope": {"sourceNumber": RYAN, "syncMessage": {"sentMessage": {"message": text, "groupInfo": {"groupId": group}}}}}


def test_which_messages_the_agent_acts_on():
    ok = lambda e: signal_bot.accept(e, RYAN, GROUP, {RYAN, JULIE})
    assert ok(data(JULIE, " Add eggs ")) == (JULIE, "Add eggs")
    assert ok(sent("Dentist Thursday 3pm")) == (RYAN, "Dentist Thursday 3pm")
    for ignored in (data(JULIE, "Board: Added eggs"), sent("Board: Added eggs"),  # its own replies, old and new
                    sent("[Pi-Family Board]\nAdded to Shopping: eggs"),
                    data(JULIE, "hi", group=None),          # a direct message
                    data(JULIE, "hi", group="other"),       # another group
                    data(STRANGER, "hi"),                  # someone else in the group
                    data(JULIE, ""),                        # a reaction or attachment only
                    {"envelope": {"sourceNumber": JULIE, "typingMessage": {}}},
                    {"envelope": {"sourceNumber": JULIE, "syncMessage": {"sentMessage": {"message": "x", "groupInfo": {"groupId": GROUP}}}}}):
        assert ok(ignored) is None


def test_settings_and_logging(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ACCOUNT_NUMBER", RYAN)
    monkeypatch.setenv("SIGNAL_ALLOWED_NUMBERS", f"{JULIE}, {RYAN}")
    monkeypatch.setenv("SIGNAL_GROUP_ID", "group." + base64.b64encode(GROUP.encode()).decode())
    cfg = signal_bot.settings()
    assert cfg["group"] == GROUP and cfg["allowed"] == {RYAN, JULIE}

    conn = db.connect(str(tmp_path / "board.db"))
    signal_bot.link_members(conn, RYAN, cfg["allowed"])  # order in .env doesn't matter
    assert signal_bot.record(conn, JULIE, "Add eggs") == (1, "Julie")
    row = conn.execute("SELECT m.name, a.message FROM agent_log a JOIN members m ON m.id = a.from_member").fetchone()
    assert tuple(row) == ("Julie", "Add eggs")

    monkeypatch.setenv("SIGNAL_GROUP_ID", "")
    assert signal_bot.settings() is None
