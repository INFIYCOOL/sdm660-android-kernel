#!/usr/bin/env bash
# Fetch the audited source and apply each patch, including on a repeated build.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
kdir="${1:?kernel directory}"
# SDM660 7.3.6 plus the pinned kernel.org stable deltas below.
revision=7932d6f404dee758d47fd428c8ea7867b3202fb6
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
work=$(mktemp -d "$(git -C "$kdir" rev-parse --absolute-git-dir)/port-prepare.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
# Check the compressed upstream files before feeding either one to Git.
(
    cd "$root/patches/stable"
    sha256sum -c SHA256SUMS
)
# SDM660 has a short-event check in msft_vendor_evt. Rebase it around
# stable's new hdev lock inside the private index so early exits unlock.
patches=("$root/patches/stable/msft-before.patch")
for delta in patch-7.3.6-7 patch-7.3.7-8 patch-7.3.9 patch-7.3.9-10 patch-7.3.10-11; do
    xz -dc "$root/patches/stable/$delta.xz" > "$work/$delta"
    patches+=("$work/$delta")
done
patches+=("$root/patches/stable/msft-after.patch")
patches+=("$root"/patches/[0-9][0-9][0-9][0-9]-*.patch)
# Stage the reviewed Tulip sources through the same reversible index as
# the numbered patches. Refuse to overwrite a different existing file.
for src in "$root"/compat/tulip/{tulip-qseecom.c,qseecom-abi.h,qseecom-buffer.h,qseecom-image.h,qseecom-listener-map.h,qseecom-listener.h,qseecom-modfd.h}; do
    name="drivers/misc/${src##*/}"
    patch="$work/${src##*/}.patch"
    {
        printf 'diff --git a/%s b/%s\nnew file mode 100644\n' "$name" "$name"
        printf '%s\n' '--- /dev/null' "+++ b/$name" "@@ -0,0 +1,$(wc -l < "$src") @@"
        sed 's/^/+/' "$src"
    } > "$patch"
    patches+=("$patch")
done
export GIT_INDEX_FILE="$work/index"
git -C "$kdir" read-tree --empty
git -C "$kdir" apply --numstat -z "${patches[@]}" > "$work/numstat"
# Renames in the IPA series need both their old and new paths.
git -C "$kdir" apply --reverse --numstat -z "${patches[@]}" >> "$work/numstat"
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
git -C "$kdir" show :Makefile > "$work/Makefile"
grep -Fxq 'SUBLEVEL = 11' "$work/Makefile"
git -C "$kdir" diff --cached --no-renames --binary "$before" > "$work/changes"
if [[ -s "$work/changes" ]]; then
    git -C "$kdir" apply "$work/changes"
fi
