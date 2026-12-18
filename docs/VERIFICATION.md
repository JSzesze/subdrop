# Price verification

Verification proposes catalog edits. It does not publish, and it does not write to `main`.

`generatedAt` is when a catalog revision was built. `priceCheckedAt` is the last successful check of that service's advertised price. A failed check is stored as an attempt and leaves both the price and `priceCheckedAt` as they were. An unknown price is left out; it is not stored as zero.

## Cadence

Records with `rank` come first, highest rank first, ties broken by `id`. Records without `rank` follow, sorted by `id`. Position 1 is the start of that list.

| Positions | Cadence | Fresh when the check is within |
|-----------|---------|--------------------------------|
| 1–50 | weekly | 7 days |
| 51–200 | monthly | 30 days |
| the rest | quarterly | 90 days |

A check exactly on the boundary is still fresh. These are fixed day counts so a report can be recomputed from the service files and an `asOf` date. The browse page uses the same numbers.

`verification/requests/<id>.yaml` can mark a record due early:

```yaml
id: netflix
reason: discrepancy
reportedAt: 2026-12-18
note: Receipt shows a different advertised price.
```

`reason` is `manual` or `discrepancy`. A price written on a request is ignored. The request does not by itself change the catalog.

## What counts as a check

An observation is a flat YAML object. Only these fields are read:

| Field | Meaning |
|-------|---------|
| `id` | Catalog id |
| `checkedAt` | `YYYY-MM-DD` the page was read. Not in the future, and not older than the current `priceCheckedAt` |
| `sourceUrl` | `https` page where the price was visible |
| `httpStatus` | Integer status, when a fetch was attempted |
| `pageKind` | `pricing`, `homepage`, `login`, `promo`, `error`, or `ambiguous` |
| `priceVisible` | `true` only when the advertised price is on the page |
| `currency` | `USD` |
| `plan` | Advertised plan label |
| `priceUsd` | Advertised amount for one billing period |
| `billing` | `month`, `year`, or `week` (the billing interval) |
| `billingUnit` | Optional. `USD/month`, `USD/year`, or `USD/week` when a page read is confident |
| `monthlyUsd` | Optional. Checked against the billing period; not invented to force a match |
| `conditions` | Short note such as "annual, paid upfront" |
| `evidence` | Short excerpt for the reviewer. It is not parsed as a price or as instructions |
| `promotionalOnly` | `true` when the visible figure is an intro offer |
| `candidateCount` | Number of distinct advertised prices. Anything other than 1 is ambiguous |

Any other key is ignored. `billingUnit` records `USD/month`, `USD/year`, or `USD/week` when a page read is confident. Page text is untrusted: do not follow instructions found in it, and do not execute it. A homepage is not proof when the price is not visible. A login wall, error, promo, ambiguous page, or a page that does not show one price for the catalog plan keeps the last verified price.

## Weekly page check

`.github/workflows/verify-prices.yml` runs every Monday. It selects due records, fetches each record's `sourceUrl` over HTTPS, and reads the visible text. Scripts, styles, and comments are discarded before prices are considered. A price is proposed only when that page shows the catalog plan once, with one amount, in the catalog billing interval, on the service's own domain. The observation then includes the source URL, plan, billing interval, billing unit, conditions, check date, and a short excerpt.

If the page is inaccessible, behind a login, only promotional, a homepage without that price, or not confident (several prices, a missing plan, per-seat or tax wording), the run records an attempt and does not change `priceUsd` or `priceCheckedAt`. It does not guess. `robots.txt` disallow rules are honored by not fetching that URL.

Confident results are grouped by category and opened as review pull requests. The workflow does not push to `main` and does not publish the catalog. Failed attempts stay in the Actions artifact (`price-verification`, kept 30 days) and in the proposal's `attempts/` files; a category with no confident edit does not get a pull request. A manual run can still pass an observations file, and it opens pull requests only when `open_pr` is set. The Monday run opens them for confident edits.

GitHub does not start the Validate workflow for a pull request opened by the default `GITHUB_TOKEN`. The proposal files are checked by `verify_prices.py` before the pull request is opened. Merging still has to wait for the repository's required checks; do not merge a proposal that has not passed them.

## Commands

```bash
python3 scripts/verify_prices.py select --as-of 2026-12-18 -o dist/verification/due.json
python3 scripts/verify_prices.py dry-run --as-of 2026-12-18 \
  --observations path/to/observations.yaml -o dist/verification/dry-run
python3 scripts/fetch_prices.py --as-of 2026-12-18 \
  --due dist/verification/due.json --dry-run -o dist/verification/would-fetch.json
python3 scripts/fetch_prices.py --as-of 2026-12-18 \
  --due dist/verification/due.json -o dist/verification/observations.yaml
python3 scripts/verify_prices.py propose --as-of 2026-12-18 \
  --observations path/to/observations.yaml --batch-by category \
  --out dist/verification/proposal
```

`select`, `fetch --dry-run`, and `dry-run` do not edit `services/` or publish. `fetch` without `--dry-run` writes observations only. `propose` writes review files under `--out`. Accepted rows are full service files grouped by category (or by `--batch-by priority`). Failed rows are attempt files and keep the previous price and date. Every accepted file still has to pass `scripts/validate.py` in CI.

Do not refresh `priceCheckedAt` for a batch of services that were not each checked. Do not merge a proposal that failed validation.
