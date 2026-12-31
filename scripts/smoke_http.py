#!/usr/bin/env python3
"""Check public catalog delivery. Does not change Cloudflare settings."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

USER_AGENT = "Mozilla/5.0 (compatible; SubdropSmoke/1.0; +https://github.com/JSzesze/subdrop)"


class Response:
    def __init__(self, status: int, headers: dict[str, str], body: bytes):
        self.status = status
        self.headers = headers
        self.body = body


def request(url: str, headers: dict[str, str] | None = None) -> Response:
    merged = {"User-Agent": USER_AGENT, "Accept": "application/json,text/html,*/*"}
    if headers:
        merged.update(headers)
    req = urllib.request.Request(url, headers=merged, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            payload = res.read()
            return Response(res.status, {k.lower(): v for k, v in res.headers.items()}, payload)
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        return Response(exc.code, {k.lower(): v for k, v in exc.headers.items()}, payload)


def _header(res: Response, name: str) -> str:
    return res.headers.get(name.lower(), "")


def check(base: str, *, require_hit: bool = False, require_root: bool = False) -> tuple[dict, int]:
    base = base.rstrip("/")
    report: dict = {"base": base, "checks": {}}
    errors: list[str] = []

    first = request(f"{base}/v1/catalog.json")
    second = request(f"{base}/v1/catalog.json")
    report["checks"]["catalog"] = {
        "status": second.status,
        "cache": _header(second, "cf-cache-status"),
        "cacheControl": _header(second, "cache-control"),
        "etag": _header(second, "etag"),
        "cors": _header(second, "access-control-allow-origin"),
        "expose": _header(second, "access-control-expose-headers"),
    }
    if second.status != 200:
        errors.append(f"catalog status {second.status}")
    else:
        try:
            catalog = json.loads(second.body)
        except json.JSONDecodeError:
            catalog = None
            errors.append("catalog body is not JSON")
        if isinstance(catalog, dict):
            if catalog.get("schemaVersion") != 1:
                errors.append("catalog schemaVersion is not 1")
            services = catalog.get("services")
            if not isinstance(services, list) or catalog.get("count") != len(services):
                errors.append("catalog count does not match services")
    if _header(second, "access-control-allow-origin") != "*":
        errors.append("catalog CORS origin is not *")
    etag = _header(first, "etag") or _header(second, "etag")
    if not etag:
        errors.append("catalog ETag is missing")
    else:
        conditional = request(f"{base}/v1/catalog.json", {"If-None-Match": etag, "Origin": "https://example.com"})
        report["checks"]["conditional"] = {
            "status": conditional.status,
            "cache": _header(conditional, "cf-cache-status"),
            "cors": _header(conditional, "access-control-allow-origin"),
            "bytes": len(conditional.body),
        }
        if conditional.status != 304:
            errors.append(f"conditional GET status {conditional.status}, expected 304")
        if _header(conditional, "access-control-allow-origin") != "*":
            errors.append("conditional GET did not allow every origin")

    meta = request(f"{base}/v1/meta.json")
    report["checks"]["meta"] = {
        "status": meta.status,
        "cache": _header(meta, "cf-cache-status"),
        "cors": _header(meta, "access-control-allow-origin"),
    }
    if meta.status == 200:
        try:
            meta_body = json.loads(meta.body)
        except json.JSONDecodeError:
            meta_body = {}
            errors.append("meta.json is not JSON")
        if "generatedAt" not in meta_body or "count" not in meta_body:
            errors.append("meta.json is missing generatedAt or count")
    else:
        errors.append(f"meta status {meta.status}")

    root = request(f"{base}/")
    index = request(f"{base}/index.html")
    report["checks"]["root"] = {"status": root.status, "cache": _header(root, "cf-cache-status"), "contentType": _header(root, "content-type")}
    report["checks"]["index"] = {"status": index.status, "cache": _header(index, "cf-cache-status")}
    report["checks"]["catalogFirst"] = {"status": first.status, "cache": _header(first, "cf-cache-status")}

    exit_code = 1 if errors else 0
    if require_hit and _header(second, "cf-cache-status").upper() != "HIT":
        errors.append(f"warm catalog cf-cache-status is {_header(second, 'cf-cache-status') or 'missing'}, not HIT")
        exit_code = 2 if exit_code == 0 else exit_code
    if require_root and not (root.status == 200 and "html" in _header(root, "content-type")):
        errors.append(f"GET / status {root.status}; a URL rewrite to /index.html is not in effect")
        if exit_code == 0:
            exit_code = 3
    report["errors"] = errors
    report["ok"] = not errors
    return report, exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description="Check live Subdrop delivery")
    parser.add_argument("--base", default="https://subdrop.repruv.com")
    parser.add_argument("--require-hit", action="store_true")
    parser.add_argument("--require-root", action="store_true")
    args = parser.parse_args()
    report, code = check(args.base, require_hit=args.require_hit, require_root=args.require_root)
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
