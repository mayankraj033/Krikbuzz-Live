#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if ! docker info >/dev/null 2>&1; then
    open -a Docker
    for i in {1..60}; do
        docker info >/dev/null 2>&1 && break
        sleep 2
    done
fi
export KRIK_PORT="${KRIK_PORT:-8092}"
docker compose -f compose.yaml -f compose.ai.yaml up -d --build
url="http://localhost:$KRIK_PORT"
for i in {1..60}; do
    if curl -fsS "$url/api/health" >/dev/null 2>&1; then
        echo "Open $url"
        open "$url"
        exit 0
    fi
    sleep 2
done
echo 'Startup took longer than expected. Check docker compose logs api.'
exit 1
