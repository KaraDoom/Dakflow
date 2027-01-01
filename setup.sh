#!/bin/bash
# Installs Clivoy on a fresh Ubuntu server. Run it again at any time: it keeps your settings and your data.
#   sudo bash setup.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m%s\033[0m\n' "$*"; }
stop() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

# ask NAME "question" [default]. An answer is needed, unless the default is "-", which means it can stay empty.
ask() {
  local answer default="${3:-}" hint=""
  [ -n "$default" ] && [ "$default" != "-" ] && hint=" [$default]"
  while true; do
    read -rp "$2$hint: " answer || stop "No answer. Run this in a terminal."
    answer="$(printf '%s' "$answer" | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
    [ "$default" = "-" ] || answer="${answer:-$default}"
    if [ -n "$answer" ] || [ "$default" = "-" ]; then printf -v "$1" '%s' "$answer"; return; fi
  done
}
ask_email() {
  while true; do
    ask "$1" "$2" "${3:-}"
    [[ "${!1}" =~ ^[^[:space:]@\'\"]+@[^[:space:]@\'\"]+\.[^[:space:]@\'\"]+$ || ( -z "${!1}" && "${3:-}" = "-" ) ]] && return
    warn "That is not a full email address."
  done
}
ask_password() {
  local answer=""
  while [ -z "$answer" ]; do
    read -rsp "$2 (nothing shows while you type or paste): " answer || stop "No answer. Run this in a terminal."
    echo
    answer="${answer%$'\r'}"
    case "$answer" in *\'*|*\\*) warn "A password with ' or \\ cannot be used here. Change it at your email provider first."; answer="" ;; esac
  done
  printf -v "$1" '%s' "$answer"
}
# Writes NAME='value' in .env, over the old line.
put() {
  local rest
  rest="$(grep -v "^$1=" .env || true)"
  printf '%s\n%s='\''%s'\''\n' "$rest" "$1" "$2" > .env.new
  mv .env.new .env
}
value() { sed -n "s/^$1='\{0,1\}\([^']*\)'\{0,1\}$/\1/p" .env | tail -n 1; }
reach() { timeout 8 bash -c "exec 3<>/dev/tcp/$1/$2" 2>/dev/null; }

ask_sender() {
  say "The email account that Clivoy sends its own messages from, such as password links"
  echo "Your email provider's help page names the server. Gmail: smtp.gmail.com, with an app password. Namecheap Private Email: mail.privateemail.com"
  ask_email FROM "Email address" "${FROM:-}"
  ask HOST "Outgoing (SMTP) server" "${HOST:-}"
  while true; do ask PORT "Port: 465 or 587" "${PORT:-465}"; [[ "$PORT" = 465 || "$PORT" = 587 ]] && break; PORT=""; done
  ask LOGIN "User name" "${LOGIN:-$FROM}"
  ask_password PASS "Password"
  case "$FROM$HOST$LOGIN" in *\'*) stop "These details cannot contain a '. Run this again." ;; esac
  if [[ "$HOST" = *.gmail.com ]]; then PASS="${PASS// /}"; fi
  put SYSTEM_SMTP_HOST "$HOST"; put SYSTEM_SMTP_PORT "$PORT"
  put SYSTEM_SMTP_SECURITY "$([ "$PORT" = 465 ] && echo ssl || echo starttls)"
  put SYSTEM_SMTP_USERNAME "$LOGIN"; put SYSTEM_SMTP_PASSWORD "$PASS"; put SYSTEM_FROM_EMAIL "$FROM"
}

[ "$(id -u)" = 0 ] || stop "Run it like this: sudo bash setup.sh"
say "1. Checking this server"
memory="$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)"
[ "$memory" -ge 1800 ] || warn "This server has $memory MB of memory. Clivoy needs about 2000 MB."
blocked=""
for port in 465 587; do
  if reach smtp.gmail.com "$port"; then echo "Outgoing email on port $port: open"; else blocked="$blocked $port"; warn "Outgoing email on port $port: BLOCKED"; fi
done
if [ -n "$blocked" ]; then
  warn "Clivoy cannot send email through a blocked port. Ask your server company: \"Please open outgoing ports 465 and 587 on my VPS.\""
  if [ "$blocked" = " 465 587" ]; then
    ask GO "Both are blocked, so no email can leave. Type yes to go on anyway" no
    [ "$GO" = yes ] || exit 1
  fi
fi

if ! docker compose version >/dev/null 2>&1; then
  say "2. Installing Docker"
  command -v curl >/dev/null || { apt-get update -q && apt-get install -yq curl; }
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
  sh /tmp/get-docker.sh
else
  say "2. Docker is already installed"
fi

umask 077  # only root may read .env
if [ ! -f .env ]; then
  docker volume inspect clivoy_db >/dev/null 2>&1 && stop "This server has a Clivoy database, but the settings file .env is gone. Put your copy of .env back in $PWD first."
  if [ -n "$(ss -ltnH '( sport = :80 or sport = :443 )')" ]; then
    stop "Another web server already uses port 80 or 443. Use a fresh server, or follow \"If the server already runs Nginx\" in README.md."
  fi
  say "3. Your details"
  while true; do
    ask DOMAIN "Your web address, for example clivoy.com"
    DOMAIN="$(printf '%s' "$DOMAIN" | tr '[:upper:]' '[:lower:]' | sed 's#^https\{0,1\}://##; s#/.*$##')"
    [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]] && break
    warn "That is not a web address."
  done
  ask_email ADMIN "Your own email address, to sign in as the admin"
  trap 'rm -f .env .env.new' EXIT  # a half-made file would be used at the next run
  cp .env.example .env
  put PUBLIC_URL "https://$DOMAIN"
  put ADMIN_NOTIFY_EMAIL "$ADMIN"
  put OWNER_DB_PASSWORD "$(openssl rand -hex 24)"
  put APP_DB_PASSWORD "$(openssl rand -hex 24)"
  put ENCRYPTION_KEYS "$(openssl rand -base64 32 | tr '+/' '-_')"
  put LINK_SIGNING_KEY "$(openssl rand -hex 32)"
  ask_sender
  say "The check inbox: a new Gmail address that you use for nothing else. Press Enter to add it later."
  echo "Until it is there, every customer stays at 10 emails a day."
  ask_email CHECK "Gmail address" -
  if [ -n "$CHECK" ]; then ask_password CHECK_PASS "Its app password"; put CHECK_INBOX_EMAIL "$CHECK"; put CHECK_INBOX_PASSWORD "${CHECK_PASS// /}"; fi
  say "Cloudflare Turnstile keys, for public booking pages. Press Enter to add them later."
  ask SITE_KEY "Site key" -
  if [ -n "$SITE_KEY" ]; then ask SECRET_KEY "Secret key"; put TURNSTILE_SITE_KEY "$SITE_KEY"; put TURNSTILE_SECRET_KEY "$SECRET_KEY"; fi
  trap - EXIT
else
  say "3. Using the settings you already have in .env"
fi
PUBLIC_URL="$(value PUBLIC_URL)"; DOMAIN="${PUBLIC_URL#https://}"; ADMIN="$(value ADMIN_NOTIFY_EMAIL)"
FROM="$(value SYSTEM_FROM_EMAIL)"; HOST="$(value SYSTEM_SMTP_HOST)"; PORT="$(value SYSTEM_SMTP_PORT)"; LOGIN="$(value SYSTEM_SMTP_USERNAME)"

say "4. Checking that $DOMAIN points to this server"
here="$(curl -4fsS --max-time 10 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
there="$(getent ahostsv4 "$DOMAIN" | awk 'NR==1 {print $1}' || true)"
if [ "$here" = "$there" ]; then echo "Yes, it points to $here"
else
  warn "Not yet. It points to ${there:-nothing}, and this server is $here."
  warn "Where you manage the domain, add an A record: host @, value $here. It can take an hour to work."
  warn "You can go on. The website opens by itself once the domain points here."
fi

say "5. Building and starting Clivoy. The first time takes about 10 minutes."
docker compose up -d --build

say "6. Sending a test email to $ADMIN"
until docker compose exec -T api python -m app.cli test-email "$ADMIN" </dev/null; do
  warn "Check the server, port, user name and password, and try again. Press Ctrl+C to stop, and run this again later."
  ask_sender
  docker compose up -d
done

say "7. Your admin account"
docker compose exec -T api python -m app.cli create-admin "$ADMIN" </dev/null || true

say "Done. Clivoy runs at $PUBLIC_URL"
echo "1. Open the password link in your email within 48 hours. Look in spam too."
echo "2. Sign in at $PUBLIC_URL/admin/login and turn on two-step verification."
echo "3. Copy the file $PWD/.env to a safe place outside this server. Without it, a backup cannot be used."
