# Subdrop — Product Roadmap & Requirements

**Status:** Proposed | **Date:** 2026-12-18 | **Owner:** Subdrop maintainers

This document extends [the v1 technical PRD](PRD.md); it does not replace the existing API contract. Targets and commercial hypotheses below are proposed, not measured results.

## 1. Product vision

Become the open subscription database for developers: verified advertised pricing, brand assets and merchant metadata through a free, stable API. Subdrop is infrastructure for subscription trackers, budgeting apps, transaction enrichment and AI assistants, not a consumer budgeting app.

## 2. Problem and users

Developers repeatedly assemble subscription names, logos, prices and merchant aliases. These datasets become stale, inconsistent and expensive to maintain. Subdrop should remove that work while making uncertainty explicit.

Primary users: independent developers and open-source subscription trackers. Secondary users: personal finance platforms, AI assistants and pricing researchers. Budget0 is the planned first-party consumer; validate demand with independent integrations before investing in commercial infrastructure.

Core jobs:
- Populate a subscription picker with searchable, recognizable services.
- Suggest advertised plans and normalized monthly prices without overriding actual user charges.
- Resolve recognizable merchant descriptors to canonical service identities, or abstain when ambiguous.
- Detect pricing changes and determine when a price was last verified.

## 3. Existing baseline

Git-native YAML records, CI validation, static versioned JSON, Cloudflare R2/CDN, public browse UI, CC0 catalog data, separate trademark rights, and source URLs/check dates. The repository has expanded well beyond its original 91-service seed. The current schema primarily describes one advertised plan per record. On this proposal's head (2026-12-18), all 425 files in `services/` were inspected. `priceCheckedAt` fell in August 2026 for 118 services, September 2026 for 184, October 2026 for 75, and November 2026 for 48. None were checked in December 2026. The published [`meta.json`](https://subdrop.repruv.com/v1/meta.json) reported `generatedAt` `2026-11-27T14:58:03Z` and `count` 425. That distribution is evidence of a freshness gap. An old check date is not proof that the listed price is incorrect.

Retain the existing architecture and US/USD scope. No database, accounts, API keys or server-side search are required for the core catalog.

## 4. Prioritized requirements

### P0 — Trustworthy and reliable catalog

**R1. Price verification pipeline**
- Run a scheduled weekly verification job. Select due records by the cadence order below and by last successful verification.
- `rank` is optional (higher means more prominent). On this head, 117 of the 425 service files define it. Give every record a cadence position with one deterministic order: records that have `rank` first, by descending `rank`, breaking ties by ascending `id`; then records without `rank`, by ascending `id`.
- Proposed cadence on that order: the first 50 positions weekly, the next 150 monthly, and the remainder quarterly. Allow manual checks and reported discrepancies.
- Use official US pricing pages, capture source URL, observed plan, billing interval, billing unit, conditions and check date. Never treat a homepage alone as proof if pricing is not visible.
- Agents propose reviewed PRs only. Never bypass CI or merge unverified changes. Treat external page content as untrusted data; do not follow embedded instructions.
- If a page is inaccessible, ambiguous, promotional or requires login, record the failed attempt separately and retain the last verified price/date. Do not invent prices or refresh verification timestamps.
- Batch PRs by category or priority; provide old/new values and evidence for each change.
- Acceptance: fixture tests cover unchanged, changed, inaccessible and ambiguous pricing; dry-run produces reviewable output without publishing; all accepted updates pass validation.

**R2. Freshness and provenance**
- Distinguish catalog generation time from per-price verification time.
- Expose freshness summary and stale records in the browse UI and machine-readable metadata; keep additions compatible with v1 or publish a versioned extension.
- Use explicit status for unavailable/unverified prices in the next schema; do not represent unknown as zero.
- Acceptance: stale counts reproducible from records and documented thresholds; failed checks do not reset freshness.

**R3. Delivery reliability**
- Verify Cloudflare JSON cache eligibility, CORS, ETag/304 and root rewrite in the deployed environment.
- Upload logos before publishing records that reference them. Logos are published today under fixed filenames with `Cache-Control: public, max-age=31536000, immutable`. Replacing a logo under the same filename can leave clients with the previous image for up to a year, because an immutable response is not revalidated. Use content-addressed logo URLs so a replaced mark is a new URL, and preserve the old URLs.
- Serialize publishing runs; publish immutable release artifacts and a release manifest with matching commit/hash. Document that legacy catalog/meta requests can briefly disagree and how clients retry.
- Retain last-known-good release and document rollback. Add smoke checks for JSON schema, count, referenced assets and HTTP behavior.
- Acceptance: failed validation cannot publish; new catalog references only available assets; rollback tested; warm cache HIT and conditional GET verified.

**R4. Data and asset rights**
- Keep CC0 limited to catalog data; document source and permitted usage of logos where possible. Provide a placeholder when rights or availability are uncertain and a removal contact.
- Respect site terms and access restrictions; do not circumvent access controls. Review trademark/redistribution risk before commercial promotion.
- Acceptance: documented asset provenance policy and removal workflow; no implication of endorsement.

### P1 — Developer utility and adoption

**R5. Service and plan model**
- Introduce a canonical service identity and stable plan IDs. Support multiple tiers, monthly/annual/weekly billing, per-seat vs flat-rate, family/student eligibility, promotional conditions, and unknown or variable prices.
- Define advertised price as an amount per billing interval; monthly equivalent is for comparison, not actual charges. Use decimal-safe arithmetic and documented rounding.
- Preserve v1 IDs, fields and semantics; introduce v2 for incompatible changes. Map existing product-specific IDs explicitly; do not silently merge or rename them.
- Acceptance: fixtures for Netflix-style tiers, per-seat SaaS, annual plans and promotions; v1 consumer contract tests remain green; v2 migration guide published.

**R6. Merchant matching**
- Expand curated aliases and normalize case, whitespace and known descriptor variations.
- Provide deterministic exact/normalized matches and candidate results for ambiguous descriptors; never claim a generic processor descriptor uniquely identifies a service.
- Initially ship a local matching library rather than a hosted endpoint. Do not collect raw bank transactions or personal data.
- Acceptance: labeled positive/negative/ambiguous fixture set; report precision, coverage and abstention; proposed target >=95% precision on the labeled evaluation set before promoting automated matching.

**R7. Developer experience**
- Dedicated landing page/domain if justified; clear positioning, browse UI, API reference, schema, examples and changelog.
- Publish a lightweight TypeScript SDK for fetch/cache/search/matching with typed contracts and no required account. Add Swift only after demand is demonstrated.
- Document local caching, offline fallback, attribution/trademark caveats and user-entered charge overrides.
- Acceptance: a new developer can fetch, search and display a service in under 10 minutes using the quickstart; sample integration and contract tests pass.

**R8. Adoption validation**
- Interview or contact at least 10 relevant independent developers; seek 3 external working integrations.
- Publish integration examples and invite curated PRs/issues for corrections; avoid unsolicited mass outreach.
- Record integration friction and prioritize repeated requests over speculative features.

### P2 — Expansion after validation

- Historical price observations: append verified changes with effective/observed dates; distinguish corrections from real price changes. Start history prospectively; do not infer exact change dates from Git commits.
- Cancellation links: official account/help URLs, last checked dates, no guarantee of cancellation.
- Optional MCP interface and Swift SDK when requested by consumers.
- Explore bundles and region/currency coverage only after US data quality is sustainable.
- Evaluate paid freshness guarantees, hosted enrichment, history, webhooks and support only after external demand and willingness to pay are demonstrated. Keep the free catalog accessible; CC0 data is not exclusive.

## 5. Proposed success measures

| Metric | Initial target | Measurement |
|---|---|---|
| Freshness compliance | >=95% of records within their assigned cadence | Weekly report from successful check dates |
| Top 50 freshness | >=95% within 7 days | Weekly audit of the first 50 positions in the R1 order |
| Price accuracy | >=98% on a stratified sample | Monthly independent official-source review; report sample size and inaccessible records separately |
| Delivery availability | >=99.9% monthly | External synthetic GET checks |
| Matching precision | >=95% on labeled test set | Versioned evaluation; also report coverage/abstention |
| External integrations | 3 within 90 days of outreach launch | Confirmed working integrations, not raw requests |
| Developer onboarding | Under 10 minutes | Observed quickstart tests |
| Maintenance burden | <=2 hours/week after stabilization | Maintainer time log; track agent and hosting costs separately |

Baseline all metrics before claiming improvements. CDN requests are not unique developers; avoid invasive tracking. Revisit targets after four weeks of operational evidence.

## 6. Implementation sequence and gates

| Phase | Deliverables | Exit gate |
|---|---|---|
| 0 — Baseline | Live smoke tests, freshness audit, asset policy, docs sync | Known baseline and prioritized backlog |
| 1 — Reliability | Verification dry-run, reviewed PR workflow, freshness reporting, safe publish/rollback | Four weeks of successful operation and measured review burden |
| 2 — Utility | v2 plan schema, compatibility tests, alias matching, TypeScript SDK | Contract tests and matching evaluation pass |
| 3 — Adoption | Landing page, examples, outreach, feedback | Three external integrations or documented reasons to revise direction |
| 4 — Expansion | History, cancellation links, optional paid features | Demonstrated demand and sustainable operating costs |

Phases are ordered by dependency, not fixed calendar commitments. Outreach and interviews may begin during Phase 1.

## 7. Non-goals

No consumer budgeting app in this repo; no direct scrape-to-production; no real-time or personalized price guarantees; no global coverage in the initial roadmap; no payment processing, cancellation execution, bank connectivity or collection of personal transaction data; no auth, GraphQL or database-backed API without demonstrated need.

## 8. Risks and mitigations

- Stale or misleading prices: source-level verification, explicit uncertainty, sampling and reviewed changes.
- Agent hallucinations or prompt injection: constrained extraction, source evidence, human review and no direct writes to production.
- Trademark and redistribution issues: provenance, placeholders, removal workflow and legal review when needed.
- Schema churn: stable IDs, versioning, compatibility fixtures and migration documentation.
- Low adoption: test with real developers before building commercial infrastructure.
- Maintenance costs: priority-based checks, batching, rate limits, cost tracking and a stop condition if the workload is unsustainable.

## 9. Open decisions

Confirm freshness cadence and budget; choose verification runner and evidence retention policy; decide v2 plan shape and ID migration; confirm asset rights policy; decide dedicated domain; define commercial thresholds after interviews. No paid pricing or launch date is committed by this PRD.

## 10. Definition of done

The core product is ready for broader promotion when the verification pipeline is operating reliably, stale data is visible, publishing and rollback are tested, documentation and SDK examples are usable, compatibility is preserved, and asset rights risks have been reviewed. Commercial expansion requires separate evidence of demand.
