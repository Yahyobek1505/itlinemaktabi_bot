#!/bin/bash
# Serverda bir marta ishga tushiriladi:  bash ~/itlinemaktabi_bot/deploy/setup.sh
set -e
APP=/home/deploy/itlinemaktabi_bot
cd "$APP"

echo "==> 1/4 Virtual muhit va kutubxonalar"
python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt

echo "==> 2/4 .env himoyasi"
[ -f .env ] || { echo "XATO: .env fayli topilmadi"; exit 1; }
chmod 600 .env

echo "==> 3/4 Avtomatik ishga tushish (systemd)"
sudo cp deploy/itlinemaktabi-bot.service /etc/systemd/system/itlinemaktabi-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now itlinemaktabi-bot

echo "==> 4/4 Kunlik zaxira nusxa (har kuni 03:10)"
chmod +x deploy/backup.sh
( crontab -l 2>/dev/null | grep -v itlinemaktabi_bot/deploy/backup.sh || true
  echo "10 3 * * * $APP/deploy/backup.sh" ) | crontab -

sleep 3
sudo systemctl --no-pager status itlinemaktabi-bot | head -n 5
echo "TAYYOR. Loglarni ko'rish: sudo journalctl -u itlinemaktabi-bot -f"
