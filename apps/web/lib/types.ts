export type SortMode = "ranked" | "recent" | "random";

export type InteractionEventType =
  | "view"
  | "linger"
  | "save"
  | "not_interested"
  | "go_deeper";

export interface FeedCardData {
  id: string;
  node_id: string;
  node_slug: string;
  topic: string;
  hook: string;
  body: string;
  format: string;
  concept_name?: string | null;
  post_style?: string | null;
  persona_slug?: string | null;
  persona_name?: string | null;
  persona_color?: string | null;
  persona_emoji?: string | null;
  saved?: boolean;
  user_rating?: "up" | "down" | null;
  upvotes?: number;
  downvotes?: number;
}

export interface FeedResponse {
  items: FeedCardData[];
  next_offset: number | null;
  has_more: boolean;
  total: number;
}

export interface TopicCount {
  topic: string;
  cards: number;
  nodes: number;
}

export interface Persona {
  id?: string;
  handle?: string;
  slug?: string;
  display_name?: string;
  name?: string;
  bio?: string | null;
  post_style?: string | null;
  avatar_color?: string | null;
  color?: string | null;
  avatar_emoji?: string | null;
  emoji?: string | null;
  post_count?: number;
  cards?: number;
}

export interface GraphNode {
  id: string;
  name: string;
  slug: string;
  topic: string;
  depth_level: number;
  short_description?: string | null;
}

export interface GraphEdge {
  from_id: string;
  to_id: string;
  relationship_type: string;
  weight: number;
}

export interface GraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface NeighborNode {
  id: string;
  slug: string;
  name: string;
  topic: string;
  short_description?: string | null;
  depth_level: number;
  relationship_type: string;
  weight: number;
  direction: string;
}

export interface SourceDocument {
  id?: string;
  title?: string | null;
  source_type?: string | null;
  url?: string | null;
  source_url?: string | null;
  excerpt?: string | null;
}

export interface NodeDetail {
  id: string;
  slug: string;
  name: string;
  topic: string;
  short_description?: string | null;
  depth_level: number;
}

export interface NodeDetailResponse {
  node: NodeDetail;
  prerequisites: NeighborNode[];
  next_concepts: NeighborNode[];
  related: NeighborNode[];
  cards: FeedCardData[];
  sources: SourceDocument[];
}

export interface SearchNodeResult {
  id: string;
  slug: string;
  name: string;
  topic: string;
  short_description?: string | null;
  depth_level?: number;
}

export interface SearchResponse {
  query: string;
  nodes: SearchNodeResult[];
  cards: FeedCardData[];
}

export interface IngestJob {
  id: string;
  filename: string;
  status: "pending" | "running" | "done" | "error";
  step: string;
  message: string;
  nodes_added: number;
  cards_added: number;
  created_at?: string | null;
}

export interface SaveCardResponse {
  card_id: string;
  saved: boolean;
}

export interface TopicProgress {
  topic: string;
  total_nodes: number;
  explored_nodes: number;
  cards: number;
  saved_cards: number;
  avg_quality: number | null;
}

export interface PersonaStats {
  handle: string;
  display_name: string;
  avatar_color?: string | null;
  avatar_emoji?: string | null;
  post_count: number;
  upvotes: number;
  downvotes: number;
  approval_rate: number | null;
}

export interface StatsResponse {
  total_nodes: number;
  total_cards: number;
  explored_nodes: number;
  saved_cards: number;
  total_feedback: number;
  upvotes: number;
  downvotes: number;
  approval_rate: number | null;
  topics: TopicProgress[];
  personas: PersonaStats[];
}

export interface FeedbackPersonaBreakdown {
  handle: string;
  display_name?: string | null;
  upvotes: number;
  downvotes: number;
  total?: number;
  approval_rate?: number | null;
}

export interface FeedbackTopicBreakdown {
  topic: string;
  upvotes: number;
  downvotes: number;
  total?: number;
  approval_rate?: number | null;
}

export interface FeedbackCommentItem {
  card_id: string;
  node_name: string;
  node_slug: string;
  persona_handle?: string | null;
  rating: "up" | "down" | string;
  comment: string | null;
  created_at?: string | null;
}

export interface FeedbackSummaryResponse {
  total: number;
  upvotes: number;
  downvotes: number;
  approval_rate: number | null;
  by_persona: FeedbackPersonaBreakdown[];
  by_topic: FeedbackTopicBreakdown[];
  recent_comments: FeedbackCommentItem[];
}
