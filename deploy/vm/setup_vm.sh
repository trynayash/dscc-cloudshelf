#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Turns a fresh Ubuntu/Debian VM into a CloudShelf web server  ->  IaaS
# Works the same on AWS EC2, Azure VM and Google Compute Engine.
#
#   Nginx (port 80, reverse proxy)  ->  Gunicorn (port 8000)  ->  Flask app
#   Files: /var/lib/cloudshelf/uploads   Records: /var/lib/cloudshelf/cloudshelf.db
#
# Usage (on the VM):  sudo bash setup_vm.sh /path/to/app
# ---------------------------------------------------------------------------
set -euo pipefail

SRC="${1:-$HOME/app}"
APP_DIR=/opt/cloudshelf
DATA_DIR=/var/lib/cloudshelf

if [ "$(id -u)" -ne 0 ]; then echo "Run with sudo"; exit 1; fi
if [ ! -f "$SRC/main.py" ]; then echo "Can't find main.py in $SRC"; exit 1; fi

echo "==> 1/5 Installing Python and Nginx"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip nginx

echo "==> 2/5 Copying the app to $APP_DIR"
id cloudshelf >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin cloudshelf
mkdir -p "$APP_DIR" "$DATA_DIR/uploads"
cp -r "$SRC"/. "$APP_DIR"/
chown -R cloudshelf:cloudshelf "$DATA_DIR"

echo "==> 3/5 Creating a virtualenv and installing requirements"
python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

if [ ! -f /etc/cloudshelf.env ]; then
  cat > /etc/cloudshelf.env <<EOF
STORAGE_BACKEND=local
DB_BACKEND=sqlite
UPLOAD_DIR=$DATA_DIR/uploads
SQLITE_PATH=$DATA_DIR/cloudshelf.db
SECRET_KEY=$(head -c 24 /dev/urandom | base64)
TRUST_PROXY=1
# Uncomment to ask for a password:
# APP_PASSWORD=choose-one
EOF
fi

echo "==> 4/5 Registering the systemd service (starts on boot, restarts on crash)"
cat > /etc/systemd/system/cloudshelf.service <<EOF
[Unit]
Description=CloudShelf web app (Gunicorn)
After=network.target

[Service]
User=cloudshelf
WorkingDirectory=$APP_DIR
EnvironmentFile=/etc/cloudshelf.env
ExecStart=$APP_DIR/venv/bin/gunicorn -w 2 -b 127.0.0.1:8000 main:app
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now cloudshelf
systemctl restart cloudshelf

echo "==> 5/5 Configuring Nginx as a reverse proxy on port 80"
cat > /etc/nginx/sites-available/cloudshelf <<'EOF'
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    client_max_body_size 12M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/cloudshelf /etc/nginx/sites-enabled/cloudshelf
nginx -t
systemctl enable nginx
systemctl reload nginx

sleep 2
if curl -fsS http://127.0.0.1/health >/dev/null; then
  PUBLIC_IP="$(curl -fsS --max-time 5 https://checkip.amazonaws.com 2>/dev/null || echo '<public-ip>')"
  echo
  echo "CloudShelf is running. Open:  http://$PUBLIC_IP/"
else
  echo "Something went wrong. Check:  sudo journalctl -u cloudshelf -n 50"
  exit 1
fi
