#!/bin/sh
# carrel-deployd (from land) runs this from the release directory on every
# deploy and rollback, as the observer user, with /srv/apps/observer/env loaded.
set -eu
want=$(sha256sum requirements.txt | cut -d' ' -f1)
have=$(cat /opt/observer/requirements.sha256 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  echo "requirements.txt changed: run 'sh deploy/install.sh' as root on the CT, then redeploy" >&2
  exit 1
fi
export PYTHONPATH="$PWD" PYTHONUNBUFFERED=1 OBSERVER_DATA=/var/lib/observer
exec /opt/observer/.venv/bin/python -m observer.app
