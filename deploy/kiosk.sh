#!/bin/sh
# Opens the board full screen. Started by labwc at login via ~/.config/labwc/autostart.
URL=http://127.0.0.1:8000

# Wait for the backend (systemd service familyboard) to answer.
until curl -sf "$URL/health" >/dev/null; do sleep 1; done

# After a power cut Chromium thinks it crashed; mark the exit clean so no "Restore pages?" bubble.
sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/' ~/.config/chromium/Default/Preferences 2>/dev/null

# lwrespawn restarts Chromium if it ever exits. --disable-pinch stops browser zoom; the page handles gestures itself.
/usr/bin/lwrespawn chromium --kiosk --noerrdialogs --no-first-run --password-store=basic \
  --ozone-platform=wayland --hide-crash-restore-bubble --disable-pinch "$URL" &

# Hide the cursor: presses the Alt+Super+H keybind defined in ~/.config/labwc/rc.xml.
sleep 5
wtype -M alt -M logo -P h -p h -m logo -m alt
