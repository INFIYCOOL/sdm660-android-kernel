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
# Later patches may edit files created by earlier ones. Inspect them in reverse
# order on a private index so a second preparation also recognizes stacked edits.
patches=("$root"/patches/[0-9][0-9][0-9][0-9]-*.patch)
work=$(mktemp -d "$(git -C "$kdir" rev-parse --absolute-git-dir)/port-prepare.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export GIT_INDEX_FILE="$work/index"
git -C "$kdir" read-tree --empty
git -C "$kdir" apply --numstat -z "${patches[@]}" > "$work/numstat"
files=()
while IFS= read -r -d '' entry; do
    path=${entry#*$'\t'}
    path=${path#*$'\t'}
    if [[ -e "$kdir/$path" || -L "$kdir/$path" ]]; then
        files+=("$path")
    fi
done < "$work/numstat"
if (( ${#files[@]} )); then
    git -C "$kdir" update-index --add -- "${files[@]}"
fi
before=$(git -C "$kdir" write-tree)
missing=()
for ((i=${#patches[@]}-1; i>=0; i--)); do
    if ! git -C "$kdir" apply --cached --reverse "${patches[i]}" 2>/dev/null; then
        missing+=("${patches[i]}")
    fi
done
git -C "$kdir" read-tree "$before"
for ((i=${#missing[@]}-1; i>=0; i--)); do
    git -C "$kdir" apply --cached "${missing[i]}"
done
git -C "$kdir" diff --cached --binary "$before" > "$work/changes"
if [[ -s "$work/changes" ]]; then
    git -C "$kdir" apply "$work/changes"
fi
