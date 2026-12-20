#!/usr/bin/env bash
# Release notes for tag $1: the release commit's summary, then every commit since
# the previous tag grouped by its leading verb. HACS shows this in Home Assistant.
set -euo pipefail
tag="$1"
repo="${GITHUB_REPOSITORY:-Donkie/better-tibber}"
# Diff against the last stable tag, so a final release lists what its betas did.
prev=$(git describe --tags --abbrev=0 --exclude='*b*' --exclude='*rc*' "${tag}^" 2>/dev/null || true)
range="${prev:+$prev..}$tag"

summary=$(git log -1 --format=%b "$tag")
[ -n "$summary" ] && printf '%s\n\n' "$summary"

declare -A groups=([new]="" [fixed]="" [changed]="")
while IFS=$'\t' read -r sha subject; do
  case "$subject" in
    Release\ *) continue ;;
  esac
  # CI/tooling-only commits mean nothing to someone updating in Home Assistant.
  git diff-tree --no-commit-id --name-only -r "$sha" | grep -qv '^\.github/' || continue
  case "$subject" in
    Add*|Expose*|Support*) g=new ;;
    Fix*) g=fixed ;;
    *) g=changed ;;
  esac
  groups[$g]+="- ${subject} ([${sha:0:7}](https://github.com/${repo}/commit/${sha}))"$'\n'
done < <(git log --no-merges --reverse --format=$'%H\t%s' "$range")

for g in new:"✨ New" fixed:"🐛 Fixed" changed:"🔧 Changed"; do
  key=${g%%:*}
  [ -n "${groups[$key]}" ] && printf '### %s\n\n%s\n' "${g#*:}" "${groups[$key]}"
done
if [ -n "$prev" ]; then
  echo "**Full changelog:** https://github.com/${repo}/compare/${prev}...${tag}"
fi
