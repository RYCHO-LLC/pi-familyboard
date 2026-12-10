#!/bin/sh
# One-time Pi setup for step 1.3. Run on the Pi:  sudo ~/familyboard/deploy/install-kiosk.sh
# Safe to re-run.
set -eu
HERE=/home/admin/familyboard/deploy

# This Pi OS image ships without a browser.
apt-get install -y chromium wtype

# Backend starts at boot, localhost only.
install -m 644 "$HERE/familyboard.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now familyboard
systemctl restart familyboard

# Kiosk: touch, hidden cursor, Chromium at login (as user admin).
sudo -u admin install -D -m 644 "$HERE/labwc/rc.xml" /home/admin/.config/labwc/rc.xml
sudo -u admin install -D -m 644 "$HERE/labwc/autostart" /home/admin/.config/labwc/autostart

# Never blank: switching HDMI off makes this monitor show "No signal". The board's own power saver (step 3.3) goes black instead.
SUDO_USER=admin raspi-config nonint do_blanking 1

echo "Done. Reboot to start the kiosk:  sudo reboot"
