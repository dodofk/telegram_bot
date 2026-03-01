#!/bin/bash
# Start the Telegram bot

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Activate virtual environment
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

# Check for token
if [ ! -f "data/config.json" ] && [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo "❌ Error: No token found!"
    echo "Run ./setup.sh first or set TELEGRAM_BOT_TOKEN"
    exit 1
fi

echo "🤖 Starting Telegram Research Bot..."
python3 bot.py
