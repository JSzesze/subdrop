#!/usr/bin/env bash
# Open one review pull request per proposal batch. Never pushes to main.
set -euo pipefail

PROPOSAL_DIR="${1:-dist/verification/proposal}"
DATE="${2:-$(date -u +%F)}"
BASE="${3:-main}"
DRY="${VERIFICATION_PR_DRY_RUN:-0}"

if [[ ! -d "$PROPOSAL_DIR/batches" ]]; then
  echo "no proposal batches at $PROPOSAL_DIR" >&2
  exit 1
fi

run() {
  if [[ "$DRY" == "1" ]]; then
    printf '%q ' "$@"
    printf '\n'
  else
    "$@"
  fi
}

shopt -s nullglob
for batch_dir in "$PROPOSAL_DIR"/batches/*; do
  [[ -d "$batch_dir" ]] || continue
  batch="$(basename "$batch_dir")"
  if [[ ! "$batch" =~ ^[a-z0-9-]+$ ]]; then
    echo "refusing batch name $batch" >&2
    exit 1
  fi
  services=( "$batch_dir"/services/*.yaml )
  if [[ ${#services[@]} -eq 0 ]]; then
    echo "skip $batch (no catalog edits)"
    continue
  fi
  branch="verify/prices-${DATE}-${batch}"
  if [[ "$branch" == "main" || "$branch" == "master" ]]; then
    echo "refusing to publish a proposal on $branch" >&2
    exit 1
  fi
  run git checkout -B "$branch" "$BASE"
  for service in "${services[@]}"; do
    run cp "$service" "services/$(basename "$service")"
  done
  if [[ -d "$batch_dir/attempts" ]]; then
    run mkdir -p "verification/attempts/${DATE}"
    attempts=( "$batch_dir"/attempts/*.yaml )
    if [[ ${#attempts[@]} -gt 0 && -e "${attempts[0]}" ]]; then
      for attempt in "${attempts[@]}"; do
        run cp "$attempt" "verification/attempts/${DATE}/$(basename "$attempt")"
      done
    fi
  fi
  run git add services
  if [[ -d "verification/attempts/${DATE}" ]]; then
    run git add "verification/attempts/${DATE}"
  fi
  run git commit -m "Propose verified ${batch} price updates"
  run git push -u origin "HEAD:${branch}"
  run gh pr create --base "$BASE" --head "$branch" --title "Verify ${batch} prices" --body-file "$batch_dir/report.md"
  run git checkout "$BASE"
done
