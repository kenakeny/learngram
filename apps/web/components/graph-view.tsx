"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  type Node,
  type Edge,
  type NodeTypes,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ArrowUpRight, Search, X } from "lucide-react";
import type { GraphEdge, GraphNode } from "@/lib/types";
import { colorWithAlpha, topicColor } from "@/lib/utils";

interface KnowledgeNodeData {
  label: string;
  topic: string;
  dimmed?: boolean;
  selected?: boolean;
  [key: string]: unknown;
}

function KnowledgeNode({ data }: { data: KnowledgeNodeData }) {
  const color = topicColor(data.topic);
  return (
    <div
      style={{
        background: data.selected ? "#1a1a1d" : "#141416",
        border: `1px solid ${data.selected ? color : colorWithAlpha(color, 0.35)}`,
        borderLeft: `3px solid ${color}`,
        borderRadius: 8,
        padding: "7px 12px",
        minWidth: 140,
        maxWidth: 200,
        cursor: "pointer",
        opacity: data.dimmed ? 0.25 : 1,
        boxShadow: data.selected
          ? `0 0 0 2px ${colorWithAlpha(color, 0.3)}`
          : undefined,
        transition: "opacity 0.15s, border-color 0.15s",
      }}
    >
      <Handle
        type="target"
        position={Position.Left}
        style={{ background: color, border: "none", width: 6, height: 6 }}
      />
      <div
        style={{
          fontSize: 10,
          color,
          fontWeight: 700,
          textTransform: "uppercase",
          letterSpacing: "0.06em",
          marginBottom: 3,
        }}
      >
        {data.topic}
      </div>
      <div style={{ fontSize: 12, color: "#e8e8ea", lineHeight: 1.35 }}>
        {data.label}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        style={{ background: color, border: "none", width: 6, height: 6 }}
      />
    </div>
  );
}

const nodeTypes: NodeTypes = { knowledge: KnowledgeNode };

const COL_W = 240;
const ROW_H = 90;

function buildLayout(
  rawNodes: GraphNode[],
  searchLower: string,
  selectedId: string | null
): Node[] {
  const byDepth = new Map<number, GraphNode[]>();
  for (const n of rawNodes) {
    const bucket = byDepth.get(n.depth_level) ?? [];
    bucket.push(n);
    byDepth.set(n.depth_level, bucket);
  }

  const result: Node[] = [];
  for (const [depth, nodes] of byDepth) {
    const sorted = [...nodes].sort(
      (a, b) => a.topic.localeCompare(b.topic) || a.name.localeCompare(b.name)
    );
    sorted.forEach((n, i) => {
      const matchesSearch =
        !searchLower ||
        n.name.toLowerCase().includes(searchLower) ||
        n.topic.toLowerCase().includes(searchLower) ||
        n.slug.toLowerCase().includes(searchLower);

      result.push({
        id: n.id,
        type: "knowledge",
        position: { x: (depth - 1) * COL_W, y: i * ROW_H },
        data: {
          label: n.name,
          topic: n.topic,
          dimmed: Boolean(searchLower && !matchesSearch),
          selected: n.id === selectedId,
        },
      });
    });
  }
  return result;
}

export function GraphView({
  nodes: rawNodes,
  edges: rawEdges,
  apiError = false,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  apiError?: boolean;
}) {
  const [selectedTopic, setSelectedTopic] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const allTopics = useMemo(
    () => [...new Set(rawNodes.map((n) => n.topic))].sort(),
    [rawNodes]
  );

  const visibleRawNodes = useMemo(
    () =>
      selectedTopic
        ? rawNodes.filter((n) => n.topic === selectedTopic)
        : rawNodes,
    [rawNodes, selectedTopic]
  );

  const visibleNodeIds = useMemo(
    () => new Set(visibleRawNodes.map((n) => n.id)),
    [visibleRawNodes]
  );

  const visibleRawEdges = useMemo(
    () =>
      rawEdges.filter(
        (e) => visibleNodeIds.has(e.from_id) && visibleNodeIds.has(e.to_id)
      ),
    [rawEdges, visibleNodeIds]
  );

  const searchLower = search.trim().toLowerCase();

  const nodes = useMemo(
    () => buildLayout(visibleRawNodes, searchLower, selectedId),
    [visibleRawNodes, searchLower, selectedId]
  );

  const edges: Edge[] = useMemo(
    () =>
      visibleRawEdges.map((e, i) => {
        const isConnected =
          selectedId !== null &&
          (e.from_id === selectedId || e.to_id === selectedId);
        const weight = typeof e.weight === "number" ? e.weight : 1;
        const strokeWidth = Math.max(1, Math.min(3.5, 0.8 + weight * 1.4));
        return {
          id: `e-${i}`,
          source: e.from_id,
          target: e.to_id,
          label: e.relationship_type.replace(/_/g, " "),
          labelStyle: {
            fill: isConnected ? "#e8e8ea" : "#72747f",
            fontSize: 10,
          },
          labelBgStyle: { fill: "#141416", fillOpacity: 0.88 },
          style: {
            stroke: isConnected ? "#e8e8ea" : "#3e404a",
            strokeWidth: isConnected ? strokeWidth + 0.8 : strokeWidth,
            opacity: selectedId && !isConnected ? 0.35 : 0.9,
          },
          animated: isConnected,
        };
      }),
    [visibleRawEdges, selectedId]
  );

  const nodeById = useMemo(() => {
    const map = new Map<string, GraphNode>();
    for (const n of rawNodes) map.set(n.id, n);
    return map;
  }, [rawNodes]);

  const selectedNode = selectedId ? nodeById.get(selectedId) ?? null : null;

  const selectedNeighbors = useMemo(() => {
    if (!selectedNode) return { incoming: [] as GraphNode[], outgoing: [] as GraphNode[] };
    const incoming: GraphNode[] = [];
    const outgoing: GraphNode[] = [];
    for (const e of rawEdges) {
      if (e.to_id === selectedNode.id) {
        const src = nodeById.get(e.from_id);
        if (src) incoming.push(src);
      } else if (e.from_id === selectedNode.id) {
        const dst = nodeById.get(e.to_id);
        if (dst) outgoing.push(dst);
      }
    }
    return { incoming, outgoing };
  }, [selectedNode, rawEdges, nodeById]);

  if (rawNodes.length === 0) {
    return (
      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 12,
          padding: 24,
          color: "var(--text-muted)",
          textAlign: "center",
        }}
      >
        <span style={{ fontSize: 32 }}>{apiError ? "📡" : "🕸️"}</span>
        <p style={{ fontSize: 14, margin: 0 }}>
          {apiError
            ? "API not reachable — is it running on :8000?"
            : "No nodes yet — ingest a document or run extraction first."}
        </p>
        {!apiError && (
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
        )}
      </div>
    );
  }

  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodeClick={(_, node) => setSelectedId(node.id)}
        onPaneClick={() => setSelectedId(null)}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        minZoom={0.1}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        style={{ background: "#0d0d0f" }}
      >
        <Background color="#1a1a1d" gap={24} size={1} />
        <Controls
          style={{
            background: "#141416",
            border: "1px solid rgba(255,255,255,0.07)",
          }}
        />
        <MiniMap
          style={{
            background: "#141416",
            border: "1px solid rgba(255,255,255,0.07)",
          }}
          nodeColor={(n) => topicColor((n.data as KnowledgeNodeData).topic)}
          maskColor="rgba(13,13,15,0.7)"
        />
      </ReactFlow>

      {/* Top filter + search bar */}
      <div
        style={{
          position: "absolute",
          top: 12,
          left: 12,
          right: selectedNode ? 316 : 12,
          zIndex: 10,
          display: "flex",
          alignItems: "center",
          gap: 8,
          flexWrap: "wrap",
          pointerEvents: "none",
        }}
      >
        <div
          style={{
            position: "relative",
            pointerEvents: "auto",
          }}
        >
          <Search
            size={14}
            color="var(--text-muted)"
            style={{
              position: "absolute",
              left: 10,
              top: "50%",
              transform: "translateY(-50%)",
              pointerEvents: "none",
            }}
          />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Highlight node…"
            aria-label="Highlight graph node"
            style={{
              width: 170,
              padding: "6px 26px 6px 30px",
              borderRadius: 99,
              background: "rgba(20,20,22,0.92)",
              border: "1px solid var(--border-strong)",
              color: "var(--text)",
              fontSize: 12,
              outline: "none",
            }}
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label="Clear filter"
              style={{
                position: "absolute",
                right: 8,
                top: "50%",
                transform: "translateY(-50%)",
                background: "none",
                border: "none",
                color: "var(--text-muted)",
                cursor: "pointer",
                display: "flex",
              }}
            >
              <X size={13} />
            </button>
          )}
        </div>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 6,
            flexWrap: "wrap",
            pointerEvents: "auto",
          }}
        >
          <button
            type="button"
            onClick={() => setSelectedTopic(null)}
            style={{
              padding: "5px 10px",
              borderRadius: 99,
              fontSize: 11,
              fontWeight: 600,
              cursor: "pointer",
              color: selectedTopic === null ? "var(--bg)" : "var(--text-muted)",
              background:
                selectedTopic === null ? "var(--text)" : "rgba(20,20,22,0.92)",
              border: "1px solid var(--border-strong)",
            }}
          >
            All ({rawNodes.length})
          </button>
          {allTopics.map((topic) => {
            const active = selectedTopic === topic;
            const color = topicColor(topic);
            return (
              <button
                key={topic}
                type="button"
                onClick={() => setSelectedTopic(active ? null : topic)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                  padding: "5px 10px",
                  borderRadius: 99,
                  fontSize: 11,
                  fontWeight: 600,
                  cursor: "pointer",
                  color: active ? "var(--bg)" : "var(--text)",
                  background: active ? color : "rgba(20,20,22,0.92)",
                  border: `1px solid ${active ? color : "var(--border)"}`,
                }}
              >
                <span
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: "50%",
                    background: active ? "var(--bg)" : color,
                  }}
                />
                {topic}
              </button>
            );
          })}
        </div>
      </div>

      {/* Node count pill (bottom left above controls or top right when no panel) */}
      {!selectedNode && (
        <div
          style={{
            position: "absolute",
            bottom: 14,
            left: 56,
            zIndex: 10,
            background: "rgba(20,20,22,0.9)",
            border: "1px solid var(--border)",
            borderRadius: 8,
            padding: "5px 10px",
            fontSize: 11,
            color: "var(--text-muted)",
          }}
        >
          {visibleRawNodes.length} nodes · {visibleRawEdges.length} edges
        </div>
      )}

      {/* Slide-over detail panel */}
      {selectedNode && (
        <aside
          style={{
            position: "absolute",
            top: 12,
            right: 12,
            bottom: 12,
            width: 292,
            zIndex: 20,
            background: "rgba(20,20,22,0.96)",
            backdropFilter: "blur(12px)",
            border: "1px solid var(--border-strong)",
            borderRadius: 14,
            padding: 16,
            display: "flex",
            flexDirection: "column",
            gap: 12,
            overflowY: "auto",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "flex-start",
              justifyContent: "space-between",
              gap: 8,
            }}
          >
            <div>
              <span
                style={{
                  display: "inline-block",
                  fontSize: 11,
                  fontWeight: 700,
                  color: topicColor(selectedNode.topic),
                  background: colorWithAlpha(
                    topicColor(selectedNode.topic),
                    0.16
                  ),
                  padding: "2px 8px",
                  borderRadius: 99,
                  marginBottom: 6,
                }}
              >
                #{selectedNode.topic} · L{selectedNode.depth_level}
              </span>
              <h2
                style={{
                  margin: 0,
                  fontSize: 17,
                  fontWeight: 800,
                  color: "var(--text)",
                }}
              >
                {selectedNode.name}
              </h2>
            </div>
            <button
              type="button"
              onClick={() => setSelectedId(null)}
              aria-label="Close detail panel"
              style={{
                background: "none",
                border: "none",
                color: "var(--text-muted)",
                cursor: "pointer",
                padding: 4,
              }}
            >
              <X size={16} />
            </button>
          </div>

          {selectedNode.short_description && (
            <p
              style={{
                margin: 0,
                fontSize: 13,
                lineHeight: 1.55,
                color: "var(--text-muted)",
              }}
            >
              {selectedNode.short_description}
            </p>
          )}

          <div
            style={{
              fontSize: 12,
              color: "var(--text-muted)",
              borderTop: "1px solid var(--border)",
              paddingTop: 10,
            }}
          >
            {selectedNeighbors.incoming.length} incoming ·{" "}
            {selectedNeighbors.outgoing.length} outgoing
          </div>

          {selectedNeighbors.outgoing.length > 0 && (
            <div>
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  textTransform: "uppercase",
                  color: "var(--text-muted)",
                  marginBottom: 6,
                }}
              >
                Leads to
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {selectedNeighbors.outgoing.map((n) => (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => setSelectedId(n.id)}
                    style={{
                      padding: "4px 9px",
                      borderRadius: 99,
                      background: "var(--surface-2)",
                      border: "1px solid var(--border)",
                      color: "var(--text)",
                      fontSize: 12,
                      cursor: "pointer",
                    }}
                  >
                    {n.name}
                  </button>
                ))}
              </div>
            </div>
          )}

          {selectedNeighbors.incoming.length > 0 && (
            <div>
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  textTransform: "uppercase",
                  color: "var(--text-muted)",
                  marginBottom: 6,
                }}
              >
                From
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {selectedNeighbors.incoming.map((n) => (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => setSelectedId(n.id)}
                    style={{
                      padding: "4px 9px",
                      borderRadius: 99,
                      background: "var(--surface-2)",
                      border: "1px solid var(--border)",
                      color: "var(--text)",
                      fontSize: 12,
                      cursor: "pointer",
                    }}
                  >
                    {n.name}
                  </button>
                ))}
              </div>
            </div>
          )}

          <Link
            href={`/concept/${encodeURIComponent(selectedNode.slug)}`}
            style={{
              marginTop: "auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 6,
              padding: "10px 14px",
              borderRadius: 99,
              background: "var(--text)",
              color: "var(--bg)",
              fontSize: 13,
              fontWeight: 700,
              textDecoration: "none",
            }}
          >
            <span>Open concept explorer</span>
            <ArrowUpRight size={15} />
          </Link>
        </aside>
      )}
    </div>
  );
}
