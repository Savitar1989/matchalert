#!/bin/bash
# install.sh - Automatikus telepítő szkript

echo "🏈 Telegram Foci Értesítő Bot telepítése"
echo "======================================="

# Python és pip ellenőrzése
if ! command -v python3 &> /dev/null; then
    echo "❌ Python3 nem található. Telepítsd először a Python3-at!"
    exit 1
fi

if ! command -v pip3 &> /dev/null; then
    echo "❌ pip3 nem található. Telepítsd először a pip3-at!"
    exit 1
fi

# Virtuális környezet létrehozása
echo "📦 Virtuális környezet létrehozása..."
python3 -m venv football_bot_env
source football_bot_env/bin/activate

# Függőségek telepítése
echo "📦 Függőségek telepítése..."
pip install --upgrade pip
pip install python-telegram-bot==20.7
pip install aiohttp==3.9.1
pip install beautifulsoup4==4.12.2
pip install lxml

# Mappák létrehozása
echo "📁 Mappák létrehozása..."
mkdir -p data
mkdir -p logs
mkdir -p backups

# Konfigurációs fájl létrehozása
echo "⚙️ Konfiguráció beállítása..."

cat > .env << EOL
# Telegram Bot Token (kötelező)
TELEGRAM_BOT_TOKEN=your_telegram_bot_token_here

# Football API kulcsok (opcionális, de javasolt)
API_FOOTBALL_KEY=your_api_football_key_here
FOOTBALL_DATA_KEY=your_football_data_key_here
SPORTMONKS_KEY=your_sportmonks_key_here

# Adatbázis konfiguráció
DATABASE_FILE=data/football_bot.db

# Logging konfiguráció
LOG_LEVEL=INFO
LOG_FILE=logs/football_bot.log

# Bot beállítások
SCRAPING_INTERVAL=30
MAX_NOTIFICATIONS_PER_HOUR=10
EOL

# Systemd service fájl létrehozása
echo "🔧 Systemd service létrehozása..."

sudo tee /etc/systemd/system/football-bot.service > /dev/null << EOL
[Unit]
Description=Telegram Football Notification Bot
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$PWD
Environment=PATH=$PWD/football_bot_env/bin
ExecStart=$PWD/football_bot_env/bin/python $PWD/football_bot.py
Restart=always
RestartSec=10
EnvironmentFile=$PWD/.env

# Logging
StandardOutput=journal
StandardError=journal
SyslogIdentifier=football-bot

# Security beállítások
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$PWD/data $PWD/logs

[Install]
WantedBy=multi-user.target
EOL

# Logrotate konfiguráció
echo "📋 Log rotáció beállítása..."

sudo tee /etc/logrotate.d/football-bot > /dev/null << EOL
$PWD/logs/*.log {
    daily
    missingok
    rotate 7
    compress
    delaycompress
    notifempty
    copytruncate
    su $USER $USER
}
EOL

# Backup szkript létrehozása
cat > backup.sh << 'EOL'
#!/bin/bash
# Adatbázis biztonsági mentése

BACKUP_DIR="backups"
DATE=$(date +%Y%m%d_%H%M%S)
DB_FILE="data/football_bot.db"

if [ -f "$DB_FILE" ]; then
    cp "$DB_FILE" "$BACKUP_DIR/football_bot_$DATE.db"
    echo "✅ Biztonsági mentés létrehozva: $BACKUP_DIR/football_bot_$DATE.db"
    
    # 7 napnál régebbi backupok törlése
    find "$BACKUP_DIR" -name "football_bot_*.db" -mtime +7 -delete
else
    echo "❌ Adatbázis fájl nem található: $DB_FILE"
fi
EOL

chmod +x backup.sh

# Crontab bejegyzés a backup-hoz
echo "⏰ Automatikus backup beállítása..."
(crontab -l 2>/dev/null; echo "0 2 * * * $PWD/backup.sh") | crontab -

echo ""
echo "✅ Telepítés befejezve!"
echo ""
echo "📋 Következő lépések:"
echo "1. Szerkeszd a .env fájlt és add meg a Telegram bot tokent:"
echo "   nano .env"
echo ""
echo "2. (Opcionális) Add meg a Football API kulcsokat a .env fájlban"
echo ""
echo "3. Indítsd el a bot-ot:"
echo "   sudo systemctl enable football-bot"
echo "   sudo systemctl start football-bot"
echo ""
echo "4. Ellenőrizd a státuszt:"
echo "   sudo systemctl status football-bot"
echo ""
echo "5. Naplók megtekintése:"
echo "   sudo journalctl -u football-bot -f"
echo ""
echo "6. Bot leállítása:"
echo "   sudo systemctl stop football-bot"
echo ""

# start.sh - Fejlesztői indító szkript
cat > start.sh << 'EOL'
#!/bin/bash
# Fejlesztői indító szkript

# .env fájl betöltése
if [ -f .env ]; then
    export $(cat .env | grep -v '#' | xargs)
fi

# Virtuális környezet aktiválása
source football_bot_env/bin/activate

# Bot indítása
python football_bot.py
EOL

chmod +x start.sh

# stop.sh - Leállító szkript  
cat > stop.sh << 'EOL'
#!/bin/bash
# Bot leállítása

if sudo systemctl is-active --quiet football-bot; then
    sudo systemctl stop football-bot
    echo "✅ Bot leállítva"
else
    echo "ℹ️ Bot nem fut"
fi

# Fejlesztői módban futó process-ek keresése
PIDS=$(pgrep -f "python.*football_bot.py")
if [ ! -z "$PIDS" ]; then
    echo "🔍 Fejlesztői folyamatok leállítása..."
    kill $PIDS
    echo "✅ Folyamatok leállítva"
fi
EOL

chmod +x stop.sh

# logs.sh - Log megtekintő szkript
cat > logs.sh << 'EOL'
#!/bin/bash
# Log fájlok megtekintése

if [ "$1" = "follow" ] || [ "$1" = "-f" ]; then
    echo "📋 Élő naplók (Ctrl+C a kilépéshez):"
    sudo journalctl -u football-bot -f
elif [ "$1" = "errors" ] || [ "$1" = "-e" ]; then
    echo "❌ Hibák az utóbbi 24 órában:"
    sudo journalctl -u football-bot --since "24 hours ago" -p err
else
    echo "📋 Utolsó 50 log bejegyzés:"
    sudo journalctl -u football-bot -n 50
fi
EOL

chmod +x logs.sh

# status.sh - Státusz ellenőrző szkript
cat > status.sh << 'EOL'
#!/bin/bash
# Bot státusz ellenőrzése

echo "🤖 Football Bot Státusz"
echo "======================"

# Systemd service státusza
if sudo systemctl is-active --quiet football-bot; then
    echo "✅ Service: AKTÍV"
    UPTIME=$(sudo systemctl show football-bot --property=ActiveEnterTimestamp --value)
    echo "⏰ Indítva: $UPTIME"
else
    echo "❌ Service: NEM AKTÍV"
fi

# Adatbázis ellenőrzése
if [ -f "data/football_bot.db" ]; then
    SIZE=$(stat -f%z data/football_bot.db 2>/dev/null || stat -c%s data/football_bot.db 2>/dev/null)
    echo "💾 Adatbázis: ${SIZE} bytes"
else
    echo "❌ Adatbázis: NEM TALÁLHATÓ"
fi

# Log fájl ellenőrzése
if [ -f "logs/football_bot.log" ]; then
    LINES=$(wc -l < logs/football_bot.log)
    echo "📋 Log sorok: ${LINES}"
    echo "🕐 Utolsó log:"
    tail -1 logs/football_bot.log
else
    echo "📋 Log fájl: nincs"
fi

# Memória használat
if pgrep -f "python.*football_bot.py" > /dev/null; then
    MEM=$(ps -o pid,pcpu,pmem,args -C python | grep football_bot.py | awk '{print $3}')
    echo "🧠 Memória használat: ${MEM}%"
fi

echo ""
echo "🔧 Hasznos parancsok:"
echo "./logs.sh -f    # Élő naplók"
echo "./stop.sh       # Bot leállítása"
echo "./backup.sh     # Manuális backup"
EOL

chmod +x status.sh

echo "🛠️ Kiegészítő szkriptek létrehozva:"
echo "   ./start.sh   - Bot indítása (fejlesztői mód)"
echo "   ./stop.sh    - Bot leállítása"
echo "   ./status.sh  - Státusz ellenőrzése"
echo "   ./logs.sh    - Naplók megtekintése"
echo "   ./backup.sh  - Adatbázis mentése"
