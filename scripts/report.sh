#!/bin/sh
# Sends result.json to the registry with a token signed by GitHub, then uploads the proof.
# The token is tied to this exact file through its audience. See docs/interface.md.
# Usage: scripts/report.sh <registry address> <folder with result.json>
set -eu
registry=$1 result=$2/result.json proof=$2/proof.ndjson
hash=$(sha256sum "$result" | cut -d' ' -f1)
token=$(curl -sSf -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=lean-registry:$hash" | jq -r .value)
echo "::add-mask::$token"
answer=$(mktemp)
status=$(curl -sS -o "$answer" -w '%{http_code}' -X POST --data-binary "@$result" \
  -H "Authorization: Bearer $token" -H 'Content-Type: application/json' "$registry/api/results")
cat "$answer"; echo
case $status in 200|201|202) ;; *) echo "error: the registry answered $status" >&2; exit 1 ;; esac
upload=$(jq -r '.proof_upload // empty' "$answer")
if [ -n "$upload" ]; then
  gzip -c "$proof" | curl -sSf -X PUT --data-binary @- \
    -H 'Content-Type: application/gzip' "$registry$upload"
fi
