# Fany sur GCP — VM Compute Engine + Docker Compose

> **En bref (FR)** : Fany n'a jamais été déployé. Ce kit crée une VM
> Compute Engine à Paris qui s'installe toute seule au premier boot :
> Docker, clone du repo, secrets générés sur la VM, stack prod
> (Postgres, Redis, MinIO, FalkorDB, app, worker) derrière Caddy,
> migrations Alembic, opt-in diligence activé (les 5 workstreams).
> Tu colles **un bloc de commandes** dans Cloud Shell, tu attends
> ~15–30 min (build de l'image, couche Docling/torch), tu ouvres l'URL.
> Il te restera deux gestes : récupérer le mot de passe admin sur la VM
> et y coller tes clés LLM. Jamais de secret dans le chat.

## Prerequisites

- A GCP project with **billing enabled** and your account able to create
  Compute Engine resources (Owner/Editor, or Compute Admin + network).
- Open **Cloud Shell** in that project (console.cloud.google.com →
  terminal icon). Everything below runs there; nothing to install.
- Optional but recommended: a domain/subdomain you control for HTTPS
  (e.g. `app.example.com`). Without one, Fany serves plain HTTP on the
  VM's IP — fine to test, not for real client data.

## Deploy (one paste in Cloud Shell)

Edit the first three lines, then paste the whole block:

```bash
PROJECT_ID="REPLACE_WITH_YOUR_PROJECT_ID"
DOMAIN=""   # e.g. "app.example.com" for automatic HTTPS, empty = HTTP on IP
ZONE="europe-west9-a"   # Paris

gcloud config set project "$PROJECT_ID"
gcloud services enable compute.googleapis.com

# Static external IP (so DNS / bookmarks survive VM restarts)
gcloud compute addresses create fany-ip --region=europe-west9
IP="$(gcloud compute addresses describe fany-ip --region=europe-west9 --format='value(address)')"
echo "Fany IP: $IP"

# Firewall: web only from the internet; SSH only via IAP tunnel range
gcloud compute firewall-rules create fany-web \
  --allow=tcp:80,tcp:443 --target-tags=fany-web --source-ranges=0.0.0.0/0
gcloud compute firewall-rules create fany-ssh-iap \
  --allow=tcp:22 --target-tags=fany-web --source-ranges=35.235.240.0/20

# The VM: startup script does everything else on first boot
gcloud compute instances create fany-vm \
  --zone="$ZONE" \
  --machine-type=e2-standard-4 \
  --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=50GB --boot-disk-type=pd-balanced \
  --address="$IP" \
  --tags=fany-web \
  --metadata=fany-domain="$DOMAIN" \
  --metadata-from-file=startup-script=<(curl -fsSL https://raw.githubusercontent.com/yawo/fany-aws-june26/master/infra/gcp-vm/startup-script.sh)

echo "VM created. If DOMAIN is set, point its A record at $IP now."
echo "Watch progress: gcloud compute ssh fany-vm --zone=$ZONE --tunnel-through-iap --command='tail -f /var/log/fany-deploy.log'"
```

**Cost (estimate, check the GCP pricing calculator for your project):**
e2-standard-4 in europe-west9 running 24/7 ≈ **€140–180/month** all-in
(VM + 50 GB pd-balanced disk + static IP). Stopping the VM when idle
drops this to disk+IP only (a few €/month); the stack restarts itself
on boot.

## What happens on first boot (~15–30 min)

`startup-script.sh` (idempotent, reruns safely on every boot):

1. 4 GiB swap, Docker Engine + compose plugin from Docker's apt repo.
2. Clones this repo (master) to `/opt/fany`.
3. Generates `infra/.env` from `infra/.env.example` with **strong random
   secrets created on the VM** (Postgres, MinIO, JWT, encryption keys…),
   `chmod 600`, never printed, never overwritten on reboot.
   Diligence opt-in is set: all five workstreams, external research off.
4. Builds the portal SPA (node container) and the app image
   (Docling/torch layer — this is the slow part).
5. Starts the prod stack (`docker-compose.yml` + `.prod.yml` +
   `gcp-vm/docker-compose.gcp.yml`): only Caddy faces the internet
   (80/443); the BFF binds localhost; data stores publish nothing.
6. Waits for `GET /healthz`, runs **Alembic `upgrade head`** (008
   included) inside the app container.
7. Sets a **random admin password** (the seeded DB users ship with a
   placeholder hash that cannot log in) and disables the seeded
   analyst account. Password file: `/root/fany-admin-password.txt`.
8. Caddy serves HTTPS automatically if `DOMAIN` was set (DNS A record
   must point at the static IP), else HTTP on the IP.

Progress log on the VM: `/var/log/fany-deploy.log`.

## Your two remaining steps

### 1. Get the admin password (once the log says "deploy done")

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap \
  --command='sudo cat /root/fany-admin-password.txt'
```

Login at `https://$DOMAIN` (or `http://$IP`) as `admin@fany.example`.
Change the password / invite your real user from the admin panel, then
delete the file on the VM.

### 2. Add your LLM keys (needed for real analysis runs)

The generated `.env` keeps the dummy LLM keys from `.env.example` —
the app boots and the diligence panel renders, but extraction/judgment
calls return 401 until real keys are in. On the VM:

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
sudo nano /opt/fany/infra/.env
# Set the generic LLM slots (base_url + model + key each; any
# OpenAI-compatible provider). PRIMARY = fast_extract + judgment,
# SECONDARY = critical_flag. Examples in infra/.env.example:
#   FANY_LLM_PRIMARY_BASE_URL=https://api.deepseek.com/v1
#   FANY_LLM_PRIMARY_MODEL=deepseek-chat
#   FANY_LLM_PRIMARY_API_KEY=<your key>
#   FANY_LLM_SECONDARY_BASE_URL=https://open.bigmodel.cn/api/paas/v4
#   FANY_LLM_SECONDARY_MODEL=glm-4-plus
#   FANY_LLM_SECONDARY_API_KEY=<your key>
# Capability slots (base_url+model+key; Azure AI Foundry root example
# in infra/.env.example): FANY_EMBEDDING_*, FANY_RERANKING_*,
# FANY_DECISION_*, FANY_DOC_PARSE_* (Cohere parse replaces the old
# Mistral OCR backup; enabled by default when configured,
# FANY_DOC_PARSE_FALLBACK=false disables page-image egress).
# Deprecated AZURE_OPENAI_*_ENDPOINT aliases still work; canonical
# FANY_* wins — migrate by renaming ENDPOINT -> BASE_URL.
cd /opt/fany && sudo docker compose -f infra/docker-compose.yml \
  -f infra/docker-compose.prod.yml \
  -f infra/gcp-vm/docker-compose.gcp.yml up -d app worker
```

Stripe stays disabled (blank in `.env`) until you configure it;
email/password auth works without it.
Self-registration is off (`AUTH_ALLOW_SELF_REGISTER=0`).

### 3. Google login (optional, needs a domain)

"Sign in with Google" is implemented (authorization-code flow, signed
expiring `state`, verified-email check) but **disabled until configured**
(blank client id/secret in `.env` → the button returns 503).

> **A domain is required.** Google rejects OAuth redirect URIs on a bare
> IP address and plain `http` (localhost excepted), so Google login
> cannot work on `http://<VM-IP>`. Set a domain first (root README, "Domain + HTTPS").

1. In [Google Cloud Console](https://console.cloud.google.com) (same
   project): **Google Auth Platform → Branding** — app name, support
   email; **Audience** — External, add yourself under **Test users**
   (while the app is in Testing, only test users can sign in; publish
   later for everyone). Scopes needed are only the defaults
   `openid email profile` (non-sensitive, no verification review).
2. **Google Auth Platform → Clients → Create client → Web application.**
   Authorized JavaScript origins: leave empty (server-side flow).
   Authorized redirect URI, exactly:
   `https://app.example.com/auth/google/callback`
   (your domain; scheme/host/path must match byte-for-byte).
3. Copy the client ID + secret into `/opt/fany/infra/.env` on the VM
   (never git/chat), plus who may be auto-provisioned:

```ini
GOOGLE_CLIENT_ID=<id>.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=<secret>
GOOGLE_REDIRECT_URI=https://app.example.com/auth/google/callback
# Unknown Google accounts are denied (403) unless allowlisted here.
# Existing Fany users can always sign in with Google. Comma-separated.
FANY_GOOGLE_ALLOWED_EMAILS=you@example.com
FANY_GOOGLE_ALLOWED_DOMAINS=
```

4. Restart the app:
   `cd /opt/fany && sudo docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml -f infra/gcp-vm/docker-compose.gcp.yml up -d app`
   (the startup script already sets `GOOGLE_REDIRECT_URI` from the
   `fany-domain` metadata on a fresh `.env`; on an existing VM set it
   yourself as above). Google changes can take a few minutes to apply;
   `redirect_uri_mismatch` means step 2 and `GOOGLE_REDIRECT_URI` differ.



## If first boot failed (retry on the existing VM)

The initialized marker is only written after health + migrations +
admin password succeed, and `infra/.env` is never overwritten, so
re-running is safe and keeps the generated secrets:

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
cd /opt/fany && sudo git pull --ff-only
sudo bash infra/gcp-vm/startup-script.sh
sudo tail -20 /var/log/fany-deploy.log
```

Note: MinIO removed its public community images (Docker Hub 404,
quay.io 401), so the GCP override uses the drop-in `pgsty/silo` fork
(same command, env vars and data format).

The startup script also updates the checkout on every boot
(`git fetch` + `reset --hard origin/master`; untracked `infra/.env`,
`portal/dist` and the generated `infra/gcp-vm/Caddyfile` survive), so
updating the instance startup-script metadata and resetting the VM is
enough to deploy a kit fix. It removes a stray `infra/Caddyfile`
directory left by an earlier kit whose Caddy mount resolved to the
wrong path.

## Verification checklist

- [ ] `curl -fsS http://$IP/healthz` (or `https://$DOMAIN/healthz`) → OK
- [ ] Portal loads, login as admin works
- [ ] Workspace → Diligence panel shows 5 workstreams, **none** saying
      "not enabled" (opt-in active)
- [ ] Upload a test document, start a run, findings appear for review
- [ ] **F5 persistence**: restart the VM
      (`gcloud compute instances reset fany-vm --zone=europe-west9-a`),
      wait for health, confirm the run + review state survived
- [ ] **F6 migrations**: on the VM,
      `sudo docker compose … exec app uv run --no-sync --with alembic --with psycopg2-binary alembic -c infra/migrations/alembic.ini current`
      shows head (008); record F5/F6 results in
      `DD_SKILL_PLAN_CHECKLIST.md` / the §14 dossier

## Update procedure

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
cd /opt/fany && sudo git pull --ff-only
sudo docker run --rm -v /opt/fany/portal:/app -w /app node:22-slim \
  sh -c "npm ci && npm run build"
sudo docker compose -f infra/docker-compose.yml \
  -f infra/docker-compose.prod.yml \
  -f infra/gcp-vm/docker-compose.gcp.yml build app
sudo docker compose -f infra/docker-compose.yml \
  -f infra/docker-compose.prod.yml \
  -f infra/gcp-vm/docker-compose.gcp.yml up -d
# then re-run the Alembic command from the checklist above
```

`infra/.env` and Docker volumes are untouched by updates.

## Backup

All state lives in Docker volumes on the boot disk. Minimum viable
backup = scheduled disk snapshots:

```bash
gcloud compute resource-policies create snapshot-schedule fany-daily \
  --region=europe-west9 --daily-schedule --start-time=03:00 \
  --max-retention-days=14
gcloud compute disks add-resource-policies fany-vm \
  --zone=europe-west9-a --resource-policies=fany-daily
```

## Rollback / delete everything

```bash
gcloud compute instances delete fany-vm --zone=europe-west9-a
gcloud compute addresses delete fany-ip --region=europe-west9
gcloud compute firewall-rules delete fany-web fany-ssh-iap
```

Deleting the VM deletes its disk and all Fany data with it — snapshot
first if anything matters.

## Risks / honest limits

- **First build is long and heavy**: the app image carries
  Docling/torch; expect 15–30 min and several GB. The 4 GiB swap and
  e2-standard-4 (4 vCPU / 16 GiB) are sized for it; a smaller VM will
  OOM or crawl.
- Single VM = single point of failure; no HA. Right for a pilot,
  revisit (GKE/Cloud SQL) before client production.
- HTTP-on-IP mode sends credentials unencrypted — test only.
- Secrets exist only in `infra/.env` + `/root/fany-admin-password.txt`
  on the VM. Losing the disk loses them; snapshots cover this.

<!-- ci retrigger: portal timing flake -->
