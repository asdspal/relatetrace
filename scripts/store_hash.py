#!/usr/bin/env python3
"""SHA-256 over the sorted relative paths and file bytes of a store directory."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def hash_store(path):
    root = Path(path)
    files = {}
    digest_input = hashlib.sha256()
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        relative = item.relative_to(root).as_posix()
        data = item.read_bytes()
        files[relative] = hashlib.sha256(data).hexdigest()
        digest_input.update(relative.encode())
        digest_input.update(b"\0")
        digest_input.update(data)
        digest_input.update(b"\0")
    return {"sha256": digest_input.hexdigest(), "files": files}


def main():
    result = hash_store(sys.argv[1])
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
