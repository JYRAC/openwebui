#!/bin/bash
# Open WebUI を非 root で起動。秘密が読めたら起動しない。
set -euo pipefail
exec setpriv --reuid=app --regid=app --clear-groups env HOME=/home/app bash -c '
  for f in /tmp/vault-token /proc/$PPID/environ; do
    if head -c1 "$f" >/dev/null 2>&1; then echo "SELFCHECK_FAILED readable=$f" >&2; exit 1; fi
  done
  echo SELFCHECK_OK
  cd /app/backend && exec bash start.sh'
