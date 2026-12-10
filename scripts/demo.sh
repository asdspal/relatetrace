#!/usr/bin/env bash
# RelateTrace demo: scratch store, serve, fixture ingest, writers, motifs, guardrail replay.
# Every write goes to the scratch store. The committed store is read-only evidence.
set -euo pipefail
cd "$(dirname "$0")/.."

scratch_dir=$(mktemp -d /tmp/relatetrace-demo.XXXXXX); trap 'rm -rf -- "$scratch_dir"' EXIT
export DO_NOT_TRACK=1

if [ -x "$(pwd)/.venv/bin/python" ]; then
  PYTHON="$(pwd)/.venv/bin/python"
else
  PYTHON="$(command -v python3 || command -v python)"
fi

if [ -z "${RELATE_AUTH:-}" ]; then
  RELATE_AUTH="relate:$(openssl rand -hex 16)"
fi
export RELATE_AUTH

BOLT_PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")
MCP_PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")
export RELATE_DATABASE="$scratch_dir/store"
export RELATE_BOLT_PORT="$BOLT_PORT"
export RELATE_MCP_PORT="$MCP_PORT"
export RELATE_BOLT_URL="bolt://127.0.0.1:${BOLT_PORT}"
export RELATE_MCP_URL="http://127.0.0.1:${MCP_PORT}/mcp"
export RELATE_SCRATCH_DIR="$scratch_dir"
export RELATE_FIXTURE="${DEMO_FIXTURE:-fixtures/synthetic_runs.otlp.json}"

echo "scratch store: $scratch_dir"
"$PYTHON" -m relatetrace demo
