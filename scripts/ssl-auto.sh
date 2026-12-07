#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

STAMP=/var/lib/diplora-ssl-last-failure
DOMAIN="diplora.ru"
IP="$(curl -fsS --max-time 10 https://api.ipify.org)"

resolved=""
for resolver in 8.8.8.8 9.9.9.9 1.1.1.1 77.88.8.8; do
    resolved="$(dig +short +time=2 +tries=1 A "$DOMAIN" @"$resolver" | tail -n1)"
    [ -n "$resolved" ] && break
done

if [ "$resolved" != "$IP" ]; then
    exit 0
fi

if [ -f "$STAMP" ] && [ $(( $(date +%s) - $(stat -c %Y "$STAMP") )) -lt 1800 ]; then
    exit 0
fi

if ./scripts/ssl-init.sh; then
    rm -f "$STAMP"
    systemctl disable --now diplora-ssl.timer
else
    touch "$STAMP"
    exit 1
fi
