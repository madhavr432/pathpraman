"""End-to-end FastAPI tests for Phase 3 chatbot, session history, RBAC, and offline standard PDF indexing."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from pdf_fixture import make_synthetic_pdf

from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from test_app_v2_semantic import _SyntheticEmbedding


class _MockChatLLM:
    text_model = "qwen2.5:7b"

    def generate(self, *, prompt: str, model: str | None = None, images=None):
        if "ACTIVE DPR REVIEW CONTEXT" in prompt:
            return {
                "status": "ok",
                "model": self.text_model,
                "response": "Grounded review answer: Schedule rows and IRC baseline verified locally.",
            }
        return {
            "status": "ok",
            "model": self.text_model,
            "response": "Grounded home answer per [IRC:SP:84-2019 Cl. 2.4, 2.6] and uploaded standard PDF.",
        }


class Phase3ChatbotAPITests(unittest.TestCase):
    def test_chat_standards_kb_and_rbac_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            auth = root / "auth_tokens.json"
            _, _, admin_tok = provision_token(auth, principal_id="admin-chat", role="admin", run_ids=["*"])
            admin_h = {"Authorization": f"Bearer {admin_tok}"}

            app = create_app(
                data_dir=root / "data_v2",
                engine="sqlite_test",
                auth_file=auth,
                embedder=_SyntheticEmbedding(),
                vlm_factory=lambda _db: _MockChatLLM(),
                max_upload_bytes=32768,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_a = client.post(
                    "/api/runs", headers=admin_h, json={"project_name": "NH-753B Old Run", "package_mode": "HAM"}
                ).json()["run_id"]
                run_b = client.post(
                    "/api/runs", headers=admin_h, json={"project_name": "NH-753B Secret Run", "package_mode": "EPC"}
                ).json()["run_id"]

                _, _, ro_a_tok = provision_token(auth, principal_id="ro-a", role="read-only", run_ids=[run_a])
                app.state.auth_store.reload()
                ro_a_h = {"Authorization": f"Bearer {ro_a_tok}"}

                # 1. Fail-closed auth on /api/chat and /api/standards/kb
                self.assertEqual(client.post("/api/chat", json={"message": "hello"}).status_code, 401)
                self.assertEqual(client.get("/api/standards/kb").status_code, 401)

                # 2. Browse & search curated IRC/MoRTH KB
                kb = client.get("/api/standards/kb?q=paved+shoulder&body=IRC", headers=ro_a_h)
                self.assertEqual(kb.status_code, 200, kb.text)
                self.assertTrue(any(e["entry_id"] == "IRC-SP84-TCS-WIDTHS" for e in kb.json()["entries"]))

                # 3. Admin-only local IRC/MoRTH PDF indexing (read-only rejected with 403)
                std_pdf = make_synthetic_pdf(
                    [
                        "IRC:SP:84-2019 Clause 2.6 Paved Shoulder shall be minimum 1.5 m wide.",
                        "MoRTH 5th Revision Section 500 Bituminous Concrete specification.",
                    ]
                )
                self.assertEqual(
                    client.post(
                        "/api/standards/index",
                        headers=ro_a_h,
                        data={"body": "IRC", "standard_title": "IRC:SP:84 Test", "edition": "2019"},
                        files={"file": ("irc_sp84.pdf", std_pdf, "application/pdf")},
                    ).status_code,
                    403,
                )
                idx = client.post(
                    "/api/standards/index",
                    headers=admin_h,
                    data={"body": "IRC", "standard_title": "IRC:SP:84 Test", "edition": "2019"},
                    files={"file": ("irc_sp84.pdf", std_pdf, "application/pdf")},
                )
                self.assertEqual(idx.status_code, 201, idx.text)
                self.assertEqual(idx.json()["status"], "indexed")

                # Reject oversized upload on /api/standards/index cleanly with 413
                self.assertEqual(
                    client.post(
                        "/api/standards/index",
                        headers=admin_h,
                        data={"body": "IRC", "standard_title": "Too Big", "edition": "2019"},
                        files={"file": ("big.pdf", b"0" * 33000, "application/pdf")},
                    ).status_code,
                    413,
                )

                # 4. Home Screen chat (run_id=None) cites both curated KB & indexed standard PDF
                home_chat = client.post(
                    "/api/chat",
                    headers=ro_a_h,
                    json={"message": "What is paved shoulder width in IRC:SP:84?", "run_id": None, "language": "en"},
                )
                self.assertEqual(home_chat.status_code, 200, home_chat.text)
                h_body = home_chat.json()
                self.assertEqual(h_body["scope_type"], "home")
                self.assertEqual(h_body["mode"], "grounded_llm")
                self.assertTrue(any(c["source_type"] == "uploaded_standard_pdf" for c in h_body["citations"]))
                home_sid = h_body["session_id"]

                # 5. Review-scoped chat on older run A vs 403 RBAC isolation on run B
                up = client.post(
                    f"/api/runs/{run_a}/uploads",
                    headers=admin_h,
                    files={"file": ("sched.pdf", make_synthetic_pdf(["1 10+000 10+500 500 TCS-1A"]), "application/pdf")},
                )
                self.assertEqual(up.status_code, 201)

                rev_chat = client.post(
                    "/api/chat",
                    headers=ro_a_h,
                    json={"message": "Summarize this older review and IRC curve rules", "run_id": run_a},
                )
                self.assertEqual(rev_chat.status_code, 200, rev_chat.text)
                rev_sid = rev_chat.json()["session_id"]
                self.assertEqual(rev_chat.json()["scope_type"], "review")
                self.assertEqual(rev_chat.json()["run_id"], run_a)

                # Cross-run RBAC denial on POST /api/chat, GET /api/chat/sessions, GET /api/chat/sessions/{id}
                self.assertEqual(
                    client.post("/api/chat", headers=ro_a_h, json={"message": "hi", "run_id": run_b}).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(f"/api/chat/sessions?run_id={run_b}", headers=ro_a_h).status_code,
                    403,
                )
                b_sess = client.post(
                    "/api/chat", headers=admin_h, json={"message": "secret run", "run_id": run_b}
                ).json()["session_id"]
                self.assertEqual(client.get(f"/api/chat/sessions/{b_sess}", headers=ro_a_h).status_code, 403)

                # ro_a listing only sees home_sid + rev_sid, never b_sess
                visible_sids = {s["session_id"] for s in client.get("/api/chat/sessions", headers=ro_a_h).json()}
                self.assertIn(home_sid, visible_sids)
                self.assertIn(rev_sid, visible_sids)
                self.assertNotIn(b_sess, visible_sids)

                # Fetch session messages
                hist = client.get(f"/api/chat/sessions/{rev_sid}", headers=ro_a_h)
                self.assertEqual(hist.status_code, 200)
                self.assertEqual(len(hist.json()["messages"]), 2)

    def test_demo_mode_chatbot_endpoint_works_loopback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(
                data_dir=Path(tmp) / "demo_rt",
                engine="sqlite_test",
                demo_mode=True,
                embedder=_SyntheticEmbedding(),
                vlm_factory=lambda _db: _MockChatLLM(),
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                r = client.post("/api/chat", json={"message": "Explain HAM vs EPC schedules", "run_id": None})
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["scope_type"], "home")


if __name__ == "__main__":
    unittest.main()
