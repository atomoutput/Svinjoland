#!/usr/bin/env sh

set -eu

repository_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
output_directory=$repository_root/dist-pages

if [ "$#" -ne 0 ]; then
  echo "Upotreba: sh scripts/build-pages.sh" >&2
  exit 1
fi

staging_directory=$(mktemp -d "$repository_root/.pages-build.XXXXXX")
trap 'rm -rf -- "$staging_directory"' EXIT HUP INT TERM

mkdir -p \
  "$staging_directory/rewrite/web" \
  "$staging_directory/rewrite/games" \
  "$staging_directory/analysis/assets/svinja/screens" \
  "$staging_directory/analysis/assets/svinja2/screens" \
  "$staging_directory/analysis/assets/svinja3/screens" \
  "$staging_directory/analysis/assets/svinja3/credits"

cp \
  "$repository_root/rewrite/web/index.html" \
  "$repository_root/rewrite/web/styles.css" \
  "$repository_root/rewrite/web/app.js" \
  "$repository_root/rewrite/web/engine.mjs" \
  "$staging_directory/rewrite/web/"

cp "$repository_root"/rewrite/games/*.json "$staging_directory/rewrite/games/"

for game in svinja svinja2 svinja3; do
  cp \
    "$repository_root/analysis/assets/$game/icon.png" \
    "$staging_directory/analysis/assets/$game/icon.png"

  find "$repository_root/analysis/assets/$game/screens" \
    -maxdepth 1 -type f -name '*.png' ! -name 'contact-sheet.png' \
    -exec cp {} "$staging_directory/analysis/assets/$game/screens/" \;
done

cp \
  "$repository_root/analysis/assets/svinja2/intro.gif" \
  "$staging_directory/analysis/assets/svinja2/intro.gif"

for credit_number in 01 02 03 04 05 06 07; do
  find "$repository_root/analysis/assets/svinja3/credits" \
    -maxdepth 1 -type f -name "$credit_number-*.png" \
    -exec cp {} "$staging_directory/analysis/assets/svinja3/credits/" \;
done

cp \
  "$repository_root/pages/index.html" \
  "$repository_root/pages/404.html" \
  "$staging_directory/"

rm -rf -- "$output_directory"
mv -- "$staging_directory" "$output_directory"
trap - EXIT HUP INT TERM

file_count=$(find "$output_directory" -type f | wc -l)
size=$(du -sh "$output_directory" | cut -f1)
echo "GitHub Pages paket je spreman: $output_directory ($file_count fajlova, $size)"
