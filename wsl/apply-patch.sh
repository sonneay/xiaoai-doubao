#!/bin/bash
# Apply patches/*.patch to the upstream checkout (already applied patches are skipped).
# Usage (in WSL): bash wsl/apply-patch.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$HERE/common.sh"

cd "$REPO"
for p in "$HERE"/../patches/*.patch; do
    name="$(basename "$p")"
    if git apply --check -R "$p" 2>/dev/null; then
        echo "already applied: $name"
        continue
    fi
    git apply --check "$p"
    git apply "$p"
    echo "applied: $name"
done
echo "--- git status of $REPO (expect the patched files as modified/untracked; do not commit them to upstream)"
git status --short
