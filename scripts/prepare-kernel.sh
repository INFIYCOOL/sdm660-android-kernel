#!/usr/bin/env bash
# Fetch the audited source and apply each patch, including on a repeated build.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
kdir="${1:?kernel directory}"
revision=5690ded6161e97967f9a5c23cc22a93e022c3c62
if [[ ! -e "$kdir/.git" ]]; then
  mkdir -p "$kdir"
  if [[ -n "$(ls -A "$kdir")" ]]; then
    echo "Expected an empty kernel directory: $kdir" >&2
    exit 1
  fi
  git init -q "$kdir"
  git -C "$kdir" remote add origin https://github.com/sdm660-mainline/linux.git
fi
if ! git -C "$kdir" rev-parse --verify HEAD >/dev/null 2>&1; then
  git -C "$kdir" fetch --depth 1 origin "$revision"
  git -C "$kdir" checkout --detach FETCH_HEAD
fi
if [[ "$(git -C "$kdir" rev-parse HEAD)" != "$revision" ]]; then
  echo "Use a fresh kernel directory or check out $revision in $kdir." >&2
  exit 1
fi
for patch in "$root"/patches/000*.patch; do
  if git -C "$kdir" apply --reverse --check "$patch" 2>/dev/null; then
    continue
  fi
  git -C "$kdir" apply "$patch"
done
