# Fany — démo Nordwind Components

Script de démonstration : il crée un deal entièrement fictif
(« Nordwind Components SAS », société qui n'existe pas), génère cinq
documents synthétiques, les envoie dans Fany et lance un run complet
avec les cinq workstreams de diligence.

> ⚠️ **Données 100 % fictives.** Tous les chiffres, noms et documents
> sont inventés pour la démonstration. Ne jamais présenter ces résultats
> comme une analyse réelle.

## What it does

`demo_seed.py` (Python stdlib only, no dependencies):

1. Generates four synthetic PDFs (annual accounts 2022–2024 with planted
   red flags — one-off insurance income, related-party rent above
   market, rising DSO, untested goodwill — a management presentation, an
   audit opinion and interim half-year accounts, so data-room readiness
   can unblock) plus an .xlsx trial balance + monthly P&L in the
   supported reconciliation shape. All documents are byte-identical
   across runs, so ingestion sha256 dedupe makes reruns idempotent.
2. Logs in as the seeded admin (password read from
   `/root/fany-admin-password.txt` on the VM, never printed or stored
   in this repo), uploads the documents to deal
   `demo-nordwind-components`.
3. Starts a full run with all five diligence workstreams
   (data_room, financial_dd, commercial_dd, lbo_review, spa_review)
   and prints the workstream statuses, findings, open items,
   conclusion, reconciliation reliability and data-room readiness.

## Run it (on the GCP VM)

```bash
sudo python3 /opt/fany/demo/demo_seed.py
```

The run is synchronous and can take several minutes. Afterwards, open
the app and select the `demo-nordwind-components` deal to explore the
diligence panel.

Dry run (generates the documents locally, no network):

```bash
python3 demo/demo_seed.py --dry-run
```
