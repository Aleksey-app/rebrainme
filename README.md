RSS (РИА, ТАСС, Ъ)
      │  poll каждые 5 мин / POST /refresh
      ▼
┌─────────────┐  publish   ┌─────────┐  consume   ┌──────────────────┐
│  monitor    │──────────▶ │  redis  │──────────▶ │  worker          │
│  FastAPI +  │            │(broker) │            │  FastStream +    │
│  feedparser │            └─────────┘            │  SpaCy ru_core   │
└─────────────┘                                   └────────┬─────────┘
                                                           ▼
                                                   ┌──────────────┐
                                                   │  postgres:16 │
                                                   └──────────────┘
