#!/usr/bin/env python3
"""Check published catalog artifacts (catalog.json + schema.json + meta.json)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cadence import summarize  # noqa: E402

MONEY_INT_RE = re.compile(r'"(?:priceUsd|monthlyUsd)": -?\d+(?=[,\n])')
LOGO_URL_RE = re.compile(r"^https://[^/]+/logos/.+\.[0-9a-f]{16}\.(png|webp)$")


def main() -> int:
    catalog_path = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/v1/catalog.json")
    schema_path = catalog_path.parent / "schema.json"
    meta_path = catalog_path.parent / "meta.json"
    errors: list[str] = []

    raw = catalog_path.read_text()
    catalog = json.loads(raw)
    if MONEY_INT_RE.search(raw):
        errors.append("catalog.json: priceUsd/monthlyUsd must be JSON floats (69.0), not ints (69)")

    for svc in catalog.get("services", []):
        sid = svc.get("id", "?")
        if "logo" in svc:
            errors.append(f"{sid}: unexpected relative logo in published dump")
        if "plans" in svc:
            errors.append(f"{sid}: unexpected plans in published dump")
        for key in ("priceUsd", "monthlyUsd"):
            if not isinstance(svc.get(key), float):
                errors.append(f"{sid}: {key} is {type(svc.get(key)).__name__}, expected float")
        logo_url = svc.get("logoUrl")
        if not logo_url:
            errors.append(f"{sid}: missing logoUrl")
        elif not LOGO_URL_RE.match(logo_url):
            errors.append(f"{sid}: logoUrl must be a content-addressed PNG or WebP URL")
        if not svc.get("url"):
            errors.append(f"{sid}: missing url")
        if not svc.get("sourceUrl"):
            errors.append(f"{sid}: missing sourceUrl")
        if not svc.get("plan"):
            errors.append(f"{sid}: missing plan")

    if catalog.get("schemaVersion") != 1:
        errors.append("catalog.json: schemaVersion must be 1")

    schema = json.loads(schema_path.read_text())
    if schema.get("$id") != "https://subdrop.repruv.com/v1/schema.json":
        errors.append("schema.json: unexpected $id")
    if "service" not in schema.get("$defs", {}):
        errors.append("schema.json: missing $defs.service")

    meta = json.loads(meta_path.read_text())
    for key in ("schemaVersion", "generatedAt", "count", "catalogUrl", "schemaUrl", "note"):
        if key not in meta:
            errors.append(f"meta.json: missing {key}")
    if meta.get("count") != catalog.get("count"):
        errors.append("meta.json: count does not match catalog.json")
    if meta.get("generatedAt") != catalog.get("generatedAt"):
        errors.append("meta.json: generatedAt does not match catalog.json")
    if "priceCheckedAt" not in meta.get("note", ""):
        errors.append("meta.json: note must distinguish generatedAt from priceCheckedAt")

    freshness_path = catalog_path.parent / "freshness.json"
    if not freshness_path.is_file():
        errors.append("freshness.json: missing")
    else:
        freshness = json.loads(freshness_path.read_text())
        summary = freshness.get("summary") or {}
        again = summarize(catalog.get("services", []), freshness.get("asOf", ""))
        if freshness.get("generatedAt") != catalog.get("generatedAt"):
            errors.append("freshness.json: generatedAt does not match catalog.json")
        if freshness.get("asOf") != str(catalog.get("generatedAt", ""))[:10]:
            errors.append("freshness.json: asOf must be the catalog build date, not a verification date")
        if freshness.get("schemaVersion") != 1:
            errors.append("freshness.json: schemaVersion must be 1")
        if summary.get("total") != catalog.get("count"):
            errors.append("freshness.json: summary.total does not match catalog count")
        if summary.get("fresh", 0) + summary.get("stale", 0) != summary.get("total"):
            errors.append("freshness.json: fresh + stale must equal total")
        counted = again["summary"]
        if counted.get("stale") != summary.get("stale") or counted.get("fresh") != summary.get("fresh"):
            errors.append("freshness.json: stale counts are not reproducible from the service records")
        stale_ids = [row.get("id") for row in freshness.get("stale", [])]
        expected_ids = [row.get("id") for row in again["stale"]]
        if stale_ids != expected_ids:
            errors.append("freshness.json: stale record list does not match the cadence rules")
        if any(row.get("priceUsd") == 0 and row.get("priceCheckedAt") in (None, "") for row in freshness.get("stale", [])):
            errors.append("freshness.json: unknown prices must not be represented as zero")

    if errors:
        print("Published catalog check failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"OK: {catalog['count']} services, "
        f"schema + meta present, money fields are JSON floats"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
