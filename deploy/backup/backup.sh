#!/bin/sh
# Backups (step 5.3), run on the Pi: push the board's data/ folder (SQLite, Google and Nest tokens, Signal account)
# to the Mac as one .tar.gz. Cron runs this every hour; it sends at most one a day, so a Mac that slept
# through the night gets that day's copy the next time it is awake on the home network.
# The Pi connects out to the Mac (nothing comes in to the Pi), with a key that can only run receive.sh there.
# ponytail: Signal's files are copied while it runs; a rare torn copy is fixed by the next day's backup.
set -eu

MAC="${MAC:-$(grep -s "^BACKUP_MAC=" "$(dirname "$0")/../../.env" | cut -d= -f2)}"  # user@your-mac.local
[ -n "$MAC" ] || { echo "set BACKUP_MAC in .env" >&2; exit 1; }
DONE="$HOME/.familyboard-backup-day"  # the date of the last backup that reached the Mac
[ "$(cat "$DONE" 2>/dev/null)" = "$(date +%F)" ] && exit 0

cd "$(dirname "$0")/../../backend"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# A consistent copy of the live database (a plain cp could catch it mid-write).
.venv/bin/python -c 'import sqlite3, sys; d = sqlite3.connect(sys.argv[2]); sqlite3.connect(sys.argv[1]).backup(d); d.close()' \
  data/familyboard.db "$TMP/familyboard.db"
cp -a data/signal data/google_token.json "$TMP/"
[ -f data/nest_token.json ] && cp -a data/nest_token.json "$TMP/"  # step 6.9
tar -czf - -C "$TMP" . | ssh -i "$HOME/.ssh/backup_to_mac" -o BatchMode=yes -o ConnectTimeout=10 \
  -o StrictHostKeyChecking=accept-new "$MAC"
date +%F > "$DONE"
