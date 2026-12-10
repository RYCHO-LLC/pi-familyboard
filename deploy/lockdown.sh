#!/bin/sh
# Step 5.1 lock down (brief section 6). Ryan runs it on the Pi, in two stages:
#   sudo sh ~/familyboard/deploy/lockdown.sh browser   # safe any time; Claude can still check it over SSH
#   sudo sh ~/familyboard/deploy/lockdown.sh network   # LAST: SSH goes off, deploy.sh stops working
# To undo the network stage later (keyboard on the Pi): sudo systemctl enable --now ssh; sudo ufw allow from 192.168.0.0/16 to any port 22
set -eu
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
BOARD=/home/admin/familyboard

case "${1:-}" in
browser)
  # Kiosk Chromium: only the board's own page, and none of Google's background services.
  mkdir -p /etc/chromium/policies/managed
  cat > /etc/chromium/policies/managed/familyboard.json <<'EOF'
{
  "URLBlocklist": ["*"],
  "URLAllowlist": ["http://127.0.0.1:8000"],
  "SafeBrowsingProtectionLevel": 0,
  "MetricsReportingEnabled": false,
  "UrlKeyedAnonymizedDataCollectionEnabled": false,
  "SearchSuggestEnabled": false,
  "NetworkPredictionOptions": 2,
  "AlternateErrorPagesEnabled": false,
  "TranslateEnabled": false,
  "SpellcheckEnabled": false,
  "SpellCheckServiceEnabled": false,
  "PasswordManagerEnabled": false,
  "AutofillAddressEnabled": false,
  "AutofillCreditCardEnabled": false,
  "BrowserSignin": 0,
  "SyncDisabled": true,
  "BackgroundModeEnabled": false
}
EOF
  # Secrets and data readable only by the service user (admin).
  chmod 600 "$BOARD/.env"
  chmod 700 "$BOARD/backend/data"
  chmod 600 "$BOARD/backend/data/familyboard.db"
  chown -R admin:admin "$BOARD/backend/data"
  pkill -f "/usr/lib/[c]hromium/chromium" || true  # lwrespawn reopens it with the policy
  echo "browser stage done"
  ;;
network)
  # Nothing gets in: firewall on, SSH and the unused rpcbind off. Outgoing (calendars, Signal, Claude,
  # weather, backups to the Mac) is unaffected; Docker's ports are bound to 127.0.0.1 already.
  apt-get install -y ufw
  ufw default deny incoming
  ufw default allow outgoing
  ufw --force enable
  systemctl disable --now rpcbind.socket rpcbind.service 2>/dev/null || true
  systemctl disable --now ssh.socket ssh.service 2>/dev/null || true
  ufw status verbose
  ss -tlnH
  echo "network stage done: only 127.0.0.1 should be listed above"
  ;;
*)
  echo "usage: sudo sh lockdown.sh browser|network"
  exit 1
  ;;
esac
