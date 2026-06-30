"""PDF rendering for the output layer (AGENTS_09).

Public surface:
    PackRenderer — renders the one-page + analysis-pack PDFs from an
    :class:`OutputContext`, plus a citation index mapping every displayed
    number to its audit-trail entity ULID.
"""

from fany_output.render.renderer import BrandConfig, PackRenderer, RenderedPdfs

__all__ = ["BrandConfig", "PackRenderer", "RenderedPdfs"]
