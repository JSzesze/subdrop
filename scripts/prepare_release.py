#!/usr/bin/env python3
"""Stage an immutable release. Validation failure deletes the stage and writes no READY gate."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from assets import published_logo_key, sha256_bytes  # noqa: E402
from release_plan import (  # noqa: E402
    MUTABLE_JSON,
    REQUIRED_RELEASE_FILES,
    plan_upload_keys,
)
from yaml_lite import load  # noqa: E402

COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
IMMUTABLE = "public, max-age=31536000, immutable"
JSON_MUTABLE = "public, max-age=300, stale-while-revalidate=86400"
SCHEMA_MUTABLE = "public, max-age=86400, stale-while-revalidate=604800"
LEGACY_CACHE = "public, max-age=86400"
JSON_TYPE = "application/json; charset=utf-8"


class ReleaseError(Exception):
    pass


def content_type(name: str) -> str:
    suffix = name.rsplit(".", 1)[-1].lower()
    return {
        "png": "image/png",
        "webp": "image/webp",
        "svg": "image/svg+xml",
        "json": JSON_TYPE,
        "html": "text/html; charset=utf-8",
        "css": "text/css; charset=utf-8",
        "js": "text/javascript; charset=utf-8",
    }.get(suffix, "application/octet-stream")


def mutable_cache(key: str) -> str:
    if key.endswith("/schema.json") or key == "v1/schema.json":
        return SCHEMA_MUTABLE
    return JSON_MUTABLE


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise ReleaseError(f"missing {path}")
    return json.loads(path.read_text())


def prepare_release(
    root: Path,
    dist: Path,
    commit: str,
    *,
    validation_ok: bool,
    published_ok: bool,
) -> int:
    release_root = dist / "release"
    if release_root.exists():
        shutil.rmtree(release_root)
    if not validation_ok or not published_ok:
        print("refusing to stage a release: validation did not pass", file=sys.stderr)
        return 1
    if not COMMIT_RE.match(commit):
        print("refusing to stage a release: commit must be a hex sha", file=sys.stderr)
        return 1

    try:
        _stage(root, dist, commit)
    except ReleaseError as exc:
        if release_root.exists():
            shutil.rmtree(release_root)
        print(f"refusing to stage a release: {exc}", file=sys.stderr)
        return 1
    return 0


def _stage(root: Path, dist: Path, commit: str) -> None:
    v1 = dist / "v1"
    catalog = _read_json(v1 / "catalog.json")
    meta = _read_json(v1 / "meta.json")
    freshness = _read_json(v1 / "freshness.json")
    schema_bytes = (v1 / "schema.json").read_bytes()
    if meta.get("commit") not in (None, commit) and meta.get("commit") != commit:
        raise ReleaseError("meta.commit does not match the release commit")
    if catalog.get("schemaVersion") != 1:
        raise ReleaseError("catalog schemaVersion must be 1")
    if catalog.get("count") != len(catalog.get("services", [])):
        raise ReleaseError("catalog count does not match services")

    objects = dist / "release" / "objects"
    objects.mkdir(parents=True)
    logo_rows = []
    for service in catalog["services"]:
        sid = service["id"]
        source_path = root / "services" / f"{sid}.yaml"
        if not source_path.is_file():
            raise ReleaseError(f"{sid}: source YAML missing")
        source = load(source_path.read_text())
        logo_rel = source.get("logo")
        if not isinstance(logo_rel, str):
            raise ReleaseError(f"{sid}: source logo missing")
        logo_file = root / logo_rel
        if not logo_file.is_file():
            raise ReleaseError(f"{sid}: logo file {logo_rel} missing")
        data = logo_file.read_bytes()
        key = published_logo_key(logo_rel, data)
        url_path = urlparse(service.get("logoUrl", "")).path.lstrip("/")
        if url_path != key:
            raise ReleaseError(f"{sid}: catalog logoUrl does not match the logo bytes")
        dest = objects / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        logo_rows.append(
            {
                "id": sid,
                "source": logo_rel,
                "objectKey": key,
                "legacyKey": logo_rel,
                "sha256": sha256_bytes(data),
                "bytes": len(data),
            }
        )

    catalog_bytes = (v1 / "catalog.json").read_bytes()
    meta_bytes = (v1 / "meta.json").read_bytes()
    freshness_bytes = (v1 / "freshness.json").read_bytes()
    prefix = f"v1/releases/{commit}"
    files = {
        "catalog": catalog_bytes,
        "meta": meta_bytes,
        "schema": schema_bytes,
        "freshness": freshness_bytes,
    }
    host = "{uri.scheme}://{uri.netloc}".format(uri=urlparse(meta["catalogUrl"]))
    manifest = {
        "schemaVersion": 1,
        "commit": commit,
        "generatedAt": catalog.get("generatedAt"),
        "count": catalog.get("count"),
        "catalogSha256": sha256_bytes(catalog_bytes),
        "metaSha256": sha256_bytes(meta_bytes),
        "schemaSha256": sha256_bytes(schema_bytes),
        "freshnessSha256": sha256_bytes(freshness_bytes),
        "files": {name: f"{prefix}/{name}.json" for name in files},
        "logos": logo_rows,
        "note": (
            "This release is immutable. Mutable /v1/catalog.json and /v1/meta.json are "
            "updated after it and can briefly disagree. If their generatedAt, count, or "
            "commit values differ, retry or fetch the URLs in this manifest. "
            "Rollback republishes an older release onto the mutable keys and does not "
            "delete retained releases or previously published logo URLs."
        ),
    }
    files["manifest"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()

    for name, body in files.items():
        rel = f"{prefix}/{name}.json"
        dest = objects / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        mutable = objects / "v1" / f"{name}.json"
        mutable.parent.mkdir(parents=True, exist_ok=True)
        mutable.write_bytes(body)

    current = {
        "schemaVersion": 1,
        "commit": commit,
        "generatedAt": catalog.get("generatedAt"),
        "manifest": f"{host}/{prefix}/manifest.json",
        "catalog": f"{host}/{prefix}/catalog.json",
        "manifestSha256": sha256_bytes(files["manifest"]),
        "note": manifest["note"],
    }
    last_known = {
        "schemaVersion": 1,
        "commit": commit,
        "manifest": current["manifest"],
        "note": (
            "Pointer to the last release whose mutable catalog keys were uploaded. "
            "It is written after those keys. Rollback leaves every v1/releases/<commit>/ tree in place."
        ),
    }
    (objects / "v1" / "current.json").write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n")
    (objects / "v1" / "last-known-good.json").write_text(
        json.dumps(last_known, indent=2, ensure_ascii=False) + "\n"
    )

    logo_keys = sorted({row["objectKey"] for row in logo_rows})
    release_keys = [f"{prefix}/{name}" for name in REQUIRED_RELEASE_FILES]
    order = plan_upload_keys(logo_keys, release_keys, list(MUTABLE_JSON))
    lines = []
    for key in order:
        cache = IMMUTABLE if key.startswith("logos/") or key.startswith(f"{prefix}/") else mutable_cache(key)
        lines.append(f"{key}\t{cache}\t{content_type(key)}")
    release_root = dist / "release"
    (release_root / "UPLOAD_ORDER").write_text("\n".join(lines) + "\n")

    legacy_lines = []
    for path in sorted((root / "logos").iterdir()):
        if not path.is_file() or path.name == "README.md" or path.name.startswith("."):
            continue
        key = f"logos/{path.name}"
        legacy_lines.append(f"{key}\t{LEGACY_CACHE}\t{content_type(path.name)}")
    (release_root / "LEGACY_IF_MISSING").write_text("\n".join(legacy_lines) + "\n")
    (release_root / "READY").write_text(commit + "\n")


def main() -> int:
    parser_args = sys.argv[1:]
    dist = Path("dist")
    commit = None
    args = list(parser_args)
    index = 0
    while index < len(args):
        if args[index] == "--dist":
            dist = Path(args[index + 1])
            index += 2
        elif args[index] == "--commit":
            commit = args[index + 1]
            index += 2
        else:
            raise SystemExit(f"unknown argument {args[index]}")
    if not commit:
        raise SystemExit("--commit is required")
    dist = dist.resolve()
    validation = subprocess.call([sys.executable, str(ROOT / "scripts" / "validate.py")])
    published = subprocess.call(
        [sys.executable, str(ROOT / "scripts" / "check-published.py"), str(dist / "v1" / "catalog.json")]
    )
    return prepare_release(
        ROOT,
        dist,
        commit,
        validation_ok=validation == 0,
        published_ok=published == 0,
    )


if __name__ == "__main__":
    sys.exit(main())
