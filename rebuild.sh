#!/bin/bash
# Rebuild the image without cache and restart only this project's container.
# Other Docker projects on the machine, their images and volumes are left alone.

set -e

echo "🔨 Building Docker image (no cache)..."
docker compose build --no-cache

echo "🚀 Restarting the bot..."
docker compose up -d

echo "✅ Done! Bot restarted with fresh build."
