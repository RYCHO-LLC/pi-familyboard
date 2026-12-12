#!/bin/sh
# Turn SSH back on for the home LAN without a keyboard (SSH and inbound are off since step 5.1).
# Copied onto the SD card's boot partition from the Mac and started once by cmdline.txt:
#   systemd.run=/boot/firmware/reopen-ssh.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target
# It takes those words back out of cmdline.txt first, so the next boot is a normal one whatever happens,
# then does what the keyboard commands in docs/STATUS.md do, deletes itself and exits 0 (the Pi reboots).
B=/boot/firmware
sed -i 's| systemd.run=[^ ]*||; s| systemd.run_success_action=[^ ]*||; s| systemd.unit=kernel-command-line.target||' "$B/cmdline.txt"
# Copy the evidence onto the boot partition too, where a Mac can read it (it can't read the Linux partition).
L="$B/pi-logs"; mkdir -p "$L"
cp /var/log/familyboard-health.log "$L/" 2>/dev/null
{ journalctl --list-boots --no-pager; last -x -F | head -80; vcgencmd get_throttled; uptime; } > "$L/boots.txt" 2>&1
journalctl -k --since -7d --no-pager | grep -iE 'voltage|throttl|brownout|watchdog|panic|oops|brcmf|wlan0|thermal' | tail -400 > "$L/kernel.txt" 2>&1
for i in -1 -2 -3; do journalctl -b "$i" -n 150 --no-pager | grep -v 'UFW BLOCK' > "$L/boot$i-end.txt" 2>&1; done
journalctl --since -3d --no-pager -u familyboard -u NetworkManager -u unattended-upgrades -u systemd-logind | grep -v 'UFW BLOCK' | tail -1500 > "$L/services.txt" 2>&1
systemctl enable ssh || true
ufw allow from 192.168.0.0/16 to any port 22 || true
rm -f "$B/reopen-ssh.sh"
sync
exit 0
