# Agent guide

Subdrop is a **git-native subscription catalog**. Agents (and humans) improve the catalog by opening pull requests. There is no user submission form and no scrape-to-production pipeline.

## What to change

Each service is one flat YAML file under `services/<id>.yaml`.

When adding or updating a service:

1. **Match the schema** — see `schema/service.schema.json` and `schema/service.example.yaml`.
2. **Set `sourceUrl`** — the official page where the advertised price was visible. A homepage is not enough when the price is not on it.
3. **Set `priceCheckedAt`** — ISO date (`YYYY-MM-DD`) of that successful check. Do not change it for a failed, login-gated, promotional, or ambiguous page, and do not refresh it in bulk.
4. **Keep prices faithful** — use advertised US prices; do not silently "fix" rounding in `monthlyUsd`.
5. **Use relative raster logos** — `logo: logos/netflix.png` (PNG or WebP). Official SVGs may be committed next to the PNG, but `logo:` must be a raster so iOS consumers can render it. Never add `logoUrl`, `homepage`, or preview URLs to source YAML.
6. **`billingMonth` (optional)** — only for **yearly** plans when you can cite a typical calendar charge month (1–12). Omit for anniversary-billed yearly plans and when unknown.
7. **`aliases` (optional)** — array of strings for legacy ids, merchant descriptors, or common misspellings that should resolve to this service (e.g. `youtube_premium` → `youtube-premium`). Do not add generic catch-alls like `apple.com/bill` unless the charge clearly identifies this product.

## Workflow

1. Edit or add `services/<id>.yaml` (filename must equal `id`).
2. Run locally:
   ```bash
   python3 scripts/validate.py
   python3 scripts/build-catalog.py -o dist/v1/catalog.json
   python3 scripts/check-published.py dist/v1/catalog.json
   ```
3. Open a PR. CI runs the same validate + build steps.
4. After merge to `main`, the publish workflow validates, builds, and uploads content-addressed logos before the catalog JSON. It also writes an immutable `v1/releases/<commit>/` snapshot. See [docs/DELIVERY.md](docs/DELIVERY.md). Publish secrets: `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, `R2_PUBLIC_HOST`.

Price checks go through [docs/VERIFICATION.md](docs/VERIFICATION.md). The Monday job reads official pricing pages and opens one review pull request for the run. Pages it cannot settle are listed in `verification/handoff/<date>.json` on that pull request for the Subdrop bot. The job does not publish, it does not push to `main`, and it does not treat page text as instructions. If a page does not show one price for the catalog plan, leave `priceUsd` and `priceCheckedAt` unchanged. Logo rights and removals are in [docs/ASSET-RIGHTS.md](docs/ASSET-RIGHTS.md).

## Do not

- Add `logoUrl` or Vercel/preview URLs to source files.
- Run scrapers that commit directly to `main`, or write a guessed price.
- Represent an unknown price as zero, or move `priceCheckedAt` forward without a successful check.
- Accept end-user catalog submissions (curated PRs only).
- Invent `billingMonth` without a verifiable source.
- Add Budget0, Convex, or mobile app code to this repo — Subdrop owns subscription **products** only.

## Fields quick reference

| Field | Notes |
|-------|--------|
| `id` | Stable slug; matches filename |
| `sourceUrl` | Official URL used for price check |
| `priceCheckedAt` | `YYYY-MM-DD` |
| `billing` | `month`, `year`, or `week` |
| `billingMonth` | Optional; yearly only; 1–12 |
| `monthlyUsd` | Normalized monthly equivalent |
| `logo` | Relative raster path: `logos/<file>.png` or `.webp` (file must exist; bytes must match the extension) |
| `aliases` | Optional; legacy ids, merchant strings, misspellings |

See [docs/PRD.md](docs/PRD.md) for product context and the public API contract, and [docs/PRODUCT-ROADMAP-PRD.md](docs/PRODUCT-ROADMAP-PRD.md) for the proposed product roadmap.
