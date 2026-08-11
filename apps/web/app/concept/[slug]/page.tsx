import Link from "next/link";
import { ApiError, fetchNodeDetail } from "@/lib/api";
import { ConceptExplorer } from "@/components/concept-explorer";

export default async function ConceptPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;

  try {
    const detail = await fetchNodeDetail(slug);
    return <ConceptExplorer detail={detail} />;
  } catch (err) {
    const isNotFound = err instanceof ApiError && err.status === 404;
    return (
      <div
        className="feed-scroll mobile-safe-bottom"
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
        <span style={{ fontSize: 32 }}>{isNotFound ? "🔍" : "📡"}</span>
        <h1
          style={{
            margin: 0,
            fontSize: 18,
            fontWeight: 700,
            color: "var(--text)",
          }}
        >
          {isNotFound
            ? `Concept "${slug}" not found`
            : "Could not load concept"}
        </h1>
        <p style={{ margin: 0, fontSize: 14 }}>
          {isNotFound
            ? "This concept doesn't exist in the knowledge graph yet."
            : "API not reachable — is it running on :8000?"}
        </p>
        <Link
          href="/"
          style={{
            marginTop: 6,
            padding: "8px 18px",
            borderRadius: 99,
            background: "var(--text)",
            color: "var(--bg)",
            fontSize: 13,
            fontWeight: 700,
            textDecoration: "none",
          }}
        >
          Back to feed
        </Link>
      </div>
    );
  }
}
