"""Unit tests for Phase 2: DPRChatbotService (Home KB mode, Review RAG+SQL mode, citation guard, offline/busy fallback)."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from app_v2.chatbot import DPRChatbotService
from app_v2.db import DPRDatabase
from app_v2.semantic import SemanticService
from test_app_v2_semantic import _SyntheticEmbedding


class _FakeOnlineLLM:
    def __init__(self, response_text: str) -> None:
        self.text_model = "qwen2.5:7b"
        self.calls: list[dict[str, str]] = []
        self._response_text = response_text

    def generate(self, *, prompt: str, model: str | None = None, images=None, temperature: float | None = None):
        self.calls.append({"prompt": prompt, "model": model or self.text_model, "temperature": temperature})
        return {"status": "ok", "model": model or self.text_model, "response": self._response_text}


class _FakeOfflineLLM:
    text_model = "qwen2.5:7b"

    def generate(self, *, prompt: str, model: str | None = None, images=None):
        return {"status": "unavailable", "model": self.text_model, "reason": "Ollama server not running"}


class _BusyPipelineStub:
    _active = "some-run-id"


class Phase2ChatbotServiceTests(unittest.TestCase):
    def _seed_review_run(self, db: DPRDatabase, tmp: str) -> tuple[SemanticService, str, str]:
        semantic = SemanticService(db, embedder=_SyntheticEmbedding(), backend="sqlite_vec")
        run_id = db.create_run("NH-753B Audit Review", "HAM")
        up_dir = Path(tmp) / "runs" / run_id / "uploads"
        up_dir.mkdir(parents=True, exist_ok=True)
        (up_dir / "schedule_b.pdf").write_bytes(b"Schedule B mock bytes")
        (up_dir / "patsc.pptx").write_bytes(b"PATSC mock bytes")
        f_sched, f_ppt = db.register_uploaded_files(
            run_id,
            [
                {
                    "original_name": "Schedule B (NH-753B).pdf",
                    "relative_path": "uploads/schedule_b.pdf",
                    "extension": "pdf",
                    "size_bytes": 23,
                    "sha256": hashlib.sha256(b"Schedule B mock bytes").hexdigest(),
                    "page_count": 5,
                    "ingestion_status": "processed",
                },
                {
                    "original_name": "PATSC PPT (NH-753B).pptx",
                    "relative_path": "uploads/patsc.pptx",
                    "extension": "pptx",
                    "size_bytes": 16,
                    "sha256": hashlib.sha256(b"PATSC mock bytes").hexdigest(),
                    "slide_count": 39,
                    "ingestion_status": "processed",
                },
            ],
        )
        fid = db.save_finding(
            {
                "run_id": run_id,
                "domain": "structures",
                "severity": "major",
                "tier": "tier_1",
                "status": "confirmed_document_difference",
                "title": "Structure count mismatch for minor_bridge: 21 vs 6",
                "description": "Schedule B lists 21 minor bridges while PATSC PPT lists 6.",
                "rule_or_method": "nh753b_structure_count_v1",
                "suggested_action": "Reconcile minor bridge count.",
                "extraction_status": "verified",
            },
            [
                {
                    "file_id": f_sched,
                    "source_label": "source_a",
                    "page_number": 4,
                    "source_locator": "Schedule B (NH-753B).pdf: page 4",
                    "extracted_value": "21 minor_bridge",
                    "extraction_status": "verified",
                },
                {
                    "file_id": f_ppt,
                    "source_label": "source_b",
                    "slide_number": 12,
                    "source_locator": "PATSC PPT (NH-753B).pptx: slide 12",
                    "extracted_value": "6 minor_bridge",
                    "extraction_status": "verified",
                },
            ],
        )
        db.add_judgement_item(run_id, "HYDRO-01", "Verify HFL hydrology data", source_ref="Main DPR Ch. 9", category="Hydrology")
        semantic.index_passage(
            run_id,
            f_sched,
            "Section 4.2 Minor Bridges: 21 minor bridges are proposed along NH-753B corridor.",
            page=4,
            locator="Schedule B (NH-753B).pdf: page 4",
        )
        return semantic, run_id, fid

    def test_home_mode_answers_irc_morth_and_persists_turns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="sqlite_test") as db:
                db.create_run("NH-753B Older Run", "HAM")
                llm = _FakeOnlineLLM(
                    "Per [IRC:SP:84-2019 Cl. 2.4, 2.6], minimum carriageway width is 7.0 m and paved shoulder is 1.5 m."
                )
                bot = DPRChatbotService(db, llm_client=llm)

                res1 = bot.ask(
                    message="What is paved shoulder width in IRC:SP:84 and show my recent reviews?",
                    run_id=None,
                    language="en",
                )
                self.assertEqual(res1["scope_type"], "home")
                self.assertIsNone(res1["run_id"])
                self.assertEqual(res1["mode"], "grounded_llm")
                self.assertTrue(res1["review_required"])
                self.assertTrue(any(c.get("id") == "IRC-SP84-TCS-WIDTHS" for c in res1["citations"]))
                self.assertIn("NH-753B Older Run", llm.calls[0]["prompt"])

                # Multi-turn follow-up uses same session_id
                res2 = bot.ask(
                    message="And what about MoRTH Section 500?",
                    run_id=None,
                    session_id=res1["session_id"],
                    language="en",
                )
                self.assertEqual(res2["session_id"], res1["session_id"])
                self.assertIn("RECENT CHAT TURNS", llm.calls[1]["prompt"])
                self.assertEqual(len(db.list_chat_messages(res1["session_id"])), 4)

    def test_review_mode_grounds_findings_rag_and_sanitizes_hallucinated_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="sqlite_test") as db:
                semantic, run_id, fid = self._seed_review_run(db, tmp)
                other_run = db.create_run("Other Package", "EPC")
                # Pretend LLM mentions real finding + invented finding FIND-deadbeef1234
                llm = _FakeOnlineLLM(
                    f"Verified bridge count mismatch [{fid}] (21 vs 6) and fake ref FIND-deadbeef1234."
                )
                bot = DPRChatbotService(db, semantic=semantic, llm_client=llm)

                res = bot.ask(
                    message="Explain the minor bridge structure count mismatch in this DPR",
                    run_id=run_id,
                    language="en",
                )
                self.assertEqual(res["scope_type"], "review")
                self.assertEqual(res["run_id"], run_id)
                self.assertIn(fid, res["answer"])
                self.assertNotIn("FIND-deadbeef1234", res["answer"])
                self.assertIn("[unverified-ref]", res["answer"])
                self.assertTrue(any("Removed unverified finding" in w for w in res["grounding_warnings"]))
                self.assertTrue(any(c.get("finding_id") == fid for c in res["citations"]))
                self.assertTrue(any(c.get("source_type") == "dpr_document" for c in res["citations"]))

                # Session isolation check: cannot reuse run_id session inside home or another run
                with self.assertRaises(ValueError):
                    bot.ask(message="leak check", run_id=other_run, session_id=res["session_id"])
                with self.assertRaises(ValueError):
                    bot.ask(message="leak check", run_id=None, session_id=res["session_id"])

    def test_offline_and_busy_pipeline_fallbacks_en_and_hi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="sqlite_test") as db:
                semantic, run_id, fid = self._seed_review_run(db, tmp)
                bot_offline = DPRChatbotService(db, semantic=semantic, llm_client=_FakeOfflineLLM())
                res_hi = bot_offline.ask(message="Bridge mismatch summary", run_id=run_id, language="hi")
                self.assertEqual(res_hi["mode"], "retrieval_only_fallback")
                self.assertEqual(res_hi["llm_status"], "unavailable")
                self.assertIn(fid, res_hi["answer"])
                self.assertIn("स्थानीय सारांश", res_hi["answer"])

                bot_busy = DPRChatbotService(
                    db, semantic=semantic, llm_client=_FakeOnlineLLM("should not be called"), pipeline=_BusyPipelineStub()
                )
                res_busy = bot_busy.ask(message="IRC:SP:84 radius?", run_id=None, language="en")
                self.assertEqual(res_busy["mode"], "retrieval_only_fallback")
                self.assertEqual(res_busy["llm_status"], "busy_pipeline_active")
                self.assertIn("IRC:SP:84-2019", res_busy["answer"])

    def test_multi_domain_with_critical_word_preserves_major_findings_and_ignores_cost_false_match(self) -> None:
        from app_v2.chatbot import _detect_domains

        self.assertEqual(
            _detect_domains("Explain minor bridge mismatch, pavement BC mismatch, and critical blank appendices"),
            ["structures", "pavement", "completeness"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="sqlite_test") as db:
                semantic, run_id, major_fid = self._seed_review_run(db, tmp)
                files = db.list_files(run_id)
                crit_fid = db.save_finding(
                    {
                        "run_id": run_id,
                        "domain": "completeness",
                        "severity": "critical",
                        "tier": "tier_1",
                        "status": "potential_discrepancy",
                        "title": "Blank appendix section: Appendix A-IV",
                        "description": "Appendix A-IV is blank.",
                        "rule_or_method": "nh753b_blank_appendix_v1",
                        "suggested_action": "Populate Appendix A-IV.",
                        "extraction_status": "verified",
                    },
                    [
                        {
                            "file_id": files[0]["file_id"],
                            "source_label": "source_a",
                            "page_number": 5,
                            "source_locator": "Schedule A: page 5",
                            "extracted_value": "Appendix A-IV",
                            "extraction_status": "verified",
                        }
                    ],
                )
                llm = _FakeOnlineLLM(f"Bridges [{major_fid}] and blank appendix [{crit_fid}].")
                bot = DPRChatbotService(db, semantic=semantic, llm_client=llm)
                res = bot.ask(
                    message="Explain the minor bridge structure mismatch and critical blank appendices",
                    run_id=run_id,
                )
                finding_cits = [c for c in res["citations"] if c.get("source_type") == "finding"]
                cited_ids = {c.get("finding_id") for c in finding_cits}
                self.assertIn(major_fid, cited_ids)
                self.assertIn(crit_fid, cited_ids)
                self.assertEqual(finding_cits[0]["finding_id"], crit_fid)
                self.assertEqual(llm.calls[-1]["temperature"], 0.1)
                self.assertIn(major_fid, res["answer"])
                self.assertIn(crit_fid, res["answer"])

    def test_uploaded_files_question_and_nonblocking_when_db_lock_held(self) -> None:
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="sqlite_test") as db:
                semantic, run_id, _ = self._seed_review_run(db, tmp)
                llm = _FakeOnlineLLM("Uploaded files: Schedule B (NH-753B).pdf and PATSC PPT (NH-753B).pptx.")
                bot = DPRChatbotService(db, semantic=semantic, llm_client=llm)

                # Prompt includes exact uploaded filenames even when findings exist.
                res_idle = bot.ask(message="what are the files i just uploaded?", run_id=run_id)
                self.assertIn("Schedule B (NH-753B).pdf", llm.calls[-1]["prompt"])
                self.assertIn("PATSC PPT (NH-753B).pptx", llm.calls[-1]["prompt"])
                self.assertEqual(res_idle["mode"], "grounded_llm")

                # Simulate MasterPipeline holding db.lock on another thread: chatbot must NOT deadlock.
                lock_held = threading.Event()
                release_lock = threading.Event()

                def hold_db_lock() -> None:
                    with db.lock:
                        lock_held.set()
                        release_lock.wait(timeout=5.0)

                t = threading.Thread(target=hold_db_lock, daemon=True)
                t.start()
                self.assertTrue(lock_held.wait(timeout=2.0))
                try:
                    res_busy = bot.ask(message="what are the files i just uploaded?", run_id=run_id)
                    self.assertEqual(res_busy["mode"], "retrieval_only_fallback")
                    self.assertEqual(res_busy["llm_status"], "busy_pipeline_active")
                    self.assertIn("Schedule B (NH-753B).pdf", res_busy["answer"])
                    self.assertIn("PATSC PPT (NH-753B).pptx", res_busy["answer"])
                finally:
                    release_lock.set()
                    t.join(timeout=2.0)

                # Follow-up reusing transient CHAT-LIVE-* session after lock releases works cleanly.
                followup = bot.ask(
                    message="Any critical items?",
                    run_id=run_id,
                    session_id=res_busy["session_id"],
                )
                self.assertEqual(followup["mode"], "grounded_llm")
                self.assertFalse(followup["session_id"].startswith("CHAT-LIVE-"))


if __name__ == "__main__":
    unittest.main()
