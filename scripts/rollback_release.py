#!/usr/bin/env python3
"""Restore mutable catalog pointers from a retained release. Does not delete releases."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REQUIRED = ("catalog.json", "meta.json", "schema.json")
OPTIONAL = ("freshness.json", "manifest.json")


def rollback_bucket(bucket: Path, commit: str) -> list[str]:
    """Copy a release onto the mutable v1 keys. Returns the keys that were restored.

    Other ``v1/releases/*`` directories are left in place. A release that predates
    freshness.json restores catalog, meta, and schema only.
    """
    if not commit or commit in {"main", "master"} or "/" in commit or ".." in commit:
        raise SystemExit("rollback commit must be a release id, not a branch name")
    release = bucket / "v1" / "releases" / commit
    restored: list[str] = []
    for name in REQUIRED:
        if not (release / name).is_file():
            raise SystemExit(f"retained release is missing {name}")
    for name in REQUIRED + OPTIONAL:
        source = release / name
        if not source.is_file():
            continue
        dest = bucket / "v1" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(source.read_bytes())
        restored.append(f"v1/{name}")
    note = {
        "schemaVersion": 1,
        "commit": commit,
        "note": (
            "Restored from the retained release. Other v1/releases trees were not deleted. "
            "If this release has no freshness.json, /v1/freshness.json is left untouched."
        ),
    }
    (bucket / "v1" / "last-known-good.json").write_text(
        json.dumps(note, indent=2, ensure_ascii=False) + "\n"
    )
    restored.append("v1/last-known-good.json")
    return restored


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] != "--bucket-root":
        raise SystemExit("usage: rollback_release.py --bucket-root DIR COMMIT")
    restored = rollback_bucket(Path(sys.argv[2]), sys.argv[3])
    print("restored " + ", ".join(restored))
    return 0


if __name__ == "__main__":
    sys.exit(main())
