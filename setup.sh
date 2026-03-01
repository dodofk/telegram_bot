#!/bin/bash
# Setup script for Telegram Research Bot

set -e

echo "🤖 Setting up Telegram Research Bot..."

# Check if running on the target server
if [ "$(hostname)" != "ashlee" ]; then
    echo "⚠️  Warning: This script should run on the server (ashlee)"
    read -p "Continue anyway? (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Create virtual environment
echo "📦 Creating virtual environment..."
if command -v uv &> /dev/null; then
    uv venv
    source .venv/bin/activate
    uv pip install -r requirements.txt
else
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
fi

# Create data directories
mkdir -p data/logs

# Check for token
if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo ""
    echo "⚠️  TELEGRAM_BOT_TOKEN not set!"
    echo ""
    echo "To get a token:"
    echo "1. Message @BotFather on Telegram"
    echo "2. Create a new bot with /newbot"
    echo "3. Copy the token"
    echo ""
    read -p "Enter your bot token: " token
    echo ""

    # Save to config
    echo "{\"token\": \"$token\"}" > data/config.json
    echo "✅ Token saved to data/config.json"
else
    echo "{\"token\": \"$TELEGRAM_BOT_TOKEN\"}" > data/config.json
    echo "✅ Token saved from environment variable"
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "To start the bot:"
echo "  ./start.sh"
echo ""
echo "To run as a service:"
echo "  sudo ./install_service.sh"
