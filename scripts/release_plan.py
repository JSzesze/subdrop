#!/usr/bin/env python3
"""Pure release-upload decisions plus a tiny CLI for the publish shell."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from assets import legacy_upload_mode, release_upload_mode  # noqa: E402

MUTABLE_JSON = (
    "v1/catalog.json",
    "v1/meta.json",
    "v1/schema.json",
    "v1/freshness.json",
    "v1/manifest.json",
    "v1/current.json",
    "v1/last-known-good.json",
)

REQUIRED_RELEASE_FILES = (
    "catalog.json",
    "meta.json",
    "schema.json",
    "freshness.json",
    "manifest.json",
)


def plan_upload_keys(logo_keys: list[str], release_keys: list[str], mutable_keys: list[str]) -> list[str]:
    """Logos first, then the immutable release, then the mutable pointers."""
    return list(logo_keys) + list(release_keys) + list(mutable_keys)


def snapshot_needed(live_commit: str, release_already_stored: bool) -> bool:
    return bool(live_commit) and not release_already_stored


def main() -> int:
    parser = argparse.ArgumentParser(description="Print an upload decision")
    sub = parser.add_subparsers(dest="cmd", required=True)

    manifest = sub.add_parser("manifest-mode")
    manifest.add_argument("--remote", required=True)
    manifest.add_argument("--local", required=True)

    legacy = sub.add_parser("legacy-mode")
    legacy.add_argument("--exists", choices=("yes", "no"), required=True)

    args = parser.parse_args()
    if args.cmd == "manifest-mode":
        remote_path = Path(args.remote)
        local_path = Path(args.local)
        remote = remote_path.read_bytes() if remote_path.is_file() else None
        if not local_path.is_file():
            print("refuse")
            return 1
        print(release_upload_mode(remote, local_path.read_bytes()))
        return 0
    print(legacy_upload_mode(args.exists == "yes"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
