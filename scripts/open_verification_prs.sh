#!/usr/bin/env bash
# Open one review pull request for a verification run. Never pushes to main.
set -euo pipefail

PROPOSAL_DIR="${1:-dist/verification/proposal}"
DATE="${2:-$(date -u +%F)}"
BASE="${3:-main}"
DRY="${VERIFICATION_PR_DRY_RUN:-0}"

if [[ ! "$DATE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo "refusing verification date $DATE" >&2
  exit 1
fi
if [[ ! -f "$PROPOSAL_DIR/handoff.json" ]]; then
  echo "no handoff at $PROPOSAL_DIR/handoff.json" >&2
  exit 1
fi
branch="verify/prices-${DATE}"
if [[ "$branch" == "main" || "$branch" == "master" || "$branch" == "$BASE" ]]; then
  echo "refusing to publish a proposal on $branch" >&2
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
services=( "$PROPOSAL_DIR"/batches/*/services/*.yaml )
handoff_count="$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1])).get("records", [])))' "$PROPOSAL_DIR/handoff.json")"
if [[ ${#services[@]} -eq 0 && "$handoff_count" == "0" ]]; then
  echo "nothing to propose"
  exit 0
fi

title="Verify prices ${DATE}"
run git checkout -B "$branch" "$BASE"
copied=0
for service in "${services[@]}"; do
  [[ -f "$service" ]] || continue
  run cp "$service" "services/$(basename "$service")"
  copied=$((copied + 1))
done
run mkdir -p verification/handoff
run cp "$PROPOSAL_DIR/handoff.json" "verification/handoff/${DATE}.json"
if [[ "$copied" -gt 0 ]]; then
  run git add services
fi
run git add "verification/handoff/${DATE}.json"
run git commit -m "Propose price verification ${DATE}"
run git push --force-with-lease -u origin "HEAD:${branch}"
if [[ "$DRY" == "1" ]]; then
  run gh pr create --base "$BASE" --head "$branch" --title "$title" --body-file "$PROPOSAL_DIR/pr-body.md"
  run git checkout "$BASE"
  exit 0
fi

existing="$(gh pr list --head "$branch" --base "$BASE" --state open --json number --jq '.[0].number')"
if [[ -n "$existing" ]]; then
  gh pr edit "$existing" --title "$title" --body-file "$PROPOSAL_DIR/pr-body.md"
else
  gh pr create --base "$BASE" --head "$branch" --title "$title" --body-file "$PROPOSAL_DIR/pr-body.md"
fi
git checkout "$BASE"
