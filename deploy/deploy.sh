#!/bin/sh
# Copy this repo from the Mac to the Pi over the home LAN (build period only; removed in step 5.1).
# Sends what git would track (committed + new files), so .gitignore'd secrets and data/ never leave the Mac.
# ponytail: no --delete, so files removed here stay on the Pi; clean by hand if that ever matters.
set -eu

PI="${PI:-admin@pi-familyboard.local}"
DEST="${DEST:-familyboard}"
KEY="$HOME/.ssh/familyboard"

cd "$(dirname "$0")/.."
# Build the UI here; the Pi only gets the finished files (frontend/dist is git-ignored, so add it explicitly).
npm --prefix frontend run build --silent
{ git ls-files --cached --others --exclude-standard; find frontend/dist -type f; } \
  | rsync -av --files-from=- -e "ssh -i $KEY -o BatchMode=yes" . "$PI:$DEST/"
