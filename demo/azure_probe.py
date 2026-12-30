"""Live probe for the Azure/provider capability slots.

Run inside the app container (env slots already injected):

    sudo docker exec fany-app python /app/demo/azure_probe.py

(adjust path to where the checkout is mounted; on the GCP VM the repo
is at /opt/fany on the host and demo/ ships in the image checkout).

Each capability prints one line: ``OK``/``FAIL`` + detail (HTTP status
or error excerpt). API keys are never printed. Exit code 0 only if
every configured capability passes; unconfigured slots FAIL loudly
naming the vars, so a green run means the live wire shapes work.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

Probe = Callable[[], str]


def _err(exc: BaseException) -> str:
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    text = f"{type(exc).__name__}: {exc}"[:300]
    return f"HTTP {status} {text}" if status else text


def probe_chat() -> str:
    from fany_llm import chat_complete

    out = chat_complete(
        "fast_extract",
        [{"role": "user", "content": "Reply with the single word: pong"}],
        max_tokens=256,  # reasoning models burn tokens before replying
    )
    if not out.strip():
        raise ValueError("empty chat completion")
    return f"reply={out.strip()[:60]!r}"


def probe_embedding() -> str:
    from fany_llm import create_embeddings

    vectors = create_embeddings(["Fany azure probe"])
    if not vectors or not vectors[0]:
        raise ValueError("empty embedding vector")
    return f"dim={len(vectors[0])}"


def probe_rerank() -> str:
    from fany_graph.linker.rerank import rerank

    docs = [
        {"text": "The cat sits on the mat."},
        {"text": "Quarterly revenue grew 12 percent year on year."},
        {"text": "EBITDA margin expanded after cost cuts."},
    ]
    ranked = rerank("financial results revenue EBITDA", docs, top_k=3)
    # TF-IDF fallback has no rerank_score; its presence proves the
    # provider call succeeded instead of silently degrading.
    if not ranked or "rerank_score" not in ranked[0]:
        raise ValueError("no rerank_score (provider call failed, TF-IDF fallback)")
    return f"top={ranked[0]['text'][:50]!r} score={ranked[0]['rerank_score']:.4f}"


def probe_parse() -> str:
    # 1-page PDF generated with PyMuPDF (present in the app image).
    import fitz
    from fany_ingestion.extractor import extract_with_cohere_parse

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Fany probe document. Revenue 2024: 45.6 MEUR.")
    pdf = doc.tobytes()
    blocks, tables, pages = extract_with_cohere_parse(pdf, "probe.pdf")
    text = " ".join(b.text for b in blocks).strip()
    if not text:
        raise ValueError("empty parse result")
    return f"pages={pages} tables={len(tables)} text={text[:80]!r}"


def probe_decision() -> str:
    from fany_llm import DecisionQuestion, decide

    result = decide(
        "Revenue grew 12% and EBITDA margin expanded.",
        [
            DecisionQuestion(
                id="positive",
                question="Is this financial performance positive?",
                kind="noul",
            ),
            DecisionQuestion(
                id="trend",
                question="What is the trend?",
                kind="choice",
                choices=("improving", "stable", "declining"),
            ),
        ],
    )
    answers = {a.id: a.value for a in result.answers}
    if not answers:
        raise ValueError("no decision answers")
    return f"answers={answers}"


PROBES: tuple[tuple[str, Probe], ...] = (
    ("chat_primary", probe_chat),
    ("embedding", probe_embedding),
    ("reranking", probe_rerank),
    ("doc_parse", probe_parse),
    ("decision", probe_decision),
)


def run_probes(probes: Any = PROBES) -> int:
    failures = 0
    for name, fn in probes:
        try:
            detail = fn()
        except Exception as exc:
            failures += 1
            print(f"FAIL {name}: {_err(exc)}")
        else:
            print(f"OK   {name}: {detail}")
    print(f"azure_probe: {len(probes) - failures}/{len(probes)} OK")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run_probes())
