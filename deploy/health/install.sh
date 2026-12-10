#!/bin/sh
# Install the self-heal check and keep system logs across reboots. Run once on the Pi:
#   sudo sh ~/familyboard/deploy/health/install.sh
set -eu
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
HERE=/home/admin/familyboard/deploy/health
install -m 755 "$HERE/netwatch.sh" /usr/local/sbin/familyboard-netwatch
cat > /etc/systemd/system/familyboard-netwatch.service <<'UNIT'
[Unit]
Description=Family Board network and backend self-heal check
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/familyboard-netwatch
UNIT
cat > /etc/systemd/system/familyboard-netwatch.timer <<'UNIT'
[Unit]
Description=Run the Family Board self-heal check every minute
[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=5s
[Install]
WantedBy=timers.target
UNIT
# Raspberry Pi OS keeps the journal in RAM only, so a power cut erases the evidence. Keep it on disk (capped).
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=200M\n' > /etc/systemd/journald.conf.d/90-familyboard-persistent.conf
mkdir -p /var/log/journal
systemctl restart systemd-journald
systemctl daemon-reload
systemctl enable --now familyboard-netwatch.timer
sleep 3; /usr/local/sbin/familyboard-netwatch
systemctl list-timers familyboard-netwatch.timer --no-pager | sed -n 2p
echo "journal: $(journalctl --disk-usage)"
echo "self-heal installed"
