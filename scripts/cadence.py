"""Cadence order and freshness thresholds for price verification.

Records that define ``rank`` come first, by descending rank, breaking ties by
ascending id. Records without ``rank`` follow, by ascending id. Position 1 is
the start of that order.

The first 50 positions are weekly (7 days), the next 150 are monthly (30 days),
and the remainder are quarterly (90 days). A record is fresh when its
``priceCheckedAt`` is a real date and the number of calendar days from that
date to ``asOf`` is less than or equal to the threshold. Failed verification
attempts are not an input: only ``priceCheckedAt`` moves freshness.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

WEEKLY_POSITIONS = 50
MONTHLY_POSITIONS = 150
WEEKLY_DAYS = 7
MONTHLY_DAYS = 30
QUARTERLY_DAYS = 90

CADENCES = ("weekly", "monthly", "quarterly")


def has_rank(service: dict[str, Any]) -> bool:
    return "rank" in service and service.get("rank") is not None


def cadence_for_position(position: int) -> tuple[str, int]:
    if position < 1:
        raise ValueError(f"position must be >= 1, got {position}")
    if position <= WEEKLY_POSITIONS:
        return "weekly", WEEKLY_DAYS
    if position <= WEEKLY_POSITIONS + MONTHLY_POSITIONS:
        return "monthly", MONTHLY_DAYS
    return "quarterly", QUARTERLY_DAYS


def age_days(checked: Any, as_of: str) -> int | None:
    if not isinstance(checked, str) or not isinstance(as_of, str):
        return None
    try:
        start = datetime.strptime(checked, "%Y-%m-%d").date()
        end = datetime.strptime(as_of, "%Y-%m-%d").date()
    except ValueError:
        return None
    return (end - start).days


def order_services(services: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ranked = [service for service in services if has_rank(service)]
    unranked = [service for service in services if not has_rank(service)]
    ranked.sort(key=lambda service: (-int(service["rank"]), str(service.get("id", ""))))
    unranked.sort(key=lambda service: str(service.get("id", "")))
    return ranked + unranked


def annotate(services: list[dict[str, Any]], as_of: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, service in enumerate(order_services(services), start=1):
        cadence, threshold = cadence_for_position(index)
        checked = service.get("priceCheckedAt")
        age = age_days(checked, as_of)
        rows.append(
            {
                "id": service.get("id"),
                "name": service.get("name"),
                "category": service.get("category"),
                "position": index,
                "cadence": cadence,
                "thresholdDays": threshold,
                "ageDays": age,
                "stale": age is None or age > threshold,
                "priceCheckedAt": checked if isinstance(checked, str) else None,
                "ranked": has_rank(service),
            }
        )
    return rows


def _bucket(rows: list[dict[str, Any]], cadence: str) -> dict[str, int]:
    group = [row for row in rows if row["cadence"] == cadence]
    stale = sum(1 for row in group if row["stale"])
    return {"records": len(group), "fresh": len(group) - stale, "stale": stale}


def summarize(services: list[dict[str, Any]], as_of: str) -> dict[str, Any]:
    rows = annotate(services, as_of)
    stale_rows = [row for row in rows if row["stale"]]
    summary = {
        "asOf": as_of,
        "thresholds": {
            "weeklyDays": WEEKLY_DAYS,
            "monthlyDays": MONTHLY_DAYS,
            "quarterlyDays": QUARTERLY_DAYS,
            "weeklyPositions": WEEKLY_POSITIONS,
            "monthlyPositions": MONTHLY_POSITIONS,
        },
        "total": len(rows),
        "fresh": len(rows) - len(stale_rows),
        "stale": len(stale_rows),
        "byCadence": {cadence: _bucket(rows, cadence) for cadence in CADENCES},
    }
    return {"summary": summary, "rows": rows, "stale": stale_rows}


FRESHNESS_NOTE = (
    "generatedAt is when this catalog revision was built. "
    "priceCheckedAt on each service is the last successful price verification. "
    "Failed verification attempts do not change priceCheckedAt and do not reset these counts. "
    "A missing or unknown price is omitted from the catalog; it is never stored as zero."
)


def freshness_document(
    services: list[dict[str, Any]],
    generated_at: str,
    as_of: str,
    commit: str | None = None,
) -> dict[str, Any]:
    report = summarize(services, as_of)
    stale = [
        {
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "position": row["position"],
            "cadence": row["cadence"],
            "thresholdDays": row["thresholdDays"],
            "ageDays": row["ageDays"],
            "priceCheckedAt": row["priceCheckedAt"],
        }
        for row in report["stale"]
    ]
    document: dict[str, Any] = {
        "schemaVersion": 1,
        "kind": "freshness",
        "generatedAt": generated_at,
        "asOf": as_of,
        "note": FRESHNESS_NOTE,
        "summary": report["summary"],
        "stale": stale,
    }
    if commit:
        document["commit"] = commit
    return document
