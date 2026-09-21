"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Loader2, Search, X } from "lucide-react";
import { fetchPersonas, fetchTopics, searchConcepts } from "@/lib/api";
import type { Persona, SearchResponse, TopicCount } from "@/lib/types";
import {
  colorWithAlpha,
  personaColor,
  personaDisplayName,
  personaEmoji,
  personaHandle,
  personaPostCount,
  slugToName,
  topicColor,
} from "@/lib/utils";

export function RightSidebar() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [dropdownOpen, setDropdownOpen] = useState(false);

  const [topics, setTopics] = useState<TopicCount[]>([]);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const searchBoxRef = useRef<HTMLDivElement>(null);

  // Load live topics & personas once on mount.
  useEffect(() => {
    const ac = new AbortController();
    fetchTopics(ac.signal)
      .then((data) => setTopics(data.slice(0, 6)))
      .catch(() => {});
    fetchPersonas(ac.signal)
      .then((data) => setPersonas(data.slice(0, 5)))
      .catch(() => {});
    return () => ac.abort();
  }, []);

  // Debounced live search.
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults(null);
      setSearching(false);
      return;
    }

    const ac = new AbortController();
    setSearching(true);
    const timer = setTimeout(() => {
      searchConcepts(trimmed, { limit: 5, signal: ac.signal })
        .then((res) => {
          setResults(res);
          setDropdownOpen(true);
        })
        .catch(() => {
          if (!ac.signal.aborted) setResults(null);
        })
        .finally(() => {
          if (!ac.signal.aborted) setSearching(false);
        });
    }, 250);

    return () => {
      clearTimeout(timer);
      ac.abort();
    };
  }, [query]);

  // Close dropdown on outside click.
  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (
        searchBoxRef.current &&
        !searchBoxRef.current.contains(e.target as Node)
      ) {
        setDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  function onSubmitSearch(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;
    setDropdownOpen(false);
    router.push(`/search?q=${encodeURIComponent(trimmed)}`);
  }

  return (
    <aside
      style={{
        width: 340,
        flexShrink: 0,
        padding: "12px 20px",
        overflowY: "auto",
        height: "100%",
        scrollbarWidth: "none",
      }}
      className="hidden lg:block"
    >
      {/* Search */}
      <div
        ref={searchBoxRef}
        style={{ position: "relative", marginBottom: 16 }}
      >
        <form onSubmit={onSubmitSearch} style={{ position: "relative" }}>
          <div
            style={{
              position: "absolute",
              left: 14,
              top: "50%",
              transform: "translateY(-50%)",
              color: "var(--text-muted)",
              pointerEvents: "none",
              display: "flex",
              alignItems: "center",
            }}
          >
            {searching ? (
              <Loader2 size={16} className="spin" />
            ) : (
              <Search size={16} />
            )}
          </div>
          <input
            id="sidebar-search-input"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setDropdownOpen(true);
            }}
            onFocus={(e) => {
              e.currentTarget.style.borderColor = "var(--border-strong)";
              if (query.trim()) setDropdownOpen(true);
            }}
            onBlur={(e) => {
              e.currentTarget.style.borderColor = "var(--border)";
            }}
            placeholder="Search concepts"
            aria-label="Search concepts"
            style={{
              width: "100%",
              padding: "11px 36px 11px 40px",
              background: "var(--surface)",
              border: "1px solid var(--border)",
              borderRadius: 99,
              color: "var(--text)",
              fontSize: 14,
              outline: "none",
              boxSizing: "border-box",
            }}
          />
          {!query && (
            <span
              aria-hidden="true"
              className="kbd-key"
              style={{
                position: "absolute",
                right: 12,
                top: "50%",
                transform: "translateY(-50%)",
                pointerEvents: "none",
                color: "var(--text-muted)",
              }}
            >
              /
            </span>
          )}
          {query && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => {
                setQuery("");
                setResults(null);
                setDropdownOpen(false);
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
                padding: 2,
                display: "flex",
              }}
            >
              <X size={15} />
            </button>
          )}
        </form>

        {/* Live search dropdown */}
        {dropdownOpen && query.trim() && (
          <div
            style={{
              position: "absolute",
              top: "calc(100% + 6px)",
              left: 0,
              right: 0,
              zIndex: 30,
              background: "var(--surface)",
              border: "1px solid var(--border-strong)",
              borderRadius: 14,
              overflow: "hidden",
              boxShadow: "0 12px 32px rgba(0,0,0,0.45)",
            }}
          >
            {searching && !results ? (
              <div
                style={{
                  padding: "14px 16px",
                  fontSize: 13,
                  color: "var(--text-muted)",
                }}
              >
                Searching…
              </div>
            ) : results &&
              results.nodes.length === 0 &&
              results.cards.length === 0 ? (
              <div
                style={{
                  padding: "14px 16px",
                  fontSize: 13,
                  color: "var(--text-muted)",
                }}
              >
                No matches for &ldquo;{query.trim()}&rdquo;
              </div>
            ) : results ? (
              <>
                {results.nodes.length > 0 && (
                  <div>
                    <div
                      style={{
                        padding: "8px 14px 4px",
                        fontSize: 11,
                        fontWeight: 700,
                        textTransform: "uppercase",
                        letterSpacing: "0.06em",
                        color: "var(--text-muted)",
                      }}
                    >
                      Concepts
                    </div>
                    {results.nodes.slice(0, 4).map((n) => (
                      <Link
                        key={n.id}
                        href={`/concept/${encodeURIComponent(n.slug)}`}
                        onClick={() => setDropdownOpen(false)}
                        className="sidebar-row"
                        style={{ padding: "9px 14px" }}
                      >
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 8,
                          }}
                        >
                          <span
                            style={{
                              width: 7,
                              height: 7,
                              borderRadius: "50%",
                              background: topicColor(n.topic),
                              flexShrink: 0,
                            }}
                          />
                          <span
                            style={{
                              fontSize: 14,
                              fontWeight: 600,
                              color: "var(--text)",
                            }}
                          >
                            {n.name}
                          </span>
                        </div>
                        <div
                          style={{
                            fontSize: 12,
                            color: "var(--text-muted)",
                            marginTop: 2,
                          }}
                        >
                          #{n.topic}
                        </div>
                      </Link>
                    ))}
                  </div>
                )}

                {results.cards.length > 0 && (
                  <div>
                    <div
                      style={{
                        padding: "8px 14px 4px",
                        fontSize: 11,
                        fontWeight: 700,
                        textTransform: "uppercase",
                        letterSpacing: "0.06em",
                        color: "var(--text-muted)",
                        borderTop:
                          results.nodes.length > 0
                            ? "1px solid var(--border)"
                            : undefined,
                      }}
                    >
                      Posts
                    </div>
                    {results.cards.slice(0, 3).map((c) => (
                      <Link
                        key={c.id}
                        href={`/concept/${encodeURIComponent(c.node_slug)}`}
                        onClick={() => setDropdownOpen(false)}
                        className="sidebar-row"
                        style={{ padding: "9px 14px" }}
                      >
                        <div
                          style={{
                            fontSize: 13,
                            color: "var(--text)",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {c.hook}
                        </div>
                        <div
                          style={{
                            fontSize: 11,
                            color: "var(--text-muted)",
                            marginTop: 2,
                          }}
                        >
                          {c.concept_name ?? slugToName(c.node_slug)} · #
                          {c.topic}
                        </div>
                      </Link>
                    ))}
                  </div>
                )}

                <Link
                  href={`/search?q=${encodeURIComponent(query.trim())}`}
                  onClick={() => setDropdownOpen(false)}
                  className="sidebar-row"
                  style={{
                    padding: "10px 14px",
                    fontSize: 13,
                    fontWeight: 600,
                    color: "#6b9ab8",
                  }}
                >
                  View all results for &ldquo;{query.trim()}&rdquo;
                </Link>
              </>
            ) : null}
          </div>
        )}
      </div>

      {/* Live Trending Topics */}
      <div className="sidebar-card">
        <div className="sidebar-card-header">Topics</div>
        {topics.length === 0 ? (
          <div
            style={{
              padding: "12px 16px",
              borderTop: "1px solid var(--border)",
              fontSize: 13,
              color: "var(--text-muted)",
            }}
          >
            No topics yet.
          </div>
        ) : (
          topics.map(({ topic, cards, nodes }) => (
            <Link
              key={topic}
              href={`/?topic=${encodeURIComponent(topic)}`}
              className="sidebar-row"
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  fontSize: 12,
                  color: "var(--text-muted)",
                  marginBottom: 2,
                }}
              >
                <span
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: "50%",
                    background: topicColor(topic),
                  }}
                />
                <span>{nodes} concepts</span>
              </div>
              <div
                style={{ fontSize: 15, fontWeight: 700, color: "var(--text)" }}
              >
                #{topic}
              </div>
              <div
                style={{
                  fontSize: 12,
                  color: "var(--text-muted)",
                  marginTop: 2,
                }}
              >
                {cards} posts
              </div>
            </Link>
          ))
        )}
      </div>

      {/* Live Personas */}
      <div className="sidebar-card">
        <div className="sidebar-card-header">Personas</div>
        {personas.length === 0 ? (
          <div
            style={{
              padding: "12px 16px",
              borderTop: "1px solid var(--border)",
              fontSize: 13,
              color: "var(--text-muted)",
            }}
          >
            No personas yet.
          </div>
        ) : (
          personas.map((p) => {
            const handle = personaHandle(p);
            const name = personaDisplayName(p);
            const color = personaColor(p);
            const count = personaPostCount(p);
            return (
              <Link
                key={p.id ?? handle}
                href={`/?persona=${encodeURIComponent(handle)}`}
                className="sidebar-row"
                style={{ display: "flex", alignItems: "center", gap: 12 }}
              >
                <div
                  style={{
                    width: 40,
                    height: 40,
                    borderRadius: "50%",
                    flexShrink: 0,
                    background: colorWithAlpha(color, 0.14),
                    border: `1.5px solid ${colorWithAlpha(color, 0.35)}`,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: 18,
                  }}
                >
                  {personaEmoji(p)}
                </div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div
                    style={{
                      fontWeight: 700,
                      fontSize: 14,
                      color: "var(--text)",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {name}
                  </div>
                  <div
                    style={{
                      fontSize: 12,
                      color: "var(--text-muted)",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    @{handle}
                    {count > 0 ? ` · ${count} posts` : ""}
                  </div>
                </div>
              </Link>
            );
          })
        )}
      </div>

      {/* Keyboard Shortcuts Legend */}
      <div className="sidebar-card">
        <div
          className="sidebar-card-header"
          style={{ fontSize: 14, padding: "12px 16px" }}
        >
          Keyboard shortcuts
        </div>
        <div
          style={{
            borderTop: "1px solid var(--border)",
            padding: "10px 16px 12px",
            display: "flex",
            flexDirection: "column",
            gap: 8,
            fontSize: 12,
            color: "var(--text-muted)",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
            }}
          >
            <span>Next / previous card</span>
            <span style={{ display: "inline-flex", gap: 4 }}>
              <kbd className="kbd-key">j</kbd>
              <kbd className="kbd-key">k</kbd>
            </span>
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
            }}
          >
            <span>Open concept</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              <kbd className="kbd-key">g</kbd>
              <span>/</span>
              <kbd className="kbd-key">Enter</kbd>
            </span>
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
            }}
          >
            <span>Focus search</span>
            <kbd className="kbd-key">/</kbd>
          </div>
        </div>
      </div>
    </aside>
  );
}
