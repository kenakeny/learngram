"use client";

import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Compass,
  ExternalLink,
  GitBranch,
  Layers,
  Network,
} from "lucide-react";
import { FeedCard } from "@/components/feed-card";
import { trackInteractionBestEffort } from "@/lib/api";
import type { NeighborNode, NodeDetailResponse } from "@/lib/types";
import { colorWithAlpha, topicColor } from "@/lib/utils";

function NeighborSection({
  title,
  subtitle,
  icon: Icon,
  items,
}: {
  title: string;
  subtitle: string;
  icon: React.ElementType;
  items: NeighborNode[];
}) {
  if (items.length === 0) return null;

  return (
    <section
      style={{
        padding: "16px 20px",
        borderBottom: "1px solid var(--border)",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          marginBottom: 12,
        }}
      >
        <Icon size={16} color="var(--text-muted)" />
        <h2
          style={{
            margin: 0,
            fontSize: 13,
            fontWeight: 700,
            textTransform: "uppercase",
            letterSpacing: "0.06em",
            color: "var(--text)",
          }}
        >
          {title}
        </h2>
        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
          · {subtitle}
        </span>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
          gap: 10,
        }}
      >
        {items.map((n) => {
          const color = topicColor(n.topic);
          return (
            <Link
              key={`${n.id}-${n.relationship_type}-${n.direction}`}
              href={`/concept/${encodeURIComponent(n.slug)}`}
              onClick={() =>
                trackInteractionBestEffort({
                  node_id: n.id,
                  event_type: "go_deeper",
                })
              }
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
                transition: "background 0.12s",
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
                  {n.name}
                </span>
                <ArrowRight size={14} color={color} style={{ flexShrink: 0 }} />
              </div>

              {n.short_description && (
                <p
                  style={{
                    margin: 0,
                    fontSize: 12,
                    lineHeight: 1.45,
                    color: "var(--text-muted)",
                  }}
                >
                  {n.short_description}
                </p>
              )}

              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  flexWrap: "wrap",
                  marginTop: "auto",
                  paddingTop: 2,
                }}
              >
                <span
                  style={{
                    fontSize: 11,
                    fontWeight: 600,
                    color,
                    background: colorWithAlpha(color, 0.14),
                    padding: "2px 7px",
                    borderRadius: 99,
                  }}
                >
                  #{n.topic}
                </span>
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  {n.relationship_type.replace(/_/g, " ")} · L{n.depth_level}
                </span>
              </div>
            </Link>
          );
        })}
      </div>
    </section>
  );
}

export function ConceptExplorer({ detail }: { detail: NodeDetailResponse }) {
  const { node, prerequisites, next_concepts, related, cards, sources } = detail;
  const color = topicColor(node.topic);

  return (
    <div className="feed-scroll mobile-safe-bottom">
      {/* Sticky top bar */}
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 10,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          padding: "12px 20px",
          background: "rgba(13,13,15,0.88)",
          backdropFilter: "blur(12px)",
          borderBottom: "1px solid var(--border)",
        }}
      >
        <Link
          href="/"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 8,
            color: "var(--text)",
            fontSize: 14,
            fontWeight: 700,
            textDecoration: "none",
          }}
        >
          <ArrowLeft size={16} />
          <span>Feed</span>
        </Link>

        <Link
          href="/graph"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            padding: "5px 12px",
            borderRadius: 99,
            background: "var(--surface-2)",
            border: "1px solid var(--border-strong)",
            color: "var(--text)",
            fontSize: 12,
            fontWeight: 600,
            textDecoration: "none",
          }}
        >
          <Network size={14} />
          <span>View in Graph</span>
        </Link>
      </div>

      {/* Concept hero */}
      <header
        style={{
          padding: "22px 20px 20px",
          borderBottom: "1px solid var(--border)",
          background: `linear-gradient(180deg, ${colorWithAlpha(color, 0.1)} 0%, transparent 100%)`,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            flexWrap: "wrap",
            marginBottom: 10,
          }}
        >
          <Link
            href={`/?topic=${encodeURIComponent(node.topic)}`}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              fontSize: 12,
              fontWeight: 700,
              color,
              background: colorWithAlpha(color, 0.16),
              border: `1px solid ${colorWithAlpha(color, 0.35)}`,
              padding: "3px 10px",
              borderRadius: 99,
              textDecoration: "none",
            }}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: "50%",
                background: color,
              }}
            />
            #{node.topic}
          </Link>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              fontSize: 12,
              fontWeight: 600,
              color: "var(--text-muted)",
              background: "var(--surface-2)",
              border: "1px solid var(--border)",
              padding: "3px 10px",
              borderRadius: 99,
            }}
          >
            <Layers size={12} />
            Depth {node.depth_level}
          </span>
        </div>

        <h1
          style={{
            margin: "0 0 8px",
            fontSize: 26,
            fontWeight: 800,
            letterSpacing: "-0.02em",
            color: "var(--text)",
          }}
        >
          {node.name}
        </h1>

        {node.short_description && (
          <p
            style={{
              margin: 0,
              fontSize: 15,
              lineHeight: 1.6,
              color: "var(--text-muted)",
            }}
          >
            {node.short_description}
          </p>
        )}
      </header>

      {/* Rabbit-hole navigation */}
      <NeighborSection
        title="Go Deeper"
        subtitle="Next concepts to explore"
        icon={Compass}
        items={next_concepts}
      />
      <NeighborSection
        title="Prerequisites"
        subtitle="Build up from these"
        icon={BookOpen}
        items={prerequisites}
      />
      <NeighborSection
        title="Related"
        subtitle="Connected concepts"
        icon={GitBranch}
        items={related}
      />

      {/* Sources */}
      {sources.length > 0 && (
        <section
          style={{
            padding: "16px 20px",
            borderBottom: "1px solid var(--border)",
          }}
        >
          <h2
            style={{
              margin: "0 0 10px",
              fontSize: 13,
              fontWeight: 700,
              textTransform: "uppercase",
              letterSpacing: "0.06em",
              color: "var(--text-muted)",
            }}
          >
            Sources ({sources.length})
          </h2>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {sources.map((src, idx) => {
              const href = src.url ?? src.source_url ?? null;
              const title = src.title || href || "Source document";
              return (
                <div
                  key={src.id ?? `${title}-${idx}`}
                  style={{
                    padding: "10px 14px",
                    borderRadius: 10,
                    background: "var(--surface)",
                    border: "1px solid var(--border)",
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
                    {href ? (
                      <a
                        href={href}
                        target="_blank"
                        rel="noreferrer"
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 6,
                          fontSize: 13,
                          fontWeight: 600,
                          color: "#6b9ab8",
                          textDecoration: "none",
                        }}
                      >
                        <span>{title}</span>
                        <ExternalLink size={13} />
                      </a>
                    ) : (
                      <span
                        style={{
                          fontSize: 13,
                          fontWeight: 600,
                          color: "var(--text)",
                        }}
                      >
                        {title}
                      </span>
                    )}
                    {src.source_type && (
                      <span
                        style={{
                          fontSize: 11,
                          color: "var(--text-muted)",
                          background: "var(--surface-2)",
                          padding: "2px 8px",
                          borderRadius: 99,
                        }}
                      >
                        {src.source_type}
                      </span>
                    )}
                  </div>
                  {src.excerpt && (
                    <p
                      style={{
                        margin: "6px 0 0",
                        fontSize: 12,
                        lineHeight: 1.5,
                        color: "var(--text-muted)",
                      }}
                    >
                      {src.excerpt}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Feed cards for this concept */}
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
          Posts ({cards.length})
        </div>
        {cards.length === 0 ? (
          <div
            style={{
              padding: "32px 20px",
              fontSize: 14,
              color: "var(--text-muted)",
            }}
          >
            No posts generated for this concept yet.
          </div>
        ) : (
          cards.map((card) => (
            <FeedCard key={card.id} card={card} hideConceptLink />
          ))
        )}
      </section>
    </div>
  );
}
