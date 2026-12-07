#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
DOMAIN="diplora.ru"
WWW="www.$DOMAIN"
EMAIL="$(grep -E '^SSL_EMAIL=' .env 2>/dev/null | cut -d= -f2- || true)"

resolve_a() {
    local name="$1" ip
    ip="$(getent ahostsv4 "$name" 2>/dev/null | awk 'NR==1{print $1}')"
    if [ -n "$ip" ]; then
        echo "$ip"
        return
    fi
    for resolver in 8.8.8.8 9.9.9.9 1.1.1.1 77.88.8.8; do
        ip="$(dig +short +time=2 +tries=1 A "$name" @"$resolver" | tail -n1)"
        if [ -n "$ip" ]; then
            echo "$ip"
            return
        fi
    done
}

public_ip="$(curl -fsS --max-time 10 https://api.ipify.org)"
apex_ip="$(resolve_a "$DOMAIN")"
www_ip="$(resolve_a "$WWW")"

echo "server public IP: $public_ip"
echo "$DOMAIN -> ${apex_ip:-<no A record>}"
echo "$WWW -> ${www_ip:-<no A record>}"

if [ "$apex_ip" != "$public_ip" ]; then
    echo "ERROR: $DOMAIN does not point to $public_ip yet. Update DNS A records and retry." >&2
    exit 1
fi

domains=(-d "$DOMAIN")
if [ "$www_ip" = "$public_ip" ]; then
    domains+=(-d "$WWW")
else
    echo "WARN: $WWW does not point to $public_ip, issuing for $DOMAIN only."
fi

mkdir -p certbot/conf certbot/www

docker compose up -d nginx frontend backend

if [ ! -f "certbot/conf/live/$DOMAIN/fullchain.pem" ]; then
    email_args=(--register-unsafely-without-email)
    if [ -n "$EMAIL" ]; then
        email_args=(--email "$EMAIL")
    fi
    docker compose run --rm certbot certonly \
        --webroot -w /var/www/certbot \
        --cert-name "$DOMAIN" \
        "${domains[@]}" \
        "${email_args[@]}" \
        --agree-tos --no-eff-email --non-interactive
fi

cp nginx/conf.d/https.conf.template nginx/conf.d/https.conf

docker compose exec -T nginx nginx -t
docker compose exec -T nginx nginx -s reload

if [ -f .env ]; then
    sed -i 's/^COOKIE_SECURE=.*/COOKIE_SECURE=1/' .env
    if grep -q '^ALLOWED_ORIGINS=' .env; then
        sed -i "s|^ALLOWED_ORIGINS=.*|ALLOWED_ORIGINS=https://$DOMAIN,https://$WWW|" .env
    else
        echo "ALLOWED_ORIGINS=https://$DOMAIN,https://$WWW" >> .env
    fi
    docker compose up -d backend
fi

echo "Done. https://$DOMAIN"
