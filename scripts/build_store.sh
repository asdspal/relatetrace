#!/usr/bin/env bash
# Build the committed directory store once, from the fixture. Never re-run on an existing store.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -e store/relatetrace ]; then
  echo "store/relatetrace already exists; refusing to rebuild. Exit 1." >&2
  exit 1
fi
mkdir -p store

BOLT_PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")
MCP_PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")
export RELATE_DATABASE=store/relatetrace
export RELATE_BOLT_PORT="$BOLT_PORT"
export RELATE_MCP_PORT="$MCP_PORT"
export RELATE_AUTH="relatetrace:$(openssl rand -hex 16)"
export DO_NOT_TRACK=1

bash scripts/serve.sh &
serve_pid=$!
trap 'kill "$serve_pid" 2>/dev/null || true; wait "$serve_pid" 2>/dev/null || true' EXIT

for _ in $(seq 1 200); do
  if python3 -c "import socket; s=socket.create_connection(('127.0.0.1', $BOLT_PORT), timeout=0.2); s.close()" 2>/dev/null; then
    break
  fi
  sleep 0.1
done

export RELATE_BOLT_URL="bolt://127.0.0.1:${BOLT_PORT}"
python -m relatetrace ingest fixtures/synthetic_runs.otlp.json
echo "build done"
