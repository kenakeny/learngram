-- Performance indexes for feed ranking, search, interactions, and ingestion.
-- All statements are idempotent (IF NOT EXISTS).

CREATE INDEX IF NOT EXISTS idx_cards_quality_score
    ON cards (quality_score);

CREATE INDEX IF NOT EXISTS idx_cards_feed_visible
    ON cards (quality_score, persona_id)
    WHERE quality_score >= 0.6;

CREATE INDEX IF NOT EXISTS idx_documents_processed_at
    ON documents (processed_at);

CREATE INDEX IF NOT EXISTS idx_interactions_card_event
    ON interactions (card_id, event_type);

CREATE INDEX IF NOT EXISTS idx_interactions_event_created
    ON interactions (event_type, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_card_feedback_card_created
    ON card_feedback (card_id, created_at DESC);

-- Full-text search indexes for GET /search
CREATE INDEX IF NOT EXISTS idx_nodes_fts
    ON nodes
    USING GIN (to_tsvector('english', coalesce(name, '') || ' ' || coalesce(short_description, '') || ' ' || coalesce(topic, '')));

CREATE INDEX IF NOT EXISTS idx_cards_fts
    ON cards
    USING GIN (to_tsvector('english', coalesce(hook, '') || ' ' || coalesce(body, '')));
