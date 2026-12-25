# Subdrop

Public subscription catalog for US consumer services. **Git is the CMS** — one YAML file per service, validated in CI, published as static JSON.

- [Product requirements](docs/PRD.md)
- [Product roadmap (proposed)](docs/PRODUCT-ROADMAP-PRD.md)
- [Agent / contributor guide](AGENTS.md)

## Browse

Human-readable catalog at the same host. The page is static HTML/CSS/JS; it `fetch`es the live [`/v1/catalog.json`](https://subdrop.repruv.com/v1/catalog.json) in the browser (CORS `*`). No auth, no writes.

| URL | Purpose |
|-----|---------|
| [`/index.html`](https://subdrop.repruv.com/index.html) | Browse UI (logo, name, plan, price; search + category; cards and table) |
| [`/`](https://subdrop.repruv.com/) | Same page after the one-time URL Rewrite below (R2 has no index document) |

Local preview: open `site/index.html` or `python3 -m http.server` from `site/`. Source lives in `site/`. Publish uploads those files to the R2 bucket **root** (`index.html`, `browse.css`, `browse.js`) and does not touch `/v1/*`.

#### Cloudflare dashboard step (root `/`)

R2 custom domains map keys 1:1. `GET /` is a 404 until something serves `index.html` there. After the first publish of this UI:

1. **Rules → Transform Rules → Rewrite URL → Create rule**
2. Name: `Subdrop root to browse UI`
3. When incoming requests match (Edit expression):

   ```
   (http.host eq "subdrop.repruv.com" and http.request.uri.path eq "/")
   ```

4. Then: **Rewrite to** → Static path → `/index.html` (query string unchanged)
5. Deploy. `GET /` should return the browse page; `/v1/catalog.json` stays the JSON dump.

Publish also attempts an empty-key object (some R2 setups treat that as `/`). If that upload is rejected, the rewrite is the supported path. `/index.html` works either way.

## Public API

Stable CDN host: `https://subdrop.repruv.com`

| URL | Purpose |
|-----|---------|
| [`/v1/catalog.json`](https://subdrop.repruv.com/v1/catalog.json) | Full catalog dump (wrapper + services) |
| [`/v1/schema.json`](https://subdrop.repruv.com/v1/schema.json) | JSON Schema for the published catalog wrapper and service object |
| [`/v1/meta.json`](https://subdrop.repruv.com/v1/meta.json) | Build record: `generatedAt`, `count`, `schemaVersion`, git `commit` |
| [`/v1/freshness.json`](https://subdrop.repruv.com/v1/freshness.json) | Cadence summary and stale service ids. `generatedAt` is the build time; each service's `priceCheckedAt` is the last successful price check |
| [`/v1/manifest.json`](https://subdrop.repruv.com/v1/manifest.json) | Release manifest: commit, file hashes, and immutable release URLs |
| [`/v1/current.json`](https://subdrop.repruv.com/v1/current.json) | Which release the mutable keys were updated to |

`schemaVersion` is **1**. Additive endpoints (`schema.json`, `meta.json`, `freshness.json`, `manifest.json`) do not bump it. Published services keep both `url` (homepage) and `sourceUrl` (price-check page); they often differ. `generatedAt` is when that revision was built. It is not `priceCheckedAt`.

`/v1/catalog.json` and `/v1/meta.json` are uploaded as separate objects and can briefly disagree. Retry, or follow `/v1/manifest.json` to the immutable `/v1/releases/<commit>/` objects. Details and rollback are in [docs/DELIVERY.md](docs/DELIVERY.md).

### CORS

`GET` and `HEAD` are allowed from any origin (`Access-Control-Allow-Origin: *`). Send an `Origin` header on the request. `ETag` is exposed (`Access-Control-Expose-Headers`).

### Caching and conditional GET

| Asset | `Cache-Control` (object metadata) | Edge cache |
|-------|-----------------------------------|------------|
| `/v1/catalog.json`, `/v1/meta.json`, `/v1/freshness.json`, `/v1/manifest.json`, `/v1/current.json` | `public, max-age=300, stale-while-revalidate=86400` | Needs Cache Rule (below) |
| `/v1/schema.json` | `public, max-age=86400, stale-while-revalidate=604800` | Needs Cache Rule (below) |
| `/v1/releases/<commit>/*` | `public, max-age=31536000, immutable` | Needs Cache Rule for `.json` |
| `/index.html`, `/browse.css`, `/browse.js`, `/freshness.js` | `public, max-age=300, stale-while-revalidate=86400` | HTML, CSS, and JS are in the default cacheable extensions |
| Hashed `/logos/<name>.<hash>.png` | `public, max-age=31536000, immutable` | Cached by default (png/webp) |

R2 already returns `ETag` and `Last-Modified`. Clients should send `If-None-Match` and handle **304**.

Cloudflare **does not cache JSON by default** ([R2 + Cache](https://developers.cloudflare.com/cache/interaction-cloudflare-products/r2/)). `Cache-Control` on the object is not enough. On 2026-12-18 a warm `GET /v1/catalog.json` was `cf-cache-status: HIT` while `HEAD` was `DYNAMIC`, and the cached GET advertised `max-age=14400` rather than the 300 seconds this repo sets. That behavior is a dashboard setting. It was not changed from this repository. `GET /` was still **404**. See [docs/DELIVERY.md](docs/DELIVERY.md).

Unhashed `/logos/<name>.png` keys already in the bucket are not overwritten. A replaced mark is published at a new hashed URL, and the catalog's `logoUrl` points there.

#### Cloudflare dashboard step (required once)

Code cannot create this rule. On the zone that owns `subdrop.repruv.com`:

1. **Caching → Cache Rules → Create rule**
2. Name: `Cache Subdrop v1 JSON`
3. When incoming requests match (Edit expression):

   ```
   (http.host eq "subdrop.repruv.com" and starts_with(http.request.uri.path, "/v1/") and http.request.uri.path.extension eq "json")
   ```

4. Then:
   - **Cache eligibility:** Eligible for cache
   - **Edge TTL:** Use cache-control header if present, use default Cloudflare caching behavior if not
5. Deploy the rule. Confirm with `GET` (not only `HEAD`): first request `MISS` or `EXPIRED`, then `HIT`. `DYNAMIC` means the rule is missing or not matching.

After that, warm catalog fetches should be edge HITs (~TTL 5 minutes, then revalidate). Cold R2 spikes should stop for cached PoPs.

### Published service fields (vs source YAML)

Build-time only — source files under `services/` are unchanged.

- `priceUsd` and `monthlyUsd` are always JSON **numbers with a decimal** (`17.99`, `69.0`), never ints.
- Absolute `logoUrl` is included and is content-addressed (`/logos/<name>.<hash>.png`); relative `logo` is omitted (YAML still has `logo:`). Older unhashed logo URLs are left in the bucket and are not overwritten.
- `url` and `sourceUrl` are both published (`url` is not dropped; ~half the rows differ).
- Empty `plans` is omitted. Use singular `plan`.
- `aliases` is always an array (possibly empty).

### Consumer example

```bash
# Freshness without the full dump
curl -sS https://subdrop.repruv.com/v1/meta.json

# Conditional GET
etag=$(curl -sS -D - -o /dev/null https://subdrop.repruv.com/v1/catalog.json \
  | awk -F': ' 'tolower($1)=="etag"{print $2}' | tr -d '\r')
curl -sS -D - -o catalog.json \
  -H "If-None-Match: $etag" \
  https://subdrop.repruv.com/v1/catalog.json
```

## Quick start

```bash
python3 scripts/validate.py
python3 scripts/build-catalog.py -o dist/v1/catalog.json
python3 scripts/check-published.py dist/v1/catalog.json
```

## Layout

```
catalog.yaml          # catalog metadata
categories.yaml       # category id + label
services/*.yaml       # one file per service
schema/               # source + published JSON Schema
scripts/              # validate + build (no deps)
logos/                # brand marks (relative paths in YAML)
site/                 # static browse UI (fetches live /v1/catalog.json)
dist/v1/              # catalog.json, schema.json, meta.json (generated)
```

Catalog data is [CC0 1.0](LICENSE). Trademarks remain with their owners.
