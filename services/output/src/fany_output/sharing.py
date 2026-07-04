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


def watermark_pdf(content: bytes, text: str) -> bytes:
    """Stamp ``text`` diagonally across every page of a PDF.

    Uses reportlab to draw a single translucent overlay and pypdf to merge it
    onto each page. Returns the original bytes unchanged if the content is not a
    parseable PDF (so a hermetic non-PDF fixture still round-trips).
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


__all__ = ["ShareAccess", "ShareLink", "ShareStore", "watermark_pdf"]
