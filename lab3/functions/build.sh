#!/bin/sh
# збирає каталоги з кодом і залежностями, які Terraform пакує в zip
set -eu
cd "$(dirname "$0")"

for name in processor; do
  rm -rf "build/$name"
  mkdir -p "build/$name"
  python3 -m pip install --quiet --disable-pip-version-check \
    -r "$name/requirements.txt" -t "build/$name"
  cp "$name"/*.py "$name"/*.pem "build/$name/"
  find "build/$name" -name __pycache__ -type d -prune -exec rm -rf {} +
done
echo "Готово: functions/build/"
