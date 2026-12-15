#!/bin/sh
# Збирає каталоги з кодом і залежностями, які Terraform пакує в zip.
set -eu
cd "$(dirname "$0")"

for name in processor history upload; do
  rm -rf "build/$name"
  mkdir -p "build/$name"
  python3 -m pip install --quiet --disable-pip-version-check \
    -r common/requirements.txt -t "build/$name"
  # спільний код роботи з базою та код самої функції
  cp common/*.py common/rds-ca.pem "$name"/*.py "build/$name/"
  find "build/$name" -name __pycache__ -type d -prune -exec rm -rf {} +
done
echo "Готово: functions/build/"
