"""Upload a file or URL and turn it into feed cards via the auto pipeline.

POST /ingest        multipart file → creates a job, processes in the background
POST /ingest/url    { url } → fetches HTML, extracts text, runs pipeline in background
GET  /ingest        list recent ingest jobs
GET  /ingest/{id}   poll job status/progress

The pipeline makes many local-LLM calls (can take minutes), so it runs as a
FastAPI background task (a sync function → threadpool, off the event loop) while
the frontend polls the job row for progress.
"""
import html as html_lib
import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlparse
from uuid import UUID

import httpx
import psycopg
from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from learngram_shared.config import settings
from learngram_shared.db.pool import get_pool
from learngram_ingestion.ingest_file import ingest_bytes
from learngram_ingestion.pipeline import run_pipeline
from learngram_ingestion.text_utils import detect_topics

from ..models import IngestJob, IngestUrlRequest, IngestUrlResponse

router = APIRouter()

_JOB_COLS = ("status", "step", "message", "nodes_added", "cards_added")
ALLOWED_EXTENSIONS = {".md", ".markdown", ".txt", ".pdf", ".docx", ".pptx", ".html", ".htm"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
_READ_CHUNK_BYTES = 1024 * 1024  # 1 MB
MAX_URL_FETCH_BYTES = 5 * 1024 * 1024  # 5 MB of HTML is plenty for one article
MAX_URL_REDIRECTS = 5

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_TITLE_RE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def _validate_ingest_url(raw_url: str) -> tuple[str, str]:
    """Validate URL scheme and guard against SSRF to localhost/loopback/private IPs."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(
            status_code=400,
            detail="URL must use http or https scheme",
        )
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL must include a valid host")

    host = parsed.hostname.lower().rstrip(".")
    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
    ):
        raise HTTPException(
            status_code=400,
            detail="local and internal hostnames are not allowed",
        )

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None and not _is_public_ip(ip):
        raise HTTPException(
            status_code=400,
            detail="private, loopback, and reserved IP addresses are not allowed",
        )

    path = parsed.path.rstrip("/")
    label = f"{host}{path}" if path else host
    return url, label[:120]


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True only for globally routable unicast addresses (also unwraps ::ffff:a.b.c.d)."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _resolve_public_host(host: str, port: int) -> None:
    """Resolve host and refuse if ANY address it maps to is non-public.

    Blocks DNS names that point at internal targets (e.g. 127.0.0.1.nip.io or a
    record aimed at 169.254.169.254), which a hostname-string check can't see.
    """
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise ValueError(f"could not resolve host {host!r}") from e
    for info in infos:
        addr = info[4][0].split("%", 1)[0]  # drop IPv6 zone id
        if not _is_public_ip(ipaddress.ip_address(addr)):
            raise ValueError(f"host {host!r} resolves to a non-public address")


def _fetch_public_url(url: str) -> httpx.Response:
    """GET url, validating every redirect hop and capping the body size.

    Redirects are followed by hand so each target is checked *before* we
    connect to it; the body is streamed so a huge page can't exhaust memory.
    """
    with httpx.Client(timeout=20, follow_redirects=False, headers={"User-Agent": "learngram-bot/0.1"}) as client:
        for _ in range(MAX_URL_REDIRECTS + 1):
            _validate_ingest_url(url)
            parsed = urlparse(url)
            _resolve_public_host(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
            with client.stream("GET", url) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers["location"])
                    continue
                resp.raise_for_status()
                declared = resp.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > MAX_URL_FETCH_BYTES:
                    raise ValueError("page too large to ingest")
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_URL_FETCH_BYTES:
                        raise ValueError("page too large to ingest")
                return httpx.Response(resp.status_code, headers=resp.headers, content=bytes(body), request=resp.request)
    raise ValueError(f"too many redirects (max {MAX_URL_REDIRECTS})")


def _extract_text_from_html(html_text: str, fallback_title: str) -> tuple[str, str]:
    """Extract (title, clean_text) using trafilatura if installed, else basic tag strip."""
    title_match = _TITLE_RE.search(html_text)
    if title_match:
        title = _WS_RE.sub(" ", html_lib.unescape(title_match.group(1))).strip() or fallback_title
    else:
        title = fallback_title

    cleaned: str | None = None
    try:
        import trafilatura  # type: ignore[import-not-found]

        cleaned = trafilatura.extract(
            html_text, include_comments=False, include_tables=True
        )
    except ImportError:
        cleaned = None
    except Exception:  # noqa: BLE001 — fall back to basic HTML strip
        cleaned = None

    if not cleaned or not cleaned.strip():
        stripped = _SCRIPT_STYLE_RE.sub(" ", html_text)
        stripped = _TAG_RE.sub("\n", stripped)
        stripped = html_lib.unescape(stripped)
        lines = [_WS_RE.sub(" ", line).strip() for line in stripped.splitlines()]
        cleaned = _BLANK_LINES_RE.sub("\n\n", "\n".join(line for line in lines if line)).strip()

    return title[:250], cleaned.strip()


def _run_url_job(job_id: str, url: str, label: str) -> None:
    """Background worker for URL ingestion: fetch → extract text → land doc → pipeline."""
    status_conn = psycopg.connect(settings.database_url, autocommit=True)

    def set_status(**fields) -> None:
        sets = [f"{k} = %s" for k in _JOB_COLS if fields.get(k) is not None]
        vals = [fields[k] for k in _JOB_COLS if fields.get(k) is not None]
        if fields.get("status") in ("done", "error"):
            sets.append("finished_at = NOW()")
        if not sets:
            return
        vals.append(job_id)
        status_conn.execute(f"UPDATE ingest_jobs SET {', '.join(sets)} WHERE id = %s", vals)

    try:
        set_status(status="running", step="fetch", message=f"fetching {label}")
        resp = _fetch_public_url(url)

        set_status(step="extract_text", message="extracting article text")
        title, cleaned_text = _extract_text_from_html(resp.text, label)
        if not cleaned_text:
            set_status(
                status="error",
                step="error",
                message="No readable text extracted from URL.",
            )
            return

        with psycopg.connect(settings.database_url) as conn:
            if conn.execute(
                "SELECT 1 FROM documents WHERE source_url = %s", (url,)
            ).fetchone():
                set_status(
                    status="done",
                    step="done",
                    message="No new content found (already ingested?).",
                )
                return

            topics = detect_topics(f"{title} {cleaned_text}")
            row = conn.execute(
                """
                INSERT INTO documents (source_url, source_type, title, raw_text, cleaned_text, topic_tags)
                VALUES (%s, 'blog', %s, %s, %s, %s)
                RETURNING id
                """,
                (url, title, resp.text, cleaned_text, topics),
            ).fetchone()
            conn.commit()
            doc_id = row[0]

            summary = run_pipeline(
                conn,
                [doc_id],
                progress=lambda step, msg: set_status(step=step, message=msg),
            )
        set_status(
            status="done",
            step="done",
            message=f"+{summary['nodes_added']} concepts, +{summary['cards_added']} cards",
            nodes_added=summary["nodes_added"],
            cards_added=summary["cards_added"],
        )
    except Exception as e:  # noqa: BLE001 — surface any failure to the job row
        set_status(status="error", step="error", message=str(e)[:500])
    finally:
        status_conn.close()


def _run_job(job_id: str, filename: str, data: bytes) -> None:
    """Background worker: convert → extract → approve → embed → generate."""
    status_conn = psycopg.connect(settings.database_url, autocommit=True)

    def set_status(**fields) -> None:
        sets = [f"{k} = %s" for k in _JOB_COLS if fields.get(k) is not None]
        vals = [fields[k] for k in _JOB_COLS if fields.get(k) is not None]
        if fields.get("status") in ("done", "error"):
            sets.append("finished_at = NOW()")
        if not sets:
            return
        vals.append(job_id)
        status_conn.execute(f"UPDATE ingest_jobs SET {', '.join(sets)} WHERE id = %s", vals)

    try:
        set_status(status="running", step="convert", message="converting file")
        with psycopg.connect(settings.database_url) as conn:
            doc_ids = ingest_bytes(conn, filename, data)
            if not doc_ids:
                set_status(status="done", step="done",
                           message="No new content found (already ingested?).")
                return
            summary = run_pipeline(
                conn, doc_ids,
                progress=lambda step, msg: set_status(step=step, message=msg),
            )
        set_status(
            status="done", step="done",
            message=f"+{summary['nodes_added']} concepts, +{summary['cards_added']} cards",
            nodes_added=summary["nodes_added"], cards_added=summary["cards_added"],
        )
    except Exception as e:  # noqa: BLE001 — surface any failure to the job row
        set_status(status="error", step="error", message=str(e)[:500])
    finally:
        status_conn.close()


def _create_job_row(filename: str) -> str:
    pool = get_pool()
    with pool.connection() as conn:
        row = conn.execute(
            "INSERT INTO ingest_jobs (filename) VALUES (%s) RETURNING id", (filename,)
        ).fetchone()
    return str(row[0])


@router.post("/ingest")
async def create_ingest(background: BackgroundTasks, file: UploadFile = File(...)) -> dict:
    filename = Path(file.filename or "upload.bin").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed_str = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"unsupported file type '{ext or '(none)'}'; allowed: {allowed_str}",
        )

    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"file too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)",
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="empty file")

    job_id = await run_in_threadpool(_create_job_row, filename)

    background.add_task(_run_job, job_id, filename, data)
    return {"job_id": job_id, "filename": filename}


@router.post("/ingest/url", response_model=IngestUrlResponse)
async def create_url_ingest(
    req: IngestUrlRequest,
    background: BackgroundTasks,
) -> IngestUrlResponse:
    url, label = _validate_ingest_url(req.url)
    job_id = await run_in_threadpool(_create_job_row, label)
    background.add_task(_run_url_job, job_id, url, label)
    return IngestUrlResponse(
        id=job_id,
        job_id=job_id,
        filename=label,
        status="pending",
        step="queued",
        message="",
        nodes_added=0,
        cards_added=0,
    )


@router.get("/ingest", response_model=list[IngestJob])
def list_ingests() -> list[IngestJob]:
    pool = get_pool()
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id, filename, status, step, message, nodes_added, cards_added "
            "FROM ingest_jobs ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
    return [
        IngestJob(
            id=str(r[0]), filename=r[1], status=r[2], step=r[3],
            message=r[4], nodes_added=r[5], cards_added=r[6],
        )
        for r in rows
    ]


@router.get("/ingest/{job_id}", response_model=IngestJob)
def get_ingest(job_id: UUID) -> IngestJob:
    pool = get_pool()
    with pool.connection() as conn:
        r = conn.execute(
            "SELECT id, filename, status, step, message, nodes_added, cards_added "
            "FROM ingest_jobs WHERE id = %s",
            (str(job_id),),
        ).fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="job not found")
    return IngestJob(
        id=str(r[0]), filename=r[1], status=r[2], step=r[3],
        message=r[4], nodes_added=r[5], cards_added=r[6],
    )
