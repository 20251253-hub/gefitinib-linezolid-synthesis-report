import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.validate_evidence import ValidationError, validate_bundle


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_evidence.py"
RAW_BYTES = b"{}\n"


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.base = self.root / "bundle"
        self.base.mkdir()
        self.path = self.base / "evidence.json"
        self.raw = self.base / "raw.json"
        self.raw.write_bytes(RAW_BYTES)

        self.bundle = {
            "schema_version": 1,
            "target": {"name": "Synthetic target", "smiles": "*"},
            "runs": [{
                "run_id": "run-1",
                "model": "fixture-model",
                "model_version": "0",
                "status": "success",
                "source": "raw.json",
                "sha256": hashlib.sha256(RAW_BYTES).hexdigest(),
            }],
            "steps": [{
                "step_id": "step-1",
                "reactants": ["*"],
                "product": "*",
                "reaction_class": "fixture only",
            }],
            "estimates": [{
                "step_id": "step-1",
                "run_id": "run-1",
                "quantity": "yield",
                "value": 50,
                "unit": "percent",
                "evidence_kind": "prediction",
                "applicability": "supported",
                "rationale": "Synthetic applicability statement.",
                "source_locator": "fixture row 1",
            }],
            "failures": [],
        }
        self.estimate = self.bundle["estimates"][0]
        self.run = self.bundle["runs"][0]

    def write_bundle(self):
        self.path.write_text(json.dumps(self.bundle), encoding="utf-8")

    def assert_invalid(self, message):
        self.write_bundle()
        with self.assertRaisesRegex(ValidationError, message):
            validate_bundle(self.path)

    def test_valid_fixture_and_cli(self):
        self.write_bundle()
        validate_bundle(self.path)
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.path)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("local hash checks", result.stdout)

        self.raw.write_bytes(b"changed")
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.path)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("raw file hash mismatch", result.stderr)

    def test_out_of_domain_yield_is_rejected_until_suppressed(self):
        for applicability in ("out_of_domain", "unknown"):
            with self.subTest(applicability=applicability):
                self.estimate["applicability"] = applicability
                self.assert_invalid(r"applicability: numeric yield predictions require supported")
        self.estimate["value"] = None
        self.write_bundle()
        validate_bundle(self.path)

    def test_estimate_and_failure_references(self):
        for field in ("step_id", "run_id"):
            with self.subTest(field=field):
                original = self.estimate[field]
                self.estimate[field] = "wrong-id"
                self.assert_invalid(rf"estimates\[0\]\.{field}: unknown ID")
                self.estimate[field] = original
        self.bundle["failures"] = [{"run_id": "run-1", "step_id": "missing", "message": "Fixture"}]
        self.assert_invalid(r"failures\[0\]\.step_id: unknown ID")

    def test_duplicate_run_and_step_ids(self):
        for collection in ("runs", "steps"):
            with self.subTest(collection=collection):
                items = self.bundle[collection]
                items.append(items[0].copy())
                self.assert_invalid(rf"{collection}\[1\].*duplicate ID")
                items.pop()

    def test_tampered_raw_file(self):
        self.raw.write_bytes(b"changed")
        self.assert_invalid("raw file hash mismatch")

    def test_nonfinite_and_boolean_values(self):
        for value in (float("nan"), float("inf"), -float("inf"), True):
            with self.subTest(value=value):
                self.estimate["value"] = value
                self.assert_invalid("non-finite constant|expected a JSON number")
        self.estimate["value"] = 12345
        self.path.write_text(json.dumps(self.bundle).replace("12345", "1e999"), encoding="utf-8")
        with self.assertRaisesRegex(ValidationError, r"value: expected a finite number"):
            validate_bundle(self.path)

    def test_missing_value_is_allowed_for_unsupported_run(self):
        self.run.update(status="unsupported", model_version=None, source=None, sha256=None)
        self.estimate.update(applicability="out_of_domain", source_locator=None)
        self.estimate.pop("value")
        self.estimate.pop("unit")
        self.bundle["failures"] = [{
            "run_id": "run-1", "step_id": "step-1", "message": "Fixture model unsupported",
        }]
        self.write_bundle()
        validate_bundle(self.path)
        self.estimate.update(value=50, unit="percent")
        for status in ("failed", "unsupported", "not_run"):
            with self.subTest(status=status):
                self.run["status"] = status
                self.assert_invalid(r"value: numeric predictions require a successful run")

    def test_success_requires_model_version_and_local_provenance(self):
        self.run["model_version"] = None
        self.assert_invalid(r"model_version: expected nonblank text")
        self.run.update(model_version="0", source=None, sha256=None)
        self.assert_invalid(r"source: expected nonblank text")
        self.run["source"] = "raw.json"
        self.assert_invalid(r"sha256: expected nonblank text")

    def test_outside_paths_are_rejected_even_with_matching_hash(self):
        outside = self.root / "outside.json"
        outside.write_bytes(RAW_BYTES)
        for source in ("../outside.json", r"..\outside.json", outside.as_posix(), "C:/outside.json"):
            with self.subTest(source=source):
                self.run["source"] = source
                self.assert_invalid(r"source: expected a relative file path")

    def test_symlink_outside_bundle(self):
        outside = self.root / "outside.json"
        outside.write_bytes(RAW_BYTES)
        try:
            (self.base / "link.json").symlink_to(outside)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Cannot create a symlink: {error}")
        self.run["source"] = "link.json"
        self.assert_invalid(r"source: path escapes bundle directory")

    def test_yield_range_unit_and_rationale(self):
        for value in (-0.01, 100.01):
            with self.subTest(value=value):
                self.estimate["value"] = value
                self.assert_invalid("yield must be within 0 to 100 percent")
        self.estimate.update(value=100, unit="%")
        self.assert_invalid(r"unit: expected one of percent")
        self.estimate.update(unit="percent", rationale=" ")
        self.assert_invalid(r"rationale: expected nonblank text")

    def test_temperature_valid_units_and_absolute_zero(self):
        self.estimate["quantity"] = "temperature"
        for unit, boundary in (("C", -273.15), ("K", 0)):
            with self.subTest(unit=unit):
                self.estimate.update(unit=unit, value=boundary)
                self.write_bundle()
                validate_bundle(self.path)
                self.estimate["value"] = boundary - 0.01
                self.assert_invalid("temperature must be at or above absolute zero")
        self.estimate.update(unit="F", value=80)
        self.assert_invalid(r"unit: expected one of K, C")

    def test_literature_url_requires_locator_and_can_outlive_model_failure(self):
        self.run.update(status="not_run", model_version=None, source=None, sha256=None)
        self.estimate.update(evidence_kind="literature", applicability="unknown",
                             source="https://example.invalid/paper", source_locator="Table 2")
        self.write_bundle()
        validate_bundle(self.path)
        self.estimate["source_locator"] = None
        self.assert_invalid(r"source_locator: expected nonblank text")
        self.estimate.update(source_locator="Table 2", source="file:///outside.txt")
        self.assert_invalid("expected an absolute HTTP")


if __name__ == "__main__":
    unittest.main()
