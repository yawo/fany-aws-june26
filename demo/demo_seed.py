#!/usr/bin/env python3
"""Fany demo seed — fictional deal, synthetic docs, full diligence run.

Runs ON the VM: python3 demo_seed.py
Reads admin password from /root/fany-admin-password.txt (never printed).
Stdlib only. All data is fictional (Nordwind Components SAS does not exist).
"""

import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from xml.sax.saxutils import escape

BASE = "http://127.0.0.1:8089"
DEAL_ID = "demo-nordwind-components"
ADMIN_EMAIL = "admin@fany.example"


def req(method, path, token=None, body=None, headers=None, timeout=120):
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    r = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code, {"detail": e.read().decode("utf-8", "replace")[:500]}


def upload(token, filename, content, mime):
    boundary = "----fany" + uuid.uuid4().hex
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'
        ).encode()
        + content
        + f"\r\n--{boundary}--\r\n".encode()
    )
    r = urllib.request.Request(
        BASE + "/bff/documents",
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "X-Deal-Id": DEAL_ID,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    with urllib.request.urlopen(r, timeout=300) as resp:
        return json.loads(resp.read().decode())


# ---------------------------------------------------------------- documents
def make_pdf(lines):
    """Minimal multi-page text PDF (stdlib)."""
    pages, cur = [], []
    for ln in lines:
        cur.append(ln)
        if len(cur) >= 46:
            pages.append(cur)
            cur = []
    if cur:
        pages.append(cur)
    objs = []

    def add(b):
        objs.append(b if isinstance(b, bytes) else b.encode())
        return len(objs)

    font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    for pg in pages:
        stream = ["BT /F1 10 Tf 48 800 Td 14 TL"]
        for ln in pg:
            t = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            t = t.encode("latin-1", "replace").decode("latin-1")
            stream.append(f"({t}) Tj T*")
        stream.append("ET")
        data = "\n".join(stream).encode("latin-1")
        cid = add(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        page_ids.append((cid, None))
    pages_id_placeholder = len(objs) + len(page_ids) + 1
    kids = []
    for cid, _ in page_ids:
        pid = add(
            f"<< /Type /Page /Parent {pages_id_placeholder} 0 R "
            f"/MediaBox [0 0 595 842] /Contents {cid} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>"
        )
        kids.append(pid)
    pages_id = add(
        f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] " f"/Count {len(kids)} >>"
    )
    assert pages_id == pages_id_placeholder
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objs)+1} /Root {catalog} 0 R >>\n" f"startxref\n{xref}\n%%EOF"
    ).encode()
    return bytes(out)


FINANCIALS = """NORDWIND COMPONENTS SAS - Comptes annuels (DONNEES FICTIVES DE DEMONSTRATION)
Annual report / rapport annuel - Exercices clos les 31 decembre 2022, 2023 et 2024
Societe fictive creee pour demonstration Fany. Aucune donnee reelle.
Activite: composants mecaniques de precision pour l'industrie, Lyon, France.
Effectif: 214 salaries. Actionnariat: famille fondatrice 78%, management 22%.

COMPTE DE RESULTAT (en milliers d'euros, kEUR)
                               2022      2023      2024
Chiffre d'affaires net       38 400    42 100    45 600
Production stockee              210       340       890
Achats consommes            -17 900   -19 650   -21 300
Charges externes             -6 100    -6 700    -7 450
  dont loyer immobilier        -610      -655      -980
  dont honoraires              -420      -510      -690
Charges de personnel        -9 850   -10 600   -11 200
Impots et taxes               -480      -510      -545
EBITDA reporte                4 280     4 980     6 815
Dotations amortissements     -1 650    -1 720    -1 810
Resultat d'exploitation       2 630     3 260     5 005
Resultat financier             -390      -460      -620
Resultat net                  1 720     2 140     3 310

Notes annexes:
1. EBITDA 2024 inclut une indemnite d'assurance exceptionnelle de 1 200 kEUR
   (sinistre incendie atelier, produit non recurrent comptabilise en autres
   produits d'exploitation). Hors cet element, EBITDA 2024 = 5 615 kEUR.
2. Loyer immobilier: bail signe en 2024 avec SCI Nordwind Immo, societe
   detenu par la famille fondatrice (partie liee). Loyer annuel 980 kEUR,
   contre 655 kEUR en 2023 pour les memes locaux. Une expertise independante
   citee en annexe estime le loyer de marche a environ 540 kEUR par an.
3. Honoraires 2024 incluent 310 kEUR de frais de conseil lies au projet de
   cession (non recurrents).
4. Production stockee en forte hausse (+550 kEUR) liee a un stock de produits
   finis non encore livres au 31/12/2024.

BILAN (en milliers d'euros, kEUR)
                               2022      2023      2024
Immobilisations incorporelles  3 900     4 150     4 600
  dont goodwill                3 400     3 650     4 100
Immobilisations corporelles    8 900     9 400     9 850
Stocks                         4 600     5 300     6 900
Creances clients               5 470     8 190    11 750
Tresorerie                     2 300     1 850     1 240
Total actif                   25 170    29 890    35 340
Capitaux propres               9 800    11 940    15 250
Dettes financieres             7 600     8 900     10 400
Dettes fournisseurs            3 900     4 350     4 610
Autres dettes                  3 870     4 700     5 080
Total passif                  25 170    29 890    35 340

Notes bilan:
5. Creances clients: delai moyen de reglement (DSO) passe de 52 jours en
   2022 a 71 jours en 2023 puis 94 jours en 2024. Creances echues a plus de
   90 jours: 2 150 kEUR au 31/12/2024 (640 kEUR en 2023). Provision pour
   depreciation des creances: 180 kEUR seulement.
6. Goodwill: 4 100 kEUR, issu de l'acquisition de Mecaprecision SAS en 2021.
   Aucun test de depreciation documente depuis 2022 malgre la baisse de
   rentabilite de la filiale acquise.
7. Dette financiere nette 2024: 10 400 - 1 240 = 9 160 kEUR. Un emprunt
   obligataire de 3 000 kEUR arrive a echeance en juin 2026.
8. Engagements hors bilan: caution donnee a la SCI Nordwind Immo de 1 500 kEUR.
"""

PRESENTATION = """NORDWIND COMPONENTS SAS - Management presentation (FICTIF / DEMO)
Document fictif de demonstration Fany. Aucune donnee reelle.

Marche: composants mecaniques de precision, marche europeen estime a 9 Mds EUR,
croissance 3-4% par an. Nordwind: part de marche environ 0,5% en France.
Clients: top 5 clients = 46% du chiffre d'affaires 2024; plus gros client
(AeroParts Group, fictif) = 19% du CA, contrat cadre renouvelable en 2026.
Carnet de commandes: 14,2 M EUR au 31/12/2024 (+9% vs 2023).
Pipeline commercial: 3 appels d'offres majeurs en cours, decision attendue S2 2025.
Objectifs management: CA 2025 budget 49,5 M EUR, EBITDA budget 7,4 M EUR
(marge 15%). Hypotheses: croissance volume +6%, prix +2%, aucun element
exceptionnel. Le management presente l'EBITDA 2024 de 6,8 M EUR comme
"recurrent" sans retraiter l'indemnite d'assurance de 1,2 M EUR.
Risques cites: concentration client, tension sur les delais clients,
renouvellement du bail immobilier en 2027, depart prevu du directeur
financier en septembre 2025.
Projet: cession majoritaire, valorisation visee 8,5x EBITDA reporte.
"""


AUDIT_OPINION = """NORDWIND COMPONENTS SAS - Audit opinion (FICTIF / DEMO)
Rapport de l'auditeur independant - exercice clos le 31 decembre 2024.
Document fictif de demonstration Fany. Aucune donnee reelle, aucun cabinet reel.

Opinion: a notre avis, les etats financiers presentes donnent une image
fidele du patrimoine, de la situation financiere et du resultat de la
societe fictive Nordwind Components SAS pour l'exercice 2024, conformement
au referentiel comptable francais (PCG). Opinion sans reserve.

Points d'attention de l'auditeur (fictifs):
- Indemnite d'assurance exceptionnelle de 1 200 kEUR comptabilisee en autres
  produits d'exploitation: presentation conforme, caractere non recurrent
  signale en annexe.
- Creances clients: delai moyen passe a 94 jours; provision de 180 kEUR
  jugee faible au regard des creances echues a plus de 90 jours (2 150 kEUR).
- Goodwill de 4 100 kEUR: aucun test de depreciation documente depuis 2022;
  recommandation de formaliser le test avant toute operation.
- Bail avec la SCI Nordwind Immo (partie liee): loyer de 980 kEUR, au-dessus
  de l'estimation de marche citee en annexe (environ 540 kEUR).

Fait a Lyon, le 28 mars 2025. Cabinet fictif: Demo Audit & Associes.
"""

INTERIM = """NORDWIND COMPONENTS SAS - Interim half-year accounts (FICTIF / DEMO)
Comptes semestriels au 30 juin 2025, non audites. Document fictif de
demonstration Fany. Aucune donnee reelle.

Activite du premier semestre 2025: chiffre d'affaires de 23,9 M EUR
(+4,8% vs premier semestre 2024), EBITDA semestriel de 2,6 M EUR hors
elements exceptionnels. Le carnet de commandes reste a 13,8 M EUR.
Tresorerie au 30 juin 2025: 0,9 M EUR. Dette financiere brute: 10,1 M EUR.
Delai moyen de reglement clients: 97 jours, toujours en degradation;
creances echues a plus de 90 jours: 2,4 M EUR. Stocks: 7,3 M EUR.
Aucun element exceptionnel au premier semestre. Le loyer verse a la SCI
Nordwind Immo reste de 490 kEUR pour le semestre (partie liee).
Perspectives second semestre: le management maintient son budget, avec un
risque signale sur le renouvellement du contrat du plus gros client en 2026.
"""


def make_xlsx():
    """Trial balance + monthly PL in the supported reconciliation shape."""

    def sheet(rows):
        out = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>',
        ]
        for r, row in enumerate(rows, 1):
            cells = []
            for c, v in enumerate(row):
                col = chr(65 + c) if c < 26 else chr(64 + c // 26) + chr(65 + c % 26)
                ref = f"{col}{r}"
                if isinstance(v, int | float):
                    cells.append(f'<c r="{ref}"><v>{v}</v></c>')
                else:
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>')
            out.append(f'<row r="{r}">' + "".join(cells) + "</row>")
        out.append("</sheetData></worksheet>")
        return "".join(out).encode()

    tb = [
        ["currency=EUR"],
        ["scale=1000"],
        ["period=2024-12"],
        ["entity=Nordwind Components SAS"],
        ["account_code", "account_label", "debit", "credit", "row_type"],
        ["411000", "Clients", 11750, 0, "detail"],
        ["370000", "Stocks", 6900, 0, "detail"],
        ["512000", "Banque", 1240, 0, "detail"],
        ["207000", "Goodwill", 4100, 0, "detail"],
        ["215000", "Immobilisations corporelles", 9850, 0, "detail"],
        ["401000", "Fournisseurs", 0, 4610, "detail"],
        ["164000", "Emprunts", 0, 10400, "detail"],
        ["101000", "Capitaux propres", 0, 15250, "detail"],
        ["467000", "Autres dettes", 0, 5080, "detail"],
        ["TOTAL", "Total balance", 35340, 35340, "total"],
    ]
    # balance the TB detail sums: debit 33840, credit 35340 -> add 1500 debit
    # line; stated totals above already include it (35340 = 35340)
    tb.insert(-1, ["486000", "Charges constatees d'avance", 1500, 0, "detail"])
    months = [f"2024-{m:02d}" for m in range(1, 13)]
    rev = [3400, 3500, 3800, 3700, 3900, 4000, 3600, 2900, 4100, 4200, 4300, 4200]
    assert sum(rev) == 45600
    pl = [
        ["currency=EUR"],
        ["scale=1000"],
        ["account_code", "account_label"] + months + ["2024"],
        ["701000", "Chiffre d'affaires"] + rev + [45600],
        ["607000", "Achats consommes"] + [-1775] * 12 + [-21300],
        ["641000", "Charges de personnel"] + [-933] * 11 + [-937, -11200],
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:

        def writestr(name, data):
            # Fixed timestamp: ingestion dedupes by sha256 per deal, so the
            # workbook must be byte-identical across seed runs (zip entries
            # otherwise embed the current time and stack duplicates).
            info = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            z.writestr(info, data)

        writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        )
        writestr(
            "_rels/.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            '<sheet name="TB" sheetId="1" r:id="rId1"/><sheet name="PL" sheetId="2" r:id="rId2"/></sheets></workbook>',
        )
        writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>',
        )
        writestr("xl/worksheets/sheet1.xml", sheet(tb))
        writestr("xl/worksheets/sheet2.xml", sheet(pl))
    return buf.getvalue()


def wait_for_extraction(token, timeout_s=900, poll_s=10, fetch=None, sleep=time.sleep):
    """Poll document lifecycle until extraction lands for every upload.

    Uploads extract asynchronously (arq worker): starting the run right
    after upload races extraction and yields a 0-LineItem graph slice.
    Terminal states: extracted / review_required / reconciled / failed.
    """
    fetch = fetch or (lambda: req("GET", f"/bff/documents?deal_id={DEAL_ID}", token=token))
    deadline = time.time() + timeout_s
    while True:
        status, data = fetch()
        docs = data.get("documents") or [] if status == 200 else []
        states = {d.get("filename"): d.get("status") or d.get("lifecycle_status") for d in docs}
        pending = {
            n: st
            for n, st in states.items()
            if st not in ("extracted", "review_required", "reconciled", "failed")
        }
        print(f"extraction states: {states}")
        if docs and not pending:
            failed = [n for n, st in states.items() if st == "failed"]
            if failed:
                print(f"WARNING extraction failed for: {failed}")
            return states
        if time.time() >= deadline:
            raise SystemExit(
                f"extraction not finished after {timeout_s}s: {states} "
                "(check arq worker logs; run not started)"
            )
        sleep(poll_s)


def main():
    dry = "--dry-run" in sys.argv
    docs = [
        (
            "nordwind_comptes_annuels_2022_2024.pdf",
            make_pdf(FINANCIALS.splitlines()),
            "application/pdf",
        ),
        (
            "nordwind_management_presentation.pdf",
            make_pdf(PRESENTATION.splitlines()),
            "application/pdf",
        ),
        (
            "nordwind_audit_opinion_2024.pdf",
            make_pdf(AUDIT_OPINION.splitlines()),
            "application/pdf",
        ),
        (
            "nordwind_interim_h1_2025.pdf",
            make_pdf(INTERIM.splitlines()),
            "application/pdf",
        ),
        (
            "nordwind_balance_et_pl_2024.xlsx",
            make_xlsx(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
    ]
    for name, content, _ in docs:
        print(f"doc {name}: {len(content)} bytes")
    if dry:
        print("dry-run OK")
        return
    pw = open("/root/fany-admin-password.txt").read()
    m = re.search(r"password:\s*(\S+)", pw)
    password = m.group(1) if m else pw.strip().splitlines()[-1]
    status, tok = req("POST", "/bff/auth/login", body={"email": ADMIN_EMAIL, "password": password})
    assert status == 200, f"login failed {status}: {tok}"
    token = tok["access_token"]
    print("login OK")
    for name, content, mime in docs:
        res = upload(token, name, content, mime)
        print(f"uploaded {name}: {res.get('ulid') or res.get('id') or res}")
    wait_for_extraction(token)
    body = {
        "mode": "full",
        "sector": "industrial components",
        "size_band": "mid-market",
        "diligence": {
            "workflow": "financial_dd",
            "workstreams": [
                "data_room",
                "financial_dd",
                "commercial_dd",
                "lbo_review",
                "spa_review",
            ],
            "context": {
                "perspective": "buy_side",
                "currency": "EUR",
                "accounting_framework": "French GAAP (PCG)",
                "periods": ["2022", "2023", "2024"],
                "deal_multiple": 8.5,
                "investment_thesis": "Demo fictive Nordwind Components SAS",
            },
        },
    }
    print("starting run (synchronous, may take minutes)...")
    t0 = time.time()
    status, run = req(
        "POST", f"/bff/agents/run?deal_id={DEAL_ID}", token=token, body=body, timeout=1800
    )
    print(f"run HTTP {status} in {time.time()-t0:.0f}s")
    run_id = run.get("run_id")
    print("run_id:", run_id, "status:", run.get("status"), "confidence:", run.get("confidence"))
    if run.get("adjusted_financials"):
        print("adjusted_financials:", json.dumps(run["adjusted_financials"])[:1200])
    if run_id:
        s, dil = req("GET", f"/bff/deals/{DEAL_ID}/runs/{run_id}/diligence", token=token)
        print("diligence HTTP", s)
        d = dil.get("diligence_result") or dil
        for ws in d.get("workstreams") or []:
            print(
                " workstream",
                ws.get("workstream") or ws.get("id"),
                ws.get("status"),
                ws.get("conclusion"),
            )
        findings = d.get("findings") or []
        print(f"findings: {len(findings)}")
        for f in findings[:15]:
            print(
                "  -",
                f.get("workstream"),
                "|",
                f.get("title"),
                "| amount:",
                f.get("amount"),
                "| grade:",
                f.get("support_grade"),
            )
        print("open_items:", len(d.get("open_items") or []))
        print(
            "conclusion:",
            d.get("conclusion"),
            "reliability:",
            (d.get("reconciliation_assessment") or {}).get("reliability"),
        )
        s, ready = req("GET", f"/bff/documents/{DEAL_ID}/readiness", token=token)
        print("readiness HTTP", s, json.dumps(ready)[:600])
    print(f"DEMO DONE deal_id={DEAL_ID} — open https://app.getfany.com and select this deal")


if __name__ == "__main__":
    main()
