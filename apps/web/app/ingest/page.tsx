"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  FileUp,
  Globe,
  Loader2,
  TriangleAlert,
} from "lucide-react";
import {
  fetchIngestJob,
  fetchIngestJobs,
  ingestUrl,
  uploadIngestFile,
} from "@/lib/api";
import type { IngestJob } from "@/lib/types";

type IngestMode = "file" | "url";

const ALLOWED_EXTENSIONS = [
  ".md",
  ".markdown",
  ".txt",
  ".pdf",
  ".docx",
  ".pptx",
  ".html",
  ".htm",
];
const ACCEPT = ALLOWED_EXTENSIONS.join(",");
const MAX_FILE_BYTES = 25 * 1024 * 1024; // 25 MB

const STEP_LABEL: Record<string, string> = {
  queued: "Queued",
  fetch: "Fetching URL",
  extract_text: "Extracting article text",
  convert: "Converting file",
  extract: "Reading & extracting concepts",
  approve: "Building the knowledge graph",
  embed: "Embedding for retrieval",
  generate: "Writing cards",
  done: "Done",
  error: "Error",
};

function validateUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return "Please enter a URL starting with http:// or https://.";
  }
  if (!/^https?:\/\//i.test(trimmed)) {
    return "URL must start with http:// or https://.";
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return "Only http:// and https:// URLs are supported.";
    }
    if (!parsed.hostname) {
      return "Please enter a valid URL.";
    }
  } catch {
    return "Please enter a valid URL.";
  }
  return null;
}

function validateFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return `Unsupported file type. Allowed: ${ALLOWED_EXTENSIONS.join(", ")}`;
  }
  if (file.size > MAX_FILE_BYTES) {
    return `File is too large (${(file.size / (1024 * 1024)).toFixed(1)} MB). Max size is 25 MB.`;
  }
  return null;
}

export default function IngestPage() {
  const [mode, setMode] = useState<IngestMode>("file");
  const [urlInput, setUrlInput] = useState("");
  const [job, setJob] = useState<IngestJob | null>(null);
  const [recentJobs, setRecentJobs] = useState<IngestJob[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const inputRef = useRef<HTMLInputElement>(null);
  const pollAbortRef = useRef<AbortController | null>(null);

  const loadRecentJobs = useCallback(async (signal?: AbortSignal) => {
    try {
      const jobs = await fetchIngestJobs(signal);
      if (!signal?.aborted) setRecentJobs(jobs);
    } catch {
      // non-fatal if recent jobs cannot be fetched
    }
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    void loadRecentJobs(ac.signal);
    return () => {
      ac.abort();
      pollAbortRef.current?.abort();
    };
  }, [loadRecentJobs]);

  const poll = useCallback(
    async (jobId: string) => {
      pollAbortRef.current?.abort();
      const ac = new AbortController();
      pollAbortRef.current = ac;

      while (!ac.signal.aborted) {
        await new Promise<void>((resolve) => {
          const timer = setTimeout(resolve, 1500);
          ac.signal.addEventListener(
            "abort",
            () => {
              clearTimeout(timer);
              resolve();
            },
            { once: true }
          );
        });
        if (ac.signal.aborted) return null;

        const j = await fetchIngestJob(jobId, ac.signal);
        if (ac.signal.aborted) return null;
        setJob(j);
        if (j.status === "done" || j.status === "error") {
          void loadRecentJobs();
          return j;
        }
      }
      return null;
    },
    [loadRecentJobs]
  );

  const upload = useCallback(
    async (file: File) => {
      const validationErr = validateFile(file);
      if (validationErr) {
        setError(validationErr);
        return;
      }

      setBusy(true);
      setError(null);
      setJob(null);
      try {
        const { job_id } = await uploadIngestFile(file);
        setJob({
          id: job_id,
          filename: file.name,
          status: "running",
          step: "queued",
          message: "",
          nodes_added: 0,
          cards_added: 0,
        });
        await poll(job_id);
      } catch (e) {
        if ((e as Error)?.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "something went wrong");
      } finally {
        setBusy(false);
      }
    },
    [poll]
  );

  const submitUrl = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      if (busy) return;
      const trimmed = urlInput.trim();
      const validationErr = validateUrl(trimmed);
      if (validationErr) {
        setError(validationErr);
        return;
      }

      setBusy(true);
      setError(null);
      setJob(null);
      try {
        const created = await ingestUrl(trimmed);
        const initialJob: IngestJob = {
          id: created.id,
          filename: created.filename || trimmed,
          status: created.status || "running",
          step: created.step || "queued",
          message: created.message || "",
          nodes_added: created.nodes_added ?? 0,
          cards_added: created.cards_added ?? 0,
          created_at: created.created_at,
        };
        setJob(initialJob);
        setUrlInput("");
        if (initialJob.status === "done" || initialJob.status === "error") {
          void loadRecentJobs();
        } else if (initialJob.id) {
          await poll(initialJob.id);
        }
      } catch (err) {
        if ((err as Error)?.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "something went wrong");
      } finally {
        setBusy(false);
      }
    },
    [busy, loadRecentJobs, poll, urlInput]
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      const file = e.dataTransfer.files?.[0];
      if (file && !busy) void upload(file);
    },
    [busy, upload]
  );

  const done = job?.status === "done";
  const failed = job?.status === "error" || !!error;
  const running =
    busy || (job != null && job.status !== "done" && job.status !== "error");

  return (
    <div className="feed-scroll mobile-safe-bottom">
      {/* Header */}
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 10,
          background: "rgba(13,13,15,0.88)",
          backdropFilter: "blur(12px)",
          borderBottom: "1px solid var(--border)",
          padding: "14px 20px",
        }}
      >
        <h1
          style={{
            margin: 0,
            fontSize: 20,
            fontWeight: 800,
            color: "var(--text)",
          }}
        >
          Ingest
        </h1>
        <p
          style={{
            margin: "2px 0 0",
            fontSize: 13,
            color: "var(--text-muted)",
          }}
        >
          Upload a document or paste an article URL and it becomes feed cards
          automatically.
        </p>
      </div>

      <div
        style={{
          padding: "24px 20px",
          display: "flex",
          flexDirection: "column",
          gap: 20,
        }}
      >
        {/* Mode switch */}
        <div
          role="tablist"
          aria-label="Ingest source type"
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 6,
            padding: 4,
            borderRadius: 12,
            background: "var(--surface)",
            border: "1px solid var(--border)",
          }}
        >
          {(
            [
              { id: "file", label: "Upload File", icon: FileUp },
              { id: "url", label: "Ingest URL", icon: Globe },
            ] as const
          ).map(({ id, label, icon: Icon }) => {
            const active = mode === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setMode(id);
                  setError(null);
                }}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 8,
                  padding: "10px 14px",
                  borderRadius: 9,
                  fontSize: 14,
                  fontWeight: active ? 700 : 600,
                  cursor: "pointer",
                  color: active ? "var(--text)" : "var(--text-muted)",
                  background: active ? "var(--surface-2)" : "transparent",
                  border: `1px solid ${active ? "var(--border-strong)" : "transparent"}`,
                  transition: "background 0.12s, color 0.12s",
                }}
              >
                <Icon size={16} />
                {label}
              </button>
            );
          })}
        </div>

        {mode === "file" ? (
          /* Drop zone */
          <div
            onClick={() => !running && inputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            style={{
              border: `1.5px dashed ${dragging ? "var(--text)" : "var(--border-strong)"}`,
              borderRadius: 16,
              padding: "48px 24px",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 12,
              cursor: running ? "default" : "pointer",
              background: dragging ? "var(--surface-2)" : "var(--surface)",
              transition: "background 0.15s, border-color 0.15s",
              opacity: running ? 0.6 : 1,
            }}
          >
            <FileUp size={32} color="var(--text-muted)" />
            <div style={{ fontSize: 15, fontWeight: 600, color: "var(--text)" }}>
              {running ? "Processing…" : "Drop a file or click to browse"}
            </div>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              .md · .pdf · .docx · .pptx · .html · .txt (max 25 MB)
            </div>
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPT}
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void upload(f);
                e.target.value = "";
              }}
            />
          </div>
        ) : (
          /* URL ingest form */
          <form
            onSubmit={(e) => void submitUrl(e)}
            style={{
              border: "1px solid var(--border)",
              borderRadius: 16,
              padding: "24px 20px",
              background: "var(--surface)",
              display: "flex",
              flexDirection: "column",
              gap: 12,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Globe size={18} color="var(--text-muted)" />
              <span style={{ fontSize: 15, fontWeight: 700, color: "var(--text)" }}>
                Ingest an article or blog post
              </span>
            </div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>
              Paste any public <code style={{ color: "var(--text)" }}>http://</code>{" "}
              or <code style={{ color: "var(--text)" }}>https://</code> URL. We
              extract the text, build concepts, and generate cards.
            </p>
            <div
              style={{
                display: "flex",
                gap: 8,
                flexWrap: "wrap",
                marginTop: 4,
              }}
            >
              <input
                type="url"
                value={urlInput}
                onChange={(e) => {
                  setUrlInput(e.target.value);
                  if (error) setError(null);
                }}
                placeholder="https://example.com/posts/distributed-consensus"
                aria-label="Article URL"
                disabled={running}
                style={{
                  flex: "1 1 260px",
                  minWidth: 0,
                  padding: "11px 14px",
                  borderRadius: 10,
                  background: "var(--surface-2)",
                  border: "1px solid var(--border-strong)",
                  color: "var(--text)",
                  fontSize: 14,
                  outline: "none",
                }}
              />
              <button
                type="submit"
                disabled={running}
                style={{
                  padding: "11px 20px",
                  borderRadius: 99,
                  background: "var(--text)",
                  color: "var(--bg)",
                  border: "none",
                  fontSize: 14,
                  fontWeight: 700,
                  cursor: running ? "default" : "pointer",
                  opacity: running ? 0.6 : 1,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  whiteSpace: "nowrap",
                }}
              >
                {running && <Loader2 size={15} className="spin" />}
                {running ? "Processing…" : "Ingest URL"}
              </button>
            </div>
          </form>
        )}

        {/* Active job status */}
        {job && (
          <div
            style={{
              border: "1px solid var(--border)",
              borderRadius: 14,
              padding: "16px 18px",
              background: "var(--surface)",
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              {done ? (
                <CheckCircle2 size={20} color="#5aa87a" />
              ) : failed ? (
                <TriangleAlert size={20} color="#c47080" />
              ) : (
                <Loader2 size={20} color="var(--text-muted)" className="spin" />
              )}
              <div style={{ minWidth: 0 }}>
                <div
                  style={{ fontSize: 14, fontWeight: 700, color: "var(--text)" }}
                >
                  {STEP_LABEL[job.step] ?? job.step}
                </div>
                <div
                  style={{
                    fontSize: 13,
                    color: "var(--text-muted)",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {job.filename}
                  {job.message ? ` · ${job.message}` : ""}
                </div>
              </div>
            </div>

            {done && (
              <div
                style={{
                  display: "flex",
                  gap: 20,
                  alignItems: "center",
                  paddingTop: 4,
                }}
              >
                <span style={{ fontSize: 14, color: "var(--text)" }}>
                  <b>{job.nodes_added}</b> concepts · <b>{job.cards_added}</b>{" "}
                  cards
                </span>
                <Link
                  href="/"
                  style={{
                    marginLeft: "auto",
                    fontSize: 14,
                    fontWeight: 700,
                    color: "var(--bg)",
                    background: "var(--text)",
                    padding: "8px 16px",
                    borderRadius: 99,
                    textDecoration: "none",
                  }}
                >
                  View feed
                </Link>
              </div>
            )}
          </div>
        )}

        {error && (
          <div
            style={{
              padding: "10px 14px",
              borderRadius: 10,
              background: "rgba(196,112,128,0.12)",
              border: "1px solid rgba(196,112,128,0.35)",
              fontSize: 13,
              color: "#e29aa7",
            }}
          >
            {error}
          </div>
        )}

        <p
          style={{
            fontSize: 12,
            color: "var(--text-muted)",
            lineHeight: 1.6,
            margin: 0,
          }}
        >
          Topics are decided by the AI — it reuses an existing topic when a
          concept fits, or creates a new one, so your topic set grows as you
          ingest.
        </p>

        {/* Recent ingest jobs */}
        {recentJobs.length > 0 && (
          <section>
            <h2
              style={{
                margin: "4px 0 10px",
                fontSize: 13,
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: "0.06em",
                color: "var(--text-muted)",
              }}
            >
              Recent Jobs
            </h2>
            <div
              style={{
                border: "1px solid var(--border)",
                borderRadius: 14,
                overflow: "hidden",
                background: "var(--surface)",
              }}
            >
              {recentJobs.map((j, idx) => (
                <div
                  key={j.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 10,
                    padding: "12px 16px",
                    borderTop: idx > 0 ? "1px solid var(--border)" : undefined,
                  }}
                >
                  {j.status === "done" ? (
                    <CheckCircle2
                      size={16}
                      color="#5aa87a"
                      style={{ flexShrink: 0 }}
                    />
                  ) : j.status === "error" ? (
                    <TriangleAlert
                      size={16}
                      color="#c47080"
                      style={{ flexShrink: 0 }}
                    />
                  ) : (
                    <Loader2
                      size={16}
                      color="var(--text-muted)"
                      className="spin"
                      style={{ flexShrink: 0 }}
                    />
                  )}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div
                      style={{
                        fontSize: 13,
                        fontWeight: 600,
                        color: "var(--text)",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                    >
                      {j.filename}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      {STEP_LABEL[j.step] ?? j.step}
                      {j.status === "done"
                        ? ` · ${j.nodes_added} concepts · ${j.cards_added} cards`
                        : j.message
                          ? ` · ${j.message}`
                          : ""}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
