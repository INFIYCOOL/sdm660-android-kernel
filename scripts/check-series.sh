#!/usr/bin/env bash
# Does our kernel patch series still apply to a given sdm660-mainline branch (or commit)? Reads and applies patches only; builds nothing.
# usage: scripts/check-series.sh <branch-or-sha> [patch_dir]      e.g. scripts/check-series.sh sdm660-7.3.y patches
set -euo pipefail
ref="${1:?branch or commit}"
dir="$(cd "${2:-patches}" && pwd)"   # absolute: git -C changes the working directory below
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git init -q "$work/linux"
git -C "$work/linux" remote add origin https://github.com/sdm660-mainline/linux.git
git -C "$work/linux" fetch -q --depth 1 origin "$ref"
git -C "$work/linux" checkout -q --detach FETCH_HEAD
ver="$(sed -n 's/^VERSION = //p;s/^PATCHLEVEL = //p;s/^SUBLEVEL = //p' "$work/linux/Makefile" | paste -sd.)"
echo "base: $(git -C "$work/linux" rev-parse HEAD) (Linux $ver)"
fail=0
for p in "$dir"/[0-9][0-9][0-9][0-9]-*.patch; do
  if git -C "$work/linux" apply --check "$p" 2>"$work/err"; then
    git -C "$work/linux" apply "$p"
    echo "OK    $(basename "$p")"
  else
    echo "FAIL  $(basename "$p")"
    head -5 "$work/err" | sed 's/^/        /'
    fail=1
  fi
done
exit "$fail"
