#!/bin/sh
set -eu
dir=$(mktemp -d)
export DB="$dir/test.db"
unset LLM_API_KEY DATABASE_URL REQUIRE_POSTGRES EVAL_BASE
export REPORT="${REPORT:-$dir/check.json}"
python -m unittest
python -m unittest voice_tests
python -m unittest selection_tests
python -m unittest audit_tests
python -m uvicorn app:app --port 8000 >"$dir/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" || true; rm -rf "$dir"' EXIT
for n in $(seq 1 30); do
  kill -0 "$pid" || exit 1
  if curl --noproxy '*' -fs http://127.0.0.1:8000/readyz; then break; fi
  sleep 1
done
python verify_remote.py http://127.0.0.1:8000
python smoke.py
python browser_check.py
python layout_check.py
python journey_check.py
python voice_check.py
python evaluate.py
