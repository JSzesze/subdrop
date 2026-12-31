#!/usr/bin/env bash
# Republish a retained v1/releases/<commit>/ snapshot onto the mutable v1 keys.
# Does not delete releases or logo objects. Mutable objects get a short cache,
# not the immutable cache of the release prefix.
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "usage: rollback_release.sh COMMIT" >&2
  exit 1
fi

COMMIT="$1"
if [[ ! "$COMMIT" =~ ^[0-9a-f]{7,40}$ ]]; then
  echo "refusing rollback: commit must be the hex id of a retained release" >&2
  exit 1
fi

: "${R2_ACCOUNT_ID:?}"
: "${R2_BUCKET_NAME:?}"
: "${AWS_ACCESS_KEY_ID:?}"
: "${AWS_SECRET_ACCESS_KEY:?}"

ENDPOINT="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
JSON_CACHE="public, max-age=300, stale-while-revalidate=86400"
SCHEMA_CACHE="public, max-age=86400, stale-while-revalidate=604800"
JSON_TYPE="application/json; charset=utf-8"

copy_required() {
  local name="$1"
  local cache="$2"
  aws s3 cp "s3://${R2_BUCKET_NAME}/v1/releases/${COMMIT}/${name}" "s3://${R2_BUCKET_NAME}/v1/${name}" \
    --endpoint-url "$ENDPOINT" \
    --content-type "$JSON_TYPE" \
    --cache-control "$cache" \
    --metadata-directive REPLACE
}

copy_required catalog.json "$JSON_CACHE"
copy_required meta.json "$JSON_CACHE"
copy_required schema.json "$SCHEMA_CACHE"

copy_optional() {
  local name="$1"
  local cache="$2"
  if aws s3api head-object --bucket "$R2_BUCKET_NAME" --key "v1/releases/${COMMIT}/${name}" --endpoint-url "$ENDPOINT" >/dev/null 2>&1; then
    aws s3 cp "s3://${R2_BUCKET_NAME}/v1/releases/${COMMIT}/${name}" "s3://${R2_BUCKET_NAME}/v1/${name}" \
      --endpoint-url "$ENDPOINT" \
      --content-type "$JSON_TYPE" \
      --cache-control "$cache" \
      --metadata-directive REPLACE
  else
    echo "release ${COMMIT} has no ${name}; leaving the mutable key as it is"
  fi
}

copy_optional freshness.json "$JSON_CACHE"
copy_optional manifest.json "$JSON_CACHE"

pointer="$(mktemp)"
python3 - "$COMMIT" > "$pointer" <<'PY'
import json, sys
print(json.dumps({
    "schemaVersion": 1,
    "commit": sys.argv[1],
    "note": "Restored from the retained release. Other releases and logo URLs were not deleted.",
}, indent=2))
PY
aws s3 cp "$pointer" "s3://${R2_BUCKET_NAME}/v1/last-known-good.json" \
  --endpoint-url "$ENDPOINT" \
  --content-type "application/json; charset=utf-8" \
  --cache-control "$JSON_CACHE"
rm -f "$pointer"

echo "rolled mutable pointers back to ${COMMIT}"
