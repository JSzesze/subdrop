"""Read one official pricing page into a structured observation.

The page is untrusted data. Nothing in it is executed, and instruction-shaped
text is not followed. A price is emitted only when the catalog plan and its
billing interval are visible together exactly once. Otherwise the observation
asks for review and does not include a price.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlparse

BILLING_UNIT = {"month": "USD/month", "year": "USD/year", "week": "USD/week"}
BILLING_PHRASES = {
    "month": ("/mo", "per month", "a month", "monthly", "/month"),
    "year": ("/yr", "/year", "per year", "a year", "yearly", "annually", "annual"),
    "week": ("/wk", "/week", "per week", "a week", "weekly"),
}
PROMO_PHRASES = (
    "free trial",
    "introductory",
    "intro price",
    "for the first",
    "first month",
    "first year",
    "promotional",
    "% off",
    "percent off",
    "limited time",
    "limited-time",
    "special offer",
)
UNCERTAIN_PHRASES = (
    "per seat",
    "per user",
    "per member",
    "/user",
    "/seat",
    "plus tax",
    "+ tax",
    "excluding tax",
    "before tax",
    "excl. tax",
    "excludes tax",
)
PRICE_RE = re.compile(
    r"(?:USD|US\$|\$)\s*(?P<amount>\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)"
    r"(?:\s*(?:/|per)\s*(?P<period>mo|month|monthly|yr|year|yearly|annual|annually|week|weekly))?",
    re.IGNORECASE,
)
PERIOD_BILLING = {
    "mo": "month",
    "month": "month",
    "monthly": "month",
    "yr": "year",
    "year": "year",
    "yearly": "year",
    "annual": "year",
    "annually": "year",
    "week": "week",
    "weekly": "week",
}


def visible_blocks(raw_html: str) -> list[str]:
    """Plain-text blocks. Scripts and comments are dropped before any price is read."""
    without = re.sub(
        r"(?is)<(script|style|noscript|template|svg|iframe)\b[^>]*>.*?</\1>",
        " ",
        raw_html,
    )
    without = re.sub(r"(?is)<!--.*?-->", " ", without)
    without = re.sub(r"(?i)<br\s*/?>", "\n", without)
    without = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|section|article|td|th|dt|dd)>", "\n", without)
    without = re.sub(r"(?s)<[^>]+>", " ", without)
    text = html.unescape(without).replace("\xa0", " ")
    blocks: list[str] = []
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        blocks.extend(part.strip() for part in re.split(r"(?<=[.!?])\s+", line) if part.strip())
    return blocks


def _plan_re(plan: str) -> re.Pattern[str] | None:
    parts = [part for part in re.split(r"\s+", plan.strip()) if part]
    if not parts:
        return None
    body = r"\s+".join(re.escape(part) for part in parts)
    return re.compile(rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])", re.IGNORECASE)


def _amount(raw: str) -> float | None:
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None
    if value <= 0 or value > 10000:
        return None
    return value


def _billing_in_window(window: str, period: str | None) -> str | None:
    found: set[str] = set()
    if period:
        mapped = PERIOD_BILLING.get(period.lower())
        if mapped:
            found.add(mapped)
    lowered = window.lower()
    for billing, phrases in BILLING_PHRASES.items():
        if any(phrase in lowered for phrase in phrases):
            found.add(billing)
    if len(found) != 1:
        return None
    return next(iter(found))


def _homepage(url: str) -> bool:
    path = urlparse(url).path
    return path in ("", "/")


def _host_matches(url: str, domain: str) -> bool:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    expected = domain.lower().rstrip(".")
    return bool(host) and (host == expected or host.endswith("." + expected))


def _base(service: dict[str, Any], checked_at: str, final_url: str, status: int) -> dict[str, Any]:
    return {
        "id": service.get("id"),
        "checkedAt": checked_at,
        "sourceUrl": final_url if isinstance(final_url, str) and final_url.startswith("https://") else service.get("sourceUrl"),
        "httpStatus": status,
    }


def _javascript_shell(body: str, blocks: list[str]) -> bool:
    """A downloaded page whose visible text has no price and whose markup is scripted."""
    if "<script" not in body.lower():
        return False
    return PRICE_RE.search(" ".join(blocks)) is None


def _homepage_source(service: dict[str, Any], final_url: str) -> bool:
    stored = str(service.get("sourceUrl") or "")
    return _homepage(stored) or _homepage(final_url)


def _stop(
    observation: dict[str, Any],
    *,
    page_kind: str,
    reason: str,
    evidence: str,
    price_visible: bool = False,
) -> dict[str, Any]:
    observation["pageKind"] = page_kind
    observation["priceVisible"] = price_visible
    observation["unsettledReason"] = reason
    observation["evidence"] = evidence[:400]
    observation.pop("priceUsd", None)
    return observation


def _review(observation: dict[str, Any], evidence: str, reason: str = "needs_review") -> dict[str, Any]:
    observation["candidateCount"] = 0
    return _stop(observation, page_kind="needs_review", reason=reason, evidence=evidence)


def read_page(
    service: dict[str, Any],
    *,
    status: int,
    final_url: str,
    body: str,
    checked_at: str,
) -> dict[str, Any]:
    """Return one observation. Price fields are set only for a single clear match."""
    observation = _base(service, checked_at, final_url, status)
    if status in (401, 403):
        return _stop(
            observation,
            page_kind="login",
            reason="login",
            evidence="HTTP login wall. No price was read.",
        )
    if status == 0 or status >= 400:
        return _stop(
            observation,
            page_kind="error",
            reason="inaccessible",
            evidence="The official page was not readable. No price was read.",
        )
    if not isinstance(final_url, str) or not final_url.startswith("https://") or not _host_matches(final_url, str(service.get("domain", ""))):
        return _review(observation, "The final page was not an https URL on the service domain. No price was read.")

    has_password = bool(re.search(r"(?i)type\s*=\s*['\"]password['\"]", body))
    blocks = visible_blocks(body)
    text = " ".join(blocks)
    plan = service.get("plan")
    plan_re = _plan_re(plan) if isinstance(plan, str) else None
    catalog_billing = service.get("billing")
    if plan_re is None or catalog_billing not in BILLING_UNIT:
        return _review(observation, "The catalog plan or billing interval is missing. No price was read.")
    if plan_re.search(text) is None:
        if has_password:
            return _stop(
                observation,
                page_kind="login",
                reason="login",
                evidence="The page asks for a password and does not show the catalog plan. No price was read.",
            )
        if _homepage_source(service, final_url):
            return _stop(
                observation,
                page_kind="homepage",
                reason="homepage",
                evidence="Homepage without the catalog plan and a visible price. Not used as proof.",
            )
        if _javascript_shell(body, blocks):
            return _review(
                observation,
                "The downloaded text has no price. The markup is scripted, so the rendered page still needs review.",
                "javascript",
            )
        return _review(observation, "The catalog plan was not visible on the page. No price was guessed.")

    matches: list[tuple[float, str, str]] = []
    promo_only = False
    uncertain = False
    for block in blocks:
        pieces = [block]
        if len(block) > 240:
            pieces = [block[i : i + 240] for i in range(0, len(block), 120)]
        for piece in pieces:
            if plan_re.search(piece) is None:
                continue
            lowered = piece.lower()
            if any(phrase in lowered for phrase in UNCERTAIN_PHRASES):
                uncertain = True
                continue
            if any(phrase in lowered for phrase in PROMO_PHRASES):
                promo_only = True
                continue
            amounts: list[tuple[float, str]] = []
            for found in PRICE_RE.finditer(piece):
                amount = _amount(found.group("amount"))
                if amount is None:
                    continue
                billing = _billing_in_window(piece, found.group("period"))
                if billing != catalog_billing:
                    continue
                amounts.append((amount, billing))
            distinct = {round(amount * 100) for amount, _billing in amounts}
            if len(distinct) == 1:
                matches.append((amounts[0][0], amounts[0][1], piece))
            elif len(distinct) > 1:
                observation["candidateCount"] = len(distinct)
                return _stop(
                    observation,
                    page_kind="ambiguous",
                    reason="ambiguous",
                    evidence="More than one price was tied to the catalog plan. None was chosen.",
                    price_visible=True,
                )

    if uncertain:
        return _review(
            observation,
            "A price sat next to the plan but tax or per-seat wording made it ambiguous. No price was read.",
        )
    unique_amounts = {round(amount * 100) for amount, _billing, _window in matches}
    if len(unique_amounts) > 1:
        observation["candidateCount"] = len(unique_amounts)
        return _stop(
            observation,
            page_kind="ambiguous",
            reason="ambiguous",
            evidence="More than one price was tied to the catalog plan. None was chosen.",
            price_visible=True,
        )
    if len(unique_amounts) == 0:
        if promo_only:
            observation["promotionalOnly"] = True
            return _stop(
                observation,
                page_kind="promo",
                reason="promotional",
                evidence="Only a promotional price was next to the catalog plan. The regular price was kept.",
                price_visible=True,
            )
        if has_password:
            return _stop(
                observation,
                page_kind="login",
                reason="login",
                evidence="The page asks for a password and does not show one plan price. No price was read.",
            )
        if _homepage_source(service, final_url):
            return _stop(
                observation,
                page_kind="homepage",
                reason="homepage",
                evidence="Homepage without one visible price for the catalog plan. Not used as proof.",
            )
        if _javascript_shell(body, blocks):
            return _review(
                observation,
                "The downloaded text has no price for the catalog plan. The markup is scripted, so the rendered page still needs review.",
                "javascript",
            )
        return _review(observation, "The catalog plan was visible, but not with one billed price. No price was guessed.")

    amount, billing, window = matches[0]
    observation.update(
        {
            "pageKind": "pricing",
            "priceVisible": True,
            "currency": "USD",
            "plan": plan,
            "priceUsd": amount,
            "billing": billing,
            "billingUnit": BILLING_UNIT[billing],
            "candidateCount": 1,
            "conditions": BILLING_UNIT[billing],
            "evidence": re.sub(r"\s+", " ", window).strip()[:400],
        }
    )
    return observation
