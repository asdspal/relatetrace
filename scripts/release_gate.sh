#!/usr/bin/env bash
# Release gate: run every P0/P1 acceptance test on a clean clone of the
# repository. Prints one line per row with PASS, FAIL, or NARROWED and exits
# non-zero on any FAIL. Never writes the committed results/ or docs/ tree.
set -uo pipefail

missing=0
for var in RELATETRACE_CLONE_URL RELATETRACE_REPO VIDEO_PATH; do
  if [ -z "${!var:-}" ]; then
    echo "required variable unset: $var" >&2
    missing=1
  fi
done
[ "$missing" -eq 0 ] || exit 2
case "$RELATETRACE_CLONE_URL" in
  https://*) ;;
  *) echo "refusing non-https clone URL" >&2; exit 2 ;;
esac

clone=$(mktemp -d); fresh=$(mktemp -d); trap 'rm -rf -- "$clone" "$fresh"' EXIT
export RELATETRACE_RESULTS_DIR="$fresh"

git clone --quiet "$RELATETRACE_CLONE_URL" "$clone/relatetrace" || { echo "clone failed" >&2; exit 2; }
cd "$clone/relatetrace"
python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt -r requirements-dev.txt
export PATH="$HOME/.local/bin:$PATH"

overall_fail=0

# Phase 2: committed-evidence check before any fresh measurement.
echo "== committed evidence check =="
if python -m pytest tests/test_scale_claims.py -q >/dev/null 2>&1; then
  echo "committed-evidence PASS"
else
  echo "committed-evidence FAIL"
  overall_fail=1
fi

# Phase 3: fresh measurements, writing only under $fresh.
echo "== fresh measurements =="
for var in RELATETRACE_SAFE_MODE_DECISION_REF RELATETRACE_STORE_HASH_DECISION_REF; do
  if [ -n "${!var:-}" ]; then export "$var"; fi
done
python -m pytest tests/test_guardrail_latency.py tests/test_scale.py tests/test_exhaustion.py \
  tests/test_cold_clone.py tests/test_safe_mode.py tests/test_store_hash.py -q >/dev/null 2>&1 || true

# Phase 4+5: classify rows. Verify the fresh outcome files exist before
# classification, so a missing measurement is visible instead of silent.
echo "== fresh outcome files =="
for outcome_file in guardrail_latency.json scale_p95.json exhaustion.json cold_clone.json safe_mode.json store_hash.json; do
  if [ -f "$fresh/$outcome_file" ]; then
    echo "outcome-file $outcome_file present"
  else
    echo "outcome-file $outcome_file MISSING"
  fi
done
echo "== gate rows =="
print_row() {
  echo "$1 $2 $3"
}

classify_outcome() {
  # $1: outcome file name inside $fresh; prints STATE or nothing
  if [ -f "$fresh/$1" ]; then
    python scripts/gate_state.py "$fresh/$1" 2>/dev/null | awk '{print $2}'
  fi
}

t025_states=""
python - <<'PYEOF' > /tmp/gate_rows.$$ 2>/dev/null
import sys
sys.path.insert(0, "scripts")
import gate_table
for row_id, files, outcome in gate_table.ROWS:
    print(f"{row_id}|{' '.join(files)}|{outcome or ''}")
PYEOF

while IFS='|' read -r row_id files outcome; do
  # run the row's pytest command
  if python -m pytest $files -q >/dev/null 2>&1; then
    pytest_state="PASS"
  else
    pytest_state="FAIL"
  fi
  state="$pytest_state"
  measured=""
  if [ -n "$outcome" ] && [ "$outcome" != "T-025-combined" ]; then
    outcome_state=$(classify_outcome "$outcome")
    if [ -n "$outcome_state" ]; then
      # outcome rows: gate_state decides when pytest passed
      if [ "$pytest_state" = "PASS" ]; then
        state="$outcome_state"
      fi
      measured=$(python scripts/gate_state.py "$fresh/$outcome" 2>/dev/null | awk '{print $3}')
    fi
  elif [ "$outcome" = "T-025-combined" ]; then
    states=()
    for f in guardrail_latency.json scale_p95.json exhaustion.json; do
      sub=$(classify_outcome "$f")
      states+=("${sub:-FAIL}")
    done
    state=$(python -c "
import sys; sys.path.insert(0, 'scripts')
from gate_table import combine_t025
print(combine_t025(['${states[0]}','${states[1]}','${states[2]}']))")
    t025_states="${states[*]}"
    measured="p95+exhaustion: ${states[*]}"
    if [ "$pytest_state" = "FAIL" ]; then
      state="FAIL"
    fi
  fi
  print_row "$row_id" "$state" "$measured"
  if [ "$state" = "FAIL" ]; then
    overall_fail=1
  fi
  if [ "$state" = "NARROWED" ]; then
    case "$row_id" in
      T-025|T-036) ;;
      *) echo "  narrowed-row-not-allowed: $row_id" ;;
    esac
  fi
done < /tmp/gate_rows.$$
rm -f /tmp/gate_rows.$$

# claim-scope line after the 36-row table
if python -m pytest tests/test_claim_scope.py -q >/dev/null 2>&1; then
  echo "claim-scope PASS"
else
  echo "claim-scope FAIL"
  overall_fail=1
fi

# Phase 6: committed tree unchanged.
echo "== committed tree check =="
dirty=$(git -C "$clone/relatetrace" status --porcelain -- results docs)
if [ -z "$dirty" ]; then
  echo "committed-tree PASS"
else
  echo "committed-tree FAIL"
  echo "$dirty"
  overall_fail=1
fi

exit "$overall_fail"
