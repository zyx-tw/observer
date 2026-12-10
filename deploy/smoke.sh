#!/usr/bin/env bash
# The release bundle as deployed: copy /release out of the image, check it
# holds the package and the page, and that the Python compiles. The models need
# the GPU host, so the server itself is checked by the deploy's health check.
set -euo pipefail
image=${1:-ghcr.io/zyx-tw/observer:ci}
dir=$(mktemp -d)
cid=$(docker create "$image" /none)
docker cp "$cid:/release/." "$dir/"
docker rm "$cid" >/dev/null
test -s "$dir/requirements.txt"
test -s "$dir/observer/app.py"
test -s "$dir/observer/auth-key.json"
test -s "$dir/web/index.html"
test -s "$dir/web/view.js"
docker run --rm -v "$dir:/app:ro" python:3.12-slim python -c "import ast, pathlib; [ast.parse(p.read_text(), str(p)) for p in pathlib.Path('/app/observer').rglob('*.py')]"
echo "smoke passed"
