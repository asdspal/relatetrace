#!/usr/bin/env bash
# Cold-clone check: clone the repository fresh, install pinned dependencies,
# and print the read-only span count of the committed store with elapsed time.
# Uses only commands documented in README.md. Never writes to the store.
set -euo pipefail
tmp=$(mktemp -d); trap 'rm -rf -- "$tmp"' EXIT

: "${RELATETRACE_CLONE_URL:?set RELATETRACE_CLONE_URL to the https clone URL}"
case "$RELATETRACE_CLONE_URL" in
  https://*) ;;
  *) echo "refusing non-https clone URL: $RELATETRACE_CLONE_URL" >&2; exit 2 ;;
esac

start=$(date +%s)
git clone --quiet "$RELATETRACE_CLONE_URL" "$tmp/relatetrace"
cd "$tmp/relatetrace"
python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt -r requirements-dev.txt
bash scripts/install_relate.sh
export PATH="$HOME/.local/bin:$PATH"

count=$(relate --database store/relatetrace --read-only --json \
  "MATCH (s:Span) RETURN count(s) AS n" \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['data'][0]['n'])")
elapsed=$(( $(date +%s) - start ))
echo "row count: $count"
echo "elapsed: ${elapsed}s"
