#!/bin/bash
# Install systemd service for auto-start

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER=$(whoami)

# Create service file
SERVICE_FILE="/tmp/tg-research-bot.service"

cat > "$SERVICE_FILE" << EOF
[Unit]
Description=Telegram Research Bot
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$SCRIPT_DIR
Environment=PATH=$SCRIPT_DIR/.venv/bin:/usr/local/bin:/usr/bin:/bin
Environment=TELEGRAM_BOT_TOKEN_FILE=$SCRIPT_DIR/data/config.json
ExecStart=$SCRIPT_DIR/.venv/bin/python $SCRIPT_DIR/bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

echo "📋 Installing systemd service..."
sudo cp "$SERVICE_FILE" /etc/systemd/system/tg-research-bot.service
sudo systemctl daemon-reload
sudo systemctl enable tg-research-bot.service

echo ""
echo "✅ Service installed!"
echo ""
echo "Commands:"
echo "  sudo systemctl start tg-research-bot    # Start now"
echo "  sudo systemctl stop tg-research-bot     # Stop"
echo "  sudo systemctl status tg-research-bot   # Check status"
echo "  sudo journalctl -u tg-research-bot -f   # View logs"
