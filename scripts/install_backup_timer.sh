#!/usr/bin/env bash
# Installs the daily IAchat SQLite snapshot units on the Oracle VM. Idempotent:
# safe to run from every deployment. Root required (reads the service process).
#
# Usage: sudo bash scripts/install_backup_timer.sh [/ruta/a/IAchat]
set -Eeuo pipefail
app="${1:-$HOME/Proyecto/Aplicaciones/IAchat}"
backup_dir="${IACHAT_DB_BACKUP_DIR:-/var/backups/iachat}"
keep="${IACHAT_DB_BACKUP_KEEP:-14}"
[[ $EUID -eq 0 ]] || { echo "::error::backup_timer_requires_root"; exit 1; }
[[ -f "$app/scripts/backup_iachat_db.py" ]] || { echo "::error::backup_script_missing"; exit 1; }
[[ "$keep" =~ ^[0-9]+$ ]] && (( keep >= 1 )) || { echo "::error::invalid_retention"; exit 1; }
command -v systemctl >/dev/null
install -d -m 700 "$backup_dir"
service=/etc/systemd/system/iachat-backup.service
timer=/etc/systemd/system/iachat-backup.timer
# The snapshot is taken online (SQLite backup API) so IAchat keeps serving.
cat > "$service" <<UNIT
[Unit]
Description=IAchat SQLite snapshot (online backup, integrity checked)
# After= only: a snapshot job must never start the application by itself.
After=iachat.service

[Service]
Type=oneshot
User=root
Environment=IACHAT_DB_BACKUP_DIR=$backup_dir
Environment=IACHAT_DB_BACKUP_KEEP=$keep
ExecStart=/usr/bin/python3 $app/scripts/backup_iachat_db.py --scheduled
PrivateTmp=yes
NoNewPrivileges=yes
UNIT
cat > "$timer" <<UNIT
[Unit]
Description=Daily IAchat SQLite snapshot

[Timer]
OnCalendar=*-*-* 03:20:00 UTC
Persistent=true
RandomizedDelaySec=15m

[Install]
WantedBy=timers.target
UNIT
chmod 644 "$service" "$timer"
systemctl daemon-reload
systemctl enable --now iachat-backup.timer
systemctl is-active --quiet iachat-backup.timer || {
  echo "::error::backup_timer_not_active"
  exit 1
}
# Run once now so a broken snapshot job is visible during the deployment
# instead of going unnoticed until the next scheduled run.
if ! systemctl start iachat-backup.service; then
  echo "::error::backup_first_run_failed (see: journalctl -u iachat-backup)"
  exit 1
fi
systemctl is-failed --quiet iachat-backup.service && {
  echo "::error::backup_first_run_failed (see: journalctl -u iachat-backup)"
  exit 1
}
echo "IAchat backup timer: daily snapshot in $backup_dir, keeping $keep files"
