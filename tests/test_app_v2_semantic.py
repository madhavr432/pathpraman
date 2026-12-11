"""Synthetic API tests for secured local semantic retrieval (sqlite_vec & lancedb)."""
from __future__ import annotations

import hashlib
import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app_v2.agents import AgentOrchestratorV2, AgentOutputV2, ReadOnlyRunViewV2, SpecialistAgentV2
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token


class _SyntheticEmbedding:
    dimension = 384
    model_id = "synthetic-api-fixture-only"

    def chunks(self, text: str):
        yield text, 0, len(text)

    def encode(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * 384
            for word in re.findall(r"[a-z]+", text.lower()):
                if word in ("slope", "gradient", "camber"):
                    vec[0] += 1.0
                elif word in ("cost", "payment", "boq"):
                    vec[1] += 1.0
                else:
                    vec[2] += 0.1
            out.append(vec)
        return out


class _SyntheticIngestionWithPassagesAgent(SpecialistAgentV2):
    agent_name = "synthetic_semantic_ingestor"
    stage_name = "ingestion"

    def run(self, run_id: str, payload: dict, db_view: ReadOnlyRunViewV2) -> AgentOutputV2:
        return AgentOutputV2(
            passages=[
                {
                    "file_id": payload["file_id"],
                    "text": "Synthetic camber and longitudinal gradient passage.",
                    "page": 2,
                    "locator": "page 2 para 1",
                    "section": "Geometry",
                    "kind": "dpr",
                    "revision": "R1",
                }
            ]
        )


class AppV2SemanticTests(unittest.TestCase):
    def test_semantic_disabled_when_model_path_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_token = provision_token(
                auth_file, principal_id="admin-synth", role="admin", run_ids=["*"]
            )
            headers = {"Authorization": f"Bearer {admin_token}"}

            missing_model = tmp_path / "missing_model"
            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine="duckdb",
                embed_model_dir=missing_model,
                auth_file=auth_file,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                status = client.get("/api/semantic/status", headers=headers).json()
                self.assertFalse(status["enabled"])
                self.assertFalse(status["lazy_loaded"])
                self.assertEqual(status["backend"], "sqlite_vec")

                run_id = client.post(
                    "/api/runs",
                    headers=headers,
                    json={"project_name": "Synthetic Disabled Check", "package_mode": "HAM"},
                ).json()["run_id"]
                fid = client.post(
                    f"/api/runs/{run_id}/files",
                    headers=headers,
                    json={
                        "files": [
                            {
                                "original_name": "doc.pdf",
                                "relative_path": "uploads/doc.pdf",
                                "extension": "pdf",
                                "size_bytes": 10,
                                "sha256": hashlib.sha256(b"doc.pdf").hexdigest(),
                                "page_count": 2,
                            }
                        ]
                    },
                ).json()["file_ids"][0]

                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/semantic/index",
                        headers=headers,
                        json={"file_id": fid, "text": "Synthetic text", "page": 1},
                    ).status_code,
                    503,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/semantic/search",
                        headers=headers,
                        json={"query": "gradient"},
                    ).status_code,
                    503,
                )

    def _exercise_backend(self, backend: str | None) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_token = provision_token(
                auth_file, principal_id="admin-synth", role="admin", run_ids=["*"]
            )
            headers = {"Authorization": f"Bearer {admin_token}"}

            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine="duckdb",
                embedder=_SyntheticEmbedding(),
                vector_backend=backend,
                auth_file=auth_file,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                pre_status = client.get("/api/semantic/status", headers=headers).json()
                self.assertTrue(pre_status["enabled"])
                self.assertFalse(pre_status["lazy_loaded"])
                self.assertEqual(pre_status["backend"], backend or "sqlite_vec")

                run_a = client.post(
                    "/api/runs",
                    headers=headers,
                    json={"project_name": "Synthetic Run A", "package_mode": "HAM"},
                ).json()["run_id"]
                run_b = client.post(
                    "/api/runs",
                    headers=headers,
                    json={"project_name": "Synthetic Run B", "package_mode": "HAM"},
                ).json()["run_id"]

                fid_std = client.post(
                    f"/api/runs/{run_a}/files",
                    headers=headers,
                    json={
                        "files": [
                            {
                                "original_name": "std.pdf",
                                "relative_path": "uploads/std.pdf",
                                "extension": "pdf",
                                "size_bytes": 10,
                                "sha256": hashlib.sha256(b"std.pdf").hexdigest(),
                                "page_count": 3,
                            }
                        ]
                    },
                ).json()["file_ids"][0]
                fid_dpr = client.post(
                    f"/api/runs/{run_a}/files",
                    headers=headers,
                    json={
                        "files": [
                            {
                                "original_name": "dpr.pdf",
                                "relative_path": "uploads/dpr.pdf",
                                "extension": "pdf",
                                "size_bytes": 20,
                                "sha256": hashlib.sha256(b"dpr.pdf").hexdigest(),
                                "page_count": 3,
                            }
                        ]
                    },
                ).json()["file_ids"][0]
                fid_b = client.post(
                    f"/api/runs/{run_b}/files",
                    headers=headers,
                    json={
                        "files": [
                            {
                                "original_name": "other.pdf",
                                "relative_path": "uploads/other.pdf",
                                "extension": "pdf",
                                "size_bytes": 10,
                                "sha256": hashlib.sha256(b"other.pdf").hexdigest(),
                                "page_count": 2,
                            }
                        ]
                    },
                ).json()["file_ids"][0]

                # Unauthenticated requests rejected.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_a}/semantic/index",
                        json={"file_id": fid_std, "text": "x", "page": 1},
                    ).status_code,
                    401,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_a}/semantic/search",
                        json={"query": "gradient"},
                    ).status_code,
                    401,
                )

                # Standard without edition rejected; out-of-range page rejected.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_a}/semantic/index",
                        headers=headers,
                        json={
                            "file_id": fid_std,
                            "text": "Synthetic standard slope requirement.",
                            "page": 1,
                            "kind": "standard",
                        },
                    ).status_code,
                    400,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_a}/semantic/index",
                        headers=headers,
                        json={
                            "file_id": fid_std,
                            "text": "Out of range page.",
                            "page": 9,
                            "kind": "dpr",
                        },
                    ).status_code,
                    400,
                )

                # Valid standard passage triggers lazy load.
                idx_std = client.post(
                    f"/api/runs/{run_a}/semantic/index",
                    headers=headers,
                    json={
                        "file_id": fid_std,
                        "text": "Longitudinal gradient controls road slope.",
                        "page": 1,
                        "locator": "Clause 1.1",
                        "section": "Alignment",
                        "kind": "standard",
                        "edition": "Synthetic 2020",
                        "revision": "R1",
                    },
                )
                self.assertEqual(idx_std.status_code, 201)
                self.assertEqual(idx_std.json()["chunk_count"], 1)

                post_status = client.get("/api/semantic/status", headers=headers).json()
                self.assertTrue(post_status["lazy_loaded"])
                self.assertEqual(post_status["model_id"], "synthetic-api-fixture-only")

                # Index separate passage into run_b to verify run isolation.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_b}/semantic/index",
                        headers=headers,
                        json={
                            "file_id": fid_b,
                            "text": "Isolated run B gradient text.",
                            "page": 1,
                        },
                    ).status_code,
                    201,
                )

                # Optional ingestion hook indexes passage via AgentOrchestratorV2.
                orchestrator = AgentOrchestratorV2(app.state.db, semantic=app.state.semantic)
                hook_res = orchestrator.execute_agent(
                    run_a,
                    _SyntheticIngestionWithPassagesAgent(),
                    {"file_id": fid_dpr},
                )
                self.assertEqual(len(hook_res["indexed_chunk_ids"]), 1)

                hybrid = client.post(
                    f"/api/runs/{run_a}/semantic/search",
                    headers=headers,
                    json={"query": "road gradient", "top_k": 5, "mode": "hybrid"},
                )
                self.assertEqual(hybrid.status_code, 200)
                body = hybrid.json()
                self.assertTrue(body["review_required"])
                self.assertEqual(len(body["hits"]), 2)
                for hit in body["hits"]:
                    self.assertEqual(hit["run_id"], run_a)
                    self.assertTrue(hit["review_required"])
                    self.assertNotIn("vector", hit)

                std_only = client.post(
                    f"/api/runs/{run_a}/semantic/search",
                    headers=headers,
                    json={
                        "query": "slope",
                        "kind": "standard",
                        "edition": "Synthetic 2020",
                        "mode": "vector",
                    },
                ).json()
                self.assertEqual(len(std_only["hits"]), 1)
                self.assertEqual(std_only["hits"][0]["file_id"], fid_std)

                kw_only = client.post(
                    f"/api/runs/{run_a}/semantic/search",
                    headers=headers,
                    json={"query": "camber", "kind": "dpr", "mode": "keyword"},
                ).json()
                self.assertEqual(len(kw_only["hits"]), 1)
                self.assertEqual(kw_only["hits"][0]["file_id"], fid_dpr)

    def test_semantic_default_sqlite_vec(self) -> None:
        self._exercise_backend(None)

    @unittest.skipUnless(importlib.util.find_spec("lancedb"),"optional LanceDB not installed")
    def test_semantic_optional_lancedb(self) -> None:
        self._exercise_backend("lancedb")


if __name__ == "__main__":
    unittest.main()
