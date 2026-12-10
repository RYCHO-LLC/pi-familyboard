"""One-time calendar setup, run by hand from backend/.

  On the Mac (opens a browser to sign in):   .venv/bin/python -m app.google_setup signin
  On the Pi (choose whose calendar is whose, Google and iCloud): .venv/bin/python -m app.google_setup pick
  On the Mac (Nest thermostat sign-in, step 6.9):  .venv/bin/python -m app.google_setup nest
"""
import os
import sys
from pathlib import Path

from app import db, google_cal, icloud_cal


def signin() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    client = os.environ.get("GOOGLE_OAUTH_CLIENT_FILE", "data/google_client_secret.json")
    flow = InstalledAppFlow.from_client_secrets_file(client, google_cal.SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")  # consent => Google returns a refresh token
    path = google_cal.token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(creds.to_json())
    path.chmod(0o600)
    print(f"Saved {path}. Copy it to the Pi (see the step 1.5 instructions).")


def nest_signin() -> None:
    """Device Access sign-in: Google's partner-connections page, then the code from the address bar."""
    import webbrowser
    from urllib.parse import parse_qs, urlencode, urlparse

    from google_auth_oauthlib.flow import Flow

    from app import nest

    project = os.environ.get("NEST_PROJECT_ID") or input("Device Access project ID: ").strip()
    client = os.environ.get("NEST_OAUTH_CLIENT_FILE", "data/nest_client_secret.json")
    flow = Flow.from_client_secrets_file(client, nest.SCOPES, redirect_uri="https://www.google.com")
    url = f"https://nestservices.google.com/partnerconnections/{project}/auth?" + urlencode({
        "redirect_uri": "https://www.google.com", "access_type": "offline", "prompt": "consent",
        "client_id": flow.client_config["client_id"], "response_type": "code", "scope": nest.SCOPES[0],
    })
    print(f"Opening Google's sign-in. If no browser opens, visit:\n{url}\n")
    webbrowser.open(url)
    back = input("After allowing, you land on google.com. Paste that page's whole address here: ").strip()
    code = parse_qs(urlparse(back).query).get("code", [back])[0]
    flow.fetch_token(code=code)
    path = nest.token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(flow.credentials.to_json())
    path.chmod(0o600)
    os.environ["NEST_PROJECT_ID"] = project
    print(f"Saved {path}. Checking: {nest.get_state()}")  # Google needs one device list to finish linking


def _assign(conn, members, provider: str, cals: list[tuple[str, str, bool]]) -> None:
    """Ask, for each (remote_id, label, writable) calendar, which member it belongs to."""
    menu = "  ".join(f"[{i}] {m['name']}" for i, m in enumerate(members, 1)) + "  [Enter] skip"
    current = dict(conn.execute("SELECT remote_id, member_id FROM calendar_sources WHERE provider = ?", (provider,)).fetchall())
    for remote_id, label, writable in cals:
        now = next((m["name"] for m in members if m["id"] == current.get(remote_id)), "skipped")
        print(f"\n{label}  (currently: {now})\n  {menu}")
        answer = input("  > ").strip()
        with conn:
            if answer.isdigit() and 1 <= int(answer) <= len(members):
                conn.execute(
                    """INSERT INTO calendar_sources (member_id, provider, remote_id, writable) VALUES (?, ?, ?, ?)
                       ON CONFLICT (provider, remote_id) DO UPDATE SET member_id = excluded.member_id, writable = excluded.writable""",
                    (members[int(answer) - 1]["id"], provider, remote_id, int(writable)),
                )
            else:
                conn.execute("DELETE FROM calendar_sources WHERE provider = ? AND remote_id = ?", (provider, remote_id))


def pick() -> None:
    http, dav = google_cal.session(), icloud_cal.client()
    if http is None and dav is None:
        sys.exit("No Google token and no iCloud app password in .env; nothing to pick from.")
    conn = db.connect()
    members = conn.execute("SELECT id, name FROM members ORDER BY id").fetchall()

    if http:
        print("== Google ==")
        _assign(conn, members, "google", [
            (c["id"], f"{c['summary']}  ({c['accessRole']})", c["accessRole"] in ("writer", "owner"))
            for c in google_cal.list_calendars(http)
            if c["accessRole"] in ("reader", "writer", "owner")  # free/busy only: no event details to show
        ])
    if dav is None:
        print("\n== iCloud: skipped (ICLOUD_USERNAME / ICLOUD_APP_PASSWORD not set in .env) ==")
    else:
        print("\n== iCloud ==")  # writable since step 2.3 (Ryan's OK); the app password can write
        _assign(conn, members, "icloud", [(url, name, True) for url, name in icloud_cal.list_calendars(dav)])

    print("\nSyncing now...")
    n = (google_cal.sync_all(conn, http) if http else 0) + (icloud_cal.sync_all(conn, dav) if dav else 0)
    count = conn.execute("SELECT count(*) FROM events").fetchone()[0]
    print(f"Synced {n} calendar(s); {count} events cached. The board keeps them fresh every minute.")

def load_env() -> None:
    """The service gets .env from systemd; a hand-run command reads it here (already-set values win)."""
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


if __name__ == "__main__":
    load_env()
    {"signin": signin, "pick": pick, "nest": nest_signin}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
