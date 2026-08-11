"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowUpRight, Loader2, Search, X } from "lucide-react";
import { FeedCard } from "@/components/feed-card";
import { fetchTopics, searchConcepts } from "@/lib/api";
import type { SearchResponse, TopicCount } from "@/lib/types";
import { colorWithAlpha, topicColor } from "@/lib/utils";

function SearchPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQ = searchParams.get("q") ?? "";
  const initialTopic = searchParams.get("topic") ?? null;

  const [input, setInput] = useState(initialQ);
  const [topic, setTopic] = useState<string | null>(initialTopic);
  const [topics, setTopics] = useState<TopicCount[]>([]);
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setInput(initialQ);
    setTopic(initialTopic);
  }, [initialQ, initialTopic]);

  useEffect(() => {
    const ac = new AbortController();
    fetchTopics(ac.signal)
      .then(setTopics)
      .catch(() => {});
    return () => ac.abort();
  }, []);

  useEffect(() => {
    const q = initialQ.trim();
    if (!q) {
      setResults(null);
      setLoading(false);
      setError(null);
      return;
    }

    const ac = new AbortController();
    setLoading(true);
    setError(null);
    searchConcepts(q, { topic: initialTopic, limit: 20, signal: ac.signal })
      .then((res) => {
        if (!ac.signal.aborted) setResults(res);
      })
      .catch((err) => {
        if ((err as Error)?.name === "AbortError" || ac.signal.aborted) return;
        setError("Search failed — is the API running on :8000?");
      })
      .finally(() => {
        if (!ac.signal.aborted) setLoading(false);
      });

    return () => ac.abort();
  }, [initialQ, initialTopic]);

  function navigateSearch(nextQ: string, nextTopic: string | null) {
    const qs = new URLSearchParams();
    if (nextQ.trim()) qs.set("q", nextQ.trim());
    if (nextTopic) qs.set("topic", nextTopic);
    const str = qs.toString();
    router.push(str ? `/search?${str}` : "/search");
  }

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    navigateSearch(input, topic);
  }

  return (
    <div className="feed-scroll mobile-safe-bottom">
      {/* Sticky header + search form */}
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 10,
          background: "rgba(13,13,15,0.88)",
          backdropFilter: "blur(12px)",
          borderBottom: "1px solid var(--border)",
          padding: "14px 20px 12px",
        }}
      >
        <form onSubmit={onSubmit} style={{ position: "relative" }}>
          <Search
            size={16}
            color="var(--text-muted)"
            style={{
              position: "absolute",
              left: 14,
              top: "50%",
              transform: "translateY(-50%)",
              pointerEvents: "none",
            }}
          />
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Search concepts, mechanisms, or posts…"
            aria-label="Search concepts and posts"
            style={{
              width: "100%",
              padding: "11px 38px 11px 40px",
              background: "var(--surface)",
              border: "1px solid var(--border-strong)",
              borderRadius: 99,
              color: "var(--text)",
              fontSize: 15,
              outline: "none",
              boxSizing: "border-box",
            }}
          />
          {input && (
            <button
              type="button"
              aria-label="Clear query"
              onClick={() => {
                setInput("");
                navigateSearch("", topic);
              }}
              style={{
                position: "absolute",
                right: 12,
                top: "50%",
                transform: "translateY(-50%)",
                background: "none",
                border: "none",
                color: "var(--text-muted)",
                cursor: "pointer",
                display: "flex",
              }}
            >
              <X size={16} />
            </button>
          )}
        </form>

        {topics.length > 0 && (
          <div
            style={{
              display: "flex",
              gap: 6,
              marginTop: 10,
              overflowX: "auto",
              scrollbarWidth: "none",
            }}
          >
            <button
              type="button"
              onClick={() => {
                setTopic(null);
                navigateSearch(input, null);
              }}
              style={{
                flexShrink: 0,
                padding: "4px 12px",
                borderRadius: 99,
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
                color: topic === null ? "var(--bg)" : "var(--text-muted)",
                background: topic === null ? "var(--text)" : "var(--surface-2)",
                border: "1px solid var(--border)",
              }}
            >
              All topics
            </button>
            {topics.map((t) => {
              const active = topic === t.topic;
              const color = topicColor(t.topic);
              return (
                <button
                  key={t.topic}
                  type="button"
                  onClick={() => {
                    const next = active ? null : t.topic;
                    setTopic(next);
                    navigateSearch(input, next);
                  }}
                  style={{
                    flexShrink: 0,
                    padding: "4px 12px",
                    borderRadius: 99,
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: "pointer",
                    color: active ? "var(--bg)" : "var(--text)",
                    background: active ? color : "var(--surface-2)",
                    border: `1px solid ${active ? color : "var(--border)"}`,
                  }}
                >
                  #{t.topic}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Results */}
      {!initialQ.trim() ? (
        <div
          style={{
            padding: "64px 24px",
            textAlign: "center",
            color: "var(--text-muted)",
            fontSize: 14,
          }}
        >
          Type a concept or keyword and press Enter to search the knowledge
          graph.
        </div>
      ) : loading ? (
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
          <span>Searching for &ldquo;{initialQ}&rdquo;…</span>
        </div>
      ) : error ? (
        <div
          style={{
            padding: "56px 24px",
            textAlign: "center",
            color: "#c47080",
            fontSize: 14,
          }}
        >
          {error}
        </div>
      ) : results &&
        results.nodes.length === 0 &&
        results.cards.length === 0 ? (
        <div
          style={{
            padding: "64px 24px",
            textAlign: "center",
            color: "var(--text-muted)",
            fontSize: 14,
          }}
        >
          No concepts or posts matched &ldquo;{results.query}&rdquo;.
        </div>
      ) : results ? (
        <div>
          {results.nodes.length > 0 && (
            <section
              style={{
                padding: "16px 20px",
                borderBottom: "1px solid var(--border)",
              }}
            >
              <h2
                style={{
                  margin: "0 0 12px",
                  fontSize: 13,
                  fontWeight: 700,
                  textTransform: "uppercase",
                  letterSpacing: "0.06em",
                  color: "var(--text-muted)",
                }}
              >
                Concepts ({results.nodes.length})
              </h2>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
                  gap: 10,
                }}
              >
                {results.nodes.map((node) => {
                  const color = topicColor(node.topic);
                  return (
                    <Link
                      key={node.id}
                      href={`/concept/${encodeURIComponent(node.slug)}`}
                      style={{
                        display: "flex",
                        flexDirection: "column",
                        gap: 6,
                        padding: "12px 14px",
                        borderRadius: 12,
                        background: "var(--surface)",
                        border: "1px solid var(--border)",
                        borderLeft: `3px solid ${color}`,
                        textDecoration: "none",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 6,
                        }}
                      >
                        <span
                          style={{
                            fontSize: 14,
                            fontWeight: 700,
                            color: "var(--text)",
                          }}
                        >
                          {node.name}
                        </span>
                        <ArrowUpRight size={14} color={color} />
                      </div>
                      {node.short_description && (
                        <p
                          style={{
                            margin: 0,
                            fontSize: 12,
                            lineHeight: 1.45,
                            color: "var(--text-muted)",
                          }}
                        >
                          {node.short_description}
                        </p>
                      )}
                      <span
                        style={{
                          alignSelf: "flex-start",
                          fontSize: 11,
                          fontWeight: 600,
                          color,
                          background: colorWithAlpha(color, 0.14),
                          padding: "2px 8px",
                          borderRadius: 99,
                        }}
                      >
                        #{node.topic}
                      </span>
                    </Link>
                  );
                })}
              </div>
            </section>
          )}

          {results.cards.length > 0 && (
            <section>
              <div
                style={{
                  padding: "14px 20px 6px",
                  fontSize: 13,
                  fontWeight: 700,
                  textTransform: "uppercase",
                  letterSpacing: "0.06em",
                  color: "var(--text-muted)",
                }}
              >
                Posts ({results.cards.length})
              </div>
              {results.cards.map((card) => (
                <FeedCard key={card.id} card={card} />
              ))}
            </section>
          )}
        </div>
      ) : null}
    </div>
  );
}

export default function SearchPage() {
  return (
    <Suspense
      fallback={
        <div
          style={{
            padding: "56px 24px",
            textAlign: "center",
            color: "var(--text-muted)",
            fontSize: 14,
          }}
        >
          Loading search…
        </div>
      }
    >
      <SearchPageInner />
    </Suspense>
  );
}
