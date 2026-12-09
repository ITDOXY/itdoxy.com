#!/bin/sh
set -eu
: "${GITHUB_REPOSITORY:?}"
: "${GITHUB_SHA:?}"
current=$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)
if [ "$current" != "$GITHUB_SHA" ]; then
  echo 'main уже обновлён. Запустите публикацию для текущего коммита.' >&2
  exit 1
fi
