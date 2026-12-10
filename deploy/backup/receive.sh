#!/bin/sh
# Backups (step 5.3), Mac side. The Pi's backup key may run only this (see the command= in ~/.ssh/authorized_keys).
# Reads one backup from the Pi on stdin into backups/ (git-ignored) and keeps the newest 14.
set -eu
umask 077  # Signal keys and sign-in tokens inside: readable by this Mac account only

DIR="$(cd "$(dirname "$0")/../.." && pwd)/backups"
mkdir -p "$DIR"
chmod 700 "$DIR"
f="$DIR/familyboard-$(date +%Y-%m-%d_%H%M).tar.gz"
cat > "$f.part"
gzip -t "$f.part" || { rm -f "$f.part"; exit 1; }  # a dropped connection leaves a broken file: refuse it, so the Pi tries again next hour
mv "$f.part" "$f"
ls -1t "$DIR"/familyboard-*.tar.gz | tail -n +15 | while IFS= read -r old; do rm -- "$old"; done
