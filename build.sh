#!/usr/bin/env bash
# Build the Lambda deployment package: dist/spend-tracker-lambda.zip
# Runtime: Python 3.12, architecture x86_64. Handler: app.handler.lambda_handler
# The zip must stay under 50 MB so it can be uploaded straight from the Lambda console.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build dist && mkdir -p build dist
PLATFORM=(--platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 --implementation cp --python-version 3.12 --only-binary=:all:)
python3 -m pip install -r requirements.txt -t build --quiet "${PLATFORM[@]}"
python3 -m pip install -r requirements-nlp.txt -t build --quiet --no-deps "${PLATFORM[@]}"
cp -r app scripts sql build/
# Parts of the libraries the app never imports (tests, converters, type stubs).
rm -rf build/onnxruntime/{tools,transformers,quantization,datasets} build/numpy/{f2py,_pyinstaller,testing/_private} \
       build/numpy/*/tests build/numpy/tests build/bin
find build -name "__pycache__" -type d -prune -exec rm -rf {} +
find build -name "*.pyi" -delete
(cd build && zip -qr9 ../dist/spend-tracker-lambda.zip .)
SIZE=$(stat -c %s dist/spend-tracker-lambda.zip)
echo "Built dist/spend-tracker-lambda.zip ($(du -h dist/spend-tracker-lambda.zip | cut -f1))"
if [ "$SIZE" -ge 50000000 ]; then echo "ERROR: over 50 MB; the console upload will fail" >&2; exit 1; fi
