#!/bin/sh
# Turn SSH back on for the home LAN without a keyboard (SSH and inbound are off since step 5.1).
# Copied onto the SD card's boot partition from the Mac and started once by cmdline.txt:
#   systemd.run=/boot/firmware/reopen-ssh.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target
# It takes those words back out of cmdline.txt first, so the next boot is a normal one whatever happens,
# then does what the keyboard commands in docs/STATUS.md do, deletes itself and exits 0 (the Pi reboots).
B=/boot/firmware
sed -i 's| systemd.run=[^ ]*||; s| systemd.run_success_action=[^ ]*||; s| systemd.unit=kernel-command-line.target||' "$B/cmdline.txt"
systemctl enable ssh || true
ufw allow from 192.168.0.0/16 to any port 22 || true
rm -f "$B/reopen-ssh.sh"
sync
exit 0
