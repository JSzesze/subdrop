# Delivery

Publishing is a GitHub Actions job on `main`. Validation runs first. If it fails, `scripts/prepare_release.py` does not write `dist/release/READY`, and `scripts/publish_release.sh` refuses to upload. The job uses a concurrency group named `subdrop-r2-publish` with `cancel-in-progress: false`, so a second publish waits instead of overlapping the first.

## Upload order

1. Copy the current `v1/catalog.json`, `v1/meta.json`, and `v1/schema.json` to `v1/releases/<live commit>/` when that prefix is not already stored. That is the retained copy of whatever was live.
2. Upload content-addressed logo objects, `logos/<name>.<16 hex sha256>.png` (or `.webp`), with `Cache-Control: public, max-age=31536000, immutable`.
3. Upload `v1/releases/<commit>/` (`catalog.json`, `schema.json`, `meta.json`, `freshness.json`, `manifest.json`) with the same immutable cache. The manifest records the commit and the sha256 of each JSON file and each referenced logo.
4. Copy those objects onto the mutable keys: `/v1/catalog.json`, `/v1/meta.json`, `/v1/schema.json`, `/v1/freshness.json`, `/v1/manifest.json`, then `/v1/current.json` and `/v1/last-known-good.json`.

`last-known-good.json` is uploaded last, after the mutable catalog keys. A crashed publish can leave the previous last-known-good pointer in place.

Existing unhashed logo keys are not overwritten. Replacing `logos/netflix.png` in git publishes a new hashed URL and leaves the previous object where it is, so a client that cached the old URL for a year still has a URL that resolves. The catalog's `logoUrl` is the hashed URL. Source YAML stays `logo: logos/netflix.png`.

If a release prefix already exists and its manifest bytes differ, the upload stops. Rebuilding the same commit is byte-stable because `generatedAt` is that commit's timestamp.

## Clients

`/v1/catalog.json` and `/v1/meta.json` are separate objects. During step 4 they can briefly disagree in `generatedAt`, `count`, or `commit`. When they disagree, retry the GETs, or read `/v1/manifest.json` and then the immutable `/v1/releases/<commit>/` URLs named there. `/v1/current.json` names the release the mutable keys were meant to match.

`generatedAt` is the build time of that revision. It is not `priceCheckedAt`.

## Rollback

On the Actions tab, run **Publish** and set `rollback_commit` to the hex id under `v1/releases/`. The workflow copies that snapshot back onto the mutable keys and does not delete other releases or logo objects. Mutable objects are uploaded with a short `Cache-Control`, not the immutable cache of the release prefix.

A snapshot taken from a publish that predates this pipeline has catalog, meta, and schema only. Rollback restores those three and leaves `/v1/freshness.json` as it is when the old release has no freshness file.

The same copy is covered for a local bucket mirror by `scripts/rollback_release.py`.

## What was observed on 2026-12-18

These are public responses from `https://subdrop.repruv.com`. This change does not edit Cloudflare dashboard rules, and it does not claim the settings below were modified.

| Request | Result |
|---------|--------|
| Warm `GET /v1/catalog.json` | `200`, `cf-cache-status: HIT`, `access-control-allow-origin: *`, `ETag` present, `cache-control: public, max-age=14400, stale-while-revalidate=86400` |
| Warm `GET /v1/meta.json` | `200`, `cf-cache-status: HIT`, CORS `*` |
| Warm `GET /v1/schema.json` | `200`, `cf-cache-status: HIT` |
| `GET /v1/catalog.json` with `If-None-Match` | `304` with an empty body and CORS `*`. `cf-cache-status` on that 304 was `HIT` in one probe and `UPDATING` in a later one the same day |
| `HEAD /v1/catalog.json` | `cf-cache-status: DYNAMIC`, `cache-control: public, max-age=300, stale-while-revalidate=86400` |
| `GET /logos/netflix.png` | `200`, `cf-cache-status: HIT`, `cache-control: public, max-age=31536000, immutable` |
| `GET /index.html` | `200`, `cf-cache-status: DYNAMIC`, `cache-control: public, max-age=300` |
| `GET /` | `404` |

The repository still sets JSON object metadata to `max-age=300`. The cached GET responses advertised `max-age=14400`. That difference is in the Cloudflare configuration, which is not in this repo. HEAD staying `DYNAMIC` while GET is `HIT` is the same split: eligibility is a dashboard behavior, not an object-metadata behavior.

JSON edge caching was already working for GET on that date. It is not something this pull request turned on. Re-check with:

```bash
python3 scripts/smoke_http.py --base https://subdrop.repruv.com --require-hit
```

## Still set in the Cloudflare dashboard

These cannot be changed from the repository. They were not changed here.

1. **Cache Rule for `/v1/*.json`.** Keep `/v1/*.json` eligible for cache if the HIT above should continue. The rule is not in git. If it is removed, `cf-cache-status` on GET goes back to `DYNAMIC` even though the objects carry `Cache-Control`. Confirm the rule's browser TTL separately: live GET responses said 4 hours, while the object metadata from this repo says 5 minutes.
2. **URL Rewrite for `/`.** `GET /` returned **404**. `GET /index.html` returned the browse page. Create **Rules → Transform Rules → Rewrite URL** named `Subdrop root to browse UI`, matching `(http.host eq "subdrop.repruv.com" and http.request.uri.path eq "/")`, rewriting to `/index.html`. An empty-key upload is attempted at publish time and may still be rejected by R2.
3. **Logo cache.** Hashed logo URLs are immutable on purpose. Do not add a rule that rewrites them back to the unhashed filename.

`.github/workflows/delivery-smoke.yml` checks CORS, JSON, and conditional GET on a schedule. A second step reports cache HIT and the root rewrite and is allowed to fail while those dashboard items differ from the checks.
