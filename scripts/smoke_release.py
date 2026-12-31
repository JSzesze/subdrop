#!/usr/bin/env python3
"""Check a staged release: schema, counts, logo bytes, and upload order."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from assets import sha256_bytes  # noqa: E402
from cadence import summarize  # noqa: E402


def smoke(release_dir: Path) -> list[str]:
    errors: list[str] = []
    ready = release_dir / "READY"
    if not ready.is_file():
        return ["READY is missing, so this tree must not be published"]
    commit = ready.read_text().strip().splitlines()[0]
    order_path = release_dir / "UPLOAD_ORDER"
    if not order_path.is_file():
        return ["UPLOAD_ORDER is missing"]
    keys = [line.split("\t", 1)[0] for line in order_path.read_text().splitlines() if line.strip()]
    objects = release_dir / "objects"
    try:
        catalog_at = keys.index("v1/catalog.json")
    except ValueError:
        errors.append("upload order has no mutable v1/catalog.json")
        catalog_at = len(keys)
    for key in keys[:catalog_at]:
        if not (key.startswith("logos/") or key.startswith(f"v1/releases/{commit}/")):
            errors.append(f"{key} is listed before the mutable catalog")
    if any(key.startswith("logos/") for key in keys[catalog_at:]):
        errors.append("a logo is listed after the mutable catalog")
    for key in keys:
        if not (objects / key).is_file():
            errors.append(f"referenced object is missing: {key}")

    release = objects / "v1" / "releases" / commit
    required = ["catalog.json", "meta.json", "schema.json", "freshness.json", "manifest.json"]
    loaded: dict[str, dict] = {}
    raw: dict[str, bytes] = {}
    for name in required:
        path = release / name
        if not path.is_file():
            errors.append(f"release is missing {name}")
            continue
        raw[name] = path.read_bytes()
        loaded[name] = json.loads(raw[name])
        mutable = objects / "v1" / name
        if not mutable.is_file() or mutable.read_bytes() != raw[name]:
            errors.append(f"mutable {name} does not match the immutable release")

    if "manifest.json" not in loaded or "catalog.json" not in loaded:
        return errors
    manifest = loaded["manifest.json"]
    catalog = loaded["catalog.json"]
    if manifest.get("commit") != commit:
        errors.append("manifest commit does not match READY")
    if manifest.get("count") != catalog.get("count"):
        errors.append("manifest count does not match catalog")
    if catalog.get("count") != len(catalog.get("services", [])):
        errors.append("catalog count does not match the service array")
    if catalog.get("schemaVersion") != 1:
        errors.append("catalog schemaVersion must be 1")
    for name, field in (
        ("catalog.json", "catalogSha256"),
        ("meta.json", "metaSha256"),
        ("schema.json", "schemaSha256"),
        ("freshness.json", "freshnessSha256"),
    ):
        if name in raw and sha256_bytes(raw[name]) != manifest.get(field):
            errors.append(f"manifest {field} does not match {name}")

    logos = {row["objectKey"]: row for row in manifest.get("logos", [])}
    for service in catalog.get("services", []):
        url = service.get("logoUrl", "")
        key = url.split("://", 1)[-1].split("/", 1)[-1] if "://" in url else ""
        row = logos.get(key)
        if row is None:
            errors.append(f"{service.get('id')}: logoUrl is not in the manifest")
            continue
        blob = objects / key
        if not blob.is_file():
            errors.append(f"{service.get('id')}: logo object {key} is not in the release")
        elif sha256_bytes(blob.read_bytes()) != row.get("sha256"):
            errors.append(f"{service.get('id')}: logo bytes do not match the manifest")

    if "freshness.json" in loaded:
        freshness = loaded["freshness.json"]
        summary = freshness.get("summary") or {}
        again = summarize(catalog.get("services", []), freshness.get("asOf", ""))
        if again["summary"].get("stale") != summary.get("stale"):
            errors.append("freshness counts do not match the service records")
        if summary.get("fresh", 0) + summary.get("stale", 0) != catalog.get("count"):
            errors.append("freshness fresh + stale must equal the catalog count")
    return errors


def main() -> int:
    release_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/release")
    errors = smoke(release_dir)
    if errors:
        print("Release smoke check failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"OK: release { (release_dir / 'READY').read_text().strip().splitlines()[0] }")
    return 0


if __name__ == "__main__":
    sys.exit(main())
