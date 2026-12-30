#!/usr/bin/env bash
# Fany GCP VM startup script (Compute Engine, Debian 12).
#
# Idempotent: safe on every boot. First boot installs Docker, clones the
# repo, generates infra/.env with strong random secrets (on the VM only,
# never printed, never committed), builds the portal SPA + app image,
# starts the prod compose stack behind Caddy, applies Alembic migrations
# and sets a random admin password. Later boots just ensure the stack
# is up. Progress: /var/log/fany-deploy.log
#
# Instance metadata honoured (all optional):
#   fany-domain    e.g. app.example.com -> Caddy automatic HTTPS.
#                  Unset -> plain HTTP on the VM external IP.
#   fany-repo-url  default https://github.com/yawo/fany-aws-june26.git
#   fany-branch    default master
set -euo pipefail

exec >>/var/log/fany-deploy.log 2>&1
echo "=== fany deploy $(date -Is) ==="

APP_DIR=/opt/fany
MARKER="$APP_DIR/.deploy-initialized"
META="http://metadata.google.internal/computeMetadata/v1/instance/attributes"
meta() { curl -fs -H "Metadata-Flavor: Google" "$META/$1" 2>/dev/null || true; }
DOMAIN="$(meta fany-domain)"
REPO_URL="$(meta fany-repo-url)"; REPO_URL="${REPO_URL:-https://github.com/yawo/fany-aws-june26.git}"
BRANCH="$(meta fany-branch)"; BRANCH="${BRANCH:-master}"
COMPOSE=(docker compose
  -f infra/docker-compose.yml
  -f infra/docker-compose.prod.yml
  -f infra/gcp-vm/docker-compose.gcp.yml)
# Absolute host path of the built SPA for the app bind mount in
# docker-compose.gcp.yml. A relative mount resolves from the compose
# project dir (infra/), which put it at /opt/portal/dist (empty) and
# / served the BFF 404 JSON. Exported, never written to infra/.env:
# FANY_PORTAL_DIST there is the CONTAINER path (/app/portal-dist).
export FANY_PORTAL_DIST_HOST="$APP_DIR/portal/dist"

# --- swap (image build pulls Docling/torch; 4 GiB headroom avoids OOM) ---
if [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile
fi
swapon /swapfile 2>/dev/null || true
grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab

# --- Docker Engine + compose plugin (official apt repo) ---
if ! command -v docker >/dev/null; then
  apt-get update
  apt-get install -y ca-certificates curl git gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg \
    | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    >/etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io \
    docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

# --- clone (first boot) / update (later boots) ---
# Updating on every boot makes startup-script metadata changes take
# effect: the metadata script runs, pulls latest master, and the rest
# of this run uses the new kit. reset --hard only touches tracked
# files; infra/.env, portal/dist and the generated Caddyfile are
# untracked/gitignored and survive.
if [ ! -d "$APP_DIR/.git" ]; then
  git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
git fetch origin "$BRANCH" && git reset --hard "origin/$BRANCH" || \
  echo "WARN: git update failed, continuing with checkout as-is"
# Rebuild when the checkout moved since the last successful build.
# Gating builds on the first-boot marker alone meant merged fixes
# were pulled on reset but never built, so the old image kept
# running (observed 30 Dec 2026, PR #32). The built-SHA file is
# written only after build + compose up succeed, so a failed build
# retries next boot even though HEAD no longer changes.
HEAD_SHA="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
BUILT_SHA="$(cat "$APP_DIR/.deploy-built-sha" 2>/dev/null || true)"
NEED_BUILD=0
[ ! -f "$MARKER" ] && NEED_BUILD=1
[ "$HEAD_SHA" != "$BUILT_SHA" ] && NEED_BUILD=1
echo "checkout $HEAD_SHA built ${BUILT_SHA:-<none>} need_build=$NEED_BUILD"

# --- generate infra/.env once; never overwrite (secrets live only here) ---
if [ ! -f infra/.env ]; then
  echo "generating infra/.env with on-VM random secrets"
  cp infra/.env.example infra/.env
  rand() { openssl rand -hex 24; }
  PG_PASS="$(rand)"; MINIO_PASS="$(rand)"
  set_env() { # key value -- replace or append, value never echoed
    if grep -q "^$1=" infra/.env; then
      python3 - "$1" "$2" <<'PY'
import re, sys
key, val = sys.argv[1], sys.argv[2]
p = "infra/.env"
s = open(p).read()
s = re.sub(rf"^{re.escape(key)}=.*$", f"{key}={val}", s, flags=re.M)
open(p, "w").write(s)
PY
    else
      printf '%s=%s\n' "$1" "$2" >>infra/.env
    fi
  }
  set_env POSTGRES_PASSWORD "$PG_PASS"
  set_env MINIO_ROOT_PASSWORD "$MINIO_PASS"
  # DSNs in the example point at localhost with the dev password; inside
  # compose the hosts are service names and the password is the one above.
  sed -i "s/fany_dev_password/$PG_PASS/g; s/@localhost:/@postgres:/g" infra/.env
  set_env FALKORDB_URL "redis://falkordb:6379/0"
  set_env REDIS_URL "redis://fany-redis:6379/0"
  set_env FANY_REDIS_URL "redis://fany-redis:6379/0"
  set_env MINIO_ENDPOINT "minio:9000"
  set_env DOCUMENT_ENCRYPTION_KEY "$(openssl rand -base64 32)"
  set_env AUTH_JWT_SECRET "$(rand)$(rand)"
  set_env FANY_PORTAL_AUTH_KEY "$(rand)"
  set_env FANY_AUDIT_EXPORT_KEY "$(rand)"
  set_env BILLING_ENCRYPTION_KEY "$(rand)"
  set_env MFA_ENCRYPTION_KEY "$(rand)"
  set_env SSO_ENCRYPTION_KEY "$(rand)"
  set_env API_KEY_SALT "$(rand)"
  # Diligence opt-in (Lu's §14 GO WITH FOLLOW-UP): all five workstreams,
  # external research stays off. Also pinned in docker-compose.gcp.yml.
  set_env FANY_DILIGENCE_ENABLED_WORKSTREAMS \
    "data_room,financial_dd,commercial_dd,lbo_review,spa_review"
  set_env FANY_DILIGENCE_EXTERNAL_RESEARCH_ENABLED "false"
  # Container path where the SPA bind mount lands (see
  # FANY_PORTAL_DIST_HOST above for the host side). The example ships
  # it empty, which reads as "no UI" and confused diagnosis.
  set_env FANY_PORTAL_DIST "/app/portal-dist"
  # LLM keys stay as dummy placeholders from .env.example: real runs need
  # Lu to paste his LLM slot triples (FANY_LLM_PRIMARY_*/SECONDARY_*
  # base_url+model+key) into infra/.env on the VM (see
  # infra/gcp-vm/README.md). Never send keys through chat.
  if [ -n "$DOMAIN" ]; then
    set_env GOOGLE_REDIRECT_URI "https://$DOMAIN/auth/google/callback"
    set_env OIDC_REDIRECT_URI "https://$DOMAIN/auth/sso/callback"
  fi
  chmod 600 infra/.env
fi

# Self-heal pre-fix state: an .env generated before FANY_PORTAL_DIST
# was set carries the example's empty value (the gcp override pins the
# container path anyway, this just removes the confusion), and docker
# auto-created an empty /opt/portal/dist for the wrong relative mount.
# rmdir only succeeds on empty dirs, so real content is never removed.
sed -i 's|^FANY_PORTAL_DIST=$|FANY_PORTAL_DIST=/app/portal-dist|' infra/.env
rmdir /opt/portal/dist /opt/portal 2>/dev/null || true

# --- Caddyfile: HTTPS with a domain, HTTP on the IP otherwise ---
# Self-heal: an earlier kit mounted ./Caddyfile (resolved to
# infra/Caddyfile) which did not exist, so docker auto-created a
# DIRECTORY there and caddy could not start. Remove stray directories
# at both paths before writing the real file.
for p in infra/Caddyfile infra/gcp-vm/Caddyfile; do
  [ -d "$p" ] && rm -rf "$p"
done
if [ -n "$DOMAIN" ]; then
  cat >infra/gcp-vm/Caddyfile <<EOF
$DOMAIN {
	reverse_proxy app:8089
}
EOF
else
  cat >infra/gcp-vm/Caddyfile <<'EOF'
:80 {
	reverse_proxy app:8089
}
EOF
fi

# --- portal SPA build (node in a container; nothing installed on host) ---
if [ ! -f portal/dist/index.html ] || [ "$NEED_BUILD" = 1 ]; then
  echo "building portal SPA"
  docker run --rm -v "$APP_DIR/portal:/app" -w /app node:22-slim \
    sh -c "npm ci && npm run build"
fi

# --- stack up. Build the app image explicitly first: worker reuses
# fany/app:latest with no build section, so a bare `up --build` races
# into pulling it from Docker Hub (pull access denied) and aborts.
# Marker is only touched at the very end, after health + migrations +
# admin password, so a failed first boot retries fully on re-run. ---
if [ "$NEED_BUILD" = 1 ]; then
  echo "building app image for $HEAD_SHA (layer cache makes small changes fast)"
  "${COMPOSE[@]}" build app
fi
# Retry once on dependency failure: on reboot a data store can still
# be recovering when its healthcheck window closes, compose aborts
# with "dependency failed to start" and app/worker never launch even
# though postgres becomes healthy seconds later (observed 30 Dec
# 2026). The second `up -d` is a no-op for already-running services
# and starts whatever the first attempt skipped.
if ! "${COMPOSE[@]}" up -d; then
  echo "WARN: compose up failed (dependency health?), retrying once in 30s"
  "${COMPOSE[@]}" ps || true
  sleep 30
  "${COMPOSE[@]}" up -d
fi

# --- wait for the BFF health endpoint ---
for i in $(seq 1 60); do
  curl -fsS http://127.0.0.1:8089/healthz >/dev/null 2>&1 && break
  [ "$i" = 60 ] && { echo "ERROR: app not healthy after 10 min"; "${COMPOSE[@]}" ps; exit 1; }
  sleep 10
done
echo "app healthy"

# --- Alembic migrations (008 included). Alembic is not baked into the
# app image, so run it via uv --with inside the app container, where
# POSTGRES_DSN already points at the compose postgres. Idempotent. ---
"${COMPOSE[@]}" exec -T app uv run --no-sync \
  --with alembic --with psycopg2-binary \
  alembic -c infra/migrations/alembic.ini upgrade head
echo "alembic upgrade head done"

# --- admin password: the seeded DB users carry a placeholder hash that
# cannot log in. Generate a random admin password once, store it root-only
# on the VM, set its Argon2 hash, and disable the seeded analyst. ---
if [ ! -f /root/fany-admin-password.txt ]; then
  ADMIN_PASS="$(openssl rand -base64 18 | tr -d '/+=' | head -c 24)"
  HASH="$("${COMPOSE[@]}" exec -T -e ADMIN_PASS="$ADMIN_PASS" app \
    .venv/bin/python -c \
    'import os; from argon2 import PasswordHasher; print(PasswordHasher().hash(os.environ["ADMIN_PASS"]))')"
  "${COMPOSE[@]}" exec -T postgres psql -U fany -d fany -v ON_ERROR_STOP=1 \
    -v hash="$HASH" <<'SQL'
UPDATE users SET password_hash = :'hash' WHERE email = 'admin@fany.example';
UPDATE users SET status = 'disabled' WHERE email = 'analyst@fany.example';
SQL
  printf 'email: admin@fany.example\npassword: %s\n' "$ADMIN_PASS" \
    >/root/fany-admin-password.txt
  chmod 600 /root/fany-admin-password.txt
  echo "admin password generated -> /root/fany-admin-password.txt (root only)"
fi

printf '%s\n' "$HEAD_SHA" >"$APP_DIR/.deploy-built-sha"
touch "$MARKER"
echo "=== fany deploy done $(date -Is) domain=${DOMAIN:-<vm-ip>} ==="
