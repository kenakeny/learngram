"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Bookmark,
  Compass,
  Loader2,
  MessageSquare,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { getFeedbackSummary, getStats } from "@/lib/api";
import type {
  FeedbackCommentItem,
  FeedbackSummaryResponse,
  PersonaStats,
  StatsResponse,
  TopicProgress,
} from "@/lib/types";
import { colorWithAlpha, slugToName, topicColor } from "@/lib/utils";

function computeApprovalPct(
  rate: number | null | undefined,
  upvotes: number,
  total: number
): number | null {
  if (total <= 0) {
    return null;
  }
  if (typeof rate === "number" && Number.isFinite(rate)) {
    return Math.round(rate <= 1 ? rate * 100 : rate);
  }
  return Math.round((upvotes / total) * 100);
}

function formatQuality(val: number | null | undefined): string | null {
  if (typeof val !== "number" || !Number.isFinite(val)) return null;
  if (val <= 1) return `${Math.round(val * 100)}%`;
  return val.toFixed(1);
}

function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return "";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export default function StatsPage() {
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [feedback, setFeedback] = useState<FeedbackSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (signal?: AbortSignal, isRefresh = false) => {
    if (isRefresh) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    setError(null);
    try {
      const [statsRes, fbRes] = await Promise.all([
        getStats(signal),
        getFeedbackSummary(signal).catch(() => null),
      ]);
      if (signal?.aborted) return;
      setStats(statsRes);
      setFeedback(fbRes);
    } catch (e) {
      if ((e as Error)?.name === "AbortError" || signal?.aborted) return;
      setError(e instanceof Error ? e.message : "Could not load insights.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    void loadData(ac.signal);
    return () => ac.abort();
  }, [loadData]);

  const exploredPct =
    stats && stats.total_nodes > 0
      ? Math.round((stats.explored_nodes / stats.total_nodes) * 100)
      : 0;

  const approvalPct = stats
    ? computeApprovalPct(stats.approval_rate, stats.upvotes, stats.total_feedback)
    : null;

  const topicQualities = (stats?.topics ?? [])
    .map((t) => t.avg_quality)
    .filter((q): q is number => typeof q === "number" && Number.isFinite(q));
  const overallAvgQuality =
    topicQualities.length > 0
      ? topicQualities.reduce((sum, q) => sum + q, 0) / topicQualities.length
      : null;

  const sortedTopics: TopicProgress[] = [...(stats?.topics ?? [])].sort((a, b) => {
    const ratioA = a.total_nodes > 0 ? a.explored_nodes / a.total_nodes : 0;
    const ratioB = b.total_nodes > 0 ? b.explored_nodes / b.total_nodes : 0;
    if (ratioB !== ratioA) return ratioB - ratioA;
    return b.total_nodes - a.total_nodes;
  });

  const sortedPersonas: PersonaStats[] = [...(stats?.personas ?? [])].sort(
    (a, b) => b.post_count - a.post_count
  );

  const recentComments: FeedbackCommentItem[] = feedback?.recent_comments ?? [];

  return (
    <div className="feed-scroll mobile-safe-bottom">
      {/* Sticky Header */}
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 10,
          background: "rgba(13,13,15,0.88)",
          backdropFilter: "blur(12px)",
          borderBottom: "1px solid var(--border)",
          padding: "14px 20px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
        }}
      >
        <div>
          <h1
            style={{
              margin: 0,
              fontSize: 20,
              fontWeight: 800,
              color: "var(--text)",
            }}
          >
            Insights
          </h1>
          <p
            style={{
              margin: "2px 0 0",
              fontSize: 13,
              color: "var(--text-muted)",
            }}
          >
            Learning progress, topic mastery, and persona feedback.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadData(undefined, true)}
          disabled={loading || refreshing}
          aria-label="Refresh insights"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            padding: "7px 12px",
            borderRadius: 99,
            background: "var(--surface-2)",
            border: "1px solid var(--border-strong)",
            color: "var(--text)",
            fontSize: 12,
            fontWeight: 600,
            cursor: loading || refreshing ? "default" : "pointer",
            opacity: loading || refreshing ? 0.6 : 1,
          }}
        >
          <RefreshCw size={13} className={refreshing ? "spin" : undefined} />
          Refresh
        </button>
      </div>

      {loading ? (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 8,
            padding: "72px 24px",
            color: "var(--text-muted)",
            fontSize: 14,
          }}
        >
          <Loader2 size={18} className="spin" />
          <span>Loading insights…</span>
        </div>
      ) : error || !stats ? (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 12,
            padding: "80px 24px",
            textAlign: "center",
            color: "var(--text-muted)",
          }}
        >
          <p style={{ margin: 0, fontSize: 14 }}>
            {error ?? "API not reachable — is it running on :8000?"}
          </p>
          <button
            type="button"
            onClick={() => void loadData()}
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
      ) : (
        <div
          style={{
            padding: "20px",
            display: "flex",
            flexDirection: "column",
            gap: 24,
          }}
        >
          {/* Top KPI Strip */}
          <section
            aria-label="Key metrics"
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(125px, 1fr))",
              gap: 10,
            }}
          >
            <KpiCard
              icon={Compass}
              iconColor="#6b9ab8"
              label="Concepts Explored"
              value={`${stats.explored_nodes} / ${stats.total_nodes}`}
              sub={`${exploredPct}% of graph`}
            />
            <KpiCard
              icon={Bookmark}
              iconColor="#b89a5a"
              label="Saved Cards"
              value={String(stats.saved_cards)}
              sub={`of ${stats.total_cards} total`}
            />
            <KpiCard
              icon={ThumbsUp}
              iconColor="#5aa87a"
              label="Approval Rate"
              value={approvalPct !== null ? `${approvalPct}%` : "—"}
              sub={
                stats.total_feedback > 0
                  ? `${stats.upvotes} / ${stats.total_feedback} votes`
                  : "No votes yet"
              }
            />
            <KpiCard
              icon={Sparkles}
              iconColor="#9b8fc4"
              label="Quality Cards"
              value={String(stats.total_cards)}
              sub={
                overallAvgQuality !== null
                  ? `Avg ${formatQuality(overallAvgQuality)} quality`
                  : `${stats.topics.length} topics`
              }
            />
          </section>

          {/* Topic Mastery */}
          <section>
            <SectionHeading
              title="Topic Mastery"
              subtitle="Click any topic to jump straight into its feed"
            />
            <div
              style={{
                border: "1px solid var(--border)",
                borderRadius: 14,
                overflow: "hidden",
                background: "var(--surface)",
              }}
            >
              {sortedTopics.length === 0 ? (
                <EmptyRow text="No topics yet — ingest a document or URL to start building your graph." />
              ) : (
                sortedTopics.map((t, idx) => {
                  const color = topicColor(t.topic);
                  const pct =
                    t.total_nodes > 0
                      ? Math.min(100, Math.round((t.explored_nodes / t.total_nodes) * 100))
                      : 0;
                  const qualityStr = formatQuality(t.avg_quality);

                  return (
                    <Link
                      key={t.topic}
                      href={`/?topic=${encodeURIComponent(t.topic)}`}
                      className="sidebar-row"
                      style={{
                        borderTop: idx > 0 ? "1px solid var(--border)" : "none",
                        padding: "14px 16px",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 10,
                          flexWrap: "wrap",
                          marginBottom: 8,
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 8,
                            minWidth: 0,
                          }}
                        >
                          <span
                            style={{
                              width: 8,
                              height: 8,
                              borderRadius: "50%",
                              background: color,
                              flexShrink: 0,
                            }}
                          />
                          <span
                            style={{
                              fontSize: 15,
                              fontWeight: 700,
                              color: "var(--text)",
                            }}
                          >
                            #{t.topic}
                          </span>
                          {qualityStr && (
                            <span
                              style={{
                                fontSize: 11,
                                fontWeight: 600,
                                color,
                                background: colorWithAlpha(color, 0.14),
                                border: `1px solid ${colorWithAlpha(color, 0.28)}`,
                                padding: "1px 7px",
                                borderRadius: 99,
                              }}
                            >
                              ★ {qualityStr}
                            </span>
                          )}
                        </div>

                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 10,
                            fontSize: 12,
                            color: "var(--text-muted)",
                          }}
                        >
                          <span>{t.saved_cards} saved</span>
                          <span>·</span>
                          <span style={{ color: "var(--text)", fontWeight: 600 }}>
                            {t.explored_nodes}/{t.total_nodes} concepts ({pct}%)
                          </span>
                        </div>
                      </div>

                      {/* Progress track */}
                      <div
                        style={{
                          height: 6,
                          borderRadius: 99,
                          background: "var(--surface-2)",
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            width: `${pct}%`,
                            height: "100%",
                            borderRadius: 99,
                            background: color,
                            transition: "width 0.3s ease",
                          }}
                        />
                      </div>
                    </Link>
                  );
                })
              )}
            </div>
          </section>

          {/* Persona Performance */}
          <section>
            <SectionHeading
              title="Persona Performance"
              subtitle="Upvote / downvote ratio by author voice"
            />
            <div
              style={{
                border: "1px solid var(--border)",
                borderRadius: 14,
                overflow: "hidden",
                background: "var(--surface)",
              }}
            >
              {sortedPersonas.length === 0 ? (
                <EmptyRow text="No persona stats available yet." />
              ) : (
                sortedPersonas.map((p, idx) => {
                  const color = p.avatar_color ?? topicColor(p.handle);
                  const totalVotes = p.upvotes + p.downvotes;
                  const pct = computeApprovalPct(p.approval_rate, p.upvotes, totalVotes);
                  const upWidth = totalVotes > 0 ? (p.upvotes / totalVotes) * 100 : 0;
                  const downWidth = totalVotes > 0 ? (p.downvotes / totalVotes) * 100 : 0;

                  return (
                    <Link
                      key={p.handle}
                      href={`/?persona=${encodeURIComponent(p.handle)}`}
                      className="sidebar-row"
                      style={{
                        borderTop: idx > 0 ? "1px solid var(--border)" : "none",
                        padding: "14px 16px",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 12,
                          marginBottom: 8,
                        }}
                      >
                        <div
                          style={{
                            width: 36,
                            height: 36,
                            borderRadius: "50%",
                            flexShrink: 0,
                            background: colorWithAlpha(color, 0.14),
                            border: `1.5px solid ${colorWithAlpha(color, 0.35)}`,
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            fontSize: p.avatar_emoji ? 16 : 13,
                            fontWeight: 700,
                            color,
                          }}
                        >
                          {p.avatar_emoji || p.display_name.slice(0, 1).toUpperCase()}
                        </div>

                        <div style={{ flex: 1, minWidth: 0 }}>
                          <div
                            style={{
                              display: "flex",
                              alignItems: "baseline",
                              gap: 6,
                              flexWrap: "wrap",
                            }}
                          >
                            <span
                              style={{
                                fontSize: 14,
                                fontWeight: 700,
                                color: "var(--text)",
                              }}
                            >
                              {p.display_name}
                            </span>
                            <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                              @{p.handle} · {p.post_count} posts
                            </span>
                          </div>
                        </div>

                        <div
                          style={{
                            fontSize: 12,
                            fontWeight: 700,
                            color:
                              pct === null
                                ? "var(--text-muted)"
                                : pct >= 70
                                  ? "#5aa87a"
                                  : pct >= 40
                                    ? "#b89a5a"
                                    : "#c47080",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {pct !== null ? `${pct}% approval` : "No votes"}
                        </div>
                      </div>

                      {/* Ratio bar */}
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 10,
                        }}
                      >
                        <div
                          style={{
                            flex: 1,
                            height: 6,
                            borderRadius: 99,
                            background: "var(--surface-2)",
                            overflow: "hidden",
                            display: "flex",
                          }}
                        >
                          {totalVotes > 0 && (
                            <>
                              <div
                                style={{
                                  width: `${upWidth}%`,
                                  height: "100%",
                                  background: "#5aa87a",
                                }}
                              />
                              <div
                                style={{
                                  width: `${downWidth}%`,
                                  height: "100%",
                                  background: "#c47080",
                                }}
                              />
                            </>
                          )}
                        </div>
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 8,
                            fontSize: 11,
                            color: "var(--text-muted)",
                            flexShrink: 0,
                          }}
                        >
                          <span
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 3,
                              color: p.upvotes > 0 ? "#5aa87a" : "var(--text-muted)",
                            }}
                          >
                            <ThumbsUp size={11} />
                            {p.upvotes}
                          </span>
                          <span
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 3,
                              color: p.downvotes > 0 ? "#c47080" : "var(--text-muted)",
                            }}
                          >
                            <ThumbsDown size={11} />
                            {p.downvotes}
                          </span>
                        </div>
                      </div>
                    </Link>
                  );
                })
              )}
            </div>
          </section>

          {/* Recent Feedback Notes */}
          <section>
            <SectionHeading
              title="Recent Feedback Notes"
              subtitle="Comments from thumbs-down & card ratings"
            />
            <div
              style={{
                border: "1px solid var(--border)",
                borderRadius: 14,
                overflow: "hidden",
                background: "var(--surface)",
              }}
            >
              {recentComments.length === 0 ? (
                <EmptyRow text="No feedback notes yet — rate cards on the feed to tune quality." />
              ) : (
                recentComments.map((item, idx) => {
                  const isUp = item.rating === "up";
                  const dateStr = formatTimestamp(item.created_at);
                  const conceptLabel = item.node_name || slugToName(item.node_slug);

                  return (
                    <Link
                      key={`${item.card_id}-${idx}`}
                      href={`/concept/${encodeURIComponent(item.node_slug)}`}
                      className="sidebar-row"
                      style={{
                        borderTop: idx > 0 ? "1px solid var(--border)" : "none",
                        padding: "14px 16px",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 8,
                          marginBottom: 6,
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 8,
                            minWidth: 0,
                            flexWrap: "wrap",
                          }}
                        >
                          <span
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 4,
                              fontSize: 11,
                              fontWeight: 700,
                              padding: "2px 7px",
                              borderRadius: 99,
                              color: isUp ? "#5aa87a" : "#c47080",
                              background: isUp
                                ? "rgba(90,168,122,0.14)"
                                : "rgba(196,112,128,0.14)",
                            }}
                          >
                            {isUp ? <ThumbsUp size={11} /> : <ThumbsDown size={11} />}
                            {isUp ? "Up" : "Down"}
                          </span>
                          <span
                            style={{
                              fontSize: 14,
                              fontWeight: 700,
                              color: "var(--text)",
                            }}
                          >
                            {conceptLabel}
                          </span>
                          {item.persona_handle && (
                            <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                              @{item.persona_handle}
                            </span>
                          )}
                        </div>

                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 6,
                            fontSize: 12,
                            color: "var(--text-muted)",
                            flexShrink: 0,
                          }}
                        >
                          {dateStr && <span>{dateStr}</span>}
                          <ArrowUpRight size={14} />
                        </div>
                      </div>

                      {item.comment ? (
                        <div
                          style={{
                            display: "flex",
                            alignItems: "flex-start",
                            gap: 8,
                            fontSize: 13,
                            lineHeight: 1.5,
                            color: "var(--text-muted)",
                          }}
                        >
                          <MessageSquare
                            size={14}
                            style={{ marginTop: 3, flexShrink: 0, opacity: 0.7 }}
                          />
                          <span>{item.comment}</span>
                        </div>
                      ) : null}
                    </Link>
                  );
                })
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

function KpiCard({
  icon: Icon,
  iconColor,
  label,
  value,
  sub,
}: {
  icon: React.ElementType;
  iconColor: string;
  label: string;
  value: string;
  sub: string;
}) {
  return (
    <div
      style={{
        background: "var(--surface)",
        border: "1px solid var(--border)",
        borderRadius: 14,
        padding: "14px 14px",
        display: "flex",
        flexDirection: "column",
        gap: 6,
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
            fontSize: 11,
            fontWeight: 700,
            textTransform: "uppercase",
            letterSpacing: "0.05em",
            color: "var(--text-muted)",
          }}
        >
          {label}
        </span>
        <Icon size={15} color={iconColor} style={{ flexShrink: 0 }} />
      </div>
      <div
        style={{
          fontSize: 22,
          fontWeight: 800,
          color: "var(--text)",
          letterSpacing: "-0.02em",
          lineHeight: 1.15,
        }}
      >
        {value}
      </div>
      <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{sub}</div>
    </div>
  );
}

function SectionHeading({
  title,
  subtitle,
}: {
  title: string;
  subtitle: string;
}) {
  return (
    <div style={{ marginBottom: 10 }}>
      <h2
        style={{
          margin: 0,
          fontSize: 13,
          fontWeight: 700,
          textTransform: "uppercase",
          letterSpacing: "0.06em",
          color: "var(--text-muted)",
        }}
      >
        {title}
      </h2>
      <p style={{ margin: "2px 0 0", fontSize: 12, color: "var(--text-muted)" }}>
        {subtitle}
      </p>
    </div>
  );
}

function EmptyRow({ text }: { text: string }) {
  return (
    <div
      style={{
        padding: "18px 16px",
        fontSize: 13,
        color: "var(--text-muted)",
      }}
    >
      {text}
    </div>
  );
}
