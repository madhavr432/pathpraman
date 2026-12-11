"""Synthetic GIS acceptance: no real survey, inferred standards or network services."""
import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from dpr_database_v2.backend.app.db.gis_validation import GISValidation
from dpr_database_v2.backend.app.db.utm_utils import lonlat_to_utm


def _has_terrain_deps() -> bool:
    if not all(importlib.util.find_spec(x) for x in ("rasterio", "pyproj", "numpy")):
        return False
    try:
        import numpy  # noqa: F401
        import pyproj  # noqa: F401
        import rasterio  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def _setup_gis_fixture(root: Path):
    auth = root / "auth.json"
    _, _, tok = provision_token(auth, principal_id="gis-admin", role="admin", run_ids=["*"])
    headers = {"Authorization": "Bearer " + tok}
    app = create_app(data_dir=root / "runtime", auth_file=auth)
    return headers, app


def _register_upload(db, run_id: str, name: str, data: bytes, metadata=None, status="queued"):
    rel = "uploads/" + name
    (db.op.run_root(run_id) / rel).write_bytes(data)
    return db.register_uploaded_files(
        run_id,
        [
            dict(
                original_name=name,
                relative_path=rel,
                extension=Path(name).suffix[1:],
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                metadata=metadata or {},
                ingestion_status=status,
            )
        ],
    )[0]


def _register_line(db, run_id: str, name: str, coords, **extra):
    kml = (
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><LineString><coordinates>'
        + " ".join(f"{x},{y}" for x, y in coords)
        + "</coordinates></LineString></Placemark></kml>"
    )
    fid = _register_upload(db, run_id, name, kml.encode())
    raw = dict(
        crs="EPSG:4326",
        coordinates=coords,
        alignment_id="fixture",
        revision="R1",
        chainage_basis="Design",
        coverage_id="same-segment",
        **extra,
    )
    rid = db.analytical.save_rows(
        run_id,
        "kmz_features",
        [
            dict(
                file_id=fid,
                feature_id="reviewed-line",
                geometry_type="LineString",
                source_locator="reviewed placemark 1",
                raw=raw,
                extraction_status="verified",
            )
        ],
    )[0]
    return fid, rid


class GISPipelineTests(unittest.TestCase):
    def test_utm_utils_projection(self):
        e_n, n_n = lonlat_to_utm(77.4, 23.2, 32643)
        self.assertAlmostEqual(e_n, 745641.6893221289, places=4)
        self.assertAlmostEqual(n_n, 2567687.509283723, places=4)

        e_s, n_s = lonlat_to_utm(151.2093, -33.8688, 32756)
        self.assertAlmostEqual(e_s, 334368.633648097, places=6)
        self.assertAlmostEqual(n_s, 6250948.345385009, places=6)

        for bad_args in (
            (180.1, 0.0, 32631),
            (0.0, 90.1, 32631),
            (float("nan"), 0.0, 32631),
            (0.0, float("inf"), 32631),
            (True, 0.0, 32631),
            (0.0, 0.0, 4326),
            (0.0, 0.0, 32600),
            (0.0, 0.0, 32661),
        ):
            with self.assertRaises(ValueError):
                lonlat_to_utm(*bad_args)

    def test_alignment_and_profile_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            headers, app = _setup_gis_fixture(Path(tmp))
            with TestClient(app, base_url="http://127.0.0.1") as c:
                db = app.state.db
                r = c.post("/api/runs", headers=headers, json={"project_name": "Synthetic GIS fixture"}).json()["run_id"]
                prefix = f"/api/runs/{r}"
                coords = [[77.4, 23.2], [77.401, 23.2]]
                f, a = _register_line(
                    db,
                    r,
                    "a.kml",
                    coords,
                    station_equations=False,
                    profile_distance_basis="horizontal_chainage_m",
                    vertical_datum="synthetic datum",
                    elevation_unit="m",
                    profile_surface="existing_ground",
                    verified_profile=[
                        dict(chainage_m=0, elevation_m=100, stated_gradient_pct=2),
                        dict(chainage_m=100, elevation_m=102, stated_gradient_pct=1),
                        dict(chainage_m=200, elevation_m=99),
                    ],
                )
                f2, b = _register_line(db, r, "b.kml", [[77.4, 23.2001], [77.401, 23.2001]])
                f3, same = _register_line(db, r, "same.kml", coords)

                gis = GISValidation(db)
                self.assertEqual(gis.alignment(r, a, same, tolerance_m=1)[0]["result_status"], "match")
                self.assertEqual(gis.alignment(r, a, b, tolerance_m=2)[0]["result_status"], "difference")
                grades = gis.profile(r, a, gradient_tolerance_pct=0.1)
                self.assertEqual([x["result_status"] for x in grades], ["match", "difference"])
                self.assertAlmostEqual(grades[1]["delta"], -4)

                req = dict(
                    file_ids=[f, f2, f3],
                    ocr=False,
                    semantic=False,
                    gis_checks=[
                        dict(kind="alignment", record_id=a, other_record_id=b, tolerance=2),
                        dict(kind="gradient", record_id=a, tolerance=0.1),
                    ],
                )
                result = c.post(prefix + "/pipeline/start", headers=headers, json=req)
                self.assertEqual(result.status_code, 200, result.text)
                out = result.json()
                self.assertEqual(out["status"], "completed_with_warnings", out)
                self.assertEqual(out["counts"]["gis_checks_executed"], 2)
                self.assertEqual(out["counts"]["gis_comparisons"], 3)
                self.assertEqual(out["findings"]["created"], 2)

                repeat = c.post(prefix + "/pipeline/start", headers=headers, json=req).json()
                self.assertEqual(repeat["findings"]["created"], 0)
                self.assertEqual(repeat["findings"]["reused"], 2)

                # Fail closed on unrelated source or missing selected source file.
                other = db.create_run("Other")
                with self.assertRaises(ValueError):
                    gis.profile(other, a, gradient_tolerance_pct=0.1)
                bad = c.post(prefix + "/pipeline/start", headers=headers, json={**req, "file_ids": [f]})
                self.assertEqual(bad.status_code, 400)

    @unittest.skipUnless(_has_terrain_deps(), "optional rasterio/pyproj terrain dependencies missing")
    def test_terrain_geotiff_pipeline(self):
        import numpy as np
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin

        with tempfile.TemporaryDirectory() as tmp:
            headers, app = _setup_gis_fixture(Path(tmp))
            with TestClient(app, base_url="http://127.0.0.1") as c:
                db = app.state.db
                r = c.post("/api/runs", headers=headers, json={"project_name": "Synthetic GIS terrain fixture"}).json()["run_id"]
                prefix = f"/api/runs/{r}"
                coords = [[77.4, 23.2], [77.401, 23.2]]
                f, a = _register_line(
                    db,
                    r,
                    "a.kml",
                    coords,
                    station_equations=False,
                    profile_distance_basis="horizontal_chainage_m",
                    vertical_datum="synthetic datum",
                    elevation_unit="m",
                    profile_surface="existing_ground",
                    verified_profile=[
                        dict(chainage_m=0, elevation_m=100, stated_gradient_pct=2),
                        dict(chainage_m=100, elevation_m=102, stated_gradient_pct=1),
                        dict(chainage_m=200, elevation_m=99),
                    ],
                    terrain_samples=[
                        dict(lon=77.4001, lat=23.2009, elevation_m=100),
                        dict(lon=77.4011, lat=23.2009, elevation_m=110),
                        dict(lon=77.4001, lat=23.1999, elevation_m=100),
                        dict(lon=77.5, lat=23.2, elevation_m=100),
                    ],
                )
                f2, b = _register_line(db, r, "b.kml", [[77.4, 23.2001], [77.401, 23.2001]])
                f3, _ = _register_line(db, r, "same.kml", coords)
                with MemoryFile() as mem:
                    with mem.open(
                        driver="GTiff",
                        width=2,
                        height=2,
                        count=1,
                        dtype="float32",
                        crs="EPSG:4326",
                        transform=from_origin(77.4, 23.201, 0.001, 0.001),
                        nodata=-9999,
                    ) as ds:
                        ds.write(np.array([[100, 100], [-9999, 100]], dtype="float32"), 1)
                    data = mem.read()
                dem = _register_upload(
                    db,
                    r,
                    "ground.tif",
                    data,
                    dict(vertical_datum="synthetic datum", elevation_unit="m", surface_type="existing_ground"),
                    "processed",
                )
                gis = GISValidation(db)
                terrain = gis.terrain(r, a, dem, tolerance_m=1)
                self.assertEqual([x["result_status"] for x in terrain], ["match", "difference", "not_evaluated", "not_evaluated"])

                req = dict(
                    file_ids=[f, f2, f3, dem],
                    ocr=False,
                    semantic=False,
                    gis_checks=[
                        dict(kind="alignment", record_id=a, other_record_id=b, tolerance=2),
                        dict(kind="gradient", record_id=a, tolerance=0.1),
                        dict(kind="terrain", record_id=a, dem_file_id=dem, tolerance=1),
                    ],
                )
                result = c.post(prefix + "/pipeline/start", headers=headers, json=req)
                self.assertEqual(result.status_code, 200, result.text)
                out = result.json()
                self.assertEqual(out["status"], "completed_with_warnings", out)
                self.assertEqual(out["counts"]["gis_checks_executed"], 3)
                self.assertEqual(out["counts"]["gis_comparisons"], 7)
                self.assertEqual(out["findings"]["created"], 3)

                repeat = c.post(prefix + "/pipeline/start", headers=headers, json=req).json()
                self.assertEqual(repeat["findings"]["created"], 0)
                self.assertEqual(repeat["findings"]["reused"], 3)

                # Alter DEM bytes: the original comparison cannot be silently re-evaluated.
                (db.op.run_root(r) / "uploads/ground.tif").write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    gis.terrain(r, a, dem, tolerance_m=1)
