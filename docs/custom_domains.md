# Custom domains (AGENTS_19 §3)

> White-label deployments serve the portal from a customer-owned domain (e.g.
> `deals.mycompany.com`). This document captures the DNS + TLS + routing
> contract the branding service implements.

## Lifecycle

1. **Add domain** — `POST /settings/domains` creates a verification challenge
   (a TXT record the analyst must publish) + a CNAME target the domain must
   point at. The domain is `pending`.
2. **Verify** — `POST /settings/domains/{id}/verify` resolves the TXT + CNAME
   records via `dnspython`. Both must be present; the verifier never
   fabricates a success. On success the domain moves to `verified` and TLS
   provisioning is triggered automatically.
3. **TLS** — the `TLSProvisioner` issues a Let's Encrypt certificate via the
   ACME protocol. Hermetic by default: when no `ACME_ACCOUNT_KEY_PATH` is
   configured (dev/tests) the provisioner short-circuits to an `active`
   status without hitting the Let's Encrypt rate limits. The domain moves to
   `active` once the certificate is provisioned.
4. **Serve** — only `active` domains resolve a brand (`BrandResolver.resolve_
   by_domain`); a `pending`/`verified`/`failed` domain never serves the
   portal.

## Routing

The reference nginx config (AGENTS_19 §3) terminates TLS per custom domain
and proxies to the portal BFF, stamping `X-Organization-Id` from the domain
lookup:

```nginx
server {
    listen 443 ssl;
    server_name ~^(?<subdomain>.+)\.custom\.fany\.ai$;

    ssl_certificate /etc/letsencrypt/live/$subdomain/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$subdomain/privkey.pem;

    location / {
        proxy_pass http://portal:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Organization-Id $org_id;
    }
}
```

In v1 the portal BFF resolves the org from the signed bearer token
(`_org_id_for`); the production upgrade stamps the org id on the JWT and the
nginx `X-Organization-Id` header is the seam the BFF reads to short-circuit
the token lookup for a custom-domain request.
