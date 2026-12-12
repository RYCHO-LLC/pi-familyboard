#!/bin/sh
# Family Board self-heal (runs every minute as root, from familyboard-netwatch.timer).
# The Pi's Wi-Fi has died and stayed dead until a power cut (Dec 7 and Dec 8, 2026), taking Signal, the Nest
# and the cameras with it. This checks the router, the internet and the board's backend; it logs every failure
# with a snapshot, resets Wi-Fi after 3 bad minutes (again every 10), restarts the backend after 3, and reboots
# only for a backend stuck 10 minutes. Network trouble never reboots: on 2026-12-10/11 that rebooted the Pi every
# 20 minutes for a day and a half and never fixed the Wi-Fi.
LOG=/var/log/familyboard-health.log
RUN=/run/familyboard-health; mkdir -p "$RUN"   # /run is wiped on reboot, so counts start over
GW=$(ip route | awk '/^default/ {print $3; exit}')
UP=$(cut -d. -f1 /proc/uptime)

count() { # count NAME ok|bad -> prints consecutive bad minutes
  n=$(cat "$RUN/$1" 2>/dev/null || echo 0)
  [ "$2" = ok ] && n=0 || n=$((n + 1))
  echo "$n" > "$RUN/$1"; echo "$n"
}
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }
snapshot() {
  { echo "----- snapshot $(date '+%F %T') up ${UP}s"; ip -br addr show wlan0; ip route
    /usr/sbin/iw dev wlan0 link; nmcli -t dev status
    journalctl -k -n 25 --no-pager | grep -v "UFW BLOCK"; journalctl -u NetworkManager -n 15 --no-pager; } >> "$LOG" 2>&1
}

{ [ -n "$GW" ] && ping -c1 -W3 "$GW" >/dev/null 2>&1; } && gw=ok || gw=bad
curl -s -m8 -o /dev/null http://clients3.google.com/generate_204 && inet=ok || inet=bad
curl -sf -m10 -o /dev/null http://127.0.0.1:8000/health && board=ok || board=bad
# Down only if both fail: the router often ignores a single ping while the internet works fine.
{ [ $gw = ok ] || [ $inet = ok ]; } && net=ok || net=bad
n=$(count net $net); b=$(count board $board)

[ "$(date +%M)" = 00 ] && log "hourly gw=$gw internet=$inet board=$board up=${UP}s"
[ $net = bad ] && log "NET DOWN ${n} min (gw=$gw ${GW:-no-route} internet=$inet)"
[ $board = bad ] && log "BOARD DOWN ${b} min"

if [ $((n % 10)) = 3 ]; then snapshot; log "action: Wi-Fi off/on"; nmcli radio wifi off; sleep 5; nmcli radio wifi on; fi
if [ "$b" = 3 ]; then log "action: restart familyboard"; systemctl restart familyboard; fi
if [ "$b" -ge 10 ] && [ "$UP" -gt 1200 ]; then  # never within 20 min of a boot: no reboot loop
  snapshot; log "action: reboot"; sync; systemctl reboot
fi
