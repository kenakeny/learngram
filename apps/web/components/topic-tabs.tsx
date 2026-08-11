"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDownWideNarrow, Clock, Loader2, Shuffle, X } from "lucide-react";
import { FeedCard } from "@/components/feed-card";
import { fetchFeed } from "@/lib/api";
import type {
  FeedCardData,
  FeedResponse,
  SortMode,
  TopicCount,
} from "@/lib/types";
import { topicColor } from "@/lib/utils";

const SORT_OPTIONS: {
  value: SortMode;
  label: string;
  icon: React.ElementType;
}[] = [
  { value: "ranked", label: "Ranked", icon: ArrowDownWideNarrow },
  { value: "recent", label: "Recent", icon: Clock },
  { value: "random", label: "Shuffle", icon: Shuffle },
];

function buildFeedUrl(params: {
  topic: string | null;
  persona: string | null;
  sort: SortMode;
}): string {
  const qs = new URLSearchParams();
  if (params.topic) qs.set("topic", params.topic);
  if (params.persona) qs.set("persona", params.persona);
  if (params.sort !== "ranked") qs.set("sort", params.sort);
  const str = qs.toString();
  return str ? `/?${str}` : "/";
}

export function TopicTabs({
  initialFeed,
  initialTopics,
  initialTopic,
  initialPersona,
  initialSort,
  initialApiError,
}: {
  initialFeed: FeedResponse;
  initialTopics: TopicCount[];
  initialTopic: string | null;
  initialPersona: string | null;
  initialSort: SortMode;
  initialApiError: boolean;
}) {
  const router = useRouter();
  const [topics] = useState<TopicCount[]>(initialTopics);
  const [selectedTopic, setSelectedTopic] = useState<string | null>(
    initialTopic
  );
  const [selectedPersona, setSelectedPersona] = useState<string | null>(
    initialPersona
  );
  const [sort, setSort] = useState<SortMode>(initialSort);
  const [seed, setSeed] = useState<number | undefined>(undefined);

  const [cards, setCards] = useState<FeedCardData[]>(initialFeed.items);
  const [nextOffset, setNextOffset] = useState<number | null>(
    initialFeed.next_offset
  );
  const [hasMore, setHasMore] = useState<boolean>(initialFeed.has_more);
  const [total, setTotal] = useState<number>(initialFeed.total);

  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [apiError, setApiError] = useState(initialApiError);

  const abortRef = useRef<AbortController | null>(null);

  // Sync state when server props change (e.g. clicking a topic/persona link in RightSidebar).
  useEffect(() => {
    setSelectedTopic(initialTopic);
    setSelectedPersona(initialPersona);
    setSort(initialSort);
    setCards(initialFeed.items);
    setNextOffset(initialFeed.next_offset);
    setHasMore(initialFeed.has_more);
    setTotal(initialFeed.total);
    setApiError(initialApiError);
  }, [
    initialTopic,
    initialPersona,
    initialSort,
    initialFeed,
    initialApiError,
  ]);

  // Abort any in-flight fetch on unmount.
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const loadFeed = useCallback(
    async (opts: {
      topic: string | null;
      persona: string | null;
      sort: SortMode;
      seed?: number;
      offset?: number;
      append?: boolean;
      syncUrl?: boolean;
    }) => {
      abortRef.current?.abort();
      const ac = new AbortController();
      abortRef.current = ac;

      const isAppend = Boolean(opts.append);
      if (isAppend) {
        setLoadingMore(true);
      } else {
        setLoading(true);
        setApiError(false);
      }

      if (opts.syncUrl) {
        router.replace(
          buildFeedUrl({
            topic: opts.topic,
            persona: opts.persona,
            sort: opts.sort,
          }),
          { scroll: false }
        );
      }

      try {
        const res = await fetchFeed({
          limit: 20,
          offset: opts.offset ?? 0,
          sort: opts.sort,
          topic: opts.topic,
          persona: opts.persona,
          seed: opts.seed,
          signal: ac.signal,
        });
        if (ac.signal.aborted) return;

        setCards((prev) => {
          if (!isAppend) return res.items;
          const seen = new Set(prev.map((c) => c.id));
          return [...prev, ...res.items.filter((c) => !seen.has(c.id))];
        });
        setNextOffset(res.next_offset);
        setHasMore(res.has_more);
        setTotal(res.total);
        setApiError(false);
      } catch (err) {
        if ((err as Error)?.name === "AbortError" || ac.signal.aborted) return;
        if (!isAppend) {
          setCards([]);
          setHasMore(false);
          setNextOffset(null);
        }
        setApiError(true);
      } finally {
        if (!ac.signal.aborted) {
          setLoading(false);
          setLoadingMore(false);
        }
      }
    },
    [router]
  );

  function handleSelectTopic(topic: string | null) {
    if (topic === selectedTopic) return;
    setSelectedTopic(topic);
    void loadFeed({
      topic,
      persona: selectedPersona,
      sort,
      seed,
      offset: 0,
      append: false,
      syncUrl: true,
    });
  }

  function handleClearPersona() {
    setSelectedPersona(null);
    void loadFeed({
      topic: selectedTopic,
      persona: null,
      sort,
      seed,
      offset: 0,
      append: false,
      syncUrl: true,
    });
  }

  function handleSelectSort(nextSort: SortMode) {
    const nextSeed =
      nextSort === "random" ? Math.floor(Math.random() * 1_000_000) : undefined;
    if (nextSort === sort && nextSort !== "random") return;
    setSort(nextSort);
    setSeed(nextSeed);
    void loadFeed({
      topic: selectedTopic,
      persona: selectedPersona,
      sort: nextSort,
      seed: nextSeed,
      offset: 0,
      append: false,
      syncUrl: true,
    });
  }

  function handleLoadMore() {
    if (loadingMore || !hasMore) return;
    const offset = nextOffset ?? cards.length;
    void loadFeed({
      topic: selectedTopic,
      persona: selectedPersona,
      sort,
      seed,
      offset,
      append: true,
      syncUrl: false,
    });
  }

  return (
    <div className="feed-scroll mobile-safe-bottom">
      {/* Sticky header */}
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 10,
          background: "rgba(13,13,15,0.88)",
          backdropFilter: "blur(12px)",
          borderBottom: "1px solid var(--border)",
        }}
      >
        {/* Topic chips */}
        <div
          style={{
            display: "flex",
            gap: 8,
            padding: "10px 16px 8px",
            overflowX: "auto",
            scrollbarWidth: "none",
          }}
        >
          <Chip
            label="For You"
            active={selectedTopic === null}
            color="var(--text)"
            onClick={() => handleSelectTopic(null)}
          />
          {topics.map((t) => (
            <Chip
              key={t.topic}
              label={t.topic}
              active={selectedTopic === t.topic}
              color={topicColor(t.topic)}
              onClick={() => handleSelectTopic(t.topic)}
            />
          ))}
        </div>

        {/* Sort & active filters bar */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            padding: "4px 16px 10px",
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {SORT_OPTIONS.map(({ value, label, icon: Icon }) => {
              const active = sort === value;
              return (
                <button
                  key={value}
                  type="button"
                  onClick={() => handleSelectSort(value)}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 5,
                    padding: "4px 10px",
                    borderRadius: 99,
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: "pointer",
                    color: active ? "var(--text)" : "var(--text-muted)",
                    background: active ? "var(--surface-2)" : "transparent",
                    border: `1px solid ${active ? "var(--border-strong)" : "transparent"}`,
                    transition: "background 0.12s, color 0.12s",
                  }}
                >
                  <Icon size={13} />
                  {label}
                </button>
              );
            })}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {selectedPersona && (
              <button
                type="button"
                onClick={handleClearPersona}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                  padding: "3px 10px",
                  borderRadius: 99,
                  fontSize: 12,
                  fontWeight: 600,
                  color: "var(--text)",
                  background: "var(--surface-2)",
                  border: "1px solid var(--border-strong)",
                  cursor: "pointer",
                }}
              >
                @{selectedPersona}
                <X size={12} />
              </button>
            )}
            {total > 0 && !loading && (
              <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                {total} posts
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Feed body */}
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
          <span>Loading feed…</span>
        </div>
      ) : apiError && cards.length === 0 ? (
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
          <span style={{ fontSize: 32 }}>📡</span>
          <p style={{ fontSize: 14, margin: 0 }}>
            API not reachable — is it running on :8000?
          </p>
          <button
            type="button"
            onClick={() =>
              void loadFeed({
                topic: selectedTopic,
                persona: selectedPersona,
                sort,
                seed,
                offset: 0,
              })
            }
            style={{
              padding: "7px 16px",
              borderRadius: 99,
              background: "var(--surface-2)",
              border: "1px solid var(--border-strong)",
              color: "var(--text)",
              fontSize: 13,
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Retry
          </button>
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
          <span style={{ fontSize: 32 }}>📚</span>
          <p style={{ fontSize: 14, margin: 0 }}>
            {selectedTopic || selectedPersona
              ? "No cards match this filter yet."
              : "No cards yet — ingest a document to populate your feed."}
          </p>
          <div style={{ display: "flex", gap: 10 }}>
            {(selectedTopic || selectedPersona) && (
              <button
                type="button"
                onClick={() => {
                  setSelectedTopic(null);
                  setSelectedPersona(null);
                  void loadFeed({
                    topic: null,
                    persona: null,
                    sort,
                    offset: 0,
                    syncUrl: true,
                  });
                }}
                style={{
                  padding: "7px 16px",
                  borderRadius: 99,
                  background: "var(--surface-2)",
                  border: "1px solid var(--border-strong)",
                  color: "var(--text)",
                  fontSize: 13,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Clear filters
              </button>
            )}
            <Link
              href="/ingest"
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
              Ingest a document
            </Link>
          </div>
        </div>
      ) : (
        <>
          {cards.map((card) => (
            <FeedCard key={card.id} card={card} />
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
                onClick={handleLoadMore}
                disabled={loadingMore}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 8,
                  padding: "10px 24px",
                  borderRadius: 99,
                  background: "var(--surface-2)",
                  border: "1px solid var(--border-strong)",
                  color: "var(--text)",
                  fontSize: 14,
                  fontWeight: 600,
                  cursor: loadingMore ? "default" : "pointer",
                }}
              >
                {loadingMore && <Loader2 size={15} className="spin" />}
                {loadingMore ? "Loading…" : "Load more"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Chip({
  label,
  active,
  color,
  onClick,
}: {
  label: string;
  active: boolean;
  color: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      style={{
        flexShrink: 0,
        display: "flex",
        alignItems: "center",
        gap: 6,
        padding: "6px 14px",
        borderRadius: 99,
        fontSize: 14,
        fontWeight: 600,
        cursor: "pointer",
        whiteSpace: "nowrap",
        color: active ? "var(--bg)" : "var(--text)",
        background: active ? color : "var(--surface-2)",
        border: `1px solid ${active ? color : "var(--border)"}`,
        transition: "background 0.15s, color 0.15s",
      }}
    >
      <span
        style={{
          width: 8,
          height: 8,
          borderRadius: "50%",
          background: active ? "var(--bg)" : color,
          flexShrink: 0,
          opacity: active ? 0.7 : 1,
        }}
      />
      {label}
    </button>
  );
}
