CREATE TABLE news (
    id SERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    link TEXT NOT NULL UNIQUE,
    published_at TIMESTAMPTZ,
    text TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE entities (
    id SERIAL PRIMARY KEY,
    news_id INTEGER NOT NULL REFERENCES news(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    label TEXT NOT NULL,
    count INTEGER DEFAULT 1
);
