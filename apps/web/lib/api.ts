import type {
  FeedCardData,
  FeedResponse,
  FeedbackSummaryResponse,
  GraphResponse,
  IngestJob,
  InteractionEventType,
  NodeDetailResponse,
  Persona,
  SaveCardResponse,
  SearchResponse,
  SortMode,
  StatsResponse,
  TopicCount,
} from "./types";

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    cache: "no-store",
    ...init,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export interface FetchFeedParams {
  limit?: number;
  offset?: number;
  sort?: SortMode;
  topic?: string | null;
  persona?: string | null;
  saved?: boolean;
  seed?: number;
  signal?: AbortSignal;
}

export async function fetchFeed(params: FetchFeedParams = {}): Promise<FeedResponse> {
  const qs = new URLSearchParams();
  qs.set("limit", String(params.limit ?? 20));
  if (params.offset && params.offset > 0) qs.set("offset", String(params.offset));
  if (params.sort) qs.set("sort", params.sort);
  if (params.topic) qs.set("topic", params.topic);
  if (params.persona) qs.set("persona", params.persona);
  if (params.saved) qs.set("saved", "true");
  if (params.seed !== undefined) qs.set("seed", String(params.seed));

  const data = await request<
    Partial<FeedResponse> & { cards?: FeedCardData[] }
  >(`/feed?${qs.toString()}`, { signal: params.signal });

  const items = data.items ?? data.cards ?? [];
  return {
    items,
    next_offset: data.next_offset ?? null,
    has_more: Boolean(data.has_more),
    total: data.total ?? items.length,
  };
}

export async function fetchTopics(signal?: AbortSignal): Promise<TopicCount[]> {
  return request<TopicCount[]>("/topics", { signal });
}

export async function fetchPersonas(signal?: AbortSignal): Promise<Persona[]> {
  return request<Persona[]>("/personas", { signal });
}

export async function fetchGraph(
  topic?: string | null,
  signal?: AbortSignal
): Promise<GraphResponse> {
  const qs = topic ? `?topic=${encodeURIComponent(topic)}` : "";
  return request<GraphResponse>(`/graph${qs}`, { signal });
}

export async function fetchNodeDetail(
  slug: string,
  signal?: AbortSignal
): Promise<NodeDetailResponse> {
  return request<NodeDetailResponse>(`/nodes/${encodeURIComponent(slug)}`, {
    signal,
  });
}

export async function searchConcepts(
  q: string,
  options?: { topic?: string | null; limit?: number; signal?: AbortSignal }
): Promise<SearchResponse> {
  const qs = new URLSearchParams();
  qs.set("q", q);
  if (options?.topic) qs.set("topic", options.topic);
  if (options?.limit) qs.set("limit", String(options.limit));
  return request<SearchResponse>(`/search?${qs.toString()}`, {
    signal: options?.signal,
  });
}

export async function toggleSaveCard(cardId: string): Promise<SaveCardResponse> {
  return request<SaveCardResponse>(`/cards/${encodeURIComponent(cardId)}/save`, {
    method: "POST",
  });
}

export async function postFeedback(payload: {
  card_id: string;
  rating: "up" | "down";
  comment?: string | null;
}): Promise<void> {
  await request<unknown>("/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      card_id: payload.card_id,
      rating: payload.rating,
      comment: payload.comment || null,
    }),
  });
}

export async function postInteraction(payload: {
  node_id: string;
  card_id?: string | null;
  event_type: InteractionEventType;
  dwell_ms?: number | null;
}): Promise<void> {
  await request<unknown>("/interactions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function trackInteractionBestEffort(payload: {
  node_id: string;
  card_id?: string | null;
  event_type: InteractionEventType;
  dwell_ms?: number | null;
}): void {
  void postInteraction(payload).catch(() => {
    // Interactions are telemetry; never block navigation or feed UX.
  });
}

export async function fetchIngestJobs(signal?: AbortSignal): Promise<IngestJob[]> {
  return request<IngestJob[]>("/ingest", { signal });
}

export async function fetchIngestJob(
  jobId: string,
  signal?: AbortSignal
): Promise<IngestJob> {
  return request<IngestJob>(`/ingest/${encodeURIComponent(jobId)}`, { signal });
}

export async function uploadIngestFile(file: File): Promise<{ job_id: string }> {
  const form = new FormData();
  form.append("file", file);
  return request<{ job_id: string }>("/ingest", {
    method: "POST",
    body: form,
  });
}

export async function ingestUrl(url: string): Promise<IngestJob> {
  const res = await request<IngestJob & { job_id?: string }>("/ingest/url", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
  return {
    ...res,
    id: res.id ?? res.job_id ?? "",
  };
}

export async function getStats(signal?: AbortSignal): Promise<StatsResponse> {
  return request<StatsResponse>("/stats", { signal });
}

export async function getFeedbackSummary(
  signal?: AbortSignal
): Promise<FeedbackSummaryResponse> {
  return request<FeedbackSummaryResponse>("/feedback/summary", { signal });
}
