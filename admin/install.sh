#!/bin/bash
# Installs or updates the dashboard of yasamannozari.com. Run it as root on the server:
#   bash install.sh
# Running it again is safe: content, photos, versions and the password are kept.
#   bash install.sh --new-password   also sets a new password
set -u
DOMAIN=yasamannozari.com
PORT=8791
APP=/opt/yasi-admin
DATA=/var/lib/yasi-admin
CONF=/etc/yasi-admin.env
USER_NAME=yasi-admin
HERE=$(cd "$(dirname "$0")" && pwd)

stop() {
  echo
  echo "STOP: $1"
  echo "Please send everything in this window to Claude."
  exit 1
}

details() {
  echo "--- details ---"
  ss -ltnp 2>/dev/null | grep -E ':(80|443) '
  command -v docker >/dev/null && docker ps --format '{{.Names}} {{.Image}} {{.Ports}}'
  command -v nginx >/dev/null && nginx -T 2>/dev/null | grep -E '^# configuration file|server_name|listen |root |proxy_pass'
  [ -f /etc/caddy/Caddyfile ] && grep -vE '^\s*#|basic_?auth|\$2[aby]\$' /etc/caddy/Caddyfile | head -60
  echo "--- end of details ---"
}

[ "$(id -u)" = 0 ] || stop "run this as root"
command -v systemctl >/dev/null || stop "systemd was not found"

# 1. The site's folder
SITE=""
[ -f "$CONF" ] && SITE=$(sed -n 's/^YASI_SITE="\(.*\)"$/\1/p' "$CONF")
if [ -z "$SITE" ]; then
  mapfile -t FOUND < <(find / \( -path /proc -o -path /sys -o -path "$HERE" -o -path '/var/lib/docker/overlay2' \) -prune -o -name making-waves.html -print 2>/dev/null)
  if [ "${#FOUND[@]}" -ne 1 ]; then
    printf '%s\n' "${FOUND[@]}"
    stop "expected one site folder, found ${#FOUND[@]}"
  fi
  SITE=$(realpath "$(dirname "${FOUND[0]}")")
fi
[ -f "$SITE/index.html" ] && [ -f "$SITE/styles.css" ] || stop "$SITE does not look like the site's folder"
echo "Site folder: $SITE"

# 2. What the dashboard needs
if ! /usr/bin/python3 -c 'from PIL import Image, ImageCms, features; assert features.check("webp")' 2>/dev/null; then
  echo "Installing Python packages..."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q >/dev/null 2>&1
  apt-get install -y -q python3 python3-pil >/tmp/yasi-admin-apt.log 2>&1 || { tail -20 /tmp/yasi-admin-apt.log; stop "the packages could not be installed"; }
  /usr/bin/python3 -c 'from PIL import Image, ImageCms, features; assert features.check("webp")' || stop "the photo library does not work"
fi

# 3. A backup of the whole site, the first time only
if [ ! -f "$DATA/published.json" ]; then
  BACKUP=/root/site-backup-before-dashboard-$(date +%F-%H%M%S).tar.gz
  tar -czf "$BACKUP" -C "$SITE" . || stop "the backup failed"
  echo "Backup: $BACKUP"
fi

# 4. The program, under a user of its own that can only write to the site and its data
id "$USER_NAME" >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --no-create-home --shell /usr/sbin/nologin "$USER_NAME" || stop "the user could not be created"
rm -rf "$APP.new"
mkdir -p "$APP.new" "$DATA"
cp -r "$HERE/app" "$HERE/static" "$HERE/seed-content.json" "$HERE/seed-manifest.json" "$APP.new/" || stop "copying failed"

cat > "$APP.new/nginx.conf" <<EOF
location = /admin { return 301 /admin/; }
location ^~ /admin/ {
    proxy_pass http://127.0.0.1:$PORT;
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_read_timeout 180s;
    client_max_body_size 45m;
}
EOF
cat > "$APP.new/apache.conf" <<EOF
RedirectMatch 301 ^/admin\$ /admin/
ProxyPass "/admin/" "http://127.0.0.1:$PORT/admin/" timeout=180
RequestHeader set X-Real-IP "expr=%{REMOTE_ADDR}"
EOF
cat > "$APP.new/caddy.conf" <<EOF
redir /admin /admin/ 301
handle /admin/* {
    reverse_proxy 127.0.0.1:$PORT {
        header_up X-Real-IP {remote_host}
    }
}
EOF
chown -R root:root "$APP.new"
chmod -R u=rwX,go=rX "$APP.new"
rm -rf "$APP.old"
[ -d "$APP" ] && mv "$APP" "$APP.old"
mv "$APP.new" "$APP"
rm -rf "$APP.old"

# Only the folder itself changes owner: that is enough to add and replace pages, and
# leaves anything else inside it alone.
chown -R "$USER_NAME" "$DATA" && chown "$USER_NAME" "$SITE" || stop "the folder's owner could not be changed"
[ -d "$SITE/uploads" ] && chown -R "$USER_NAME" "$SITE/uploads"
chmod 700 "$DATA"
printf 'YASI_SITE="%s"\nYASI_DATA="%s"\nYASI_PORT="%s"\n' "$SITE" "$DATA" "$PORT" > "$CONF"

as_app() {
  runuser -u "$USER_NAME" -- env YASI_SITE="$SITE" YASI_DATA="$DATA" PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 "$APP/app/server.py" "$@"
}
runuser -u "$USER_NAME" -- test -w "$SITE" || stop "the dashboard's user cannot reach $SITE"
as_app seed "$APP/seed-content.json" "$APP/seed-manifest.json" || stop "the content could not be loaded"

# 5. The service
cat > /etc/systemd/system/yasi-admin.service <<EOF
[Unit]
Description=Dashboard of $DOMAIN
After=network.target

[Service]
User=$USER_NAME
EnvironmentFile=$CONF
Environment=PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $APP/app/server.py serve
Restart=always
RestartSec=2
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths="$SITE" "$DATA"
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable yasi-admin >/dev/null 2>&1
systemctl restart yasi-admin

healthy() { curl -fsS -m 10 "$@" 2>/dev/null | grep -q '"yasi-admin"'; }
for _ in 1 2 3 4 5 6 7 8 9 10; do
  healthy "http://127.0.0.1:$PORT/admin/api/health" && break
  sleep 1
done
healthy "http://127.0.0.1:$PORT/admin/api/health" || { journalctl -u yasi-admin -n 30 --no-pager; stop "the dashboard did not start"; }
echo "Dashboard is running"

# 6. The web server
/usr/bin/python3 "$HERE/webserver.py" "$SITE" "$DOMAIN" "$APP" || { details; stop "the web server is not set up yet (the site itself still works)"; }
sleep 1
if healthy "https://$DOMAIN/admin/api/health"; then
  echo "https://$DOMAIN/admin/ answers"
else
  curl -sS -m 10 -o /dev/null -w 'answer from the site: %{http_code}\n' "https://$DOMAIN/admin/api/health"
  details
  stop "the dashboard runs, but https://$DOMAIN/admin/ does not reach it yet"
fi

# 7. The password
PASSWORD=""
if [ "${1:-}" = "--new-password" ] || ! as_app has-password; then
  PASSWORD=$(as_app new-password) || stop "the password could not be set"
fi
echo
echo "DONE"
echo "Address:  https://$DOMAIN/admin/"
if [ -n "$PASSWORD" ]; then
  echo "Password: $PASSWORD"
  echo "Keep this password safe. Do not send it to anyone, Claude included."
else
  echo "The password has not changed."
fi
