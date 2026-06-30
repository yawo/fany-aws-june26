"""Multi-language report generation (Year 2).

# ponytail: stub for Year 2
Provides language support for output pack labels and narratives. The
translation function is a placeholder for an LLM-powered translation step.
"""

from __future__ import annotations

SUPPORTED_LANGUAGES: dict[str, str] = {
    "en": "English",
    "fr": "French",
    "nl": "Dutch",
    "de": "German",
}


def translate_labels(labels: dict[str, str], target_lang: str) -> dict[str, str]:
    """Translate report labels to the target language.

    # ponytail: stub for Year 2
    Returns labels unchanged until the LLM translation integration lands.
    Currently a pass-through; production will call the LLM router with a
    translation prompt for each label value.
    """
    if target_lang not in SUPPORTED_LANGUAGES:
        raise ValueError(
            f"unsupported language {target_lang!r}; "
            f"supported: {', '.join(SUPPORTED_LANGUAGES)}"
        )
    # Placeholder: return input labels unchanged.
    return dict(labels)


__all__ = ["SUPPORTED_LANGUAGES", "translate_labels"]
