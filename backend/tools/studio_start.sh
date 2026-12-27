#!/usr/bin/env bash
# REELIX — starts the backend in the private online studio (a Vercel Sandbox, see api/studio.js).
# Safe to run again at any time: a running backend is left alone.
cd "$(dirname "$0")/../.." || exit 1
up() { curl -fs -m 5 http://127.0.0.1:8000/api/door >/dev/null; }
exec 9>/tmp/reelix.lock && flock 9
up && exit 0

# The newest published version. Private files (.env, clients, uploads) are not part of Git and stay as they are.
timeout 40 git fetch -q --depth 1 origin main && git reset -q --hard FETCH_HEAD

want=$(sha256sum backend/requirements.txt | cut -d' ' -f1)
if [ "$(cat .venv/ready 2>/dev/null)" != "$want" ]; then
  [ -d .venv ] || uv venv -q --python 3.13 .venv
  uv pip install -q --python .venv/bin/python -r backend/requirements.txt && echo "$want" > .venv/ready
fi

# Storage is limited: the oldest videos make room when they pass 6 GB together.
find backend/uploads backend/exports -type f -printf '%T@ %s %p\n' 2>/dev/null | sort -rn |
  awk '{ sum += $2; if (sum > 6e9) { sub(/^[^ ]+ [^ ]+ /, ""); print } }' | tr '\n' '\0' | xargs -0 -r rm -f

set -a; . ./.env; set +a
[ -n "$REELIX_ACCESS_CODE" ] || { echo "no access code set" >&2; exit 1; }
cd backend || exit 1
PYTHONUNBUFFERED=1 setsid nohup ../.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000 --no-access-log >/tmp/reelix.log 2>&1 9>&- </dev/null &
for _ in $(seq 60); do up && exit 0; sleep 0.5; done
tail -20 /tmp/reelix.log >&2; exit 1
