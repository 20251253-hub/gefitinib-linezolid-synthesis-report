from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_solar_inputs.py"
MANIFEST = "job-manifest.json"
SKILL = "skills/synthesis-report/SKILL.md"
SKILL_BYTES = b"# Skill\n"


def fingerprint(data):
    return {"bytes": len(data), "sha256": sha256(data).hexdigest()}


class VerifySolarInputsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name)
        self.job = self.workspace / "job"
        self.job.mkdir()

    def make_job(self, combined=False):
        job_format = "combined-solar-report-job" if combined else "solar-report-job"
        files = {"task.md": b"# Root task\n"}
        if combined:
            for target in ("first", "second"):
                prefix = f"targets/{target}/"
                files[prefix + SKILL] = SKILL_BYTES
                files[prefix + MANIFEST] = b"{}\n"
                files[prefix + "task.md"] = b"# Child task\n"
        else:
            files[SKILL] = SKILL_BYTES
        for name, data in files.items():
            path = self.job / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        manifest = {
            "format": job_format, "schema_version": 1, "status": "prepared",
            "skill": f"targets/first/{SKILL}" if combined else SKILL,
            "files": {name: fingerprint(data) for name, data in files.items()},
        }
        self.write_manifest(manifest)
        return manifest

    def write_manifest(self, manifest):
        (self.job / MANIFEST).write_bytes(json.dumps(manifest).encode("utf-8"))

    def invoke(self, job=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--job", str(self.job if job is None else job)],
            cwd=self.workspace, capture_output=True, text=True, check=False,
        )

    def assert_rejected(self, message, job=None):
        result = self.invoke(job)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def assert_verified(self, count, job=None):
        result = self.invoke(job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "status": "verified", "verified_files": count,
            "skill_sha256": sha256(SKILL_BYTES).hexdigest(),
        })

    def test_valid_single_job_leaves_inputs_and_existing_report_intact(self):
        manifest = self.make_job()
        report = self.job / "report.md"
        report.write_bytes(b"existing report")
        before = {p: p.read_bytes() for p in self.job.rglob("*") if p.is_file()}
        self.assert_verified(len(manifest["files"]), self.job.name)
        self.assertEqual(before, {p: p.read_bytes() for p in self.job.rglob("*") if p.is_file()})

    def test_valid_combined_job_checks_the_root_inventory(self):
        manifest = self.make_job(combined=True)
        self.assert_verified(len(manifest["files"]))
        (self.job / "targets/second/job-manifest.json").write_bytes(b"[]\n")
        self.assert_rejected("targets/second/job-manifest.json: SHA-256 mismatch")

    def test_rejects_same_size_mutation(self):
        self.make_job()
        (self.job / SKILL).write_bytes(b"# Other\n")
        self.assert_rejected("SHA-256 mismatch")

    def test_rejects_size_change_and_missing_file(self):
        self.make_job()
        task = self.job / "task.md"
        task.write_bytes(b"longer replacement for the task")
        self.assert_rejected("task.md: byte count mismatch")
        task.unlink()
        self.assert_rejected("task.md")

    def test_rejects_traversal_and_absolute_paths_even_when_hashes_match(self):
        manifest = self.make_job()
        outside = self.workspace / "outside.txt"
        outside.write_bytes(b"outside")
        for name in ("../outside.txt", "context/../task.md", outside.as_posix(),
                     r"folder\task.md", "NUL.txt"):
            with self.subTest(name=name):
                tampered = {**manifest, "files": {
                    **manifest["files"], name: fingerprint(outside.read_bytes()),
                }}
                self.write_manifest(tampered)
                self.assert_rejected("Unsafe")

    def test_rejects_symlinked_files_directories_and_manifest(self):
        self.make_job()
        outside = self.workspace / "task-copy.md"
        outside.write_bytes((self.job / "task.md").read_bytes())
        link = self.job / "linked-file.md"
        try:
            link.symlink_to(outside)
        except OSError:
            self.skipTest("This host does not allow creating symlinks")
        manifest = json.loads((self.job / MANIFEST).read_bytes())
        manifest["files"]["linked-file.md"] = fingerprint(outside.read_bytes())
        self.write_manifest(manifest)
        self.assert_rejected("Symlink or reparse point")
        alias = self.workspace / "job-link"
        alias.symlink_to(self.job, target_is_directory=True)
        self.assert_rejected("Symlink or reparse point", alias)
        real_manifest = self.job / MANIFEST
        alternate = self.job / "manifest-copy.json"
        real_manifest.rename(alternate)
        real_manifest.symlink_to(alternate)
        self.assert_rejected("Symlink or reparse point")

    @unittest.skipUnless(sys.platform == "win32", "Windows directory junction")
    def test_rejects_windows_junction_without_requiring_symlink_privilege(self):
        from _winapi import CreateJunction

        self.make_job()
        alias = self.workspace / "job-junction"
        CreateJunction(str(self.job), str(alias))
        self.assert_rejected("Symlink or reparse point", alias)

    def test_rejects_duplicate_keys_and_invalid_fingerprints(self):
        manifest = self.make_job()
        manifest_path = self.job / MANIFEST
        manifest_path.write_bytes(b'{"format":"solar-report-job","format":"solar-report-job"}')
        self.assert_rejected("Duplicate JSON field")
        manifest["files"]["task.md"]["bytes"] = True
        self.write_manifest(manifest)
        self.assert_rejected("invalid byte count")
        manifest["files"]["task.md"] = {"bytes": 12, "sha256": "invalid"}
        self.write_manifest(manifest)
        self.assert_rejected("invalid SHA-256")


if __name__ == "__main__":
    unittest.main()
