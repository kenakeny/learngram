"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Bookmark,
  Check,
  CheckCircle2,
  Heart,
  HelpCircle,
  Share2,
  ThumbsDown,
} from "lucide-react";
import {
  postFeedback,
  toggleSaveCard,
  trackInteractionBestEffort,
} from "@/lib/api";
import type { FeedCardData } from "@/lib/types";
import {
  colorWithAlpha,
  slugToName,
  topicColor,
  topicInitials,
} from "@/lib/utils";

export type CardData = FeedCardData;

const POST_STYLE_LABEL: Record<string, string> = {
  oneliner: "one-liner",
  rant: "rant",
  stackoverflow: "Stack Overflow",
  meme: "meme",
};

function EngageBtn({
  icon: Icon,
  label,
  onClick,
  active,
  activeColor,
  count,
  text,
  disabled,
}: {
  icon: React.ElementType;
  label: string;
  onClick?: () => void;
  active?: boolean;
  activeColor?: string;
  count?: number;
  text?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      className="engage-btn"
      onClick={onClick}
      disabled={disabled}
      style={active && activeColor ? { color: activeColor } : undefined}
    >
      <Icon size={17} fill={active ? "currentColor" : "none"} />
      {text ? (
        <span style={{ fontSize: 12, fontWeight: 600 }}>{text}</span>
      ) : typeof count === "number" && count > 0 ? (
        <span style={{ fontSize: 12 }}>{count}</span>
      ) : null}
    </button>
  );
}

/** Body layout differs per persona post style. */
function PostBody({ card }: { card: FeedCardData }) {
  const style = card.post_style ?? "";

  if (style === "oneliner") {
    return (
      <p
        style={{
          margin: "2px 0 14px",
          fontSize: 18,
          lineHeight: 1.45,
          color: "var(--text)",
          fontWeight: 600,
        }}
      >
        {card.hook}
      </p>
    );
  }

  if (style === "stackoverflow") {
    return (
      <div style={{ margin: "2px 0 14px" }}>
        <div
          style={{
            display: "flex",
            gap: 8,
            alignItems: "flex-start",
            marginBottom: 10,
          }}
        >
          <HelpCircle
            size={16}
            color="var(--text-muted)"
            style={{ marginTop: 2, flexShrink: 0 }}
          />
          <p
            style={{
              margin: 0,
              fontSize: 15,
              fontWeight: 600,
              color: "var(--text)",
              lineHeight: 1.45,
            }}
          >
            {card.hook}
          </p>
        </div>
        <div
          style={{
            display: "flex",
            gap: 8,
            alignItems: "flex-start",
            borderLeft: "2px solid #5aa87a",
            paddingLeft: 10,
          }}
        >
          <CheckCircle2
            size={16}
            color="#5aa87a"
            style={{ marginTop: 2, flexShrink: 0 }}
          />
          <p
            style={{
              margin: 0,
              fontSize: 14,
              lineHeight: 1.65,
              color: "var(--text-muted)",
              whiteSpace: "pre-wrap",
            }}
          >
            {card.body}
          </p>
        </div>
      </div>
    );
  }

  if (style === "meme") {
    return (
      <div style={{ margin: "2px 0 14px", textAlign: "center" }}>
        <p
          style={{
            margin: "0 0 6px",
            fontSize: 16,
            fontWeight: 800,
            color: "var(--text)",
            lineHeight: 1.4,
            letterSpacing: "-0.01em",
          }}
        >
          {card.hook}
        </p>
        {card.body && (
          <p
            style={{
              margin: 0,
              fontSize: 14,
              lineHeight: 1.55,
              color: "var(--text-muted)",
              fontStyle: "italic",
            }}
          >
            {card.body}
          </p>
        )}
      </div>
    );
  }

  // rant (and any unknown style): bold opener + body
  return (
    <div style={{ margin: "2px 0 14px" }}>
      <p
        style={{
          margin: "0 0 6px",
          fontSize: 15,
          lineHeight: 1.5,
          color: "var(--text)",
          fontWeight: 600,
        }}
      >
        {card.hook}
      </p>
      {card.body && (
        <p
          style={{
            margin: 0,
            fontSize: 14,
            lineHeight: 1.65,
            color: "var(--text-muted)",
            whiteSpace: "pre-wrap",
          }}
        >
          {card.body}
        </p>
      )}
    </div>
  );
}

export function FeedCard({
  card,
  onSaveChange,
  hideConceptLink = false,
}: {
  card: FeedCardData;
  onSaveChange?: (cardId: string, saved: boolean) => void;
  hideConceptLink?: boolean;
}) {
  const hasPersona = !!card.persona_slug;
  const topicHue = topicColor(card.topic);
  const conceptName = card.concept_name ?? slugToName(card.node_slug);

  // Author identity: persona account, or fall back to the concept itself.
  const authorColor = hasPersona
    ? (card.persona_color ?? "#72747f")
    : topicColor(card.topic);
  const authorName = hasPersona ? (card.persona_name ?? "") : conceptName;
  const authorHandle = hasPersona ? card.persona_slug! : card.node_slug;
  const avatarBg = colorWithAlpha(authorColor, 0.14);
  const avatarBorder = colorWithAlpha(authorColor, 0.35);

  const [vote, setVote] = useState<"up" | "down" | null>(
    card.user_rating ?? null
  );
  const [upvotes, setUpvotes] = useState<number>(card.upvotes ?? 0);
  const [downvotes, setDownvotes] = useState<number>(card.downvotes ?? 0);
  const [saved, setSaved] = useState<boolean>(Boolean(card.saved));
  const [savingBookmark, setSavingBookmark] = useState(false);

  const [showComment, setShowComment] = useState(false);
  const [comment, setComment] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [copied, setCopied] = useState(false);

  const conceptHref = `/concept/${encodeURIComponent(card.node_slug)}`;

  function handleGoDeeperClick() {
    trackInteractionBestEffort({
      node_id: card.node_id,
      card_id: card.id,
      event_type: "go_deeper",
    });
  }

  async function handleUp() {
    if (sending || vote === "up") return;
    const prevVote = vote;
    const prevUp = upvotes;
    const prevDown = downvotes;

    setVote("up");
    setUpvotes((u) => u + 1);
    if (prevVote === "down") setDownvotes((d) => Math.max(0, d - 1));
    setShowComment(false);
    setStatusMsg(null);
    setSending(true);

    try {
      await postFeedback({ card_id: card.id, rating: "up" });
      setStatusMsg("thanks — noted");
    } catch {
      setVote(prevVote);
      setUpvotes(prevUp);
      setDownvotes(prevDown);
      setStatusMsg("couldn't save feedback");
    } finally {
      setSending(false);
    }
  }

  async function handleDown() {
    if (sending) return;
    if (vote === "down") {
      setShowComment((v) => !v);
      return;
    }

    const prevVote = vote;
    const prevUp = upvotes;
    const prevDown = downvotes;

    setVote("down");
    setDownvotes((d) => d + 1);
    if (prevVote === "up") setUpvotes((u) => Math.max(0, u - 1));
    setShowComment(true);
    setStatusMsg(null);
    setSending(true);

    try {
      await postFeedback({ card_id: card.id, rating: "down" });
      trackInteractionBestEffort({
        node_id: card.node_id,
        card_id: card.id,
        event_type: "not_interested",
      });
      setStatusMsg("noted — tell us what missed (optional)");
    } catch {
      setVote(prevVote);
      setUpvotes(prevUp);
      setDownvotes(prevDown);
      setShowComment(false);
      setStatusMsg("couldn't save feedback");
    } finally {
      setSending(false);
    }
  }

  async function submitComment() {
    const trimmed = comment.trim();
    if (!trimmed) {
      setShowComment(false);
      return;
    }
    setSending(true);
    try {
      await postFeedback({
        card_id: card.id,
        rating: "down",
        comment: trimmed,
      });
      setShowComment(false);
      setStatusMsg("thanks for the feedback");
    } catch {
      setStatusMsg("couldn't send comment");
    } finally {
      setSending(false);
    }
  }

  async function handleBookmark() {
    if (savingBookmark) return;
    const nextSaved = !saved;
    setSaved(nextSaved);
    setSavingBookmark(true);
    try {
      const res = await toggleSaveCard(card.id);
      setSaved(res.saved);
      onSaveChange?.(card.id, res.saved);
    } catch {
      setSaved(!nextSaved);
      setStatusMsg("couldn't update bookmark");
    } finally {
      setSavingBookmark(false);
    }
  }

  async function handleShare() {
    const url =
      typeof window !== "undefined"
        ? `${window.location.origin}${conceptHref}`
        : conceptHref;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setStatusMsg(url);
    }
  }

  return (
    <article
      className="tweet-card"
      style={{
        padding: "16px 20px",
        borderBottom: "1px solid var(--border)",
        display: "flex",
        gap: 12,
      }}
    >
      {/* Avatar */}
      <div
        style={{
          width: 44,
          height: 44,
          borderRadius: "50%",
          flexShrink: 0,
          background: avatarBg,
          border: `1.5px solid ${avatarBorder}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: hasPersona ? 22 : 12,
          fontWeight: 800,
          color: authorColor,
          letterSpacing: "0.04em",
        }}
      >
        {hasPersona ? card.persona_emoji || "🙂" : topicInitials(card.topic)}
      </div>

      {/* Content */}
      <div style={{ flex: 1, minWidth: 0 }}>
        {/* Header: author */}
        <div
          style={{
            display: "flex",
            alignItems: "baseline",
            gap: 6,
            flexWrap: "wrap",
          }}
        >
          {hasPersona ? (
            <Link
              href={`/?persona=${encodeURIComponent(authorHandle)}`}
              style={{
                display: "inline-flex",
                alignItems: "baseline",
                gap: 6,
                textDecoration: "none",
              }}
            >
              <span
                style={{ fontWeight: 700, fontSize: 15, color: "var(--text)" }}
              >
                {authorName}
              </span>
              <span style={{ fontSize: 14, color: "var(--text-muted)" }}>
                @{authorHandle}
              </span>
            </Link>
          ) : (
            <Link
              href={conceptHref}
              onClick={handleGoDeeperClick}
              style={{
                display: "inline-flex",
                alignItems: "baseline",
                gap: 6,
                textDecoration: "none",
              }}
            >
              <span
                style={{ fontWeight: 700, fontSize: 15, color: "var(--text)" }}
              >
                {authorName}
              </span>
              <span style={{ fontSize: 14, color: "var(--text-muted)" }}>
                @{authorHandle}
              </span>
            </Link>
          )}
          {hasPersona && card.post_style && (
            <span
              style={{
                marginLeft: "auto",
                fontSize: 11,
                fontWeight: 600,
                color: authorColor,
                background: avatarBg,
                padding: "2px 8px",
                borderRadius: 99,
              }}
            >
              {POST_STYLE_LABEL[card.post_style] ?? card.post_style}
            </span>
          )}
        </div>

        {/* Subject line: what this post is about */}
        {hasPersona && (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 6,
              margin: "2px 0 8px",
              fontSize: 13,
              color: "var(--text-muted)",
              flexWrap: "wrap",
            }}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: "50%",
                background: topicHue,
                flexShrink: 0,
              }}
            />
            <span>
              posting about{" "}
              <Link
                href={conceptHref}
                onClick={handleGoDeeperClick}
                style={{
                  color: "var(--text)",
                  fontWeight: 600,
                  textDecoration: "none",
                }}
              >
                {conceptName}
              </Link>{" "}
              ·{" "}
              <Link
                href={`/?topic=${encodeURIComponent(card.topic)}`}
                style={{ color: "var(--text-muted)", textDecoration: "none" }}
              >
                #{card.topic}
              </Link>
            </span>
          </div>
        )}

        {/* Body (per-style for persona posts; simple for legacy cards) */}
        {hasPersona ? (
          <PostBody card={card} />
        ) : (
          <>
            <p
              style={{
                margin: "0 0 6px",
                fontSize: 15,
                lineHeight: 1.5,
                color: "var(--text)",
                fontWeight: 500,
              }}
            >
              {card.hook}
            </p>
            <p
              style={{
                margin: "0 0 14px",
                fontSize: 14,
                lineHeight: 1.65,
                color: "var(--text-muted)",
              }}
            >
              {card.body}
            </p>
          </>
        )}

        {/* Engagement row */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <EngageBtn
              icon={Heart}
              label="Good post (thumbs up)"
              onClick={handleUp}
              active={vote === "up"}
              activeColor="#f91880"
              count={upvotes}
              disabled={sending}
            />
            <EngageBtn
              icon={ThumbsDown}
              label="Not interested / bad post (thumbs down)"
              onClick={handleDown}
              active={vote === "down"}
              activeColor="#c47080"
              count={downvotes}
              disabled={sending}
            />
            <EngageBtn
              icon={Bookmark}
              label={saved ? "Remove bookmark" : "Bookmark"}
              onClick={handleBookmark}
              active={saved}
              activeColor="#6b9ab8"
              disabled={savingBookmark}
            />
            <EngageBtn
              icon={copied ? Check : Share2}
              label="Copy concept link"
              onClick={handleShare}
              active={copied}
              activeColor="#5aa87a"
              text={copied ? "Copied!" : undefined}
            />
          </div>

          {!hideConceptLink && (
            <Link
              href={conceptHref}
              onClick={handleGoDeeperClick}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
                fontSize: 12,
                fontWeight: 600,
                color: topicHue,
                background: colorWithAlpha(topicHue, 0.12),
                border: `1px solid ${colorWithAlpha(topicHue, 0.28)}`,
                padding: "4px 10px",
                borderRadius: 99,
                textDecoration: "none",
                whiteSpace: "nowrap",
              }}
            >
              Go deeper
              <ArrowUpRight size={13} />
            </Link>
          )}
        </div>

        {/* Optional comment box on thumbs-down */}
        {showComment && (
          <div
            style={{
              display: "flex",
              gap: 8,
              marginTop: 10,
              alignItems: "center",
            }}
          >
            <input
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void submitComment();
              }}
              placeholder="what missed? (optional)"
              maxLength={280}
              autoFocus
              style={{
                flex: 1,
                background: "var(--surface-2)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: "6px 10px",
                fontSize: 13,
                color: "var(--text)",
                outline: "none",
              }}
            />
            <button
              type="button"
              onClick={() => void submitComment()}
              disabled={sending}
              style={{
                background: "var(--surface-2)",
                border: "1px solid var(--border-strong)",
                borderRadius: 8,
                padding: "6px 12px",
                fontSize: 13,
                fontWeight: 600,
                color: "var(--text)",
                cursor: "pointer",
              }}
            >
              Send
            </button>
          </div>
        )}

        {statusMsg && (
          <p
            style={{
              margin: "8px 0 0",
              fontSize: 12,
              color: "var(--text-muted)",
            }}
          >
            {statusMsg}
          </p>
        )}
      </div>
    </article>
  );
}
