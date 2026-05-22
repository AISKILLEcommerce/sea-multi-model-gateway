#!/usr/bin/env bash
set -euo pipefail

echo "=== SEA Multi-Model API Gateway deploy ==="

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is not installed. Install Docker first."
  exit 1
fi

if docker compose version >/dev/null 2>&1; then
  DC=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  DC=(docker-compose)
else
  echo "docker compose plugin not found."
  exit 1
fi

mkdir -p /opt/token-platform/key-manager/data

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from template. Edit it before continuing."
  exit 0
fi

"${DC[@]}" build
"${DC[@]}" up -d

echo
echo "Deployment complete."
"${DC[@]}" ps

