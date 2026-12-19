import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import prepare_solar_job


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prepare_combined_solar_job.py"
MANIFEST = "job-manifest.json"


def write_json(path, value):
    path.write_bytes(json.dumps(value).encode("utf-8") + b"\r\n")


def fingerprint(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def file_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


class CombinedSolarJobTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / "new parent" / "combined"
        skill = self.root / "project/skills/synthesis-report/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_bytes(b"Read `../../references/report-export.md`.\r\n")
        guide = self.root / "project/references/report-export.md"
        guide.parent.mkdir()
        guide.write_bytes(b"Export guidance\r\n")
        self.jobs = {
            "gefitinib": self.make_source_job("gefitinib", "CC", skill),
            "linezolid": self.make_source_job("linezolid", "CO", skill),
        }

    def make_source_job(self, name, smiles, skill):
        inputs = self.root / name
        inputs.mkdir()
        figures = inputs / "rendered"
        figures.mkdir()
        outputs = {}
        for filename in ("step-01.png", "target.png", "target.sdf"):
            data = f"{name}: {filename}".encode("utf-8")
            (figures / filename).write_bytes(data)
            outputs[filename] = fingerprint(data)["sha256"]
        step = {"step_id": "step-01", "reactants": ["C"], "product": smiles}
        route_step = dict(step, forward_order=1, depends_on=[])
        context = inputs / "solar-context.json"
        write_json(context, {
            "format": "solar-report-context", "schema_version": 1, "errors": [],
            "target": {"validated": {"canonical_isomeric_smiles": smiles, "inchi_key": name}},
            "selected_route": {"steps": [route_step]}, "raw_artifacts": {},
            "evidence_bundle": {"status": "validated", "path": "evidence.json"},
        })
        write_json(inputs / "evidence.json", {
            "schema_version": 1, "target": {"name": name, "smiles": smiles},
            "runs": [{"run_id": "yield", "model": "fixture", "model_version": None,
                      "status": "not_run", "source": None, "sha256": None}],
            "steps": [dict(step, reaction_class="unclassified")], "failures": [],
            "estimates": [{"step_id": "step-01", "run_id": "yield", "quantity": "yield",
                           "evidence_kind": "prediction", "applicability": "unknown",
                           "rationale": "No validated yield", "source_locator": None, "value": None}],
        })
        write_json(figures / "manifest.json", {
            "context_sha256": fingerprint(context.read_bytes())["sha256"],
            "target": {"image": "target.png", "sdf": "target.sdf", "inchikey": name},
            "steps": [dict(route_step, image="step-01.png")], "outputs": outputs,
        })
        note = inputs / "research=notes.md"
        note.write_bytes(b"Exploratory observations\r\n")
        job = inputs / "single-job"
        prepare_solar_job.prepare(context, figures, skill, [note], job)
        # Also exercise exact preservation of the manifest's serialized bytes.
        path = job / MANIFEST
        write_json(path, json.loads(path.read_bytes()))
        return job

    def manifest(self, slug="linezolid"):
        return json.loads((self.jobs[slug] / MANIFEST).read_bytes())

    def save_manifest(self, manifest, slug="linezolid"):
        write_json(self.jobs[slug] / MANIFEST, manifest)

    def cli(self, jobs=None, expected=0):
        command = [sys.executable, "-B", str(SCRIPT), "--out", str(self.out)]
        for job in jobs if jobs is not None else [f"{slug}={path}" for slug, path in self.jobs.items()]:
            command.extend(["--job", job])
        result = subprocess.run(command, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))
        return result

    def assert_rejected(self, reason, jobs=None):
        self.assertIn(reason, self.cli(jobs, expected=1).stderr)
        self.assertFalse(self.out.exists())

    def test_copies_only_declared_bytes_and_namespaces_the_report(self):
        for root in self.jobs.values():
            (root / "unlisted.txt").write_bytes(b"stays at source")
        before = {slug: file_bytes(root) for slug, root in self.jobs.items()}
        self.assertEqual(Path(self.cli().stdout.strip()), self.out / MANIFEST)
        manifest = json.loads((self.out / MANIFEST).read_bytes())
        self.assertEqual(manifest["format"], "combined-solar-report-job")
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["status"], "prepared")
        self.assertEqual(manifest["requested_model"], "Solar Pro 4")
        self.assertEqual(manifest["max_pdf_pages"], 20)
        self.assertEqual(manifest["requested_output"], "report.md")
        self.assertEqual(list(manifest["targets"]), list(self.jobs))

        actual = file_bytes(self.out)
        expected = {"task.md", MANIFEST}
        for slug, root in self.jobs.items():
            child = self.manifest(slug)
            entry = manifest["targets"][slug]
            for name in [MANIFEST, *child["files"]]:
                scoped = f"targets/{slug}/{name}"
                expected.add(scoped)
                self.assertEqual(actual[scoped], before[slug][name])
            evidence = json.loads(actual[entry["evidence"]])
            self.assertEqual(evidence["steps"][0]["step_id"], "step-01")
            self.assertIsNone(evidence["estimates"][0]["value"])
            self.assertEqual(file_bytes(root), before[slug])
        self.assertEqual(set(actual), expected)
        self.assertEqual(manifest["files"], {name: fingerprint(actual[name]) for name in expected - {MANIFEST}})
        self.assertEqual(manifest["skill"], manifest["targets"]["gefitinib"]["skill"])
        task = actual["task.md"].decode("utf-8")
        for phrase in ("actual Solar Pro 4", "at most 20 pages total", "including references",
                       "Exactly 20 pages is allowed", "report.md", "natural Korean", "<slug>:<step-id>",
                       "targets/<slug>/figures/<image>", "validated yield values null", "sensitivity analysis",
                       "targets/gefitinib/context/evidence.json", "targets/linezolid/context/solar-context.json"):
            self.assertIn(phrase, task)

    def test_rejects_size_hash_and_missing_file_tampering(self):
        path = self.jobs["linezolid"] / "figures/step-01.png"
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        self.assert_rejected("byte count mismatch")
        path.write_bytes(b"x" * len(original))
        self.assert_rejected("SHA-256 mismatch")
        path.unlink()
        self.assert_rejected("step-01.png")
        self.assertFalse(self.out.parent.exists())
        self.assertEqual(list(self.root.glob(".combined-solar-job-*")), [])

    def test_rejects_validly_hashed_skill_with_different_bytes(self):
        manifest = self.manifest()
        name = manifest["skill"]
        path = self.jobs["linezolid"] / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        manifest["files"][name] = fingerprint(path.read_bytes())
        self.save_manifest(manifest)
        self.assert_rejected("Canonical skill bytes differ")

    def test_rejects_ineligible_job_or_invalid_manifest(self):
        for change, error in (
            ({"job_mode": "diagnostic_only"}, "prepared report job with validated evidence"),
            ({"evidence_status": "unavailable"}, "prepared report job with validated evidence"),
            ({"status": "failed"}, "prepared report job with validated evidence"),
            ({"schema_version": True}, "solar-report-job version 1"),
            ({"evidence": "context/other.json"}, "canonical evidence path"),
        ):
            with self.subTest(change=change):
                self.save_manifest(dict(self.manifest("gefitinib"), **change))
                self.assert_rejected(error)
        manifest = self.manifest("gefitinib")
        del manifest["files"][manifest["evidence"]]
        self.save_manifest(manifest)
        self.assert_rejected("Missing declared job file")
        path = self.jobs["linezolid"] / MANIFEST
        path.write_bytes(b'{"files": {}, "files": {}}')
        self.assert_rejected("Duplicate JSON field")

    def test_rejects_traversal_and_case_collisions_in_inventory(self):
        for path, error in (
            ("../secret.json", "Unsafe relative path"),
            ("figures/../../secret.json", "Unsafe relative path"),
            ("/secret.json", "Unsafe relative path"),
            ("figures\\secret.json", "Unsafe relative path"),
            ("figures/C:secret.json", "Unsafe relative path"),
            ("figures/AUX.txt", "Unsafe relative path"),
            ("Figures/other.png", "Duplicate path with different casing"),
        ):
            with self.subTest(path=path):
                manifest = self.manifest("gefitinib")
                manifest["files"][path] = fingerprint(b"")
                self.save_manifest(manifest)
                self.assert_rejected(error)

    def test_requires_unique_safe_targets_and_distinct_jobs(self):
        first, second = self.jobs.values()
        for pair, error in (
            ([f"one={first}"], "at least two"),
            ([f"one={first}", f"one={second}"], "Duplicate target slug"),
            ([f"one={first}", f"two={first}"], "Duplicate source job directory"),
            ([f"one={first}", f"../escape={second}"], "Unsafe target slug"),
            ([f"one={first}", f"con={second}"], "Unsafe target slug"),
            ([f"one={first}", f"Two={second}"], "Unsafe target slug"),
        ):
            with self.subTest(pair=pair):
                self.assert_rejected(error, pair)

    def test_preserves_existing_output_and_rejects_output_inside_source(self):
        self.out.mkdir(parents=True)
        sentinel = self.out / "untouched.txt"
        sentinel.write_bytes(b"keep")
        self.assertIn("Output directory already exists", self.cli(expected=1).stderr)
        self.assertEqual(file_bytes(self.out), {sentinel.name: b"keep"})
        self.out = self.jobs["linezolid"] / "nested/result"
        self.assert_rejected("outside every source job")
        self.assertFalse(self.out.parent.exists())

    def directory_link(self, link, target):
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                self.skipTest("Cannot create directory links")
            result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                                    capture_output=True, timeout=10)
            if result.returncode:
                self.skipTest("Cannot create Windows junctions")

    def test_rejects_source_root_link_and_link_inside_source(self):
        job = self.jobs["linezolid"]
        alias = self.root / "source-alias"
        self.directory_link(alias, job)
        self.assert_rejected("Symlink or reparse point", [f"one={self.jobs['gefitinib']}", f"two={alias}"])
        # Link to an in-bundle directory so a containment check alone would accept it.
        figures = job / "figures"
        moved = job / "original-figures"
        figures.rename(moved)
        self.directory_link(figures, moved)
        self.assert_rejected("Symlink or reparse point")

    def test_rejects_output_link_ancestor(self):
        destination = self.root / "actual-parent"
        destination.mkdir()
        parent_link = self.root / "parent-link"
        self.directory_link(parent_link, destination)
        self.out = parent_link / "nested" / "combined"
        self.assert_rejected("Symlink or reparse point")
        self.assertEqual(list(destination.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
