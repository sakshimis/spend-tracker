#!/usr/bin/env bash
# Build the Lambda deployment package: dist/spend-tracker-lambda.zip
# Runtime: Python 3.12, architecture x86_64. Handler: app.handler.lambda_handler
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build dist && mkdir -p build dist
python3 -m pip install -r requirements.txt -t build --quiet \
  --platform manylinux2014_x86_64 --implementation cp --python-version 3.12 --only-binary=:all:
cp -r app scripts sql build/
find build -name "__pycache__" -type d -prune -exec rm -rf {} +
(cd build && zip -qr ../dist/spend-tracker-lambda.zip .)
echo "Built dist/spend-tracker-lambda.zip ($(du -h dist/spend-tracker-lambda.zip | cut -f1))"
