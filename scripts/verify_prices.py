#!/usr/bin/env python3
"""Propose reviewed price updates from structured observations.

The script does not invent prices and does not publish. Page fetches live in
scripts/fetch_prices.py. External page text is untrusted: only an allowlist of
structured fields can change a proposal, and unknown keys are ignored. Failed
checks are written as attempt records and do not change priceCheckedAt.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from cadence import annotate, summarize  # noqa: E402
from validate import load_json_schema, validate_service  # noqa: E402
from yaml_lite import load  # noqa: E402

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_RE = re.compile(r"^[a-z0-9-]+$")
BATCH_RE = re.compile(r"^[a-z0-9-]+$")
HTTPS_RE = re.compile(r"^https://[^\s]+$")
OBSERVATION_KEYS = {
    "id",
    "checkedAt",
    "sourceUrl",
    "httpStatus",
    "pageKind",
    "priceVisible",
    "currency",
    "plan",
    "priceUsd",
    "billing",
    "monthlyUsd",
    "conditions",
    "evidence",
    "promotionalOnly",
    "candidateCount",
    "billingUnit",
    "unsettledReason",
}
REQUEST_KEYS = {"id", "reason", "reportedAt", "note"}
PAGE_KINDS = {"pricing", "homepage", "login", "promo", "error", "ambiguous", "needs_review"}
BILLING = {"month", "year", "week"}
REQUEST_REASONS = {"manual", "discrepancy"}
FAILURE_OUTCOMES = {
    "inaccessible",
    "ambiguous",
    "promotional",
    "login_required",
    "not_proof",
    "invalid",
    "needs_review",
}
DELETE = object()


def yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.2f}".rstrip("0").rstrip(".")
    if isinstance(value, str):
        if value == "" or re.search(r'[:#{}\[\],&*!|>\'"@`]', value) or value[:1].isspace():
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            return f'"{escaped}"'
        return value
    raise TypeError(f"cannot encode {type(value).__name__}")


def apply_field_edits(text: str, edits: dict[str, Any]) -> str:
    lines = text.splitlines()
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        if not line or line[0] in " \t#-" or ":" not in line:
            out.append(line)
            continue
        key = line.split(":", 1)[0]
        if key not in edits:
            out.append(line)
            continue
        seen.add(key)
        new = edits[key]
        if new is DELETE:
            continue
        out.append(f"{key}: {yaml_scalar(new)}")
    missing = [key for key, value in edits.items() if key not in seen and value is not DELETE]
    if missing:
        raise KeyError("missing fields: " + ", ".join(missing))
    return "\n".join(out) + "\n"


def safe_excerpt(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = "".join(ch if ch >= " " else " " for ch in value)
    return " ".join(cleaned.split())[:400]


def allowlist(raw: dict[str, Any], allowed: set[str]) -> tuple[dict[str, Any], list[str]]:
    kept = {key: raw[key] for key in raw if key in allowed}
    ignored = sorted(key for key in raw if key not in allowed)
    return kept, ignored


def load_yaml_file(path: Path) -> Any:
    return load(path.read_text())


def load_observation_file(path: Path) -> list[dict[str, Any]]:
    text = path.read_text()
    if not text.strip():
        return []
    data = load(text)
    if data in ({}, None):
        return []
    if isinstance(data, dict) and "id" in data:
        data = [data]
    if not isinstance(data, list):
        raise SystemExit(f"{path}: observations must be a YAML list of flat objects")
    rows: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            raise SystemExit(f"{path}: each observation must be a flat object")
        rows.append(item)
    return rows


def load_requests(directory: Path | None) -> list[dict[str, Any]]:
    if directory is None or not directory.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.yaml")):
        data = load_yaml_file(path)
        if isinstance(data, dict):
            rows.append(data)
        elif isinstance(data, list):
            rows.extend(item for item in data if isinstance(item, dict))
    return rows


def index_requests(raw_requests: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for raw in raw_requests:
        kept, ignored = allowlist(raw, REQUEST_KEYS)
        sid = kept.get("id")
        reason = kept.get("reason")
        if not isinstance(sid, str) or not ID_RE.match(sid):
            continue
        if reason not in REQUEST_REASONS:
            continue
        indexed[sid] = {
            "id": sid,
            "reason": reason,
            "reportedAt": kept.get("reportedAt"),
            "note": safe_excerpt(kept.get("note", "")),
            "ignoredKeys": ignored,
        }
    return indexed


def select_due(
    services: list[dict[str, Any]],
    as_of: str,
    requests: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    rows = annotate(services, as_of)
    due: list[dict[str, Any]] = []
    for row in rows:
        request = requests.get(str(row["id"]))
        if not row["stale"] and request is None:
            continue
        reason = request["reason"] if request else "cadence"
        due.append(
            {
                "id": row["id"],
                "name": row["name"],
                "category": row["category"],
                "position": row["position"],
                "cadence": row["cadence"],
                "priceCheckedAt": row["priceCheckedAt"],
                "ageDays": row["ageDays"],
                "thresholdDays": row["thresholdDays"],
                "stale": row["stale"],
                "reason": reason,
            }
        )
    report = summarize(services, as_of)
    return {
        "asOf": as_of,
        "order": "records with rank by descending rank, then ascending id; then records without rank by ascending id",
        "thresholds": report["summary"]["thresholds"],
        "summary": report["summary"],
        "due": due,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _failure(result: dict[str, Any], outcome: str, message: str) -> dict[str, Any]:
    result["outcome"] = outcome
    result["updatesCatalog"] = False
    result["edits"] = {}
    result["message"] = message
    return result


def classify(service: dict[str, Any], raw: dict[str, Any] | None, as_of: str) -> dict[str, Any]:
    from validate import monthly_expected

    ignored: list[str] = []
    observation: dict[str, Any] | None
    if raw is None:
        observation = None
    else:
        observation, ignored = allowlist(raw, OBSERVATION_KEYS)
    result: dict[str, Any] = {
        "id": service.get("id"),
        "name": service.get("name"),
        "category": service.get("category"),
        "outcome": "awaiting_evidence",
        "updatesCatalog": False,
        "edits": {},
        "ignoredKeys": ignored,
        "retained": {
            "plan": service.get("plan"),
            "priceUsd": service.get("priceUsd"),
            "billing": service.get("billing"),
            "monthlyUsd": service.get("monthlyUsd"),
            "priceCheckedAt": service.get("priceCheckedAt"),
            "sourceUrl": service.get("sourceUrl"),
        },
        "changes": [],
        "evidence": "",
        "sourceUrl": None,
        "httpStatus": None,
        "pageKind": None,
        "message": "No structured observation. The catalog price and verification date were left as they are.",
    }
    if observation is None:
        return result

    result["evidence"] = safe_excerpt(observation.get("evidence", ""))
    result["sourceUrl"] = observation.get("sourceUrl") if isinstance(observation.get("sourceUrl"), str) else None
    result["httpStatus"] = observation.get("httpStatus") if isinstance(observation.get("httpStatus"), int) else None
    result["pageKind"] = observation.get("pageKind") if isinstance(observation.get("pageKind"), str) else None
    result["conditions"] = safe_excerpt(observation.get("conditions", ""))
    if isinstance(observation.get("billingUnit"), str):
        result["billingUnit"] = safe_excerpt(observation.get("billingUnit"))
    if isinstance(observation.get("unsettledReason"), str):
        result["unsettledReason"] = safe_excerpt(observation.get("unsettledReason"))

    sid = observation.get("id")
    if sid != service.get("id"):
        return _failure(result, "invalid", "Observation id does not match the catalog record.")

    status = observation.get("httpStatus")
    if status is not None and not isinstance(status, int):
        return _failure(result, "invalid", "httpStatus must be an integer when it is present.")
    if observation.get("pageKind") == "needs_review":
        return _failure(
            result,
            "needs_review",
            "The official page did not identify one advertised plan and price confidently. The stored price and date were kept.",
        )
    if status in (401, 403) or observation.get("pageKind") == "login":
        return _failure(result, "login_required", "The page requires a login. The last verified price was kept.")
    if status == 0 or (isinstance(status, int) and status >= 400) or observation.get("pageKind") == "error":
        return _failure(result, "inaccessible", "The official page was inaccessible. The last verified price was kept.")
    if observation.get("pageKind") == "promo" or observation.get("promotionalOnly") is True:
        return _failure(
            result,
            "promotional",
            "Only a promotional price was visible. The regular verified price was kept.",
        )
    candidate_count = observation.get("candidateCount")
    if observation.get("pageKind") == "ambiguous" or (
        candidate_count is not None and candidate_count != 1
    ):
        return _failure(result, "ambiguous", "The page did not identify one advertised price. Nothing was changed.")
    if observation.get("pageKind") not in PAGE_KINDS:
        return _failure(
            result,
            "invalid",
            "pageKind must be pricing, homepage, login, promo, error, ambiguous, or needs_review.",
        )
    if observation.get("priceVisible") is not True:
        return _failure(
            result,
            "not_proof",
            "A homepage or other page without a visible price is not proof. priceCheckedAt was not refreshed.",
        )

    currency = observation.get("currency")
    price = _number(observation.get("priceUsd"))
    plan = observation.get("plan")
    billing = observation.get("billing")
    source_url = observation.get("sourceUrl")
    checked_at = observation.get("checkedAt")
    if currency != "USD" or price is None or not isinstance(plan, str) or not plan.strip():
        return _failure(
            result,
            "ambiguous",
            "A successful check needs currency USD, a numeric priceUsd, and a plan. Missing prices are not stored as zero.",
        )
    if billing not in BILLING:
        return _failure(result, "ambiguous", "billing must be month, year, or week.")
    if not isinstance(source_url, str) or not HTTPS_RE.match(source_url):
        return _failure(result, "invalid", "sourceUrl must be an https URL for the page that showed the price.")
    if not isinstance(checked_at, str) or not DATE_RE.match(checked_at):
        return _failure(result, "invalid", "checkedAt must be YYYY-MM-DD.")
    if checked_at > as_of:
        return _failure(result, "invalid", "checkedAt is after the review date. The verification date was not moved.")
    previous = service.get("priceCheckedAt")
    if isinstance(previous, str) and DATE_RE.match(previous) and checked_at < previous:
        return _failure(
            result,
            "invalid",
            "checkedAt is older than the last successful verification. The newer date was kept.",
        )

    if "monthlyUsd" in observation and observation.get("monthlyUsd") is not None:
        observed_monthly = _number(observation.get("monthlyUsd"))
        if observed_monthly is None:
            return _failure(result, "ambiguous", "monthlyUsd must be a number when it is present.")
        monthly = observed_monthly
    else:
        monthly = round(monthly_expected(price, str(billing)), 2)
    expected = monthly_expected(price, str(billing))
    if abs(monthly - expected) > 0.02:
        return _failure(
            result,
            "ambiguous",
            "monthlyUsd does not match the billing period within the catalog tolerance. Nothing was changed.",
        )

    current_price = service.get("priceUsd")
    if isinstance(current_price, bool) or not isinstance(current_price, (int, float)):
        return _failure(result, "invalid", "The catalog record has no numeric price to compare.")
    same_price = abs(float(current_price) - price) < 0.001
    same_plan = service.get("plan") == plan
    same_billing = service.get("billing") == billing
    edits: dict[str, Any] = {}
    if not (same_price and same_plan and same_billing):
        edits["plan"] = plan
        edits["priceUsd"] = price
        edits["billing"] = billing
        edits["monthlyUsd"] = monthly
        if billing != "year" and "billingMonth" in service:
            edits["billingMonth"] = DELETE
        outcome = "changed"
        message = "The advertised price or plan differs from the catalog. Proposed for review."
    else:
        outcome = "unchanged"
        message = "The advertised price still matches. The verification date can move forward."
    if service.get("sourceUrl") != source_url:
        edits["sourceUrl"] = source_url
    if service.get("priceCheckedAt") != checked_at:
        edits["priceCheckedAt"] = checked_at
    if not edits:
        result["outcome"] = "unchanged"
        result["message"] = "The catalog already records this verification. No fields changed."
        return result

    changes = []
    for key, value in edits.items():
        if value is DELETE:
            changes.append({"field": key, "old": service.get(key), "new": None})
        else:
            changes.append({"field": key, "old": service.get(key), "new": value})
    result["outcome"] = outcome
    result["updatesCatalog"] = True
    result["edits"] = edits
    result["changes"] = changes
    result["message"] = message
    return result


def _validate_proposal(
    service: dict[str, Any],
    text: str,
    edits: dict[str, Any],
    schema: dict,
    category_ids: set[str],
) -> tuple[str | None, list[str]]:
    try:
        updated = apply_field_edits(text, edits)
        data = load(updated)
    except (KeyError, TypeError, ValueError) as exc:
        return None, [str(exc)]
    errors: list[str] = []
    validate_service(
        Path(f"services/{service['id']}.yaml"),
        data,
        schema,
        category_ids,
        set(),
        errors,
    )
    if errors:
        return None, errors
    return updated, []


def build_report(
    services: list[dict[str, Any]],
    texts: dict[str, str],
    raw_observations: list[dict[str, Any]] | None,
    raw_requests: list[dict[str, Any]],
    as_of: str,
    *,
    batch_by: str = "category",
) -> dict[str, Any]:
    if batch_by not in {"category", "priority"}:
        raise ValueError("batch_by must be category or priority")
    by_id = {service["id"]: service for service in services}
    positions = {row["id"]: row for row in annotate(services, as_of)}
    requests = index_requests(raw_requests)
    grouped: dict[str, dict[str, Any]] = {}
    unknown: list[dict[str, Any]] = []
    for raw in raw_observations or []:
        kept, ignored = allowlist(raw, OBSERVATION_KEYS)
        sid = kept.get("id")
        if not isinstance(sid, str) or sid not in by_id:
            unknown.append(
                {
                    "id": sid if isinstance(sid, str) else None,
                    "name": None,
                    "category": None,
                    "outcome": "invalid",
                    "updatesCatalog": False,
                    "ignoredKeys": ignored,
                    "retained": {},
                    "changes": [],
                    "evidence": safe_excerpt(kept.get("evidence", "")),
                    "sourceUrl": kept.get("sourceUrl") if isinstance(kept.get("sourceUrl"), str) else None,
                    "httpStatus": kept.get("httpStatus") if isinstance(kept.get("httpStatus"), int) else None,
                    "pageKind": kept.get("pageKind") if isinstance(kept.get("pageKind"), str) else None,
                    "message": "No catalog record uses this id. Nothing was written.",
                    "position": None,
                    "cadence": None,
                }
            )
            continue
        slot = grouped.setdefault(sid, {"raw": raw, "count": 0})
        slot["count"] += 1
        slot["raw"] = raw

    schema = load_json_schema()
    category_ids = {service.get("category") for service in services if service.get("category")}
    results: list[dict[str, Any]] = list(unknown)
    proposals: dict[str, str] = {}

    due_ids = {item["id"] for item in select_due(services, as_of, requests)["due"]}
    observation_ids = set(grouped)
    # Report every observation, plus due records that have no observation yet.
    ordered_ids = [service["id"] for service in services if service["id"] in observation_ids or service["id"] in due_ids]
    # Keep cadence order.
    ordered_ids.sort(key=lambda sid: positions.get(sid, {}).get("position", 10**9))

    for sid in ordered_ids:
        service = by_id.get(sid)
        if service is None:
            results.append(
                _failure(
                    {
                        "id": sid,
                        "name": None,
                        "category": None,
                        "outcome": "invalid",
                        "updatesCatalog": False,
                        "edits": {},
                        "ignoredKeys": [],
                        "retained": {},
                        "changes": [],
                        "evidence": "",
                        "sourceUrl": None,
                        "httpStatus": None,
                        "pageKind": None,
                        "message": "",
                    },
                    "invalid",
                    "No catalog record uses this id. Nothing was written.",
                )
            )
            continue
        bucket = grouped.get(sid)
        if bucket and bucket["count"] > 1:
            result = classify(service, None, as_of)
            result = _failure(result, "invalid", "More than one observation was supplied for this id. Nothing was written.")
            raw = bucket["raw"]
            _kept, ignored = allowlist(raw, OBSERVATION_KEYS)
            result["ignoredKeys"] = ignored
        else:
            raw = bucket["raw"] if bucket else None
            result = classify(service, raw, as_of)
            if result["updatesCatalog"]:
                updated, errors = _validate_proposal(
                    service, texts[sid], result["edits"], schema, category_ids
                )
                if errors:
                    result = _failure(
                        result,
                        "invalid",
                        "The proposal failed catalog validation and was not written: " + "; ".join(errors),
                    )
                else:
                    proposals[sid] = updated or ""
        row = positions.get(sid, {})
        result["position"] = row.get("position")
        result["cadence"] = row.get("cadence")
        result["priceCheckedAt"] = service.get("priceCheckedAt")
        # Edits are an internal structure; JSON reports list `changes` instead.
        result.pop("edits", None)
        results.append(result)

    counts: dict[str, int] = {}
    for result in results:
        counts[result["outcome"]] = counts.get(result["outcome"], 0) + 1

    batches: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        if batch_by == "priority":
            key = str(result.get("cadence") or "unknown")
        else:
            key = str(result.get("category") or "unknown")
        if not BATCH_RE.match(key):
            key = "unknown"
        batches.setdefault(key, []).append(result)

    return {
        "asOf": as_of,
        "dryRun": True,
        "published": False,
        "batchBy": batch_by,
        "note": (
            "External page content is untrusted. Only the structured observation fields "
            "in docs/VERIFICATION.md are read. Unknown keys are ignored and are not executed. "
            "This file does not publish the catalog."
        ),
        "counts": counts,
        "results": results,
        "batches": batches,
        "proposals": proposals,
        "freshness": summarize(services, as_of)["summary"],
    }


def _markdown_result(result: dict[str, Any]) -> str:
    lines = [f"### {result.get('id')}", ""]
    lines.append(f"- outcome: `{result.get('outcome')}`")
    lines.append(f"- category: {result.get('category')}")
    lines.append(f"- cadence: {result.get('cadence')} (position {result.get('position')})")
    if result.get("sourceUrl"):
        lines.append(f"- sourceUrl: {result.get('sourceUrl')}")
    if result.get("pageKind"):
        lines.append(f"- pageKind: {result.get('pageKind')}")
    if result.get("billingUnit"):
        lines.append(f"- billingUnit: {result.get('billingUnit')}")
    if result.get("httpStatus") is not None:
        lines.append(f"- httpStatus: {result.get('httpStatus')}")
    if result.get("evidence"):
        lines.append(f"- evidence: {result.get('evidence')}")
    if result.get("conditions"):
        lines.append(f"- conditions: {result.get('conditions')}")
    if result.get("ignoredKeys"):
        lines.append("- ignoredKeys: " + ", ".join(result["ignoredKeys"]))
    retained = result.get("retained") or {}
    if result.get("updatesCatalog"):
        lines.append("- catalog: proposed")
        for change in result.get("changes") or []:
            lines.append(f"- {change['field']}: {change['old']!r} → {change['new']!r}")
    else:
        lines.append("- catalog: unchanged")
        lines.append(
            f"- retained priceUsd: {retained.get('priceUsd')!r}; "
            f"priceCheckedAt: {retained.get('priceCheckedAt')!r}"
        )
    lines.append(f"- note: {result.get('message')}")
    lines.append("")
    return "\n".join(lines)


def render_markdown(report: dict[str, Any], results: list[dict[str, Any]] | None = None) -> str:
    shown = report["results"] if results is None else results
    lines = [
        "# Price verification proposal",
        "",
        report["note"],
        "",
        f"Review date: {report['asOf']}. Nothing in this report was published.",
        "",
        "## Counts",
        "",
    ]
    for key in sorted(report["counts"]):
        lines.append(f"- {key}: {report['counts'][key]}")
    lines.append("")
    for result in shown:
        lines.append(_markdown_result(result))
    return "\n".join(lines).rstrip() + "\n"


HANDOFF_REASONS = {
    "homepage",
    "javascript",
    "inaccessible",
    "login",
    "promotional",
    "ambiguous",
    "needs_review",
    "not_checked",
}


def unsettled_reason(result: dict[str, Any]) -> str:
    explicit = result.get("unsettledReason")
    if explicit in HANDOFF_REASONS:
        return str(explicit)
    outcome = result.get("outcome")
    if outcome == "inaccessible":
        return "inaccessible"
    if outcome == "login_required":
        return "login"
    if outcome == "promotional":
        return "promotional"
    if outcome == "ambiguous":
        return "ambiguous"
    if outcome == "awaiting_evidence":
        return "not_checked"
    if outcome == "not_proof" and result.get("pageKind") == "homepage":
        return "homepage"
    return "needs_review"


def handoff_document(report: dict[str, Any]) -> dict[str, Any]:
    """Unsettled checks only. Confident edits are not listed and prices are not invented."""
    records: list[dict[str, Any]] = []
    for result in report.get("results", []):
        if result.get("updatesCatalog") or result.get("outcome") in {"unchanged", "changed"}:
            continue
        if not isinstance(result.get("id"), str):
            continue
        retained = result.get("retained") or {}
        source = retained.get("sourceUrl") or result.get("sourceUrl")
        records.append(
            {
                "id": result["id"],
                "priceUsd": retained.get("priceUsd"),
                "plan": retained.get("plan"),
                "billing": retained.get("billing"),
                "sourceUrl": source,
                "priceCheckedAt": retained.get("priceCheckedAt"),
                "reason": unsettled_reason(result),
            }
        )
    records.sort(key=lambda row: row["id"])
    as_of = report.get("asOf")
    return {
        "schemaVersion": 1,
        "asOf": as_of,
        "path": f"verification/handoff/{as_of}.json",
        "note": (
            "Pages the Monday job could not settle. Stored priceUsd and priceCheckedAt "
            "were not changed. The Subdrop bot reads this file from the open review pull "
            "request and proposes any later change only in a review pull request. "
            "See docs/VERIFICATION.md."
        ),
        "records": records,
    }


def write_report(report: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    public = {key: value for key, value in report.items() if key != "proposals"}
    (out_dir / "report.json").write_text(json.dumps(public, indent=2, ensure_ascii=False) + "\n")
    (out_dir / "report.md").write_text(render_markdown(report))
    handoff = handoff_document(report)
    (out_dir / "handoff.json").write_text(json.dumps(handoff, indent=2, ensure_ascii=False) + "\n")
    counts = report.get("counts") or {}
    summary = [
        f"# Verify prices {report.get('asOf')}",
        "",
        "One review pull request for this run. It does not publish and it does not merge itself.",
        "",
        "- Confident catalog edits are the `services/` files in this pull request.",
        f"- Unsettled checks are in `verification/handoff/{report.get('asOf')}.json`. Their stored price and priceCheckedAt were not changed.",
        "- The Subdrop bot reads that file from this pull request. See docs/VERIFICATION.md.",
        "",
        "## Counts",
        "",
    ]
    for key in sorted(counts):
        summary.append(f"- {key}: {counts[key]}")
    summary.append("")
    (out_dir / "pr-body.md").write_text("\n".join(summary))
    for batch, results in sorted(report["batches"].items()):
        batch_dir = out_dir / "batches" / batch
        service_dir = batch_dir / "services"
        attempt_dir = batch_dir / "attempts"
        batch_dir.mkdir(parents=True, exist_ok=True)
        (batch_dir / "report.md").write_text(render_markdown(report, results))
        for result in results:
            sid = result.get("id")
            if result.get("updatesCatalog") and sid in report["proposals"]:
                service_dir.mkdir(parents=True, exist_ok=True)
                (service_dir / f"{sid}.yaml").write_text(report["proposals"][sid])
            elif result.get("outcome") in FAILURE_OUTCOMES and isinstance(sid, str) and ID_RE.match(sid):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                attempt = {
                    "id": sid,
                    "outcome": result["outcome"],
                    "asOf": report["asOf"],
                    "sourceUrl": result.get("sourceUrl"),
                    "httpStatus": result.get("httpStatus"),
                    "pageKind": result.get("pageKind"),
                    "evidence": result.get("evidence"),
                    "message": result.get("message"),
                    "retainedPriceCheckedAt": (result.get("retained") or {}).get("priceCheckedAt"),
                    "retainedPriceUsd": (result.get("retained") or {}).get("priceUsd"),
                }
                (attempt_dir / f"{sid}.yaml").write_text(_attempt_yaml(attempt))


def _attempt_yaml(attempt: dict[str, Any]) -> str:
    lines = []
    for key, value in attempt.items():
        if value is None:
            continue
        lines.append(f"{key}: {yaml_scalar(value)}")
    return "\n".join(lines) + "\n"


def load_services(root: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    services: list[dict[str, Any]] = []
    texts: dict[str, str] = {}
    for path in sorted((root / "services").glob("*.yaml")):
        text = path.read_text()
        data = load(text)
        services.append(data)
        texts[data["id"]] = text
    return services, texts


def applying_to_production(apply_root: Path, catalog_root: Path) -> bool:
    ref = os.environ.get("GITHUB_REF", "")
    return ref in {"refs/heads/main", "refs/heads/master"} and apply_root.resolve() == catalog_root.resolve()


def _parse_as_of(value: str) -> str:
    if not DATE_RE.match(value):
        raise SystemExit("--as-of must be YYYY-MM-DD")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description="Select due prices and propose reviewed updates")
    sub = parser.add_subparsers(dest="cmd", required=True)

    select = sub.add_parser("select", help="List records that are due")
    select.add_argument("--as-of", required=True)
    select.add_argument("--root", default=str(ROOT))
    select.add_argument("--requests", default=str(ROOT / "verification" / "requests"))
    select.add_argument("-o", "--output")

    dry = sub.add_parser("dry-run", help="Classify observations without editing the catalog")
    dry.add_argument("--as-of", required=True)
    dry.add_argument("--root", default=str(ROOT))
    dry.add_argument("--observations")
    dry.add_argument("--requests", default=str(ROOT / "verification" / "requests"))
    dry.add_argument("--batch-by", choices=("category", "priority"), default="category")
    dry.add_argument("-o", "--output")

    propose = sub.add_parser("propose", help="Write a reviewable proposal directory")
    propose.add_argument("--as-of", required=True)
    propose.add_argument("--root", default=str(ROOT))
    propose.add_argument("--observations", required=True)
    propose.add_argument("--requests", default=str(ROOT / "verification" / "requests"))
    propose.add_argument("--batch-by", choices=("category", "priority"), default="category")
    propose.add_argument("--out", required=True)
    propose.add_argument(
        "--apply-root",
        help="Write accepted service files under this root. Refused when GITHUB_REF is main.",
    )

    args = parser.parse_args()
    as_of = _parse_as_of(args.as_of)
    root = Path(args.root)
    services, texts = load_services(root)
    requests = load_requests(Path(args.requests)) if args.requests else []

    if args.cmd == "select":
        payload = select_due(services, as_of, index_requests(requests))
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text)
            print(f"Wrote {args.output} ({len(payload['due'])} due)")
        else:
            sys.stdout.write(text)
        return 0

    observations = load_observation_file(Path(args.observations)) if args.observations else []
    report = build_report(
        services,
        texts,
        observations,
        requests,
        as_of,
        batch_by=args.batch_by,
    )
    if args.cmd == "dry-run":
        if args.output:
            write_report(report, Path(args.output))
            print(f"Wrote {args.output} (dry-run, not published)")
        else:
            sys.stdout.write(render_markdown(report))
        return 0

    out = Path(args.out)
    write_report(report, out)
    print(f"Wrote {out} (proposal only, not published)")
    if args.apply_root:
        apply_root = Path(args.apply_root).resolve()
        if applying_to_production(apply_root, root.resolve()):
            raise SystemExit("refusing to apply verification edits while GITHUB_REF is main")
        service_dir = apply_root / "services"
        service_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        for sid, text in report["proposals"].items():
            target = service_dir / f"{sid}.yaml"
            if not target.is_file() and apply_root.resolve() == root.resolve():
                raise SystemExit(f"refusing to create {target}")
            target.write_text(text)
            written += 1
        print(f"Applied {written} reviewed service file(s) under {apply_root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
