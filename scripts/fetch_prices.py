#!/usr/bin/env python3
"""Fetch official US pricing pages for due records and write observations.

This does not edit services/ and does not publish. Each response is passed to
scripts/read_price_page.py, which ignores instruction-shaped page content.
Pages that do not show one plan price become review observations with no price.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from read_price_page import read_page  # noqa: E402
from verify_prices import load_observation_file, yaml_scalar  # noqa: E402
from yaml_lite import load  # noqa: E402

USER_AGENT = "SubdropPriceCheck/1.0 (+https://github.com/JSzesze/subdrop; official-price review)"
MAX_BYTES = 1_500_000
MAX_REDIRECTS = 5


def dump_observations(rows: list[dict]) -> str:
    if not rows:
        return ""
    blocks: list[str] = []
    for row in rows:
        lines = []
        for key, value in row.items():
            if value is None:
                continue
            lines.append(f"{key}: {yaml_scalar(value)}")
        if not lines:
            continue
        blocks.append("- " + lines[0] + "\n" + "\n".join(f"  {line}" for line in lines[1:]))
    return "\n".join(blocks) + "\n"


def robots_disallows(robots_text: str, path: str, agent: str = "subdroppricecheck") -> bool:
    """Honor a simple robots.txt. Unknown or unreadable rules are not a bypass."""
    groups: list[tuple[list[str], list[str]]] = []
    agents: list[str] = []
    rules: list[str] = []

    def flush() -> None:
        nonlocal agents, rules
        if agents:
            groups.append((agents, rules))
        agents, rules = [], []

    for raw in robots_text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            if rules:
                flush()
            agents.append(value.lower())
        elif key == "disallow" and agents:
            rules.append(value)
    flush()
    agent = agent.lower()
    selected: list[str] | None = None
    for names, disallow in groups:
        if any(name == agent or (name != "*" and agent.startswith(name)) for name in names):
            selected = disallow
            break
    if selected is None:
        for names, disallow in groups:
            if "*" in names:
                selected = disallow
                break
    if not selected:
        return False
    target = path or "/"
    for rule in selected:
        if not rule:
            continue
        if target.startswith(rule):
            return True
    return False


class _HttpsRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if not str(newurl).startswith("https://"):
            raise urllib.error.HTTPError(req.full_url, 0, "non-https redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HttpsRedirect)
_OPENER.addheaders = [("User-Agent", USER_AGENT), ("Accept", "text/html,application/xhtml+xml")]


def _request(url: str, timeout: float) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, method="GET")
    try:
        with _OPENER.open(req, timeout=timeout) as res:
            return res.status, res.geturl(), res.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        body = exc.read(MAX_BYTES + 1) if exc.fp is not None else b""
        return exc.code, exc.geturl() or url, body


def fetch_https(url: str, timeout: float) -> tuple[int, str, bytes]:
    """GET an https URL. A redirect off https is treated as unreadable."""
    if not url.startswith("https://"):
        return 0, url, b""
    status, final, body = _request(url, timeout)
    if not str(final).startswith("https://"):
        return 0, str(final), b""
    return status, final, body


def observation_for_service(service: dict, checked_at: str, timeout: float) -> dict:
    source = service.get("sourceUrl")
    if not isinstance(source, str) or not source.startswith("https://"):
        return read_page(service, status=0, final_url=str(source or ""), body="", checked_at=checked_at)
    parsed = urlparse(source)
    robots_url = f"https://{parsed.netloc}/robots.txt"
    try:
        robots_status, _robots_final, robots_body = _request(robots_url, timeout)
    except (urllib.error.URLError, TimeoutError, OSError):
        robots_status, robots_body = 0, b""
    if robots_status == 200 and robots_disallows(robots_body.decode("utf-8", "replace"), parsed.path or "/"):
        observation = read_page(service, status=0, final_url=source, body="", checked_at=checked_at)
        observation["pageKind"] = "error"
        observation["priceVisible"] = False
        observation.pop("priceUsd", None)
        observation["evidence"] = "robots.txt disallows this URL. The page was not fetched and no price was read."
        return observation
    try:
        status, final, body = fetch_https(source, timeout)
    except (urllib.error.URLError, TimeoutError, OSError):
        status, final, body = 0, source, b""
    if len(body) > MAX_BYTES:
        body = body[:MAX_BYTES]
    return read_page(
        service,
        status=status,
        final_url=final,
        body=body.decode("utf-8", "replace"),
        checked_at=checked_at,
    )


def load_due_ids(path: Path) -> list[str]:
    payload = json.loads(path.read_text())
    return [row["id"] for row in payload.get("due", []) if isinstance(row, dict) and row.get("id")]


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch official pages for due price checks")
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--due", required=True, help="due.json from verify_prices.py select")
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--dry-run", action="store_true", help="List the pages that would be fetched and do not download them")
    args = parser.parse_args()
    root = Path(args.root)
    services = {}
    for path in sorted((root / "services").glob("*.yaml")):
        data = load(path.read_text())
        services[data["id"]] = data
    due_ids = load_due_ids(Path(args.due))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        targets = []
        for sid in due_ids:
            service = services.get(sid)
            if service is None:
                continue
            targets.append(
                {
                    "id": sid,
                    "sourceUrl": service.get("sourceUrl"),
                    "plan": service.get("plan"),
                    "billing": service.get("billing"),
                }
            )
        output.write_text(json.dumps({"fetched": False, "published": False, "targets": targets}, indent=2) + "\n")
        print(f"Dry-run: {len(targets)} official pages would be fetched. Nothing was downloaded or published.")
        return 0

    rows = []
    for index, sid in enumerate(due_ids):
        service = services.get(sid)
        if service is None:
            continue
        if index:
            time.sleep(max(0.0, args.delay))
        rows.append(observation_for_service(service, args.as_of, args.timeout))
    output.write_text(dump_observations(rows))
    # Round-trip through the proposal loader so a bad write fails here, not later.
    loaded = load_observation_file(output) if rows else []
    if len(loaded) != len(rows):
        raise SystemExit("observation file did not round-trip")
    print(f"Wrote {output} ({len(rows)} page observations, not published)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
