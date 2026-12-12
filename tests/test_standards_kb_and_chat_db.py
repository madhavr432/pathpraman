"""Unit tests for Phase 1: offline IRC/MoRTH/NHAI Standards KB, FTS5 standard PDF store, and chat DB tables."""
from __future__ import annotations

import hashlib
import tempfile
import unittest

from app_v2.db import DPRDatabase
from dpr_database_v2.backend.app.db.standards_kb import list_standards_kb, search_standards_kb


class Phase1StandardsKBAndChatDBTests(unittest.TestCase):
    def test_standards_kb_search_covers_irc_morth_nhai_and_platform(self) -> None:
        all_entries = list_standards_kb()
        self.assertGreaterEqual(len(all_entries), 12)
        bodies = {e["body"] for e in all_entries}
        self.assertEqual(bodies, {"IRC", "MoRTH", "NHAI", "Platform"})

        hcr_hits = search_standards_kb("minimum horizontal curve radius at 100 kmph IRC SP 84", body="IRC", top_k=3)
        self.assertTrue(hcr_hits)
        self.assertEqual(hcr_hits[0]["entry_id"], "IRC-SP84-HCR-RADIUS")
        self.assertEqual(hcr_hits[0]["key_values"]["100_kmph_desirable_min_radius_m"], 400)

        tcs_hits = search_standards_kb("paved shoulder width and carriageway width", body="IRC", top_k=3)
        self.assertTrue(any(h["entry_id"] == "IRC-SP84-TCS-WIDTHS" for h in tcs_hits))

        morth_hits = search_standards_kb("MoRTH Section 500 bituminous DBM BC BOQ", body="MoRTH", top_k=3)
        self.assertTrue(morth_hits)
        self.assertEqual(morth_hits[0]["entry_id"], "MORTH-REV5-OVERVIEW")

        sched_hits = search_standards_kb("difference between Schedule A B C D and Appendix A-IV", body="NHAI", top_k=3)
        self.assertTrue(any(h["entry_id"] == "NHAI-SCHEDULES-ABCD" for h in sched_hits))

        faq_hits = search_standards_kb("how does Tier 1 Tier 2 edit_digit workflow work", top_k=3)
        self.assertTrue(any(h["entry_id"] == "PLATFORM-WORKFLOW-3TIER" for h in faq_hits))

    def test_chat_sessions_messages_and_standard_docs_fts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="sqlite_test") as db:
                run_a = db.create_run("NH-753B Package A", "HAM")
                run_b = db.create_run("NH-753B Package B", "EPC")

                home_sess = db.create_chat_session(run_id=None, title="Home Standards Q&A", language="en")
                rev_a_sess = db.create_chat_session(run_id=run_a, title="Review A Chat", language="hi")
                rev_b_sess = db.create_chat_session(run_id=run_b, title="Review B Chat", language="en")

                self.assertEqual(db.get_chat_session(home_sess)["scope_type"], "home")
                self.assertIsNone(db.get_chat_session(home_sess)["run_id"])
                self.assertEqual(db.get_chat_session(rev_a_sess)["scope_type"], "review")
                self.assertEqual(db.get_chat_session(rev_a_sess)["run_id"], run_a)

                # Scope isolation checks
                self.assertEqual([s["session_id"] for s in db.list_chat_sessions(scope_type="home")], [home_sess])
                self.assertEqual([s["session_id"] for s in db.list_chat_sessions(run_id=run_a)], [rev_a_sess])
                self.assertEqual([s["session_id"] for s in db.list_chat_sessions(run_id=run_b)], [rev_b_sess])

                with self.assertRaises(ValueError):
                    db.create_chat_session(run_id="nonexistent-run", title="Bad")

                db.add_chat_message(home_sess, "user", "What is paved shoulder width in IRC:SP:84?", citations=[])
                db.add_chat_message(
                    home_sess,
                    "assistant",
                    "Minimum paved shoulder width is 1.5 m per IRC:SP:84-2019 Cl. 2.6.",
                    citations=[{"source_type": "curated_standard", "clause_ref": "IRC:SP:84-2019 Cl. 2.6"}],
                    mode="grounded_llm",
                    llm_status="ok",
                )
                msgs = db.list_chat_messages(home_sess)
                self.assertEqual(len(msgs), 2)
                self.assertEqual(msgs[0]["role"], "user")
                self.assertEqual(msgs[1]["citations"][0]["clause_ref"], "IRC:SP:84-2019 Cl. 2.6")

                # Standard document FTS5 indexing & SHA-256 idempotency
                digest = hashlib.sha256(b"synthetic-irc-pdf-bytes").hexdigest()
                idx1 = db.index_standard_document(
                    "IRC",
                    "IRC:SP:84-2019 Local Copy",
                    "2019",
                    digest,
                    [
                        "Page 1 Section 2 Design Speed 100 kmph in plain terrain.",
                        "Page 2 Paved shoulder width shall be minimum 1.5 m.",
                    ],
                )
                self.assertEqual(idx1["status"], "indexed")
                self.assertEqual(idx1["chunk_count"], 2)

                idx2 = db.index_standard_document("IRC", "IRC:SP:84-2019 Local Copy", "2019", digest, ["x"])
                self.assertEqual(idx2["status"], "existing")
                self.assertEqual(idx2["doc_id"], idx1["doc_id"])

                fts_hits = db.search_standard_documents("What is the paved shoulder minimum 1.5?", body="IRC", top_k=3)
                self.assertTrue(fts_hits)
                self.assertEqual(fts_hits[0]["page_number"], 2)
                self.assertIn("Page 2", fts_hits[0]["text"])
                self.assertEqual(db.state.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
