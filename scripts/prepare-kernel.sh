#!/usr/bin/env bash
# Fetch the audited source and apply each patch, including on a repeated build.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
kdir="${1:?kernel directory}"
# sdm660-7.3.y (Linux 7.3.6). The previous base, qcom-sdm660-7.2.y at 5690ded61 (7.2.3), needs the patches of the 7.2 series.
revision=0118400a8373373d698f86f4a123f190d423a7ca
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
for patch in "$root"/patches/[0-9][0-9][0-9][0-9]-*.patch; do
  if git -C "$kdir" apply --reverse --check "$patch" 2>/dev/null; then
    continue
  fi
  git -C "$kdir" apply "$patch"
done
