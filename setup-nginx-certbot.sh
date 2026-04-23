#!/usr/bin/env bash
# setup-nginx-certbot.sh
# Installs NGINX + Certbot, obtains a Let's Encrypt TLS certificate, and
# configures NGINX to reverse-proxy the CCO Docker Compose stack.
#
# Usage:
#   sudo ./setup-nginx-certbot.sh -d example.com -e admin@example.com [OPTIONS]
#
# Required:
#   -d, --domain      Primary domain (e.g. app.example.com)
#   -e, --email       Email for Let's Encrypt expiry notices
#
# Optional:
#   -w, --www         Also cover www.<domain>  (default: off)
#   -p, --port        Docker frontend host port (default: 3000)
#       --staging     Use Let's Encrypt staging CA (for testing; no rate-limits)
#       --skip-cert   Configure NGINX only — skip Certbot (useful when cert exists)

set -euo pipefail

# ─── Colours ──────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${CYAN}[INFO]${NC}  $*"; }
success() { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
die()     { echo -e "${RED}[ERROR]${NC} $*" >&2; exit 1; }

# ─── Defaults ─────────────────────────────────────────────────────────────────
DOMAIN=""
EMAIL=""
INCLUDE_WWW=false
FRONTEND_PORT=3000
STAGING=false
SKIP_CERT=false

# ─── Argument parsing ─────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    -d|--domain)   DOMAIN="$2";        shift 2 ;;
    -e|--email)    EMAIL="$2";         shift 2 ;;
    -w|--www)      INCLUDE_WWW=true;   shift   ;;
    -p|--port)     FRONTEND_PORT="$2"; shift 2 ;;
    --staging)     STAGING=true;       shift   ;;
    --skip-cert)   SKIP_CERT=true;     shift   ;;
    *) die "Unknown argument: $1. Run with --help for usage." ;;
  esac
done

[[ -z "$DOMAIN" ]]          && die "Domain is required. Use -d <domain>"
[[ "$SKIP_CERT" == false && -z "$EMAIL" ]] && die "Email is required for Certbot. Use -e <email>"
[[ "$EUID" -ne 0 ]]         && die "Please run as root or with sudo."

# ─── Derived values ───────────────────────────────────────────────────────────
DOMAINS=(-d "$DOMAIN")
SERVER_NAME="$DOMAIN"
$INCLUDE_WWW && { DOMAINS+=(-d "www.$DOMAIN"); SERVER_NAME="$DOMAIN www.$DOMAIN"; }

NGINX_CONF="/etc/nginx/sites-available/cco"
NGINX_LINK="/etc/nginx/sites-enabled/cco"
WEBROOT="/var/www/certbot"
CERT_PATH="/etc/letsencrypt/live/$DOMAIN"
STAGING_FLAG=""
$STAGING && STAGING_FLAG="--staging"

# ─── 1. Detect OS ─────────────────────────────────────────────────────────────
info "Detecting OS..."
if [[ -f /etc/os-release ]]; then
  . /etc/os-release
  OS_ID="${ID:-unknown}"
  OS_LIKE="${ID_LIKE:-}"
else
  OS_ID="unknown"
  OS_LIKE=""
fi

case "$OS_ID" in
  ubuntu|debian|linuxmint|pop)   PKG_MGR="apt" ;;
  amzn)
    PKG_MGR="yum"
    # Amazon Linux 2023 uses dnf
    command -v dnf &>/dev/null && PKG_MGR="dnf"
    ;;
  centos|rhel|fedora|rocky|almalinux)
    PKG_MGR="dnf"
    command -v dnf &>/dev/null || PKG_MGR="yum"
    ;;
  *)
    # Fall back to ID_LIKE
    if echo "$OS_LIKE" | grep -qi "debian"; then PKG_MGR="apt"
    elif echo "$OS_LIKE" | grep -qi "rhel\|fedora"; then PKG_MGR="dnf"
    else die "Unsupported OS: $OS_ID. Supported: Ubuntu/Debian, CentOS/RHEL/Amazon Linux."
    fi
    ;;
esac
success "OS: $OS_ID  |  Package manager: $PKG_MGR"

# ─── 2. Install NGINX + Certbot ───────────────────────────────────────────────
install_packages_apt() {
  info "Updating apt cache..."
  apt-get update -qq
  info "Installing nginx, certbot, python3-certbot-nginx..."
  apt-get install -y -qq nginx certbot python3-certbot-nginx
}

install_packages_dnf_yum() {
  local mgr="$1"
  info "Installing EPEL (needed for certbot on RHEL/CentOS/Amazon)..."
  $mgr install -y epel-release 2>/dev/null || true   # Amazon Linux 2023 has it built-in

  info "Installing nginx, certbot, python3-certbot-nginx..."
  $mgr install -y nginx certbot python3-certbot-nginx
}

info "Installing packages..."
case "$PKG_MGR" in
  apt)         install_packages_apt ;;
  dnf|yum)     install_packages_dnf_yum "$PKG_MGR" ;;
esac
success "Packages installed."

# ─── 3. Enable + start NGINX ──────────────────────────────────────────────────
info "Enabling and starting nginx..."
systemctl enable --now nginx
# Ensure sites-enabled exists (some distros don't have it by default)
mkdir -p /etc/nginx/sites-available /etc/nginx/sites-enabled

# Add include directive to nginx.conf if missing (RHEL-family skips this)
if ! grep -q "sites-enabled" /etc/nginx/nginx.conf; then
  info "Adding sites-enabled include to /etc/nginx/nginx.conf..."
  # Insert before the closing brace of the http block
  sed -i '/^http {/a\    include /etc/nginx/sites-enabled/*;' /etc/nginx/nginx.conf
fi

# ─── 4. Prepare webroot for ACME http-01 challenge ───────────────────────────
mkdir -p "$WEBROOT"
chown -R www-data:www-data "$WEBROOT" 2>/dev/null || chown -R nginx:nginx "$WEBROOT" 2>/dev/null || true

# ─── 5. Write initial HTTP-only config (required for certbot challenge) ───────
info "Writing temporary HTTP-only nginx config for ACME challenge..."
cat > "$NGINX_CONF" <<EOF
server {
    listen 80;
    server_name $SERVER_NAME;

    # Let's Encrypt ACME challenge
    location /.well-known/acme-challenge/ {
        root $WEBROOT;
    }

    # Temporarily serve a 200 so Certbot can verify the domain
    location / {
        return 200 "Certbot setup in progress";
        add_header Content-Type text/plain;
    }
}
EOF

ln -sf "$NGINX_CONF" "$NGINX_LINK"
nginx -t && systemctl reload nginx
success "Temporary HTTP config active."

# ─── 6. Obtain TLS certificate ────────────────────────────────────────────────
if [[ "$SKIP_CERT" == false ]]; then
  if [[ -f "$CERT_PATH/fullchain.pem" ]]; then
    warn "Certificate already exists at $CERT_PATH — skipping issuance."
    warn "To force renewal: certbot renew --force-renewal -d $DOMAIN"
  else
    info "Requesting Let's Encrypt certificate for: $DOMAIN${INCLUDE_WWW:+ www.$DOMAIN}..."
    certbot certonly \
      --webroot \
      --webroot-path "$WEBROOT" \
      --non-interactive \
      --agree-tos \
      --email "$EMAIL" \
      $STAGING_FLAG \
      "${DOMAINS[@]}"
    success "Certificate issued."
  fi

  # Ensure Certbot's recommended TLS params are present
  if [[ ! -f /etc/letsencrypt/options-ssl-nginx.conf ]]; then
    info "Downloading recommended TLS options from Certbot..."
    curl -fsSL https://raw.githubusercontent.com/certbot/certbot/master/certbot-nginx/certbot_nginx/_internal/tls_configs/options-ssl-nginx.conf \
      -o /etc/letsencrypt/options-ssl-nginx.conf
  fi
  if [[ ! -f /etc/letsencrypt/ssl-dhparams.pem ]]; then
    info "Generating DH params (2048-bit, ~30 s)..."
    openssl dhparam -out /etc/letsencrypt/ssl-dhparams.pem 2048
  fi
else
  warn "--skip-cert passed; skipping certificate issuance."
fi

# ─── 7. Write production NGINX config ────────────────────────────────────────
info "Writing production NGINX config..."

if [[ "$SKIP_CERT" == false && -f "$CERT_PATH/fullchain.pem" ]]; then
  # Full HTTPS config
  cat > "$NGINX_CONF" <<EOF
# CCO Platform — generated by setup-nginx-certbot.sh
# Proxy target: Docker frontend on 127.0.0.1:${FRONTEND_PORT}
# The frontend container's internal Nginx handles /v1/ → backend:5000

# ── HTTP → HTTPS redirect ────────────────────────────────────────────────────
server {
    listen 80;
    server_name $SERVER_NAME;

    # Keep ACME challenge working for renewals
    location /.well-known/acme-challenge/ {
        root $WEBROOT;
    }

    location / {
        return 301 https://\$host\$request_uri;
    }
}

# ── HTTPS ────────────────────────────────────────────────────────────────────
server {
    listen 443 ssl http2;
    server_name $SERVER_NAME;

    # ── TLS ──────────────────────────────────────────────────────────────────
    ssl_certificate     $CERT_PATH/fullchain.pem;
    ssl_certificate_key $CERT_PATH/privkey.pem;
    include             /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam         /etc/letsencrypt/ssl-dhparams.pem;

    # ── HSTS ─────────────────────────────────────────────────────────────────
    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;

    # ── Security headers ─────────────────────────────────────────────────────
    add_header X-Frame-Options           SAMEORIGIN always;
    add_header X-Content-Type-Options    nosniff    always;
    add_header X-XSS-Protection          "1; mode=block" always;
    add_header Referrer-Policy           "strict-origin-when-cross-origin" always;
    add_header Permissions-Policy        "geolocation=(), microphone=(), camera=()" always;

    # ── Gzip ─────────────────────────────────────────────────────────────────
    gzip            on;
    gzip_vary       on;
    gzip_proxied    any;
    gzip_comp_level 6;
    gzip_types      text/plain text/css text/xml text/javascript
                    application/json application/javascript application/xml
                    application/rss+xml image/svg+xml;

    # ── Logging ──────────────────────────────────────────────────────────────
    access_log /var/log/nginx/cco_access.log;
    error_log  /var/log/nginx/cco_error.log warn;

    # ── Proxy to Docker frontend ──────────────────────────────────────────────
    # The React app's embedded Nginx (frontend container) proxies /v1/ → backend
    location / {
        proxy_pass         http://127.0.0.1:${FRONTEND_PORT};
        proxy_http_version 1.1;

        # WebSocket support (used by Vite HMR in dev, SSE in prod)
        proxy_set_header Upgrade    \$http_upgrade;
        proxy_set_header Connection "upgrade";

        proxy_set_header Host              \$host;
        proxy_set_header X-Real-IP         \$remote_addr;
        proxy_set_header X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;

        proxy_read_timeout  300s;
        proxy_send_timeout  300s;
        proxy_buffer_size   16k;
        proxy_buffers       4 32k;
        proxy_busy_buffers_size 64k;

        proxy_cache_bypass \$http_upgrade;
    }
}
EOF

else
  # HTTP-only fallback (--skip-cert or cert not yet issued)
  warn "No certificate found — writing HTTP-only config (no TLS)."
  cat > "$NGINX_CONF" <<EOF
# CCO Platform — HTTP-only (no TLS certificate found)
server {
    listen 80;
    server_name $SERVER_NAME;

    location /.well-known/acme-challenge/ {
        root $WEBROOT;
    }

    location / {
        proxy_pass         http://127.0.0.1:${FRONTEND_PORT};
        proxy_http_version 1.1;
        proxy_set_header Upgrade    \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host              \$host;
        proxy_set_header X-Real-IP         \$remote_addr;
        proxy_set_header X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 300s;
    }
}
EOF
fi

ln -sf "$NGINX_CONF" "$NGINX_LINK"
nginx -t && systemctl reload nginx
success "Production NGINX config active."

# ─── 8. Auto-renewal ──────────────────────────────────────────────────────────
if [[ "$SKIP_CERT" == false ]]; then
  CRON_JOB="0 3 * * * root certbot renew --quiet --webroot --webroot-path $WEBROOT && systemctl reload nginx"
  CRON_FILE="/etc/cron.d/certbot-renew-cco"

  if [[ ! -f "$CRON_FILE" ]]; then
    info "Installing auto-renewal cron job ($CRON_FILE)..."
    echo "$CRON_JOB" > "$CRON_FILE"
    chmod 644 "$CRON_FILE"
    success "Auto-renewal cron installed (runs daily at 03:00)."
  else
    warn "Auto-renewal cron already exists at $CRON_FILE — skipping."
  fi

  # Also ensure certbot's own systemd timer is active if present (Ubuntu 20+)
  if systemctl list-units --full -all 2>/dev/null | grep -q certbot.timer; then
    systemctl enable --now certbot.timer
    success "certbot.timer systemd unit also enabled."
  fi
fi

# ─── 9. Summary ───────────────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  CCO Platform — NGINX + Certbot setup complete${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "  Domain:        ${CYAN}$DOMAIN${NC}"
$INCLUDE_WWW && echo -e "  Also covers:   ${CYAN}www.$DOMAIN${NC}"
echo -e "  Frontend port: ${CYAN}$FRONTEND_PORT${NC}"
if [[ "$SKIP_CERT" == false && -f "$CERT_PATH/fullchain.pem" ]]; then
  echo -e "  TLS cert:      ${GREEN}$CERT_PATH${NC}"
  echo -e "  App URL:       ${GREEN}https://$DOMAIN${NC}"
  $STAGING && warn "  Staging cert — not trusted by browsers. Re-run without --staging for production."
else
  echo -e "  TLS cert:      ${YELLOW}none (HTTP only)${NC}"
  echo -e "  App URL:       http://$DOMAIN"
fi
echo -e "  NGINX config:  $NGINX_CONF"
echo -e "  NGINX logs:    /var/log/nginx/cco_access.log"
echo ""
echo -e "  ${YELLOW}Next steps:${NC}"
echo -e "   1. Make sure Docker Compose is running:  docker compose up -d"
echo -e "   2. Confirm port $FRONTEND_PORT is listening: ss -tlnp | grep $FRONTEND_PORT"
if [[ "$SKIP_CERT" == false && ! -f "$CERT_PATH/fullchain.pem" ]]; then
  echo -e "   3. Obtain cert manually:  certbot certonly --webroot -w $WEBROOT -d $DOMAIN -m $EMAIL --agree-tos"
fi
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
