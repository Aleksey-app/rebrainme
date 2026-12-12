# AGENTS.md — worker

FastStream subscriber on channel "news".
Input validated via NewsMessage.model_validate_json on raw body.
Loads spaCy model ru_core_news_sm at startup (heavy, mind startup time).
Inserts news via ON CONFLICT (link) DO NOTHING.
Entities inserted only if the news row was inserted (RETURNING id).
NER labels kept: PER, ORG, LOC.

Data model: docs/architecture/data-model.md
