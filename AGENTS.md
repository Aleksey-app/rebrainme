# AGENTS.md

Event-driven news monitoring: monitor → Redis → worker (spaCy NER) → PostgreSQL.
Run: `docker compose up --build` (details in README.md).

Services:
- monitor: FastAPI RSS poller, publishes JSON to Redis channel "news".
- worker: FastStream subscriber on "news", spaCy NER, writes to PostgreSQL.
- redis: pub/sub broker.
- postgres: news and entities tables.

Documentation map:
- docs/architecture — domain maps: overview, data model, message contract.
- docs/design-docs — validated decisions: broker choice, core beliefs.
- docs/execution-plans — current work plans.
- docs/technical-debt — known issues.
- docs/principles — agent workflow norms.
- memory/ — working state.

Before changing the API or message contract — docs/architecture/message-contract.md
Before changing the DB schema or queries — docs/architecture/data-model.md
Before proposing a broker change or adding a queue — docs/design-docs/broker-choice.md
Before declaring an issue a bug or fixing it on the fly — docs/technical-debt/known-issues.md (the delay may be deliberate)
Before changing agent workflow norms — docs/principles/agent-workflow.md
Before starting or tracking work — docs/execution-plans/
Before starting any task — memory/active-context.md
After completing a task — memory/progress.md, memory/active-context.md, memory/decisions.md
