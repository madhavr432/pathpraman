"""Local grounded officer chatbot across Home Standards KB and Review workspaces (Phase 2).

Never calculates BOQ totals in LLM, never invents finding IDs or source citations,
and never replaces NHAI engineering approval. Falls back cleanly to deterministic
retrieval summaries when Ollama is unavailable or busy running MasterPipeline.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from app_v2.cad_vlm_extractor import LocalOllamaVLMClient
from app_v2.db import DPRDatabase
from app_v2.semantic import SemanticDisabledError, SemanticService
from dpr_database_v2.backend.app.db.standards_kb import search_standards_kb

_FINDING_ID_RE = re.compile(r"\bFIND-[a-f0-9]{8,64}\b", re.IGNORECASE)

_DOMAIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cost", ("cost", "boq", "recap", "crore", "cr", "inr", "rate", "gst", "utility", "centages", "estimate", "excel", "formula")),
    ("structures", ("structure", "bridge", "culvert", "vup", "lvup", "pup", "flyover", "rob", "rub", "underpass")),
    ("pavement", ("pavement", "cbr", "msa", "iitpave", "crust", "bc", "dbm", "wmm", "gsb", "pqc", "dlc", "axle")),
    ("geometry", ("geometry", "length", "chainage", "kmz", "alignment", "curve", "hcr", "vcr", "radius", "gradient", "appendix a-iv")),
    ("completeness", ("complete", "completeness", "missing", "blank", "appendix", "annexure", "manifest")),
    ("hygiene", ("leak", "stale", "template", "hygiene", "metadata", "pipli", "old project")),
    ("standards", ("irc", "clause", "rule", "standard", "morth", "specification", "paved shoulder", "carriageway")),
    ("drawing_visual", ("drawing", "tcs", "vlm", "crop", "visual", "ocr", "raster", "cad", "pdf page")),
)

_SEVERITY_WORDS = ("critical", "major", "minor", "advisory")


def _detect_body_filter(query: str) -> str | None:
    low = query.casefold()
    has_irc = bool(re.search(r"\birc\b", low))
    has_morth = "morth" in low
    has_nhai = "nhai" in low or bool(re.search(r"\bschedule\s+[a-d]\b", low))
    hits = [b for b, flag in (("IRC", has_irc), ("MoRTH", has_morth), ("NHAI", has_nhai)) if flag]
    return hits[0] if len(hits) == 1 else None


def _detect_domains(query: str) -> list[str]:
    low = query.casefold()
    found: list[str] = []
    for domain, kws in _DOMAIN_KEYWORDS:
        matched = False
        for kw in kws:
            if len(kw) <= 3 and " " not in kw:
                if re.search(rf"\b{re.escape(kw)}\b", low):
                    matched = True
                    break
            elif kw in low:
                matched = True
                break
        if matched:
            found.append(domain)
    return found


def _detect_severity(query: str) -> str | None:
    # Avoid mistaking highway bridge classes ("minor bridge", "major bridge") for finding severity.
    cleaned = re.sub(r"\b(?:minor|major)\s+bridges?\b", " ", query.casefold())
    for sev in _SEVERITY_WORDS:
        if re.search(rf"\b{sev}\b", cleaned):
            return sev
    return None


def _format_source_short(src: dict[str, Any] | None) -> str:
    if not src:
        return "-"
    bits: list[str] = []
    if src.get("file"):
        fname = str(src["file"]).rsplit("/", 1)[-1]
        fname = re.sub(r"^[0-9a-f]{16}_", "", fname)
        bits.append(fname)
    if src.get("page") is not None:
        bits.append(f"p.{src['page']}")
    elif src.get("sheet"):
        cell = f"!{src['cell']}" if src.get("cell") else ""
        bits.append(f"{src['sheet']}{cell}")
    elif src.get("slide") is not None:
        bits.append(f"slide {src['slide']}")
    elif src.get("ref"):
        bits.append(str(src["ref"]))
    return " ".join(bits) if bits else "-"


class DPRChatbotService:
    """Grounded local officer Q&A orchestrator across Home KB and Review runs."""

    def __init__(
        self,
        db: DPRDatabase,
        semantic: SemanticService | None = None,
        *,
        llm_client: Any | None = None,
        pipeline: Any | None = None,
    ) -> None:
        self._db = db
        self._semantic = semantic
        self._llm = llm_client or LocalOllamaVLMClient(timeout=180.0)
        self._pipeline = pipeline

    def _is_pipeline_llm_busy(self) -> bool:
        return bool(self._pipeline is not None and getattr(self._pipeline, "_active", None) is not None)

    def _db_lock_busy(self) -> bool:
        lock = getattr(self._db, "lock", None)
        if lock is None:
            return False
        acquired = lock.acquire(blocking=False)
        if acquired:
            lock.release()
            return False
        return True

    def _open_readonly_sqlite(self) -> sqlite3.Connection | None:
        root = getattr(self._db, "root", None)
        if not root:
            return None
        db_file = Path(root) / "app.sqlite"
        if not db_file.is_file():
            return None
        conn = sqlite3.connect(f"file:{db_file.as_posix()}?mode=ro", uri=True, timeout=1.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        return conn

    def _wants_runs_overview(self, query: str) -> bool:
        low = query.casefold()
        return any(
            k in low
            for k in (
                "run",
                "runs",
                "review",
                "reviews",
                "project",
                "projects",
                "older",
                "previous",
                "recent",
                "history",
                "latest",
                "summary",
                "nh-753b",
                "nh753b",
            )
        )

    def _gather_home_runs_overview(self, query: str) -> dict[str, Any]:
        if not self._wants_runs_overview(query):
            return {"runs": []}

        runs = self._db.list_runs()[:5]
        summaries: list[dict[str, Any]] = []
        for r in runs:
            try:
                summ = self._db.get_run_summary(r["run_id"])
                summaries.append(
                    {
                        "run_id": r["run_id"],
                        "project_name": r["project_name"],
                        "package_mode": r["package_mode"],
                        "revision_label": r.get("revision_label", "R1"),
                        "status": r["status"],
                        "file_count": summ["file_count"],
                        "missing_blank_count": summ["missing_blank_count"],
                        "findings_by_severity": summ["findings_by_severity"],
                    }
                )
            except Exception:
                continue
        return {"runs": summaries}

    def _gather_home_runs_readonly(self, conn: sqlite3.Connection, query: str) -> dict[str, Any]:
        if not self._wants_runs_overview(query):
            return {"runs": []}
        rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC, run_id LIMIT 5").fetchall()
        summaries: list[dict[str, Any]] = []
        for row in rows:
            r = dict(row)
            rid = r["run_id"]
            file_count = conn.execute("SELECT COUNT(*) FROM files WHERE run_id=?", (rid,)).fetchone()[0]
            missing_blank = conn.execute(
                "SELECT COUNT(*) FROM completeness_items WHERE run_id=? AND status IN ('missing','blank','uncertain')",
                (rid,),
            ).fetchone()[0]
            sev_rows = conn.execute(
                "SELECT severity, COUNT(*) AS n FROM findings WHERE run_id=? GROUP BY severity",
                (rid,),
            ).fetchall()
            sevs = {sr["severity"]: sr["n"] for sr in sev_rows}
            summaries.append(
                {
                    "run_id": rid,
                    "project_name": r["project_name"],
                    "package_mode": r["package_mode"],
                    "revision_label": r.get("revision_label", "R1"),
                    "status": r["status"],
                    "file_count": file_count,
                    "missing_blank_count": missing_blank,
                    "findings_by_severity": sevs,
                }
            )
        return {"runs": summaries}

    def _assemble_review_context(
        self,
        *,
        run_row: dict[str, Any],
        files: list[dict[str, Any]],
        completeness: list[dict[str, Any]],
        judgement: list[dict[str, Any]],
        all_findings: list[dict[str, Any]],
        findings_by_severity: dict[str, int],
        missing_blank_count: int,
        analytical_summary: dict[str, Any],
        dpr_passages: list[dict[str, Any]],
        query: str,
    ) -> dict[str, Any]:
        missing_or_blank = [
            {
                "item_id": c["item_id"],
                "category": c["category"],
                "required_document": c["required_document"],
                "status": c.get("effective_status") or c["status"],
                "source_locator": c.get("source_locator"),
            }
            for c in completeness
            if (c.get("effective_status") or c["status"]) in ("missing", "blank", "uncertain")
        ]

        # Targeted findings selection (keep domain diversity; boost severity instead of dropping other domains)
        explicit_ids = {m.group(0).upper() for m in _FINDING_ID_RE.finditer(query)}
        req_sev = _detect_severity(query)
        req_domains = _detect_domains(query)

        strict_sev = req_sev if (req_sev and not req_domains and not explicit_ids) else None
        candidate_findings = (
            [f for f in all_findings if f.get("severity") == strict_sev] if strict_sev else all_findings
        )
        matched_findings: list[dict[str, Any]] = []
        if explicit_ids:
            matched_findings.extend(f for f in candidate_findings if f["finding_id"].upper() in explicit_ids)

        raw_tokens = re.findall(r"[a-z0-9\.\-_]+", query.casefold())
        q_tokens = [t for t in raw_tokens if len(t) >= 3 or t in {"bc", "re"}]
        scored: list[tuple[float, dict[str, Any]]] = []
        seen_ids = {f["finding_id"] for f in matched_findings}
        for f in candidate_findings:
            if f["finding_id"] in seen_ids:
                continue
            sc = 0.0
            if req_domains and f["domain"] in req_domains:
                sc += 6.0
            if req_sev and f["severity"] == req_sev:
                sc += 4.0
            elif f["severity"] == "critical":
                sc += 3.0
            elif f["severity"] == "major":
                sc += 2.0
            elif f["severity"] == "minor":
                sc += 1.0
            title_low = str(f["title"] or "").lower()
            blob = f"{f['domain']} {title_low} {f.get('description', '')} {f.get('code_clause_ref') or ''}".lower()
            for tok in q_tokens:
                if len(tok) == 2:
                    if re.search(rf"\b{re.escape(tok)}(?:[_\s]|$)", title_low):
                        sc += 4.5
                    elif re.search(rf"\b{re.escape(tok)}\b", blob):
                        sc += 2.5
                elif tok in title_low:
                    sc += 2.5
                elif tok in blob:
                    sc += 1.5
            if not req_domains or f["domain"] in req_domains or sc >= 4.0:
                scored.append((sc, f))

        scored.sort(key=lambda pair: (-pair[0], pair[1]["finding_id"]))
        # Guarantee balanced coverage across all requested domains (keeping critical items intact).
        target_cap = 8
        if req_domains:
            per_domain_cap = max(2, target_cap // len(req_domains))
            for dom in req_domains:
                dom_cap = (
                    3
                    if (
                        dom == "completeness"
                        and (
                            req_sev == "critical"
                            or "appendix" in query.casefold()
                            or "appendices" in query.casefold()
                            or "annexure" in query.casefold()
                        )
                    )
                    else per_domain_cap
                )
                dom_added = 0
                seen_titles: set[str] = set()
                for _, f in scored:
                    if f["finding_id"] in seen_ids or f["domain"] != dom:
                        continue
                    title_key = f["title"].strip().lower()
                    if title_key in seen_titles and dom_added >= 1:
                        continue
                    matched_findings.append(f)
                    seen_ids.add(f["finding_id"])
                    seen_titles.add(title_key)
                    dom_added += 1
                    if dom_added >= dom_cap or len(matched_findings) >= target_cap:
                        break
        for _, f in scored:
            if len(matched_findings) >= target_cap:
                break
            if f["finding_id"] in seen_ids:
                continue
            matched_findings.append(f)
            seen_ids.add(f["finding_id"])

        sev_display = {"critical": 0, "major": 1, "minor": 2, "advisory": 3}
        ordered_findings = [
            f
            for _, f in sorted(
                enumerate(matched_findings[:target_cap]),
                key=lambda pair: (sev_display.get(str(pair[1].get("severity") or "").lower(), 9), pair[0]),
            )
        ]
        compact_findings = [
            {
                "finding_id": f["finding_id"],
                "severity": f["severity"],
                "tier": f["tier"],
                "domain": f["domain"],
                "status": f["status"],
                "review_status": f["review_status"],
                "title": f["title"],
                "value_a": f.get("value_a"),
                "value_b": f.get("value_b"),
                "source_a": _format_source_short(f.get("source_a")),
                "source_b": _format_source_short(f.get("source_b")),
                "code_clause_ref": f.get("code_clause_ref"),
            }
            for f in ordered_findings
        ]

        pending_judgement = [
            {
                "item_id": j["item_id"],
                "category": j.get("category"),
                "title": j["title"],
                "status": (j.get("officer_decision") or {}).get("decision") or "pending",
            }
            for j in judgement
        ]
        files_info = [
            {
                "name": f["original_name"],
                "ext": f.get("extension"),
                "size_mb": round((f.get("size_bytes") or 0) / (1024 * 1024), 2),
                "status": f.get("ingestion_status") or "queued",
                "pages": f.get("page_count"),
                "sheets": f.get("sheet_count"),
                "slides": f.get("slide_count"),
            }
            for f in files[:30]
        ]

        return {
            "run": run_row,
            "file_count": len(files),
            "file_names": [f["original_name"] for f in files[:30]],
            "files_info": files_info,
            "missing_blank_count": missing_blank_count,
            "missing_or_blank_items": missing_or_blank[:10],
            "findings_by_severity": findings_by_severity,
            "domain_counts": dict(Counter(f["domain"] for f in all_findings)),
            "top_findings": compact_findings,
            "judgement_checklist": pending_judgement[:8],
            "analytical": analytical_summary,
            "dpr_passages": dpr_passages,
        }

    def _gather_review_context(self, run_id: str, query: str) -> dict[str, Any]:
        summary = self._db.get_run_summary(run_id)
        files = self._db.list_files(run_id)
        completeness = self._db.list_completeness(run_id)
        judgement = self._db.list_judgement(run_id)
        all_findings = self._db.list_findings(run_id)

        analytical_summary: dict[str, Any] = {}
        try:
            curves = self._db.analytical.list_rows(run_id, "curve_rows")
            if curves:
                radii = [float(r["radius_m"]) for r in curves if r.get("radius_m") is not None]
                analytical_summary["curve_rows"] = {
                    "count": len(curves),
                    "min_radius_m": min(radii) if radii else None,
                    "max_radius_m": max(radii) if radii else None,
                    "bases": dict(Counter(str(r.get("chainage_basis") or "Unknown") for r in curves)),
                }
            kmz = self._db.analytical.list_rows(run_id, "kmz_features")
            if kmz:
                lengths = [float(r["length_m"]) for r in kmz if r.get("length_m") is not None]
                analytical_summary["kmz_features"] = {
                    "count": len(kmz),
                    "total_length_km": round(sum(lengths) / 1000.0, 4) if lengths else None,
                }
            tcs = self._db.analytical.list_rows(run_id, "tcs_rows")
            if tcs:
                analytical_summary["tcs_rows_count"] = len(tcs)
            sched = self._db.analytical.list_rows(run_id, "schedule_rows")
            if sched:
                analytical_summary["schedule_rows_count"] = len(sched)
        except Exception:
            pass

        dpr_passages: list[dict[str, Any]] = []
        if self._semantic is not None and self._semantic.is_enabled:
            try:
                hits = self._semantic.search(run_id, query, top_k=4, mode="hybrid")
                for h in hits:
                    dpr_passages.append(
                        {
                            "file": str(h.get("source_path") or "").rsplit("/", 1)[-1],
                            "page": h.get("page"),
                            "locator": h.get("locator"),
                            "section": h.get("section"),
                            "excerpt": " ".join(str(h.get("text") or "").split())[:350],
                        }
                    )
            except (SemanticDisabledError, ValueError, Exception):
                pass

        return self._assemble_review_context(
            run_row=summary["run"],
            files=files,
            completeness=completeness,
            judgement=judgement,
            all_findings=all_findings,
            findings_by_severity=summary["findings_by_severity"],
            missing_blank_count=summary["missing_blank_count"],
            analytical_summary=analytical_summary,
            dpr_passages=dpr_passages,
            query=query,
        )

    def _gather_review_context_readonly(self, conn: sqlite3.Connection, run_id: str, query: str) -> dict[str, Any]:
        run_r = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if run_r is None:
            raise ValueError("record not found in requested run")
        run_row = dict(run_r)
        files = [
            dict(r)
            for r in conn.execute("SELECT * FROM files WHERE run_id=? ORDER BY relative_path", (run_id,)).fetchall()
        ]
        completeness = [
            dict(r)
            for r in conn.execute("SELECT * FROM completeness_items WHERE run_id=?", (run_id,)).fetchall()
        ]
        judgement = [
            dict(r)
            for r in conn.execute("SELECT * FROM judgement_items WHERE run_id=?", (run_id,)).fetchall()
        ]
        all_findings = [
            dict(r)
            for r in conn.execute("SELECT * FROM findings WHERE run_id=? ORDER BY finding_id", (run_id,)).fetchall()
        ]
        src_rows = conn.execute(
            """
            SELECT fs.*, f.relative_path
            FROM finding_sources fs
            JOIN findings fn ON fn.finding_id = fs.finding_id
            LEFT JOIN files f ON f.file_id = fs.file_id
            WHERE fn.run_id=?
            """,
            (run_id,),
        ).fetchall()
        sources_by_fid: dict[str, dict[str, Any]] = {}
        for sr in src_rows:
            s = dict(sr)
            fid = s["finding_id"]
            slot = sources_by_fid.setdefault(fid, {})
            label = s.get("source_label")
            if label in ("source_a", "source_b") and label not in slot:
                slot[label] = {
                    "file": s.get("relative_path"),
                    "page": s.get("page_number"),
                    "sheet": s.get("sheet_name"),
                    "cell": s.get("cell_ref"),
                    "slide": s.get("slide_number"),
                    "ref": s.get("source_locator"),
                }
        for f in all_findings:
            pair = sources_by_fid.get(f["finding_id"], {})
            f.setdefault("source_a", pair.get("source_a"))
            f.setdefault("source_b", pair.get("source_b"))

        sev_counts = dict(Counter(f["severity"] for f in all_findings))
        missing_blank_count = sum(1 for c in completeness if c["status"] in ("missing", "blank", "uncertain"))
        return self._assemble_review_context(
            run_row=run_row,
            files=files,
            completeness=completeness,
            judgement=judgement,
            all_findings=all_findings,
            findings_by_severity=sev_counts,
            missing_blank_count=missing_blank_count,
            analytical_summary={},
            dpr_passages=[],
            query=query,
        )

    def _gather_standards_context(self, query: str, *, ro_conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        body_filter = _detect_body_filter(query)
        kb_hits = search_standards_kb(query, body=body_filter, top_k=4)
        if not kb_hits:
            kb_hits = search_standards_kb("irc sp 84 morth schedule nhai tier workflow", top_k=4)

        pdf_hits: list[dict[str, Any]] = []
        try:
            if ro_conn is not None:
                tokens = re.findall(r"[A-Za-z0-9]{2,}", query)
                if tokens:
                    fts_q = " OR ".join(f'"{t}"' for t in tokens[:8])
                    sql = (
                        "SELECT d.doc_id, d.standard_title, d.edition, d.body, c.page_number, c.locator, c.chunk_text "
                        "FROM standard_doc_chunks_fts fts "
                        "JOIN standard_doc_chunks c ON c.rowid = fts.rowid "
                        "JOIN standard_documents d ON d.doc_id = c.doc_id "
                        "WHERE standard_doc_chunks_fts MATCH ?"
                    )
                    args: list[Any] = [fts_q]
                    if body_filter:
                        sql += " AND d.body=?"
                        args.append(body_filter)
                    sql += " ORDER BY bm25(standard_doc_chunks_fts) LIMIT 3"
                    pdf_hits = [
                        {
                            "doc_id": r["doc_id"],
                            "standard_title": r["standard_title"],
                            "edition": r["edition"],
                            "page_number": r["page_number"],
                            "locator": r["locator"],
                            "text": r["chunk_text"],
                        }
                        for r in ro_conn.execute(sql, tuple(args)).fetchall()
                    ]
            else:
                pdf_hits = self._db.search_standard_documents(query, body=body_filter, top_k=3)
        except Exception:
            pdf_hits = []

        return {"kb_hits": kb_hits, "standard_pdf_hits": pdf_hits}

    def _build_citations(
        self,
        std_ctx: dict[str, Any],
        review_ctx: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        citations: list[dict[str, Any]] = []
        for kb in std_ctx["kb_hits"]:
            citations.append(
                {
                    "source_type": "curated_standard",
                    "id": kb["entry_id"],
                    "title": kb["standard_title"],
                    "clause_ref": kb["clause_ref"],
                    "mvp_check_status": kb["mvp_check_status"],
                }
            )
        for doc in std_ctx["standard_pdf_hits"]:
            citations.append(
                {
                    "source_type": "uploaded_standard_pdf",
                    "id": doc["doc_id"],
                    "title": f"{doc['standard_title']} ({doc['edition']})",
                    "page": doc.get("page_number"),
                    "locator": doc.get("locator"),
                }
            )
        if review_ctx is not None:
            for f in review_ctx["top_findings"]:
                citations.append(
                    {
                        "source_type": "finding",
                        "finding_id": f["finding_id"],
                        "severity": f["severity"],
                        "domain": f["domain"],
                        "title": f["title"],
                        "source_a": f["source_a"],
                        "source_b": f["source_b"],
                        "clause_ref": f["code_clause_ref"],
                    }
                )
            for p in review_ctx["dpr_passages"]:
                citations.append(
                    {
                        "source_type": "dpr_document",
                        "file": p["file"],
                        "page": p["page"],
                        "locator": p["locator"],
                    }
                )
        return citations

    def _build_prompt(
        self,
        *,
        query: str,
        language: str,
        history: list[dict[str, Any]],
        std_ctx: dict[str, Any],
        home_runs: dict[str, Any] | None,
        review_ctx: dict[str, Any] | None,
    ) -> str:
        lang_instruction = (
            "Respond clearly in Hindi (Devanagari) keeping technical code IDs (e.g. IRC:SP:84-2019, FIND-...) in English."
            if language == "hi"
            else "Respond clearly and concisely in English for an NHAI reviewing officer."
        )
        blocks: list[str] = [
            "You are the PathPraman NHAI DPR Review Assistant (fully local, evidence-grounded).",
            lang_instruction,
            "STRICT RULES:",
            "1. Copy exact values, filenames, page numbers, and [FIND-...] IDs verbatim from the context below. NEVER alter numbers, rename filenames (keep TCS separate from Traffic Survey Report), or invent figures from memory.",
            "2. NEVER invent [FIND-...] IDs, clause numbers, or code thresholds not written below, and NEVER auto-approve a DPR.",
            "3. Cite exact tags inline on every point: [FIND-...], [IRC:SP:84-2019 Cl. 2.9.2], or [file p.X].",
            "4. If a specific clause or figure is missing from the local context below, explicitly say it is not verified in the local corpus.",
        ]

        if review_ctx is not None:
            r = review_ctx["run"]
            q_low = query.casefold()
            has_findings = bool(review_ctx["top_findings"])
            kb_limit = 1 if has_findings else 2
            kb_lines = ["\n--- LOCAL IRC / MoRTH / NHAI KNOWLEDGE BASE ---"]
            for k in std_ctx["kb_hits"][:kb_limit]:
                summary = k["summary_hi"] if language == "hi" else k["summary_en"]
                kb_lines.append(f"- [{k['clause_ref']}] {k['standard_title']}: {summary[:160]}")
            blocks.append("\n".join(kb_lines))

            if std_ctx["standard_pdf_hits"]:
                pdf_compact = [
                    {"locator": d["locator"], "excerpt": d["text"][:220]}
                    for d in std_ctx["standard_pdf_hits"][:2]
                ]
                blocks.append("\n--- INDEXED OFFICIAL STANDARD PDF EXCERPTS ---\n" + json.dumps(pdf_compact, ensure_ascii=False)[:800])

            rev_lines = [
                "\n--- ACTIVE DPR REVIEW CONTEXT ---",
                (
                    f"Project: {r['project_name']} | run_id={r['run_id']} | mode={r['package_mode']} "
                    f"| status={r['status']} | files={review_ctx['file_count']} "
                    f"| missing_blank={review_ctx['missing_blank_count']}"
                ),
                f"Severities: {json.dumps(review_ctx['findings_by_severity'])}",
            ]
            wants_files = (not has_findings) or any(
                w in q_low
                for w in (
                    "file",
                    "files",
                    "upload",
                    "uploaded",
                    "document",
                    "documents",
                    "package",
                    "manifest",
                    "list",
                    "pdf",
                    "xlsx",
                    "pptx",
                    "kmz",
                )
            )
            if review_ctx.get("files_info") and wants_files:
                file_items = [
                    f"{fi['name']} ({str(fi.get('ext') or '').upper()}, {fi['size_mb']} MB, {fi['status']})"
                    for fi in review_ctx["files_info"][:25]
                ]
                rev_lines.append(f"Uploaded Files ({review_ctx['file_count']}): " + "; ".join(file_items))
            elif review_ctx.get("file_names"):
                rev_lines.append("Uploaded Files: " + ", ".join(review_ctx["file_names"][:15]))
            wants_analytical = (not has_findings) or any(w in q_low for w in ("curve", "kmz", "alignment", "length", "radius", "tcs", "schedule"))
            if review_ctx["analytical"] and wants_analytical:
                rev_lines.append(f"Analytical: {json.dumps(review_ctx['analytical'], ensure_ascii=False)}")
            wants_judgement = (not has_findings) or any(w in q_low for w in ("tier", "judg", "pending", "checklist", "hydro", "geo", "mass", "non-sor", "sanctuary"))
            if review_ctx["judgement_checklist"] and wants_judgement:
                judg_txt = "; ".join(
                    f"{j['item_id']}:{j['title']} [{j['status']}]"
                    for j in review_ctx["judgement_checklist"][:4]
                )
                rev_lines.append(f"Tier-3 Judgement Checklist: {judg_txt}")
            wants_excerpt = (not has_findings) or any(w in q_low for w in ("excerpt", "chapter", "section", "narrative", "traffic", "survey", "cbr", "text", "passage"))
            if review_ctx["dpr_passages"] and not has_findings:
                rev_lines.append("DPR Excerpts:")
                for p in review_ctx["dpr_passages"][:2]:
                    fname_short = re.sub(r"^[0-9a-f]{16}_", "", str(p["file"]))
                    rev_lines.append(f"- [{fname_short} p.{p['page']}] {p['excerpt'][:140]}")
            elif review_ctx["dpr_passages"] and wants_excerpt:
                p0 = review_ctx["dpr_passages"][0]
                fname_short = re.sub(r"^[0-9a-f]{16}_", "", str(p0["file"]))
                rev_lines.append(f"Top DPR Excerpt: [{fname_short} p.{p0['page']}] {p0['excerpt'][:110]}")
            if review_ctx["missing_or_blank_items"] and not has_findings:
                miss_txt = "; ".join(
                    f"{m['required_document']} [{m['status']}] ({m.get('source_locator') or m['category']})"
                    for m in review_ctx["missing_or_blank_items"][:6]
                )
                rev_lines.append(f"Missing/Blank Items: {miss_txt}")
            if review_ctx["top_findings"]:
                rev_lines.append("Matched Findings (MUST cite exact [FIND-...] IDs, A/B values, and pages verbatim):")
                for f in review_ctx["top_findings"]:
                    title_short = re.sub(r"\b[0-9a-f]{16}_", "", str(f["title"]))[:88]
                    src_b = f["source_b"]
                    val_b = f.get("value_b")
                    b_part = f" vs B={val_b} ({src_b})" if (val_b is not None or (src_b and src_b != "-")) else ""
                    rev_lines.append(
                        f"- [{f['finding_id']}] ({f['severity']}, {f['domain']}) {title_short} "
                        f"| A={f.get('value_a')} ({f['source_a']}){b_part}"
                        + (f" | {f['code_clause_ref']}" if f.get("code_clause_ref") else "")
                    )
            blocks.append("\n".join(rev_lines))
        else:
            if home_runs and home_runs.get("runs"):
                blocks.append(
                    "\n--- SAVED DPR REVIEWS OVERVIEW ---\n"
                    + json.dumps(home_runs["runs"], ensure_ascii=False)[:1800]
                )

            kb_lines = ["\n--- LOCAL IRC / MoRTH / NHAI KNOWLEDGE BASE ---"]
            for k in std_ctx["kb_hits"][:3]:
                summary = k["summary_hi"] if language == "hi" else k["summary_en"]
                kv = f" | thresholds={json.dumps(k['key_values'], ensure_ascii=False)}" if k.get("key_values") else ""
                kb_lines.append(f"- [{k['clause_ref']}] {k['standard_title']}: {summary[:220]}{kv[:140]}")
            blocks.append("\n".join(kb_lines)[:1300])

            if std_ctx["standard_pdf_hits"]:
                pdf_lines = [
                    f"- [{d['locator']}] {d['text'][:420]}"
                    for d in std_ctx["standard_pdf_hits"][:3]
                ]
                blocks.append("\n--- INDEXED OFFICIAL STANDARD PDF EXCERPTS ---\n" + "\n".join(pdf_lines)[:1600])

        if history:
            hist_lines = [f"{m['role'].upper()}: {m['content'][:220]}" for m in history[-4:]]
            blocks.append("\n--- RECENT CHAT TURNS ---\n" + "\n".join(hist_lines))

        blocks.append(f"\n--- OFFICER QUESTION ---\n{query.strip()}\n\nGrounded Answer:")
        return "\n".join(blocks)

    def _sanitize_answer_finding_refs(self, text: str, allowed_finding_ids: set[str]) -> tuple[str, list[str]]:
        warnings: list[str] = []
        any_find_re = re.compile(r"\bFIND-[A-Za-z0-9._-]+\b", re.IGNORECASE)
        hallucinated = [m.group(0) for m in any_find_re.finditer(text) if m.group(0) not in allowed_finding_ids]
        if hallucinated:
            warnings.append("Removed unverified finding identifier reference from LLM text")
            for bad in set(hallucinated):
                text = text.replace(bad, "[unverified-ref]")
        return text, warnings

    def _fallback_answer(
        self,
        *,
        query: str = "",
        language: str,
        std_ctx: dict[str, Any],
        home_runs: dict[str, Any] | None,
        review_ctx: dict[str, Any] | None,
        reason: str,
    ) -> str:
        lines: list[str] = []
        prefix = (
            f"स्थानीय सारांश (बिना LLM; कारण: {reason}):"
            if language == "hi"
            else f"Grounded retrieval summary (local LLM offline/busy: {reason}):"
        )
        lines.append(prefix)

        if review_ctx is not None:
            r = review_ctx["run"]
            sevs = review_ctx["findings_by_severity"]
            lines.append(
                f"\n**Review:** {r['project_name']} (`{r['run_id']}`, mode `{r['package_mode']}`, status `{r['status']}`)"
                f"\n- Files: {review_ctx['file_count']} | Missing/Blank items: {review_ctx['missing_blank_count']}"
                f"\n- Findings: critical={sevs.get('critical', 0)}, major={sevs.get('major', 0)}, minor={sevs.get('minor', 0)}, advisory={sevs.get('advisory', 0)}"
            )
            q_low = (query or "").casefold()
            wants_files = (not review_ctx["top_findings"]) or any(
                w in q_low
                for w in ("file", "files", "upload", "uploaded", "document", "documents", "package", "manifest", "list")
            )
            if review_ctx.get("files_info") and wants_files:
                lines.append(f"\n**Uploaded Files ({review_ctx['file_count']}):**")
                for fi in review_ctx["files_info"][:25]:
                    lines.append(
                        f"- `{fi['name']}` ({str(fi.get('ext') or '').upper()}, {fi['size_mb']} MB, status=`{fi['status']}`)"
                    )
            if review_ctx["top_findings"]:
                lines.append("\n**Top Matching Findings:**")
                for f in review_ctx["top_findings"][:4]:
                    lines.append(
                        f"- [{f['finding_id']}] ({f['severity']}, {f['domain']}): {f['title']} "
                        f"[{f['source_a']} vs {f['source_b']}]"
                    )
            if review_ctx["dpr_passages"]:
                lines.append("\n**Matching DPR Excerpts:**")
                for p in review_ctx["dpr_passages"][:2]:
                    lines.append(f"- [{p['file']} p.{p['page']}]: {p['excerpt']}")
        elif home_runs and home_runs.get("runs"):
            lines.append("\n**Saved Reviews:**")
            for r in home_runs["runs"][:3]:
                lines.append(
                    f"- {r['project_name']} (`{r['run_id']}`, {r['package_mode']}, {r['status']}) — "
                    f"critical={r['findings_by_severity'].get('critical', 0)}, major={r['findings_by_severity'].get('major', 0)}"
                )

        if std_ctx["kb_hits"]:
            lines.append("\n**IRC / MoRTH / NHAI References:**")
            for k in std_ctx["kb_hits"][:3]:
                summary = k["summary_hi"] if language == "hi" else k["summary_en"]
                lines.append(f"- [{k['clause_ref']}] {k['standard_title']}: {summary}")

        if std_ctx["standard_pdf_hits"]:
            lines.append("\n**Indexed Standard PDF Matches:**")
            for d in std_ctx["standard_pdf_hits"][:2]:
                lines.append(f"- [{d['locator']}]: {d['text'][:240]}")

        return "\n".join(lines)

    def _suggested_followups(self, *, run_id: str | None, language: str) -> list[str]:
        if run_id is not None:
            if language == "hi":
                return [
                    "इस DPR के सभी critical और major निष्कर्षों का सारांश दें",
                    "संरचना (bridge/culvert) संख्या अंतर और Schedule B संदर्भ दिखाएं",
                    "कौन-से Tier-3 जांच बिंदु अधिकारी स्वीकृति हेतु लंबित हैं?",
                ]
            return [
                "Summarize critical and major findings with source locators",
                "Explain structure count mismatches against Schedule B and PATSC PPT",
                "Which Tier-3 officer judgement checks are still pending?",
            ]
        if language == "hi":
            return [
                "IRC:SP:84-2019 के अनुसार न्यूनतम कैरिजवे और पेव्ड शोल्डर चौड़ाई क्या है?",
                "HAM और EPC मोड में Schedule A–D व RECAP लागत की तुलना समझाएं",
                "हाल के सहेजे गए DPR रिव्यू और उनके निष्कर्ष दिखाएं",
            ]
        return [
            "What are IRC:SP:84-2019 minimum curve radii and paved shoulder widths?",
            "Explain HAM vs EPC Schedule A-D and Appendix A-IV mapping",
            "Show my saved DPR reviews and their critical/major finding counts",
        ]

    def ask(
        self,
        *,
        message: str,
        run_id: str | None = None,
        session_id: str | None = None,
        language: str = "en",
    ) -> dict[str, Any]:
        """Answer an officer query in Home (run_id=None) or Review (run_id set) scope locally."""
        query = (message or "").strip()
        if not query:
            raise ValueError("Chat message cannot be empty")
        if language not in ("en", "hi"):
            raise ValueError("Unsupported language; choose 'en' or 'hi'")

        lock_busy = self._db_lock_busy()
        pipeline_busy = self._is_pipeline_llm_busy() or lock_busy
        is_live_session = bool(session_id and session_id.startswith("CHAT-LIVE-"))

        ro_conn: sqlite3.Connection | None = None
        try:
            if lock_busy:
                ro_conn = self._open_readonly_sqlite()
                std_ctx = self._gather_standards_context(query, ro_conn=ro_conn)
                if run_id is not None:
                    if ro_conn is None:
                        raise ValueError("Database locked by active pipeline")
                    review_ctx = self._gather_review_context_readonly(ro_conn, run_id, query)
                    home_runs = None
                else:
                    review_ctx = None
                    home_runs = (
                        self._gather_home_runs_readonly(ro_conn, query)
                        if ro_conn is not None
                        else {"runs": []}
                    )
                active_session_id = session_id or f"CHAT-LIVE-{run_id or 'home'}-{uuid.uuid4().hex[:8]}"
                history: list[dict[str, Any]] = []
            else:
                if run_id is not None:
                    self._db.get_run(run_id)

                if session_id is not None and not is_live_session:
                    existing = self._db.get_chat_session(session_id)
                    if existing["run_id"] != run_id:
                        raise ValueError("Chat session does not belong to requested run scope")
                    active_session_id = session_id
                    history = self._db.list_chat_messages(active_session_id, limit=12)
                else:
                    title = query[:72]
                    active_session_id = self._db.create_chat_session(
                        run_id=run_id, title=title, language=language
                    )
                    history = []

                std_ctx = self._gather_standards_context(query)
                review_ctx = self._gather_review_context(run_id, query) if run_id is not None else None
                home_runs = self._gather_home_runs_overview(query) if run_id is None else None
        finally:
            if ro_conn is not None:
                ro_conn.close()

        citations = self._build_citations(std_ctx, review_ctx)

        grounding_warnings: list[str] = []
        if not std_ctx["standard_pdf_hits"]:
            grounding_warnings.append(
                "No full verbatim IRC/MoRTH PDFs indexed locally; standards citations come from curated baseline summaries."
            )

        allowed_fids = {f["finding_id"] for f in review_ctx["top_findings"]} if review_ctx else set()

        if pipeline_busy:
            mode = "retrieval_only_fallback"
            llm_status = "busy_pipeline_active"
            model_used = getattr(self._llm, "text_model", "qwen2.5:7b")
            answer = self._fallback_answer(
                query=query,
                language=language,
                std_ctx=std_ctx,
                home_runs=home_runs,
                review_ctx=review_ctx,
                reason="MasterPipeline is active",
            )
            grounding_warnings.append(
                "Local Ollama skipped while MasterPipeline is active to avoid pipeline lock & respect 1-model VRAM guard."
            )
        else:
            prompt = self._build_prompt(
                query=query,
                language=language,
                history=history,
                std_ctx=std_ctx,
                home_runs=home_runs,
                review_ctx=review_ctx,
            )
            model_arg = getattr(self._llm, "text_model", "qwen2.5:7b")
            try:
                try:
                    res = self._llm.generate(prompt=prompt, model=model_arg, temperature=0.1)
                except TypeError:
                    res = self._llm.generate(prompt=prompt, model=model_arg)
            except Exception as exc:
                res = {"status": "unavailable", "model": model_arg, "reason": type(exc).__name__}

            llm_status = str(res.get("status") or "unavailable")
            model_used = str(res.get("model") or getattr(self._llm, "text_model", "qwen2.5:7b"))
            raw_answer = str(res.get("response") or "").strip()
            if llm_status == "ok" and raw_answer:
                mode = "grounded_llm"
                answer, san_warnings = self._sanitize_answer_finding_refs(raw_answer, allowed_fids)
                grounding_warnings.extend(san_warnings)
            else:
                mode = "retrieval_only_fallback"
                reason = str(res.get("reason") or "Ollama unavailable")
                answer = self._fallback_answer(
                    query=query,
                    language=language,
                    std_ctx=std_ctx,
                    home_runs=home_runs,
                    review_ctx=review_ctx,
                    reason=reason,
                )
                grounding_warnings.append(f"Returned deterministic grounded summary ({reason}).")

        if lock_busy:
            user_msg_id = f"MSG-{uuid.uuid4().hex[:16]}"
            asst_msg_id = f"MSG-{uuid.uuid4().hex[:16]}"
        else:
            user_msg_id = self._db.add_chat_message(active_session_id, "user", query, citations=[])
            asst_msg_id = self._db.add_chat_message(
                active_session_id,
                "assistant",
                answer,
                citations=citations,
                mode=mode,
                llm_status=llm_status,
            )

        return {
            "session_id": active_session_id,
            "message_id": asst_msg_id,
            "user_message_id": user_msg_id,
            "scope_type": "review" if run_id is not None else "home",
            "run_id": run_id,
            "language": language,
            "mode": mode,
            "llm_status": llm_status,
            "model": model_used,
            "answer": answer,
            "citations": citations,
            "suggested_followups": self._suggested_followups(run_id=run_id, language=language),
            "grounding_warnings": grounding_warnings,
            "review_required": True,
            "disclaimer": "Review assistance only — no automatic engineering approval.",
        }
