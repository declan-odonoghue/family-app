#!/usr/bin/env bash
# Usage: scripts/verify_public_image.sh ghcr.io/<owner>/<name> <tag>
# Checks, WITHOUT credentials (like Home Assistant pulls it), that the tag exists
# and its manifest list contains linux/amd64 and linux/arm64.
set -euo pipefail
image="$1"; tag="$2"
repo="${image#ghcr.io/}"

token=$(curl -fsS "https://ghcr.io/token?scope=repository:${repo}:pull" | jq -r .token) || {
  echo "::error::Anonymous pull of ${image} is refused. Make the package public: GitHub → Packages → family-app → Package settings → Change visibility." >&2
  exit 1
}
manifest=$(curl -fsS \
  -H "Authorization: Bearer ${token}" \
  -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json" \
  "https://ghcr.io/v2/${repo}/manifests/${tag}") || {
  echo "::error::${image}:${tag} cannot be pulled anonymously. If this is the first release, make the package public (GitHub → Packages → family-app → Package settings), then re-run this workflow." >&2
  exit 1
}
platforms=$(jq -r '[.manifests[] | select(.platform.os != "unknown") | "\(.platform.os)/\(.platform.architecture)"] | sort | join(",")' <<< "$manifest")
echo "platforms: ${platforms}"
for want in linux/amd64 linux/arm64; do
  [[ ",${platforms}," == *",${want},"* ]] || { echo "::error::${want} missing from ${image}:${tag}" >&2; exit 1; }
done
echo "ok: ${image}:${tag} is public and multi-arch"
