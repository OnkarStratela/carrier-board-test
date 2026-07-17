#!/bin/bash
# Runs once after a flashed image boots — regenerates unique machine identity.
set -euo pipefail
FLAG=/opt/cb_test/.needs_first_boot
LOG=/opt/cb_test/results/first_boot_identity.log
mkdir -p /opt/cb_test/results
exec >>"$LOG" 2>&1
echo "=== first_boot_identity $(date -Is) ==="

if [ ! -s /etc/machine-id ]; then
  echo "regenerating machine-id"
  systemd-machine-id-setup || true
fi
if [ ! -e /var/lib/dbus/machine-id ]; then
  ln -sf /etc/machine-id /var/lib/dbus/machine-id || true
fi

need_ssh=0
for k in rsa ecdsa ed25519; do
  if [ ! -f "/etc/ssh/ssh_host_${k}_key" ]; then
    need_ssh=1
  fi
done
if [ "$need_ssh" = 1 ]; then
  echo "regenerating SSH host keys"
  rm -f /etc/ssh/ssh_host_*
  ssh-keygen -A
  systemctl restart ssh 2>/dev/null || systemctl restart sshd 2>/dev/null || true
fi

rm -f "$FLAG"
echo "first-boot identity complete; flag cleared"
