from typing import Any

import spacy

from shared.settings import Settings

settings = Settings()

_nlp: spacy.Language | None = None


def load_model() -> None:
    """Load the spaCy model exactly once at worker startup."""
    global _nlp
    if _nlp is None:
        _nlp = spacy.load(settings.spacy_model)


def extract_entities(text: str) -> list[tuple[str, str, int]]:
    """Run NER on text, aggregate counts per (entity_text, label).

    Returns a list of (entity_text, label, count) tuples.
    Only PER, ORG, LOC labels are kept.
    """
    if _nlp is None:
        raise RuntimeError("spaCy model not loaded. Call load_model() first.")

    doc: Any = _nlp(text)
    counts: dict[tuple[str, str], int] = {}
    for ent in doc.ents:
        if ent.label_ in ("PER", "ORG", "LOC"):
            key = (ent.text, ent.label_)
            counts[key] = counts.get(key, 0) + 1

    return [(entity_text, label, count) for (entity_text, label), count in counts.items()]
