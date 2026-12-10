"""Signal message loop (step 4.2): listen to the family group and log what the agent should act on.

The board is a linked device on Ryan's account (brief section 5), so:
- Julie's messages arrive as dataMessage, Ryan's own as syncMessage.sentMessage; both count.
- Only the one family group, only Ryan's or Julie's number, never one of its own replies ("[Pi-Family Board]").
Messages wait on Signal's servers while nothing listens (JSON_RPC_RECEIVE_MODE=manual), so restarts lose none.
"""
import asyncio
import base64
import json
import logging
import os
import sqlite3
import urllib.request
from urllib.parse import quote

import websockets

from app import agent, db

log = logging.getLogger("uvicorn.error")
# Its own replies start with one of these; it skips them so it never answers itself.
PREFIXES = ("[Pi-Family Board]", "Board:")


def settings() -> dict | None:
    """The SIGNAL_* values from .env, or None if Signal isn't set up."""
    account = os.environ.get("SIGNAL_ACCOUNT_NUMBER", "").strip()
    group = os.environ.get("SIGNAL_GROUP_ID", "").strip()
    allowed = {n.strip() for n in os.environ.get("SIGNAL_ALLOWED_NUMBERS", "").split(",") if n.strip()}
    if not (account and group and allowed):
        return None
    # The REST API names a group "group." + base64(internal id); messages carry the internal id.
    internal = base64.b64decode(group.removeprefix("group.")).decode() if group.startswith("group.") else group
    return {"url": os.environ.get("SIGNAL_API_URL", "http://127.0.0.1:8080"), "account": account,
            "group": internal, "group_name": group, "allowed": allowed}


def link_members(conn: sqlite3.Connection, account: str, allowed: set[str]) -> None:
    """members.signal_number: the account is Ryan's (the board is linked to it); the other allowed number is Julie's."""
    others = sorted(allowed - {account})
    with conn:
        conn.execute("UPDATE members SET signal_number = ? WHERE name = 'Ryan'", (account,))
        if len(others) == 1:
            conn.execute("UPDATE members SET signal_number = ? WHERE name = 'Julie'", (others[0],))


def accept(event: dict, account: str, group: str, allowed: set[str]) -> tuple[str, str] | None:
    """(sender number, text) if the agent should act on this event, else None."""
    env = event.get("envelope") or {}
    sender = env.get("sourceNumber") or env.get("source")
    msg = env.get("dataMessage")
    if not msg and sender == account:  # Ryan typing on his phone: a copy of what he sent
        msg = (env.get("syncMessage") or {}).get("sentMessage")
    if not msg or sender not in allowed:
        return None
    text = (msg.get("message") or "").strip()
    if (msg.get("groupInfo") or {}).get("groupId") != group or not text or text.startswith(PREFIXES):
        return None
    return sender, text


def record(conn: sqlite3.Connection, sender: str, text: str) -> tuple[int, str]:
    """Log the message; (agent_log id, the sender's member name)."""
    with conn:
        cur = conn.execute(
            "INSERT INTO agent_log (from_member, message) VALUES ((SELECT id FROM members WHERE signal_number = ?), ?)",
            (sender, text),
        )
    name = conn.execute("SELECT name FROM members WHERE signal_number = ?", (sender,)).fetchone()
    return cur.lastrowid, name["name"] if name else "Ryan"


def send(cfg: dict, text: str) -> None:
    """Post `text` to the family group (it shows as from Ryan's account, starting with "Board:")."""
    body = json.dumps({"message": text, "number": cfg["account"], "recipients": [cfg["group_name"]]}).encode()
    req = urllib.request.Request(cfg["url"] + "/v2/send", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()


def respond(cfg: dict, sender: str, text: str) -> None:
    """One accepted message, start to finish (runs on a worker thread: Claude and the calendars are slow)."""
    conn = db.here()
    log_id, name = record(conn, sender, text)
    if not agent.configured():
        log.info("Signal: logged a message (no ANTHROPIC_API_KEY, so no reply)")
        return
    reply = agent.handle(conn, log_id, text, name)
    try:
        send(cfg, reply)
    except OSError as e:
        log.warning("Signal: couldn't send the reply: %s", e)


async def listen() -> None:
    """Forever: hold a websocket to signal-cli-rest-api, log every accepted message. Reconnects on any error."""
    cfg = settings()
    if not cfg:
        log.info("Signal not set up (.env SIGNAL_*); not listening")
        return
    link_members(db.here(), cfg["account"], cfg["allowed"])
    url = cfg["url"].replace("http", "ws", 1) + "/v1/receive/" + quote(cfg["account"], safe="")
    while True:
        try:
            async with websockets.connect(url) as ws:
                log.info("Signal: listening")
                async for raw in ws:
                    try:
                        hit = accept(json.loads(raw), cfg["account"], cfg["group"], cfg["allowed"])
                    except (ValueError, AttributeError) as e:  # one odd payload must not drop the rest
                        log.warning("Signal: skipped an unreadable event: %s", e)
                        continue
                    if hit:
                        await asyncio.to_thread(respond, cfg, *hit)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # container restarting, network blip, odd payload: wait and reconnect
            log.warning("Signal listener: %s; reconnecting in 10 s", e)
        await asyncio.sleep(10)
