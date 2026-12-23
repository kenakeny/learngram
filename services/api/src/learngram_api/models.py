from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class FeedbackRequest(BaseModel):
    card_id: UUID
    rating: Literal["up", "down"]
    comment: Optional[str] = None


class FeedbackResponse(BaseModel):
    id: str
    card_id: str
    node_id: Optional[str] = None
    rating: str


class InteractionRequest(BaseModel):
    node_id: UUID
    card_id: Optional[UUID] = None
    event_type: Literal["view", "linger", "save", "not_interested", "go_deeper"]
    dwell_ms: Optional[int] = Field(default=None, ge=0)
    linger_ms: Optional[int] = Field(default=None, ge=0)


class InteractionResponse(BaseModel):
    id: str
    node_id: str
    card_id: Optional[str] = None
    event_type: str
    dwell_ms: Optional[int] = None


class SaveToggleResponse(BaseModel):
    card_id: str
    saved: bool


class FeedCard(BaseModel):
    id: str
    node_id: str
    node_slug: str
    topic: str
    hook: str
    body: str
    format: str
    # Persona ("account") that authored the post, when present.
    concept_name: Optional[str] = None
    post_style: Optional[str] = None
    persona_slug: Optional[str] = None
    persona_name: Optional[str] = None
    persona_color: Optional[str] = None
    persona_emoji: Optional[str] = None
    # Engagement & feedback state
    saved: bool = False
    user_rating: Optional[Literal["up", "down"]] = None
    upvotes: int = 0
    downvotes: int = 0


class TopicCount(BaseModel):
    topic: str
    cards: int
    nodes: int


class Persona(BaseModel):
    id: str
    slug: str
    handle: str
    display_name: str
    bio: str
    post_style: str
    accent_color: str
    avatar_color: str
    avatar_emoji: str
    posts: int
    post_count: int


class FeedResponse(BaseModel):
    items: list[FeedCard]
    cards: list[FeedCard]
    next_offset: Optional[int] = None
    has_more: bool = False
    total: int = 0
    seed: int = 0


class GraphNode(BaseModel):
    id: str
    name: str
    slug: str
    topic: str
    depth_level: int


class GraphEdge(BaseModel):
    from_id: str
    to_id: str
    relationship_type: str
    weight: float


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class NodeSummary(BaseModel):
    id: str
    name: str
    slug: str
    short_description: str
    topic: str
    depth_level: int


class NeighborNode(BaseModel):
    id: str
    slug: str
    name: str
    topic: str
    short_description: str
    depth_level: int
    relationship_type: str
    weight: float
    direction: Literal["incoming", "outgoing"]


class SourceDocument(BaseModel):
    id: str
    title: str
    source_url: str
    source_type: str
    relevance_score: float = 1.0


class NodeDetailResponse(BaseModel):
    node: NodeSummary
    prerequisites: list[NeighborNode]
    next_concepts: list[NeighborNode]
    related: list[NeighborNode]
    cards: list[FeedCard]
    sources: list[SourceDocument]


class SearchResponse(BaseModel):
    query: str
    nodes: list[NodeSummary]
    cards: list[FeedCard]


class IngestJob(BaseModel):
    id: str
    filename: str
    status: str          # pending | running | done | error
    step: str
    message: str
    nodes_added: int
    cards_added: int


class IngestUrlRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)


class IngestUrlResponse(IngestJob):
    job_id: str


class TopicProgress(BaseModel):
    topic: str
    total_nodes: int
    explored_nodes: int
    cards: int
    saved_cards: int
    avg_quality: float


class PersonaStats(BaseModel):
    handle: str
    display_name: str
    avatar_color: str
    post_count: int
    upvotes: int
    downvotes: int
    approval_rate: float


class StatsResponse(BaseModel):
    total_nodes: int
    total_cards: int
    explored_nodes: int
    saved_cards: int
    total_feedback: int
    upvotes: int
    downvotes: int
    approval_rate: float
    topics: list[TopicProgress]
    personas: list[PersonaStats]


class FeedbackPersonaSummary(BaseModel):
    handle: str
    display_name: str
    avatar_color: str
    total: int
    upvotes: int
    downvotes: int
    approval_rate: float


class FeedbackTopicSummary(BaseModel):
    topic: str
    total: int
    upvotes: int
    downvotes: int
    approval_rate: float


class FeedbackCommentItem(BaseModel):
    card_id: str
    node_name: str
    node_slug: str
    persona_handle: Optional[str] = None
    rating: Literal["up", "down"]
    comment: str
    created_at: str


class FeedbackSummaryResponse(BaseModel):
    total: int
    upvotes: int
    downvotes: int
    approval_rate: float
    by_persona: list[FeedbackPersonaSummary]
    by_topic: list[FeedbackTopicSummary]
    recent_comments: list[FeedbackCommentItem]


class QuizGroundingChunk(BaseModel):
    document_title: str
    source_url: Optional[str] = None
    content: str


class QuizCandidate(BaseModel):
    node: NodeSummary
    reason: str
    saved_count: int = 0
    last_reviewed_at: Optional[str] = None
    prerequisites: list[NodeSummary] = []
    cards: list[FeedCard] = []
    grounding_chunks: list[QuizGroundingChunk] = []


class QuizNextResponse(BaseModel):
    items: list[QuizCandidate]
    total_candidates: int
