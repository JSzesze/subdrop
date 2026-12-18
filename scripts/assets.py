"""Content-addressed logo keys. Source YAML stays a relative raster path."""

from __future__ import annotations

import hashlib
from pathlib import Path

HASH_LEN = 16


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def published_logo_key(source_rel: str, data: bytes) -> str:
    """logos/netflix.png + bytes -> logos/netflix.<16 hex>.png"""
    rel = source_rel.replace("\\", "/").lstrip("/")
    if "/" in rel:
        directory, filename = rel.rsplit("/", 1)
    else:
        directory, filename = "", rel
    stem, dot, ext = filename.rpartition(".")
    if not dot or not stem:
        raise ValueError(f"logo path needs a file extension: {source_rel}")
    digest = sha256_bytes(data)[:HASH_LEN]
    hashed = f"{stem}.{digest}.{ext.lower()}"
    return f"{directory}/{hashed}" if directory else hashed


def published_logo_url(host: str, source_rel: str, data: bytes) -> str:
    return f"{host.rstrip('/')}/{published_logo_key(source_rel, data)}"


def release_upload_mode(remote: bytes | None, local: bytes) -> str:
    """upload when the key is new, skip when bytes match, refuse when they differ."""
    if remote is None:
        return "upload"
    if remote == local:
        return "skip"
    return "refuse"


def legacy_upload_mode(remote_exists: bool) -> str:
    """Never replace an existing logo key. Immutable caches would keep the old bytes."""
    return "preserve" if remote_exists else "upload"
