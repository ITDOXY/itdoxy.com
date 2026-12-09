#!/bin/sh
set -eu
: "${S3_BUCKET:?Задайте S3_BUCKET}"
: "${APP_ORIGIN:?Задайте APP_ORIGIN}"
case "$S3_BUCKET" in
  *[!a-z0-9.-]*|[!a-z0-9]*|*[!a-z0-9]) echo 'Некорректное имя бакета.' >&2; exit 1 ;;
esac
source="${1:?Укажите папку публичной сборки}"
checker="$(dirname "$0")/check_public_site.py"
set --
if [ -n "${S3_ENDPOINT_URL:-}" ]; then set -- --endpoint-url "$S3_ENDPOINT_URL"; fi

python3 -B "$checker" "$source"

if ! aws s3api list-objects-v2 --bucket "$S3_BUCKET" --page-size 1 --max-items 1 \
  --no-cli-pager "$@" >/dev/null; then
  echo "Не удалось получить список объектов бакета $S3_BUCKET." >&2
  exit 1
fi
if ! robots=$(aws s3 cp "s3://$S3_BUCKET/robots.txt" - --only-show-errors "$@"); then
  echo "Не удалось прочитать robots.txt из бакета $S3_BUCKET." >&2
  exit 1
fi
printf '%s\n' "$robots" | python3 -B "$checker" --bucket-origin

# Ресурсы появляются до ссылающихся на них страниц.
aws s3 cp "${source%/}/" "s3://$S3_BUCKET/" --exclude '*.html' \
  --recursive --no-follow-symlinks "$@"
aws s3 cp "${source%/}/" "s3://$S3_BUCKET/" --exclude '*' --include '*.html' \
  --recursive --no-follow-symlinks "$@"

# Удаление выполняется после обеих загрузок.
aws s3 sync "${source%/}/" "s3://$S3_BUCKET/" --delete --no-follow-symlinks "$@"
