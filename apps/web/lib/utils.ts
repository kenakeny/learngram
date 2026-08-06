import type { Persona } from "./types";

// Topics are AI-judged and open-ended. The original six keep their hand-picked
// colors; anything new gets a stable color derived from the topic string.
const KNOWN_TOPIC_COLORS: Record<string, string> = {
  networking: "#6b9ab8",
  caching: "#b89a5a",
  databases: "#5aa87a",
  "distributed-systems": "#9b8fc4",
  consistency: "#c47080",
  messaging: "#5ab0b0",
};

function hashHue(s: string): number {
  let h = 0;
  for (let i = 0; i < s.length; i++) {
    h = (Math.imul(h, 31) + s.charCodeAt(i)) | 0;
  }
  return ((h % 360) + 360) % 360;
}

export function topicColor(topic: string): string {
  return KNOWN_TOPIC_COLORS[topic] ?? `hsl(${hashHue(topic)} 42% 62%)`;
}

/** Apply an alpha value safely to any #hex or hsl(...) CSS color string. */
export function colorWithAlpha(color: string, alpha = 0.15): string {
  const c = color.trim();
  if (c.startsWith("#")) {
    const hex = c.length === 4
      ? `#${c[1]}${c[1]}${c[2]}${c[2]}${c[3]}${c[3]}`
      : c.slice(0, 7);
    const a = Math.round(Math.max(0, Math.min(1, alpha)) * 255)
      .toString(16)
      .padStart(2, "0");
    return `${hex}${a}`;
  }
  if (c.startsWith("hsl(") && c.endsWith(")")) {
    return c.replace(/\)$/, ` / ${alpha})`);
  }
  if (c.startsWith("rgb(") && c.endsWith(")")) {
    return c.replace(/\)$/, ` / ${alpha})`);
  }
  return c;
}

/** Same topic color at low opacity, for avatar/badge backgrounds. */
export function topicBg(topic: string, alpha = 0.15): string {
  return colorWithAlpha(topicColor(topic), alpha);
}

/** Two-letter badge from a topic slug, e.g. "distributed-systems" -> "DS". */
export function topicInitials(topic: string): string {
  const parts = topic.split("-").filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return (topic.slice(0, 2) || "SD").toUpperCase();
}

export function slugToName(slug: string): string {
  return slug
    .split("-")
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export function personaHandle(p: Persona): string {
  return p.handle ?? p.slug ?? "";
}

export function personaDisplayName(p: Persona): string {
  return p.display_name ?? p.name ?? slugToName(personaHandle(p));
}

export function personaColor(p: Persona): string {
  return p.avatar_color ?? p.color ?? topicColor(personaHandle(p) || "persona");
}

export function personaEmoji(p: Persona): string {
  return p.avatar_emoji ?? p.emoji ?? "🙂";
}

export function personaPostCount(p: Persona): number {
  return p.post_count ?? p.cards ?? 0;
}
