#!/usr/bin/env bash
set -euo pipefail

TAG="v1.6.0"
ASSET="relate-linux-amd64"
BASE="${RELATE_RELEASE_BASE:-https://github.com/relatedb/relate/releases/download}"
BIN_DIR="${RELATE_BIN_DIR:-$HOME/.local/bin}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KEY="$ROOT/distribution/release-signing-key.pub"

scratch=$(mktemp -d); trap 'rm -rf -- "$scratch"' EXIT

fetch() {
  local name="$1"
  if ! curl -fsSL -o "$scratch/$name" "$BASE/$TAG/$name"; then
    echo "failed to fetch $name from $BASE/$TAG" >&2
    exit 1
  fi
}

fetch_asset() {
  local url="$BASE/$TAG/$ASSET"
  if [[ "$BASE" == file://* ]]; then
    if ! curl -fsSL -o "$scratch/$ASSET" "$url"; then
      echo "failed to fetch $ASSET from $BASE/$TAG" >&2
      exit 1
    fi
    return
  fi

  local size
  size=$(curl -fsSIL "$url" 2>/dev/null | awk 'tolower($1) == "content-length:" {n=$2} END {gsub(/\r/, "", n); print n}')
  if [[ -z "$size" || ! "$size" =~ ^[0-9]+$ ]]; then
    echo "failed to determine release asset size from $BASE/$TAG" >&2
    exit 1
  fi

  local parts=16 chunk i start end pid fail=0
  chunk=$(( (size + parts - 1) / parts ))
  local pids=()
  for ((i=0; i<parts; i++)); do
    start=$((i * chunk))
    end=$((start + chunk - 1))
    if ((end >= size)); then end=$((size - 1)); fi
    if ((start > end)); then break; fi
    curl -fsSL --range "$start-$end" -o "$scratch/$ASSET.part$i" "$url" &
    pids+=("$!")
  done
  for pid in "${pids[@]}"; do
    if ! wait "$pid"; then fail=1; fi
  done
  if ((fail)); then
    echo "failed to fetch $ASSET from $BASE/$TAG" >&2
    exit 1
  fi
  : > "$scratch/$ASSET"
  for ((i=0; i<parts; i++)); do
    if [[ -f "$scratch/$ASSET.part$i" ]]; then cat "$scratch/$ASSET.part$i" >> "$scratch/$ASSET"; fi
  done
  local actual
  actual=$(wc -c < "$scratch/$ASSET")
  if [[ "$actual" != "$size" ]]; then
    echo "truncated release asset from $BASE/$TAG" >&2
    exit 1
  fi
}

fetch SHA256SUMS
fetch SHA256SUMS.sig
fetch_asset

if [ "$(head -n 1 "$scratch/SHA256SUMS")" != "# relate-release-version: $TAG" ]; then
  echo "release manifest header does not pin $TAG" >&2
  exit 1
fi

awk '{print "relate-release " $1 " " $2}' "$KEY" > "$scratch/allowed_signers"
if ! ssh-keygen -Y verify -f "$scratch/allowed_signers" -I relate-release -n relate-release -s "$scratch/SHA256SUMS.sig" < "$scratch/SHA256SUMS" >/dev/null 2>&1; then
  echo "release manifest signature verification failed for $TAG" >&2
  exit 1
fi

if ! (cd "$scratch" && grep -F '  relate-linux-amd64' SHA256SUMS | sha256sum -c - >/dev/null 2>&1); then
  echo "release asset checksum verification failed for $ASSET at $TAG" >&2
  exit 1
fi

mkdir -p "$BIN_DIR"
install -m 0755 "$scratch/$ASSET" "$BIN_DIR/relate"
echo "installed Relate $TAG to $BIN_DIR/relate"
