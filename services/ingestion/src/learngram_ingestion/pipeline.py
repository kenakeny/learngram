"""Full auto pipeline: documents → concepts → graph → embeddings → cards.

Given document ids that were just inserted (by ingest_file), this runs every
downstream step with NO human review, so a single "ingest" action turns a file
into feed cards. Both the CLI (`ingest-file`) and the API `/ingest` endpoint call
`run_pipeline`; the optional `progress(step, message)` callback lets the API
stream status into the ingest_jobs row while the CLI just prints.
"""
from learngram_shared.config import settings
from learngram_shared.embeddings.factory import get_embeddings
from learngram_shared.llm.factory import get_llm

from .embed import chunk_documents, embed_chunks, embed_nodes
from .extract import load_existing_topics, process_document
from .generate import RateLimiter
from .graph_ops import auto_approve_edges, auto_approve_nodes
from .personas import generate_posts_for_nodes, load_personas


def _noop(step: str, message: str) -> None:
    pass


def run_pipeline(conn, doc_ids: list, progress=None) -> dict:
    """Extract → auto-approve → embed → generate for the given documents.

    Returns {nodes_added, edges_added, cards_added}. Uses one caller-provided
    connection so it can run inside a CLI process or an API background task.
    """
    progress = progress or _noop
    llm = get_llm()
    embeddings = get_embeddings()
    limiter = RateLimiter(settings.llm_rpm)

    # 1. Extract concepts from each document and promote nodes first (pass 1)
    # so subsequent documents see newly added concepts and avoid duplicates.
    nodes_added = edges_added = 0
    processed_doc_ids: list = []
    for doc_id in doc_ids:
        row = conn.execute(
            "SELECT title, cleaned_text FROM documents WHERE id = %s", (doc_id,)
        ).fetchone()
        if not row or not row[1]:
            continue
        title, text = row

        existing = [
            {"slug": r[0], "name": r[1]}
            for r in conn.execute("SELECT slug, name FROM nodes ORDER BY name").fetchall()
        ]
        existing_topics = load_existing_topics(conn)
        progress("extract", f"reading {title[:50]}")
        process_document(conn, doc_id, title, text, existing, llm, existing_topics, limiter=limiter)

        progress("approve", f"promoting concepts from {title[:50]}")
        nodes_added += auto_approve_nodes(conn, doc_id)
        processed_doc_ids.append(doc_id)

        # Mark processed so an interrupted run can resume where it left off
        # (even when the document yielded zero proposals).
        conn.execute("UPDATE documents SET processed_at = NOW() WHERE id = %s", (doc_id,))
        conn.commit()

    # Pass 2: promote all pending edges across the batch now that every node exists.
    if processed_doc_ids:
        progress("approve", f"linking edges across {len(processed_doc_ids)} document(s)")
        for doc_id in processed_doc_ids:
            edges_added += auto_approve_edges(conn, doc_id)

    # 2. Embed only newly touched nodes + chunk/embed only the processed documents
    #    (needed for RAG grounding without scanning unrelated rows globally).
    touched_doc_ids = [str(d) for d in processed_doc_ids]
    touched_node_ids = (
        [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT node_id FROM source_links WHERE document_id = ANY(%s::uuid[])",
                (touched_doc_ids,),
            ).fetchall()
        ]
        if touched_doc_ids
        else []
    )
    progress("embed", "embedding concepts and sources")
    embed_nodes(conn, embeddings, batch=16, node_ids=touched_node_ids)
    chunk_documents(conn, rechunk=False, doc_ids=touched_doc_ids)
    embed_chunks(conn, embeddings, batch=16, doc_ids=touched_doc_ids)

    # 3. One post per persona for the concepts this ingest introduced (no posts yet).
    new_nodes = conn.execute(
        """
        SELECT DISTINCT n.id, n.name, n.slug, n.topic, n.depth_level, n.short_description
        FROM nodes n
        JOIN source_links sl ON sl.node_id = n.id
        WHERE sl.document_id = ANY(%s::uuid[])
          AND NOT EXISTS (
              SELECT 1 FROM cards c WHERE c.node_id = n.id AND c.persona_id IS NOT NULL
          )
        """,
        ([str(d) for d in doc_ids],),
    ).fetchall()

    cards_added = 0
    if new_nodes:
        personas = load_personas(conn)
        progress("generate", f"writing persona posts for {len(new_nodes)} concept(s)")
        cards_added = generate_posts_for_nodes(conn, new_nodes, personas, llm, embeddings, limiter, progress)

    return {"nodes_added": nodes_added, "edges_added": edges_added, "cards_added": cards_added}
