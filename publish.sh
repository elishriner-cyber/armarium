#!/bin/bash
# Publish the Armarium web build to GitHub Pages.
#
# Source and site live in the same repo; Pages serves `main` at the root, so a
# publish is a commit and a push. The Mac app is built separately by deploy.sh.
set -euo pipefail

cd "$(cd "$(dirname "$0")" && pwd)"

URL="https://elishriner-cyber.github.io/armarium/"

for f in index.html manifest.webmanifest sw.js icons/icon-192.png icons/icon-512.png; do
  [ -f "$f" ] || { echo "error: missing $f" >&2; exit 1; }
done

# A stale service worker is the classic way to ship an update nobody receives.
# index.html is network-first so it would recover on its own, but the icons and
# manifest are cache-first — if they changed, CACHE has to change with them.
if git rev-parse --verify -q HEAD >/dev/null 2>&1; then
  assets_changed=0
  for f in manifest.webmanifest icons; do
    if ! git diff --quiet HEAD -- "$f" 2>/dev/null; then assets_changed=1; fi
  done
  if [ "$assets_changed" = "1" ] && git diff --quiet HEAD -- sw.js; then
    echo "error: manifest/icons changed but sw.js did not." >&2
    echo "       Bump CACHE in sw.js (armarium-v1 -> v2) so clients refetch them." >&2
    exit 1
  fi
fi

# Jekyll would need turning off for any path starting with "_"; cheap insurance.
touch .nojekyll

git add -A
if git diff --cached --quiet; then
  echo "nothing to publish — no changes"
  exit 0
fi

git commit -qm "publish $(date +%Y-%m-%d)

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
git push -q origin main
echo "published ✦  $URL"
echo "(Pages takes a minute or two to rebuild.)"
