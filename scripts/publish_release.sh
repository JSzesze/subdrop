#!/usr/bin/env bash
# Upload a staged release. Refuses to run unless prepare_release.py wrote READY.
# Order: snapshot the live pointers, upload content-addressed logos, upload the
# immutable release, then flip mutable pointers. Existing legacy logo keys are
# left in place so an immutable cache is not overwritten with a new image.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REL="${SUBDROP_RELEASE_DIR:-$ROOT/dist/release}"

if [[ ! -f "$REL/READY" ]]; then
  echo "refusing to publish: validation gate READY is missing" >&2
  exit 1
fi

if [[ "${PUBLISH_DRY_RUN:-}" == "1" ]]; then
  echo "dry-run: snapshot live release, then follow UPLOAD_ORDER (logos and immutable release before mutable pointers)"
  cat "$REL/UPLOAD_ORDER"
  exit 0
fi

: "${R2_ACCOUNT_ID:?}"
: "${R2_BUCKET_NAME:?}"
: "${AWS_ACCESS_KEY_ID:?}"
: "${AWS_SECRET_ACCESS_KEY:?}"

ENDPOINT="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
COMMIT="$(head -n 1 "$REL/READY" | tr -d '[:space:]')"
IMMUTABLE="public, max-age=31536000, immutable"
JSON_CACHE="public, max-age=300, stale-while-revalidate=86400"
SCHEMA_CACHE="public, max-age=86400, stale-while-revalidate=604800"

snapshot_live() {
  local live_commit
  if ! live_commit="$(aws s3 cp "s3://${R2_BUCKET_NAME}/v1/meta.json" - --endpoint-url "$ENDPOINT" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("commit",""))')"; then
    echo "no live meta.json to snapshot; continuing"
    return 0
  fi
  if [[ -z "$live_commit" ]]; then
    echo "live meta.json has no commit; continuing"
    return 0
  fi
  if aws s3api head-object --bucket "$R2_BUCKET_NAME" --key "v1/releases/${live_commit}/catalog.json" --endpoint-url "$ENDPOINT" >/dev/null 2>&1; then
    echo "retaining existing release ${live_commit}"
    return 0
  fi
  local name
  for name in catalog.json meta.json schema.json; do
    aws s3 cp "s3://${R2_BUCKET_NAME}/v1/${name}" "s3://${R2_BUCKET_NAME}/v1/releases/${live_commit}/${name}" \
      --endpoint-url "$ENDPOINT" \
      --content-type "application/json; charset=utf-8" \
      --cache-control "$IMMUTABLE" \
      --metadata-directive REPLACE
  done
  echo "snapshotted live catalog as v1/releases/${live_commit}/"
}

# Retain the current pointers before this run replaces them.
snapshot_live

remote_manifest="$(mktemp)"
if aws s3api head-object --bucket "$R2_BUCKET_NAME" --key "v1/releases/${COMMIT}/manifest.json" --endpoint-url "$ENDPOINT" >/dev/null 2>&1; then
  aws s3 cp "s3://${R2_BUCKET_NAME}/v1/releases/${COMMIT}/manifest.json" "$remote_manifest" --endpoint-url "$ENDPOINT"
else
  rm -f "$remote_manifest"
  remote_manifest="${remote_manifest}.missing"
fi
mode="$(python3 "$ROOT/scripts/release_plan.py" manifest-mode --remote "$remote_manifest" --local "$REL/objects/v1/releases/${COMMIT}/manifest.json")"
rm -f "$remote_manifest"
if [[ "$mode" == "refuse" ]]; then
  echo "refusing to overwrite release ${COMMIT} with different bytes" >&2
  exit 1
fi

while IFS=$'\t' read -r key cache content_type; do
  [[ -z "${key:-}" ]] && continue
  if [[ "$mode" == "skip" && "$key" == v1/releases/${COMMIT}/* ]]; then
    echo "skip unchanged $key"
    continue
  fi
  aws s3 cp "$REL/objects/$key" "s3://${R2_BUCKET_NAME}/$key" \
    --endpoint-url "$ENDPOINT" \
    --content-type "$content_type" \
    --cache-control "$cache"
done < "$REL/UPLOAD_ORDER"

if [[ -f "$REL/LEGACY_IF_MISSING" ]]; then
  while IFS=$'\t' read -r key cache content_type; do
    [[ -z "${key:-}" ]] && continue
    if aws s3api head-object --bucket "$R2_BUCKET_NAME" --key "$key" --endpoint-url "$ENDPOINT" >/dev/null 2>&1; then
      legacy_mode="$(python3 "$ROOT/scripts/release_plan.py" legacy-mode --exists yes)"
    else
      legacy_mode="$(python3 "$ROOT/scripts/release_plan.py" legacy-mode --exists no)"
    fi
    if [[ "$legacy_mode" == "preserve" ]]; then
      echo "preserve existing $key"
      continue
    fi
    aws s3 cp "$ROOT/$key" "s3://${R2_BUCKET_NAME}/$key" \
      --endpoint-url "$ENDPOINT" \
      --content-type "$content_type" \
      --cache-control "$cache"
  done < "$REL/LEGACY_IF_MISSING"
fi

echo "published release ${COMMIT}"
echo "JSON object cache is origin metadata only. A Cache Rule is still required for JSON edge HIT. GET / still needs a URL rewrite to /index.html."
# SCHEMA_CACHE and JSON_CACHE are the mutable values written into UPLOAD_ORDER by prepare_release.py.
: "$SCHEMA_CACHE" "$JSON_CACHE"
