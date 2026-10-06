"""IC-grade distribution: expiring share links + access log + watermark (AGENTS_26).

Deal PDFs travel to lenders, co-investors and LPs — that is where a fund's
confidentiality exposure lives. This module makes Fany's outputs behave like
documents from a firm that understands how deal documents move:

- **Expiring, revocable links.** A token grants access to one artifact until it
  expires or is revoked.
- **Access log.** Every open records who/when/IP — "the lender opened the pack
  14 times" is negotiation intelligence.
- **Per-recipient watermark.** The served PDF carries the recipient's email +
  timestamp + deal code diagonally across every page (pypdf + reportlab — no new
  dependency), generated at share time, never baked into the master.

# ponytail: in-memory share/access store; move to Postgres when links must
# survive a restart. Token is secrets.token_urlsafe (unguessable).
"""

from __future__ import annotations

import io
import secrets
from datetime import UTC, datetime, timedelta

from fany_config import new_id
from pydantic import BaseModel, Field


class ShareLink(BaseModel):
    """One shared artifact grant."""

    id: str = Field(default_factory=new_id)
    token: str
    deal_id: str
    artifact: str = Field(..., description="e.g. 'one_page' | 'analysis_pack'.")
    recipient_email: str
    watermark: bool = True
    created_at: str
    expires_at: str
    revoked: bool = False

    def is_live(self, *, at: datetime | None = None) -> bool:
        now = at or datetime.now(UTC)
        return not self.revoked and now < datetime.fromisoformat(self.expires_at)


class ShareAccess(BaseModel):
    """One access event against a share link."""

    share_id: str
    accessed_at: str
    ip: str | None = None


class ShareStore:
    """In-memory share-link + access-log store."""

    def __init__(self) -> None:
        self._by_token: dict[str, ShareLink] = {}
        self._by_id: dict[str, ShareLink] = {}
        self._accesses: dict[str, list[ShareAccess]] = {}

    def create(
        self,
        deal_id: str,
        *,
        artifact: str,
        recipient_email: str,
        expires_in_days: int,
        watermark: bool = True,
    ) -> ShareLink:
        now = datetime.now(UTC)
        link = ShareLink(
            token=secrets.token_urlsafe(32),
            deal_id=deal_id,
            artifact=artifact,
            recipient_email=recipient_email,
            watermark=watermark,
            created_at=now.isoformat(),
            expires_at=(now + timedelta(days=expires_in_days)).isoformat(),
        )
        self._by_token[link.token] = link
        self._by_id[link.id] = link
        return link

    def resolve(self, token: str, *, ip: str | None = None) -> ShareLink | None:
        """Return the link and record an access, or None if invalid/expired."""
        link = self._by_token.get(token)
        if link is None or not link.is_live():
            return None
        self._accesses.setdefault(link.id, []).append(
            ShareAccess(share_id=link.id, accessed_at=datetime.now(UTC).isoformat(), ip=ip)
        )
        return link

    def revoke(self, deal_id: str, share_id: str) -> bool:
        link = self._by_id.get(share_id)
        if link is None or link.deal_id != deal_id:
            return False
        link.revoked = True
        return True

    def list_for_deal(self, deal_id: str) -> list[ShareLink]:
        return [s for s in self._by_id.values() if s.deal_id == deal_id]

    def accesses(self, share_id: str) -> list[ShareAccess]:
        return list(self._accesses.get(share_id, []))


class PostgresShareStore(ShareStore):
    """Production share store backed by postgres (Fable review P0 #1).

    Share links are a confidentiality record: revocation and the access log must
    survive a restart and be visible across replicas (a token minted by a
    sibling must resolve here). Every mutation writes through to
    ``share_links`` / ``share_accesses`` (schema in
    ``infra/init/output_schema.sql``); reads go to the table. Constructed lazily
    from the DSN so the service boots without a live postgres.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        super().__init__()
        self._dsn = dsn
        self._conn: object | None = None

    def _connect(self) -> object:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        conn.autocommit = True
        self._conn = conn
        return self._conn

    def _row_to_link(self, row: tuple[object, ...]) -> ShareLink:  # pragma: no cover
        return ShareLink(
            id=str(row[0]),
            token=str(row[1]),
            deal_id=str(row[2]),
            artifact=str(row[3]),
            recipient_email=str(row[4]),
            watermark=bool(row[5]),
            created_at=str(row[6]),
            expires_at=str(row[7]),
            revoked=bool(row[8]),
        )

    _COLS = (
        "id, token, deal_id, artifact, recipient_email, watermark, created_at, expires_at, revoked"
    )

    def create(
        self,
        deal_id: str,
        *,
        artifact: str,
        recipient_email: str,
        expires_in_days: int,
        watermark: bool = True,
    ) -> ShareLink:  # pragma: no cover - integration only
        link = super().create(
            deal_id,
            artifact=artifact,
            recipient_email=recipient_email,
            expires_in_days=expires_in_days,
            watermark=watermark,
        )
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                f"INSERT INTO share_links ({self._COLS}) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    link.id,
                    link.token,
                    link.deal_id,
                    link.artifact,
                    link.recipient_email,
                    link.watermark,
                    link.created_at,
                    link.expires_at,
                    link.revoked,
                ),
            )
            conn.commit()  # type: ignore[attr-defined]
        return link

    def resolve(self, token: str, *, ip: str | None = None) -> ShareLink | None:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(f"SELECT {self._COLS} FROM share_links WHERE token = %s", (token,))
            row = cur.fetchone()
        if row is None:
            return None
        link = self._row_to_link(row)
        if not link.is_live():
            return None
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "INSERT INTO share_accesses (share_id, accessed_at, ip) VALUES (%s, %s, %s)",
                (link.id, datetime.now(UTC).isoformat(), ip),
            )
            conn.commit()  # type: ignore[attr-defined]
        return link

    def revoke(self, deal_id: str, share_id: str) -> bool:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "UPDATE share_links SET revoked = TRUE "
                "WHERE id = %s AND deal_id = %s RETURNING id",
                (share_id, deal_id),
            )
            found = cur.fetchone() is not None
            conn.commit()  # type: ignore[attr-defined]
        return found

    def list_for_deal(self, deal_id: str) -> list[ShareLink]:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                f"SELECT {self._COLS} FROM share_links WHERE deal_id = %s ORDER BY created_at DESC",
                (deal_id,),
            )
            rows = cur.fetchall()
        return [self._row_to_link(r) for r in rows]

    def accesses(self, share_id: str) -> list[ShareAccess]:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "SELECT share_id, accessed_at, ip FROM share_accesses "
                "WHERE share_id = %s ORDER BY accessed_at",
                (share_id,),
            )
            rows = cur.fetchall()
        return [
            ShareAccess(
                share_id=str(r[0]),
                accessed_at=str(r[1]),
                ip=str(r[2]) if r[2] is not None else None,
            )
            for r in rows
        ]


def get_share_store(dsn: str | None = None) -> ShareStore:
    """Return a share store: postgres when a DSN is set, else in-memory."""
    if dsn:
        return PostgresShareStore(dsn)
    return ShareStore()


def watermark_pdf(content: bytes, text: str, *, footer: str | None = None) -> bytes:
    """Stamp ``text`` diagonally across every page of a PDF.

    Uses reportlab to draw a single translucent overlay and pypdf to merge it
    onto each page. ``footer``, when given, is drawn as a small confidentiality
    disclosure line along the bottom margin (plan §1). Returns the original
    bytes unchanged if the content is not a parseable PDF (so a hermetic non-PDF
    fixture still round-trips).
    """
    try:
        from pypdf import PdfReader, PdfWriter
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
    except Exception:  # pragma: no cover - deps always present in this repo
        return content

    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception:
        return content
    if not reader.pages:
        return content

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.saveState()
    c.setFont("Helvetica-Bold", 28)
    c.setFillGray(0.5, 0.28)  # light grey, ~28% opacity
    c.translate(A4[0] / 2, A4[1] / 2)
    c.rotate(45)
    c.drawCentredString(0, 0, text)
    c.restoreState()
    if footer:
        # Confidentiality disclosure along the bottom margin (plan §1).
        c.saveState()
        c.setFont("Helvetica", 6.5)
        c.setFillGray(0.35, 0.6)
        c.drawCentredString(A4[0] / 2, 14, footer)
        c.restoreState()
    c.save()
    buf.seek(0)
    stamp = PdfReader(buf).pages[0]

    writer = PdfWriter()
    for page in reader.pages:
        page.merge_page(stamp)
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


__all__ = [
    "PostgresShareStore",
    "ShareAccess",
    "ShareLink",
    "ShareStore",
    "get_share_store",
    "watermark_pdf",
]
