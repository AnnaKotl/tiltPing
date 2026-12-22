#!/bin/sh
set -eu
cd /app
umask 077
mkdir -p state
chown scanner:scanner state
chmod 700 state
export HOME=/home/scanner READ_GROUPS=0 READ_SITES=1 SITE_BROWSER=firefox
if [ -n "${WEBHOOK_SECRET:-}" ]; then
  exec gosu scanner python cloud.py
fi
exec gosu scanner python scheduled.py
