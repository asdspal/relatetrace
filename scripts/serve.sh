#!/usr/bin/env bash
set -euo pipefail

: "${RELATE_DATABASE:?RELATE_DATABASE is required}"
AUTH="${RELATE_AUTH:?RELATE_AUTH is required}"
BOLT_PORT="${RELATE_BOLT_PORT:-7687}"
MCP_PORT="${RELATE_MCP_PORT:-7475}"
QUERY_TIMEOUT="${RELATE_QUERY_TIMEOUT_SECS:-30}"
SAFE_MODE="${RELATE_SAFE_MODE:-0}"

safe_flag="--no-safe"
if [ "$SAFE_MODE" = "1" ]; then
  safe_flag="--safe"
fi

args=(
  --database "$RELATE_DATABASE"
  --bolt "$BOLT_PORT"
  --mcp "$MCP_PORT"
  --auth "$AUTH"
  --host 127.0.0.1
  --query-timeout-secs "$QUERY_TIMEOUT"
  "$safe_flag"
)

if [ "${1:-}" = "--print-args" ]; then
  echo relate serve "${args[@]}"
  exit 0
fi

exec relate serve "${args[@]}"
