"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bookmark, Loader2 } from "lucide-react";
import { FeedCard } from "@/components/feed-card";
import { fetchFeed } from "@/lib/api";
import type { FeedCardData } from "@/lib/types";

export default function SavedPage() {
  const [cards, setCards] = useState<FeedCardData[]>([]);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (offset = 0, append = false) => {
    if (append) setLoadingMore(true);
    else {
      setLoading(true);
      setError(null);
    }
    try {
      const res = await fetchFeed({ saved: true, limit: 20, offset });
      setCards((prev) => (append ? [...prev, ...res.items] : res.items));
      setNextOffset(res.next_offset);
      setHasMore(res.has_more);
    } catch {
      setError("Could not load saved posts — is the API running on :8000?");
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  }, []);

  useEffect(() => {
    void load(0, false);
  }, [load]);

  function handleSaveChange(cardId: string, saved: boolean) {
    if (!saved) {
      setCards((prev) => prev.filter((c) => c.id !== cardId));
    }
  }

  return (
    <div className="feed-scroll mobile-safe-bottom">
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 10,
          background: "rgba(13,13,15,0.88)",
          backdropFilter: "blur(12px)",
          borderBottom: "1px solid var(--border)",
          padding: "14px 20px",
        }}
      >
        <h1
          style={{
            margin: 0,
            fontSize: 20,
            fontWeight: 800,
            color: "var(--text)",
          }}
        >
          Bookmarks
        </h1>
        <p
          style={{
            margin: "2px 0 0",
            fontSize: 13,
            color: "var(--text-muted)",
          }}
        >
          Saved posts for later review.
        </p>
      </div>

      {loading ? (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 8,
            padding: "56px 24px",
            color: "var(--text-muted)",
            fontSize: 14,
          }}
        >
          <Loader2 size={18} className="spin" />
          <span>Loading bookmarks…</span>
        </div>
      ) : error ? (
        <div
          style={{
            padding: "64px 24px",
            textAlign: "center",
            color: "var(--text-muted)",
            fontSize: 14,
          }}
        >
          {error}
        </div>
      ) : cards.length === 0 ? (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 12,
            padding: "80px 24px",
            color: "var(--text-muted)",
            textAlign: "center",
          }}
        >
          <Bookmark size={30} />
          <p style={{ margin: 0, fontSize: 14 }}>No saved posts yet.</p>
          <Link
            href="/"
            style={{
              padding: "7px 16px",
              borderRadius: 99,
              background: "var(--text)",
              color: "var(--bg)",
              fontSize: 13,
              fontWeight: 700,
              textDecoration: "none",
            }}
          >
            Browse feed
          </Link>
        </div>
      ) : (
        <>
          {cards.map((card) => (
            <FeedCard
              key={card.id}
              card={{ ...card, saved: true }}
              onSaveChange={handleSaveChange}
            />
          ))}
          {hasMore && (
            <div
              style={{
                display: "flex",
                justifyContent: "center",
                padding: "24px 16px 36px",
              }}
            >
              <button
                type="button"
                disabled={loadingMore}
                onClick={() => void load(nextOffset ?? cards.length, true)}
                style={{
                  padding: "10px 24px",
                  borderRadius: 99,
                  background: "var(--surface-2)",
                  border: "1px solid var(--border-strong)",
                  color: "var(--text)",
                  fontSize: 14,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {loadingMore ? "Loading…" : "Load more"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
