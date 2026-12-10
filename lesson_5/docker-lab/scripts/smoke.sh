#!/usr/bin/env bash
set -euo pipefail
IMAGE="${1:-launch-control:step5}"
NAME="smoke-$$"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$NAME" -p 8000:8000 -e ADMIN_TOKEN=smoke-test-token "$IMAGE" >/dev/null

for i in $(seq 1 10); do
  if curl -sf http://localhost:8000/health >/dev/null; then
    echo "OK: /health -> 200"
    STATUS=$(docker inspect "$NAME" --format='{{.State.Health.Status}}')
    [ "$STATUS" = "healthy" ] && echo "OK: healthcheck=$STATUS" || { echo "FAIL: healthcheck=$STATUS"; exit 1; }
    exit 0
  fi
  sleep 1
done
echo "FAIL: /health не ответил за 10 s"
exit 1
