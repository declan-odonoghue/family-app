#!/usr/bin/env bash
# Usage: scripts/image_status.sh <image> <tag>
# Prints "exists", "missing" or exits non-zero if the registry answer is unclear.
# Uses whatever `docker login` the job has done, so it also sees private packages.
set -euo pipefail
ref="$1:$2"
if out=$(docker buildx imagetools inspect "$ref" 2>&1); then
  echo exists
elif [[ "$out" == *"not found"* || "$out" == *"manifest unknown"* || "$out" == *"MANIFEST_UNKNOWN"* || "$out" == *"NAME_UNKNOWN"* ]]; then
  echo missing
else
  echo "Could not check $ref:" >&2
  echo "$out" >&2
  exit 1
fi
