# Learngram System Architecture

Learngram turns technical documentation, engineering blogs, uploaded files, and web articles into a grounded, Twitter-style learning feed backed by a concept knowledge graph. Every card shown in the feed is anchored to retrieved source chunks and scored by a faithfulness judge before it becomes visible.

This document separates the system into four views:

1. **System Architecture** — how the workspace packages, database, and model providers connect.
2. **Ingestion, RAG & Quality Gate Pipeline** — how raw sources become verified feed cards.
3. **Database Schema (ER Diagram)** — all 11 PostgreSQL + `pgvector` tables and their relationships.
4. **Rabbit Hole & RLHF Feedback Loop** — how user exploration and feedback shape ranking, prompt tuning, and evaluation.

---

## 1. System Architecture

The repository is a `uv` Python workspace paired with a Next.js 15 App Router frontend:

- **`apps/web`** — Next.js 15 / React 19 dark-mode UI: ranked feed (`/`), rabbit-hole concept explorer (`/concept/[slug]`), full-text/hybrid search (`/search`), interactive ReactFlow knowledge graph (`/graph`), saved bookmarks (`/saved`), learning progress dashboard (`/stats`), and file/URL ingestion (`/ingest`).
- **`services/api`** — FastAPI backend serving feed ranking, graph traversal, hybrid search, interactions/bookmarks, feedback analytics, and background ingestion jobs.
- **`services/ingestion`** — Offline and triggered pipeline jobs: scrapers, file/URL converters, LLM concept extraction, two-pass graph promotion, chunking/embedding, RAG card & persona generation, RLHF prompt tuning (`tune-analogies`), and evaluation (`eval-cards`).
- **`services/shared`** — Shared `psycopg` connection pool, SQL migration runner, `pgvector` helpers, Pydantic settings, and swappable LLM/embedding provider factories.
- **`db`** — PostgreSQL 16 with `pgvector` (HNSW cosine indexes) and GIN full-text search indexes, managed via 11 idempotent SQL migrations in `db/migrations/` and a starter seed graph in `db/seed/`.

```mermaid
flowchart LR
    User["Learner Browser"] --> Web["apps/web (Next.js 15 App Router)"]

    Web -->|"REST JSON + Multipart"| API["services/api (FastAPI)"]
    API -->|"SQL + pgvector + FTS"| DB["db (PostgreSQL + pgvector)"]
    API -->|"BackgroundTasks: run_pipeline"| Ingest["services/ingestion (Pipeline & CLI)"]

    CLI["Operator CLI (uv run ...)"] --> Ingest
    Ingest -->|"Read/Write Graph, Chunks, Cards"| DB

    API --> Shared["services/shared (Pool, Config, Adapters)"]
    Ingest --> Shared

    Shared -->|"LLM_PROVIDER / EMBEDDING_PROVIDER = gemini"| Gemini["Gemini API (gemini-2.5-flash, text-embedding-004)"]
    Shared -->|"LLM_PROVIDER / EMBEDDING_PROVIDER = ollama"| Ollama["Local Ollama (qwen2.5, nomic-embed-text)"]
```

### Provider Independence

`LLM_PROVIDER` and `EMBEDDING_PROVIDER` are configured independently in `.env`. A common local/cloud split is generating with Gemini and embedding locally with Ollama (`nomic-embed-text`), or running fully local on Ollama. The Ollama embedding adapter automatically prepends Nomic's required `search_document:` and `search_query:` prefixes.

---

## 2. Ingestion, RAG & Quality Gate Pipeline

Raw content enters through four source paths, lands in `documents`, and passes through extraction, two-pass graph promotion, scoped embedding, RAG retrieval, generation, and a faithfulness gate with single retry-with-feedback.

```mermaid
flowchart TD
    S1["System Design Primer (ingest-primer)"] --> Convert["Convert & Clean (markitdown / trafilatura)"]
    S2["Engineering Blogs (ingest-blogs)"] --> Convert
    S3["File Upload (ingest-file / POST /ingest)"] --> Convert
    S4["Web Article URL (POST /ingest/url + SSRF Guard)"] --> Convert

    Convert --> Docs["Store in documents table"]
    Docs --> Extract["LLM Concept Extraction (extract.py)"]
    Extract --> Proposals["Stage in proposals table (nodes & edges)"]

    Proposals --> Pass1["Pass 1: Approve Nodes + source_links (review / graph_ops)"]
    Pass1 --> Pass2["Pass 2: Approve Edges across all nodes (review / graph_ops)"]
    Pass2 --> ScopedEmbed["Scoped Embedding: embed_nodes, chunk_documents, embed_chunks"]

    ScopedEmbed --> Chunks["pgvector HNSW Index (document_chunks)"]
    Chunks --> Retrieve["RAG Retrieval (cosine distance <= rag_max_distance)"]

    Retrieve --> GroundCheck{"Chunks found?"}
    GroundCheck -->|"No (0 chunks)"| Skip["Skip card (no ungrounded generation)"]
    GroundCheck -->|"Yes (up to k=4 chunks)"| Draft["Generate Card / Persona Post (generation_rules.md + voice)"]

    Draft --> Judge["Faithfulness Judge (0.0 to 1.0 + reason)"]
    Judge --> ScoreCheck{"score >= 0.6?"}
    ScoreCheck -->|"Yes"| Save["Save to cards with source_doc_ids & quality_score"]
    ScoreCheck -->|"No (first attempt)"| Retry["Retry Once with Judge Feedback Appended"]
    Retry --> ReJudge["Re-Judge Faithfulness"]
    ReJudge --> RetryCheck{"score >= 0.6?"}
    RetryCheck -->|"Yes"| Save
    RetryCheck -->|"No"| Discard["Discard Card"]

    Save --> FeedGate["Feed Gate (GET /feed WHERE quality_score >= 0.6)"]
```

### Why Two-Pass Graph Promotion & Scoped Embedding?

- **Two-pass promotion** promotes all pending `node` proposals first (Pass 1) before resolving `edge` proposals (Pass 2). That prevents cross-document edges from failing when a batch introduces both endpoints in different files.
- **Scoped embedding** passes only the newly touched `doc_ids` and `node_ids` during `run_pipeline()` so uploading one PDF does not re-scan every document and node in the database. Full-database CLI runs (`uv run embed`) still scan all unembedded rows when no filter is passed.
- **Hard grounding invariant**: if `retrieve_grounding()` returns zero chunks within `rag_max_distance` (`0.34` for Ollama `nomic-embed-text`, `0.50` for Gemini), generation is skipped rather than falling back to parametric model memory.

---

## 3. Database Schema (ER Diagram)

Learngram uses 11 tables across migrations `0001_init.sql` through `0011_indexes_and_constraints.sql`.

> Note on Mermaid types below: PostgreSQL array and vector types (`vector(768)`, `uuid[]`, `text[]`) are written as single-token labels (`vector_768`, `uuid_array`, `text_array`) to keep the ER diagram parser-safe.

```mermaid
erDiagram
    nodes {
        uuid id PK
        text name
        text slug UK
        text short_description
        vector_768 embedding
        text topic
        smallint depth_level
        timestamptz created_at
    }

    edges {
        uuid from_node_id PK,FK
        uuid to_node_id PK,FK
        relationship_type relationship_type PK
        real weight
    }

    documents {
        uuid id PK
        text source_url
        source_type source_type
        text title
        text raw_text
        text cleaned_text
        text_array topic_tags
        timestamptz ingested_at
        timestamptz processed_at
    }

    document_chunks {
        uuid id PK
        uuid document_id FK
        int ordinal
        text content
        vector_768 embedding
        timestamptz created_at
    }

    source_links {
        uuid node_id PK,FK
        uuid document_id PK,FK
        real relevance_score
    }

    proposals {
        uuid id PK
        uuid document_id FK
        proposal_kind kind
        jsonb payload
        proposal_status status
        timestamptz created_at
        timestamptz reviewed_at
    }

    personas {
        uuid id PK
        text slug UK
        text display_name
        text bio
        text voice
        text post_style
        text accent_color
        text avatar_emoji
        timestamptz created_at
    }

    cards {
        uuid id PK
        uuid node_id FK
        uuid persona_id FK
        text hook
        text body
        card_format format
        text post_style
        uuid_array source_doc_ids
        real quality_score
        timestamptz created_at
    }

    interactions {
        uuid id PK
        uuid card_id FK
        uuid node_id FK
        text event_type
        int linger_ms
        timestamptz created_at
    }

    card_feedback {
        uuid id PK
        uuid card_id FK
        uuid node_id
        text rating
        text comment
        timestamptz created_at
    }

    ingest_jobs {
        uuid id PK
        text filename
        ingest_status status
        text step
        text message
        int nodes_added
        int cards_added
        timestamptz created_at
        timestamptz finished_at
    }

    nodes ||--o{ edges : "from_node_id"
    nodes ||--o{ edges : "to_node_id"
    nodes ||--o{ source_links : "supported by"
    documents ||--o{ source_links : "grounds"
    documents ||--o{ document_chunks : "split into"
    documents ||--o{ proposals : "yields"
    nodes ||--o{ cards : "explained by"
    personas ||--o{ cards : "authors"
    cards ||--o{ interactions : "receives"
    nodes ||--o{ interactions : "explored via"
    cards ||--o{ card_feedback : "rated by"
```

### Key Indexes

| Table | Index | Purpose |
| --- | --- | --- |
| `nodes` | `idx_nodes_embedding` (HNSW cosine) | Concept similarity & hybrid search |
| `nodes` | `idx_nodes_fts` (GIN `tsvector`) | Full-text search across name, description, topic |
| `document_chunks` | `idx_document_chunks_embedding` (HNSW cosine) | Top-`k` RAG grounding retrieval |
| `cards` | `idx_cards_feed_visible` (partial `WHERE quality_score >= 0.6`) | Fast feed queries over passing cards |
| `cards` | `idx_cards_fts` (GIN `tsvector`) | Full-text search across card hooks and bodies |
| `interactions` | `idx_interactions_card_event`, `idx_interactions_event_created` | Bookmark state, exploration stats, feed ranking |
| `card_feedback` | `idx_card_feedback_card_created` | Latest user rating, upvotes/downvotes, RLHF export |

---

## 4. Rabbit Hole & RLHF Feedback Loop

User actions close two loops at different time scales:

- **Online loop (immediate)**: `go_deeper`, `save`, `not_interested`, and thumbs up/down votes immediately affect `GET /feed?sort=ranked` and `GET /stats`.
- **Offline loop (batch)**: accumulated `card_feedback` rows feed `uv run tune-analogies` (which updates `prompts/analogy_system.md`) and `uv run eval-cards` (which audits rule compliance, judge-vs-human calibration, and graph coverage before regeneration).

```mermaid
sequenceDiagram
    participant User as Learner
    participant Web as apps/web
    participant API as services/api
    participant DB as PostgreSQL
    participant Pipe as services/ingestion
    participant Prompts as prompts/analogy_system.md

    User->>Web: Browse ranked feed
    Web->>API: GET /feed?sort=ranked
    API->>DB: Score cards (quality + feedback + node/topic affinity - not_interested)
    DB-->>API: Ranked page + total count
    API-->>Web: FeedResponse

    User->>Web: Click Go Deeper on card
    Web->>API: POST /interactions (event_type=go_deeper)
    API->>DB: Insert interaction row
    Web->>API: GET /nodes/{slug}
    API->>DB: Load node, cards, incoming/outgoing edges, sources
    DB-->>API: Concept detail + neighbors
    API-->>Web: Concept Explorer (/concept/{slug})

    User->>Web: Bookmark card or vote up/down + comment
    Web->>API: POST /cards/{id}/save or POST /feedback
    API->>DB: Persist save interaction or card_feedback row
    API-->>Web: Updated state (reflected in /feed and /stats)

    Note over Pipe,Prompts: Offline RLHF & Calibration Loop
    Pipe->>DB: uv run tune-analogies (read card_feedback + card bodies)
    DB-->>Pipe: Upvoted/downvoted cards and comments
    Pipe->>Prompts: Distill preferences and append style notes

    Pipe->>DB: uv run eval-cards (audit rules, judge vs human, graph health)
    DB-->>Pipe: Cards, feedback, nodes, edges
    Pipe-->>Pipe: Report compliance, precision@0.6, false positives, orphans
    Pipe->>DB: uv run generate --regen / generate-posts
```

### Feed Ranking Formula (`sort=ranked`)

`GET /feed?sort=ranked` orders quality-passing cards (`quality_score >= 0.6`) by:

```text
score = quality_score * 2.0
      + (upvotes - downvotes) * 0.5
      + 0.8   (if user saved or went deeper on this concept)
      + 0.4   (if user saved or went deeper on this topic)
      - 3.0   (if user marked card not_interested)
```

Deterministic tie-breaking (`created_at DESC, id DESC`) guarantees that offset pagination never duplicates or skips cards across pages.
