"""
Deterministic evaluation harness for generated cards, judge calibration, and graph health.

Zero-LLM-cost baseline checks against `prompts/generation_rules.md`, judge-vs-human
calibration from `card_feedback`, and knowledge-graph coverage invariants.

Usage:
  uv run eval-cards                     # human-readable report from Postgres
  uv run eval-cards --json              # machine-readable JSON output
  uv run eval-cards --check             # exit non-zero if thresholds/invariants fail
  uv run eval-cards --check --max-violation-rate 0.02
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict

import psycopg

from learngram_shared.config import settings

from .generate import MIN_QUALITY, load_generation_rules

EM_DASH = "\u2014"
EN_DASH = "\u2013"

_MEME_CORRECTION_RE = re.compile(r"the actual answer\s*:\s*(.+)", re.IGNORECASE | re.DOTALL)


def load_banned_phrases(rules_text: str | None = None) -> list[str]:
    """Parse the `## Banned phrases` bullet list from `generation_rules.md`."""
    text = load_generation_rules() if rules_text is None else rules_text
    phrases: list[str] = []
    in_section = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.lower().startswith("## "):
            in_section = line.lower().startswith("## banned phrases")
            continue
        if not in_section or not line.startswith("*"):
            continue
        item = line.lstrip("*").strip()
        item = item.strip('"').strip("'").strip()
        # Strip trailing ellipsis ("It's all about..." -> "It's all about")
        item = re.sub(r"(?:\.\.\.|…)+$", "", item).strip()
        if item:
            phrases.append(item.lower())
    return phrases


def _normalize_for_scan(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u2018", "'").lower()


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(_normalize_for_scan(phrase))
    prefix = r"\b" if phrase and phrase[0].isalnum() else r"(?:^|\W)"
    suffix = r"\b" if phrase and phrase[-1].isalnum() else ""
    return re.compile(f"{prefix}{escaped}{suffix}", re.IGNORECASE)


def check_card_compliance(
    card: dict,
    banned_phrases: list[str] | None = None,
    *,
    max_hook_len: int = 200,
    max_body_len: int = 2500,
) -> list[dict]:
    """Check one card dict against deterministic style and generation_rules.md rules.

    Expected keys: `hook`, `body`, and optional `format`, `post_style`, `id`.
    Returns a list of violation dicts: `{"rule": <name>, "detail": <message>}`.
    """
    phrases = load_banned_phrases() if banned_phrases is None else banned_phrases
    hook = str(card.get("hook") or "")
    body = str(card.get("body") or "")
    card_format = card.get("format")
    post_style = card.get("post_style")
    combined = f"{hook}\n{body}"

    violations: list[dict] = []

    if EM_DASH in combined:
        violations.append({"rule": "em_dash", "detail": "contains forbidden em dash (—)"})

    if EN_DASH in combined:
        violations.append({"rule": "en_dash", "detail": "contains forbidden en dash (–)"})

    scanned = _normalize_for_scan(combined)
    for phrase in phrases:
        if _phrase_pattern(phrase).search(scanned):
            violations.append({"rule": "banned_phrase", "detail": f"matched banned phrase {phrase!r}"})

    # Meme correction invariant: meme posts must never ship uncorrected misinformation.
    if post_style == "meme":
        m = _MEME_CORRECTION_RE.search(body)
        if not m or not m.group(1).strip():
            violations.append({
                "rule": "meme_missing_correction",
                "detail": "meme post is missing a non-empty 'the actual answer:' correction",
            })
    elif card_format == "meme" and post_style is None:
        if not body.strip():
            violations.append({
                "rule": "meme_missing_correction",
                "detail": "meme card has an empty explanation/correction body",
            })

    # Length bounds
    if not hook.strip():
        violations.append({"rule": "hook_empty", "detail": "hook is empty"})
    elif len(hook) > max_hook_len:
        violations.append({
            "rule": "hook_too_long",
            "detail": f"hook length {len(hook)} exceeds max {max_hook_len}",
        })

    if post_style != "oneliner" and not body.strip():
        violations.append({"rule": "body_empty", "detail": "body is empty"})
    elif len(body) > max_body_len:
        violations.append({
            "rule": "body_too_long",
            "detail": f"body length {len(body)} exceeds max {max_body_len}",
        })

    return violations


def evaluate_rule_compliance(
    cards: list[dict],
    banned_phrases: list[str] | None = None,
    *,
    max_hook_len: int = 200,
    max_body_len: int = 2500,
) -> dict:
    """Evaluate deterministic rule compliance across a collection of cards."""
    phrases = load_banned_phrases() if banned_phrases is None else banned_phrases
    counts_by_rule: Counter[str] = Counter()
    card_violations: list[dict] = []

    for idx, card in enumerate(cards):
        vlist = check_card_compliance(
            card,
            banned_phrases=phrases,
            max_hook_len=max_hook_len,
            max_body_len=max_body_len,
        )
        if vlist:
            for v in vlist:
                counts_by_rule[v["rule"]] += 1
            card_violations.append({
                "card_id": str(card.get("id", idx)),
                "rules": sorted({v["rule"] for v in vlist}),
                "details": [v["detail"] for v in vlist],
            })

    total = len(cards)
    violating = len(card_violations)
    return {
        "total_cards": total,
        "compliant_cards": total - violating,
        "violation_cards": violating,
        "violation_rate": round(violating / total, 4) if total else 0.0,
        "counts_by_rule": dict(sorted(counts_by_rule.items())),
        "violations": card_violations,
    }


def _summarize_calibration_bucket(rows: list[dict], threshold: float) -> dict:
    up_scores = [float(r["quality_score"]) for r in rows if r.get("rating") == "up"]
    down_scores = [float(r["quality_score"]) for r in rows if r.get("rating") == "down"]

    mean_up = round(sum(up_scores) / len(up_scores), 4) if up_scores else None
    mean_down = round(sum(down_scores) / len(down_scores), 4) if down_scores else None
    gap = round(mean_up - mean_down, 4) if (mean_up is not None and mean_down is not None) else None

    tp = sum(1 for s in up_scores if s >= threshold)
    fp = sum(1 for s in down_scores if s >= threshold)
    predicted_pass = tp + fp

    precision = round(tp / predicted_pass, 4) if predicted_pass else None
    fpr = round(fp / len(down_scores), 4) if down_scores else None

    return {
        "total": len(up_scores) + len(down_scores),
        "up_count": len(up_scores),
        "down_count": len(down_scores),
        "mean_score_up": mean_up,
        "mean_score_down": mean_down,
        "score_gap": gap,
        "predicted_pass": predicted_pass,
        "true_positives": tp,
        "false_positives": fp,
        "precision_at_threshold": precision,
        "false_positive_rate": fpr,
    }


def evaluate_calibration(
    feedback_rows: list[dict],
    threshold: float = MIN_QUALITY,
) -> dict:
    """Compute judge-vs-human calibration metrics from `(quality_score, rating)` pairs.

    Each row should contain `quality_score` (float or None), `rating` ('up' | 'down'),
    and optionally `persona` (slug or None, grouped under 'classic' when None).
    """
    scored = [
        r for r in feedback_rows
        if r.get("quality_score") is not None and r.get("rating") in ("up", "down")
    ]
    unscored = len(feedback_rows) - len(scored)

    overall = _summarize_calibration_bucket(scored, threshold)

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in scored:
        persona_key = row.get("persona") or "classic"
        grouped[str(persona_key)].append(row)

    by_persona = {
        persona: _summarize_calibration_bucket(bucket, threshold)
        for persona, bucket in sorted(grouped.items())
    }

    return {
        "threshold": threshold,
        "total_feedback": len(feedback_rows),
        "scored_feedback": len(scored),
        "unscored_feedback": unscored,
        **overall,
        "by_persona": by_persona,
    }


def evaluate_graph_health(
    nodes: list[dict],
    edges: list[dict],
    cards: list[dict],
    min_quality: float = MIN_QUALITY,
) -> dict:
    """Evaluate knowledge-graph connectivity, depth balance, and grounding coverage."""
    node_ids = {str(n["id"]) for n in nodes}
    connected: set[str] = set()
    for e in edges:
        connected.add(str(e["from_node_id"]))
        connected.add(str(e["to_node_id"]))

    orphan_ids = sorted(node_ids - connected)

    depth_counts: Counter[int] = Counter()
    for n in nodes:
        depth_counts[int(n["depth_level"])] += 1

    grounded_ids: set[str] = set()
    for c in cards:
        nid = str(c["node_id"])
        score = c.get("quality_score")
        if nid in node_ids and score is not None and float(score) >= min_quality:
            grounded_ids.add(nid)

    total_nodes = len(node_ids)
    grounded_count = len(grounded_ids)
    return {
        "total_nodes": total_nodes,
        "total_edges": len(edges),
        "orphan_count": len(orphan_ids),
        "orphan_rate": round(len(orphan_ids) / total_nodes, 4) if total_nodes else 0.0,
        "orphan_node_ids": orphan_ids,
        "depth_distribution": {str(k): depth_counts[k] for k in sorted(depth_counts)},
        "min_quality": min_quality,
        "grounded_nodes": grounded_count,
        "ungrounded_nodes": total_nodes - grounded_count,
        "grounding_coverage": round(grounded_count / total_nodes, 4) if total_nodes else 0.0,
    }


def check_invariants(
    report: dict,
    *,
    max_violation_rate: float = 0.05,
    min_grounding_coverage: float = 0.0,
) -> list[str]:
    """Return a list of invariant/threshold failures (empty list means pass)."""
    failures: list[str] = []
    rc = report["rule_compliance"]
    gh = report["graph_health"]

    if rc["violation_rate"] > max_violation_rate:
        failures.append(
            f"Rule violation rate {rc['violation_rate']:.1%} exceeds max {max_violation_rate:.1%} "
            f"({rc['violation_cards']}/{rc['total_cards']} cards)."
        )

    meme_missing = rc["counts_by_rule"].get("meme_missing_correction", 0)
    if meme_missing > 0:
        failures.append(
            f"Critical invariant failed: {meme_missing} meme card(s) missing a correction."
        )

    if gh["total_nodes"] > 0 and rc["total_cards"] > 0 and gh["grounded_nodes"] == 0:
        failures.append(
            "Critical invariant failed: 0% grounding coverage across nodes despite cards existing."
        )

    if min_grounding_coverage > 0.0 and gh["total_nodes"] > 0:
        if gh["grounding_coverage"] < min_grounding_coverage:
            failures.append(
                f"Grounding coverage {gh['grounding_coverage']:.1%} is below minimum "
                f"{min_grounding_coverage:.1%}."
            )

    return failures


def run_eval_from_db(conn: psycopg.Connection, threshold: float = MIN_QUALITY) -> dict:
    """Query Postgres and run all three evaluation suites."""
    card_rows = conn.execute(
        """
        SELECT c.id, c.node_id, c.hook, c.body, c.format::text, c.post_style,
               c.quality_score, p.slug
        FROM cards c
        LEFT JOIN personas p ON p.id = c.persona_id
        """
    ).fetchall()
    cards = [
        {
            "id": str(r[0]),
            "node_id": str(r[1]),
            "hook": r[2],
            "body": r[3],
            "format": r[4],
            "post_style": r[5],
            "quality_score": r[6],
            "persona": r[7],
        }
        for r in card_rows
    ]

    fb_rows = conn.execute(
        """
        SELECT c.quality_score, f.rating, p.slug
        FROM card_feedback f
        JOIN cards c ON c.id = f.card_id
        LEFT JOIN personas p ON p.id = c.persona_id
        """
    ).fetchall()
    feedback = [
        {"quality_score": r[0], "rating": r[1], "persona": r[2]}
        for r in fb_rows
    ]

    node_rows = conn.execute("SELECT id, depth_level FROM nodes").fetchall()
    nodes = [{"id": str(r[0]), "depth_level": r[1]} for r in node_rows]

    edge_rows = conn.execute("SELECT from_node_id, to_node_id FROM edges").fetchall()
    edges = [{"from_node_id": str(r[0]), "to_node_id": str(r[1])} for r in edge_rows]

    return {
        "rule_compliance": evaluate_rule_compliance(cards),
        "calibration": evaluate_calibration(feedback, threshold=threshold),
        "graph_health": evaluate_graph_health(nodes, edges, cards, min_quality=threshold),
    }


def format_report(report: dict, check_failures: list[str] | None = None) -> str:
    """Render a concise plain-text summary of an evaluation report."""
    rc = report["rule_compliance"]
    cal = report["calibration"]
    gh = report["graph_health"]

    lines = [
        "=== LearnGram Evaluation Report ===",
        "",
        "1. Style & Rule Compliance (0 LLM calls)",
        f"   Cards checked  : {rc['total_cards']}",
        f"   Compliant      : {rc['compliant_cards']} ({1.0 - rc['violation_rate']:.1%})",
        f"   Violating      : {rc['violation_cards']} ({rc['violation_rate']:.1%})",
    ]
    if rc["counts_by_rule"]:
        breakdown = ", ".join(f"{k}={v}" for k, v in rc["counts_by_rule"].items())
        lines.append(f"   By rule        : {breakdown}")

    prec_str = f"{cal['precision_at_threshold']:.1%}" if cal["precision_at_threshold"] is not None else "n/a"
    fpr_str = f"{cal['false_positive_rate']:.1%}" if cal["false_positive_rate"] is not None else "n/a"
    lines.extend([
        "",
        f"2. Judge-vs-Human Calibration (threshold={cal['threshold']:.2f})",
        f"   Feedback pairs : {cal['scored_feedback']} scored ({cal['up_count']} up, {cal['down_count']} down)",
        f"   Mean score up  : {cal['mean_score_up'] if cal['mean_score_up'] is not None else 'n/a'}",
        f"   Mean score down: {cal['mean_score_down'] if cal['mean_score_down'] is not None else 'n/a'}",
        f"   Precision@{cal['threshold']:.1f}  : {prec_str}",
        f"   False-pos rate : {fpr_str}",
    ])
    if cal["by_persona"]:
        lines.append("   By persona:")
        for persona, stats in cal["by_persona"].items():
            prec = f"{stats['precision_at_threshold']:.1%}" if stats["precision_at_threshold"] is not None else "n/a"
            fpr = f"{stats['false_positive_rate']:.1%}" if stats["false_positive_rate"] is not None else "n/a"
            lines.append(
                f"     - {persona}: n={stats['total']} (up={stats['up_count']}, down={stats['down_count']}), "
                f"prec={prec}, fpr={fpr}"
            )

    lines.extend([
        "",
        "3. Graph & Coverage Health",
        f"   Nodes / Edges  : {gh['total_nodes']} / {gh['total_edges']}",
        f"   Orphan nodes   : {gh['orphan_count']} ({gh['orphan_rate']:.1%})",
        f"   Depth levels   : {gh['depth_distribution']}",
        f"   Grounding cov. : {gh['grounded_nodes']}/{gh['total_nodes']} ({gh['grounding_coverage']:.1%}) "
        f"with quality >= {gh['min_quality']:.2f}",
    ])

    if check_failures is not None:
        lines.append("")
        if check_failures:
            lines.append("CHECK FAILED:")
            for msg in check_failures:
                lines.append(f"  - {msg}")
        else:
            lines.append("CHECK PASSED")

    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run LearnGram card and graph evaluations.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit full JSON report.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if thresholds or invariants fail.")
    parser.add_argument(
        "--max-violation-rate",
        type=float,
        default=0.05,
        help="Maximum allowed card rule violation rate for --check (default: 0.05).",
    )
    parser.add_argument(
        "--min-grounding-coverage",
        type=float,
        default=0.0,
        help="Minimum required node grounding coverage for --check (default: 0.0).",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=MIN_QUALITY,
        help=f"Quality score threshold for calibration and grounding (default: {MIN_QUALITY}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    with psycopg.connect(settings.database_url) as conn:
        report = run_eval_from_db(conn, threshold=args.threshold)

    failures: list[str] | None = None
    if args.check:
        failures = check_invariants(
            report,
            max_violation_rate=args.max_violation_rate,
            min_grounding_coverage=args.min_grounding_coverage,
        )
        report["check"] = {"passed": len(failures) == 0, "failures": failures}

    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report, check_failures=failures))

    if failures:
        sys.exit(1)
