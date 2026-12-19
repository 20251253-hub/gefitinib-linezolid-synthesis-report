import hashlib
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import prepare_resolution_context, resolve_target

PROJECT = Path(__file__).resolve().parents[1]
HAS_RDKIT = find_spec("rdkit") is not None


class ResolutionContextTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.run = self.base / "resolution"
        self.record = self.run / "resolution.json"
        self.context = self.base / "context"
        self.figures = self.base / "figures"
        self.job = self.base / "job"

    def resolve(self, *args):
        self.assertEqual(resolve_target.main([*args, "--out", str(self.run)]), 1)
        return self.load(self.record)

    @staticmethod
    def load(path):
        return json.loads(path.read_bytes())

    def invoke(self, script, *args):
        completed = subprocess.run([sys.executable, "-B", str(PROJECT / "scripts" / script), *map(str, args)],
                                   cwd=PROJECT, capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stdout

    def ambiguous(self):
        bodies = (
            b'{"IdentifierList":{"CID":[32,19]}}',
            b'{"PropertyTable":{"Properties":[{"CID":19},{"CID":32}]}}',
        )

        def fetch(url):
            body = bodies[0] if "/name/" in url else bodies[1]
            return resolve_target.HttpResponse(200, url, {}, body)

        with patch.object(resolve_target, "timed_http", side_effect=fetch):
            record = self.resolve("--name", " example alias ")
        self.assertEqual(record["status"], "ambiguous")
        self.assertEqual(record["returned_cids"], [32, 19])
        self.assertEqual([candidate["cid"] for candidate in record["candidates"]], [19, 32])
        return record

    def verify_diagnostic_job(self, context_path, record):
        context = self.load(context_path)
        self.assertEqual(context["target_resolution"], record)
        self.assertEqual(context["errors"], [])
        self.assertIsNone(context["target"]["validated"])
        self.assertIsNone(context["route_run"])
        self.assertIsNone(context["selected_route"])
        for status in (context["route_status"], context["condition_run"]["status"], context["yield_run"]["status"]):
            self.assertEqual(status, "not_run")
        self.assertIsNone(context["yield_run"]["value"])

        self.invoke("render_context.py", "--context", context_path, "--out", self.figures)
        figures = self.load(self.figures / "manifest.json")
        self.assertIsNone(figures["target"])
        self.assertEqual(figures["steps"], [])
        self.assertEqual(figures["outputs"], {})
        self.assertEqual(set(self.figures.iterdir()), {self.figures / "manifest.json"})

        self.invoke("prepare_solar_job.py", "--context", context_path, "--figures", self.figures,
                    "--skill", PROJECT / "skills/synthesis-report/SKILL.md", "--out", self.job)
        manifest = self.load(self.job / "job-manifest.json")
        self.assertEqual(manifest["job_mode"], "diagnostic_only")
        self.assertEqual(manifest["evidence_status"], "unavailable")
        self.assertIsNone(manifest["evidence"])
        self.assertFalse((self.job / "context/evidence.json").exists())
        self.assertFalse((self.job / "report.md").exists())
        self.assertEqual(json.loads(self.invoke("verify_solar_inputs.py", "--job", self.job))["status"], "verified")

        names = ["resolution.json", *(response["raw_file"] for response in record["responses"] if "raw_file" in response)]
        self.assertEqual(set(context["raw_artifacts"]["resolution"]), set(names))
        for name in names:
            original = (self.run / name).read_bytes()
            path = f"raw/resolution/{name}"
            fingerprint = {"sha256": hashlib.sha256(original).hexdigest(), "bytes": len(original)}
            self.assertEqual(context["raw_artifacts"]["resolution"][name], {"source": path, **fingerprint})
            self.assertEqual((self.context / path).read_bytes(), original)
            self.assertEqual((self.job / "context" / path).read_bytes(), original)
            self.assertEqual(manifest["files"]["context/" + path], fingerprint)

    @unittest.skipUnless(HAS_RDKIT, "RDKit is required for rendering")
    def test_offline_invalid_smiles_to_verified_diagnostic_job(self):
        with patch.object(resolve_target, "timed_http", side_effect=AssertionError("unexpected HTTP")):
            record = self.resolve("--smiles", "  C(  ")
        self.assertEqual(record["failure"]["code"], "invalid_smiles")
        self.assertEqual(record["query"]["value"], "  C(  ")
        self.invoke("prepare_resolution_context.py", "--resolution-run", self.run, "--out", self.context)
        self.verify_diagnostic_job(self.context / "solar-context.json", record)

    @unittest.skipUnless(HAS_RDKIT, "RDKit is required for rendering")
    def test_ambiguous_lookup_keeps_candidates_and_verified_raw_http(self):
        record = self.ambiguous()
        (self.run / "unrelated.txt").write_text("ignore", encoding="utf-8")
        path = prepare_resolution_context.prepare(self.run, self.context)
        self.verify_diagnostic_job(path, record)
        second_context = self.base / "second-context"
        self.assertEqual(prepare_resolution_context.prepare(self.run, second_context).read_bytes(), path.read_bytes())

    @unittest.skipUnless(HAS_RDKIT, "RDKit is required for route input validation and rendering")
    def test_explicit_invalid_smiles_route_run_to_unmerged_diagnostic_job(self):
        route = self.base / "route"
        raw_smiles = "  C(  "
        completed = subprocess.run(
            [sys.executable, "-B", str(PROJECT / "scripts/predict_route.py"), "--smiles", raw_smiles,
             "--assets", str(self.base / "absent-assets"), "--out", str(route)],
            cwd=PROJECT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(completed.returncode, 1, completed.stderr)
        result = self.load(route / "result.json")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["stage"], "input_validation")
        self.assertEqual(result["error"]["code"], "invalid_smiles")
        self.assertNotIn("assets.json", result["artifacts"])

        self.invoke("build_report_context.py", "--route-run", route, "--out", self.context)
        context_path = self.context / "solar-context.json"
        self.assertEqual(self.load(context_path)["target"]["submitted_smiles"], raw_smiles)
        self.invoke("render_context.py", "--context", context_path, "--out", self.figures)
        self.invoke("prepare_solar_job.py", "--context", context_path, "--figures", self.figures,
                    "--skill", PROJECT / "skills/synthesis-report/SKILL.md", "--out", self.job)
        self.assertEqual(self.load(self.job / "job-manifest.json")["job_mode"], "diagnostic_only")
        self.assertEqual(json.loads(self.invoke("verify_solar_inputs.py", "--job", self.job))["status"], "verified")

    def test_unverified_and_timeout_without_a_body(self):
        with patch.object(resolve_target, "check_structure", return_value={"status": "unavailable"}):
            unverified = self.resolve("--smiles", "CCO")
        context = self.load(prepare_resolution_context.prepare(self.run, self.context))
        self.assertEqual(context["target_resolution"], unverified)
        self.assertEqual(unverified["status"], "unverified")
        self.assertIsNone(context["target"]["validated"])

        self.run = self.base / "timeout"
        self.record = self.run / "resolution.json"
        with patch.object(resolve_target, "timed_http",
                          side_effect=resolve_target.ResolutionError("request_timeout", "No response before timeout.")):
            timed_out = self.resolve("--cid", "19")
        context = self.load(prepare_resolution_context.prepare(self.run, self.base / "timeout-context"))
        self.assertEqual(context["target_resolution"], timed_out)
        self.assertEqual(timed_out["failure"]["code"], "request_timeout")
        self.assertEqual(set(context["raw_artifacts"]["resolution"]), {"resolution.json"})

    def test_rejects_wrong_capture_paths_and_unbound_metadata(self):
        record = self.ambiguous()
        for raw_file in ("../http-01.body", str(self.run / "http-01.body"), "HTTP-01.body", "http-02.body", None):
            with self.subTest(raw_file=raw_file):
                attempt = record["responses"][0]
                if raw_file is None:
                    del attempt["raw_file"]
                else:
                    attempt["raw_file"] = raw_file
                self.record.write_text(json.dumps(record), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "http-01.body|missing its raw_file"):
                    prepare_resolution_context.prepare(self.run, self.context)
                self.assertFalse(self.context.exists())

    def test_rejects_missing_or_changed_capture(self):
        self.ambiguous()
        body = self.run / "http-01.body"
        original = body.read_bytes()
        body.write_bytes(b"x" * len(original))
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            prepare_resolution_context.prepare(self.run, self.context)
        body.write_bytes(original)
        record = self.load(self.record)
        record["responses"][0]["bytes"] += 1
        self.record.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "byte count mismatch"):
            prepare_resolution_context.prepare(self.run, self.context)
        body.unlink()
        with self.assertRaises(FileNotFoundError):
            prepare_resolution_context.prepare(self.run, self.context)
        self.assertFalse(self.context.exists())

    def test_rejects_linked_capture(self):
        self.ambiguous()
        body = self.run / "http-01.body"
        outside = self.base / body.name
        body.rename(outside)
        try:
            body.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"Symlinks unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "Symlink or reparse point"):
            prepare_resolution_context.prepare(self.run, self.context)
        self.assertFalse(self.context.exists())

    def test_rejects_running_resolved_and_selected_records(self):
        record = self.ambiguous()
        for changes in ({"status": "running"}, {"status": "resolved", "handoff_ready": True},
                        {"selected": record["candidates"][0]}):
            with self.subTest(changes=changes):
                self.record.write_text(json.dumps({**record, **changes}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "no ready handoff or selected candidate"):
                    prepare_resolution_context.prepare(self.run, self.context)
                self.assertFalse(self.context.exists())


if __name__ == "__main__":
    unittest.main()
