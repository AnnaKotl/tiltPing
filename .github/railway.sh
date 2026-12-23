#!/usr/bin/env bash
set -euo pipefail
: "${RAILWAY_TOKEN:?Set RAILWAY_TOKEN in the production environment}"
cli="$RUNNER_TEMP/railway"
target=(--environment production --service listings)
stage=$(mktemp -d "$RUNNER_TEMP/tiltping.XXXXXXXX")
files=()
while IFS= read -r entry; do
  [[ "$entry" == '*' ]] && continue
  [[ "$entry" =~ ^!([[:alnum:]_.-]+)$ ]] || exit 1
  file=${BASH_REMATCH[1]}
  [[ -f "$file" && ! -L "$file" ]] || exit 1
  files+=("$file")
done < .railwayignore
(( ${#files[@]} > 0 ))

# Refuse stale reruns, but allow newer documentation on main.
git diff --quiet "$GITHUB_SHA" origin/main -- "${files[@]}" .railwayignore .github || {
  echo "::error::Deployment inputs changed on main. Run the latest revision."
  exit 1
}
git archive "$GITHUB_SHA" -- "${files[@]}" | tar -xf - -C "$stage"
cd "$stage"

# Keep project metadata and Railway logs out of the public workflow.
id=$("$cli" up "${target[@]}" --detach --json --message "GitHub $GITHUB_SHA" |
  jq -er '.deploymentId | select(type == "string" and length > 0)')
for _ in {1..75}; do
  sleep 10
  if ! status=$("$cli" deployment list "${target[@]}" --limit 5 --json |
    jq -r --arg id "$id" '.[] | select(.id == $id) | .status'); then
    continue
  fi
  case "$status" in
    SUCCESS|SLEEPING) echo "Deployment succeeded for $GITHUB_SHA"; exit 0 ;;
    FAILED|CRASHED|REMOVED|SKIPPED|CANCELED|CANCELLED)
      echo "::error::Railway reported $status. Check the deployment logs."
      exit 1 ;;
  esac
done
echo "::error::Could not verify deployment. Check Railway before retrying."
exit 1
