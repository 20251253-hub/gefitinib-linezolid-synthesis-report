import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import predict_askcos


SCRIPT = Path(predict_askcos.__file__).resolve()
REACTION = {"target": "fixture", "step_id": "step-1", "reaction_smiles": "C.O>>CO"}


class PredictAskcosTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.out = self.base / "run"
        self.source = self.base / "source"
        self.models = self.base / "models"
        self.input = self.base / "input.json"
        self.python = self.base / "missing-worker.exe"
        self.input.write_text(json.dumps([REACTION]), encoding="utf-8")

    def options(self):
        return ["--python", str(self.python), "--source", str(self.source), "--models", str(self.models),
                "--input", str(self.input), "--out", str(self.out)]

    def cli(self, expected):
        process = subprocess.run([sys.executable, "-B", str(SCRIPT), *self.options()],
                                 capture_output=True, text=True, timeout=15)
        self.assertEqual(process.returncode, expected, (process.stdout, process.stderr))
        return process

    def read(self, name):
        return json.loads((self.out / name).read_bytes())

    def create_asset_layout(self):
        recommender = self.source / predict_askcos.SOURCE_ENTRY
        recommender.parent.mkdir(parents=True)
        recommender.touch()
        (self.models / "stage0").mkdir(parents=True)

    def test_duplicate_step_is_rejected_and_original_input_is_hashed(self):
        self.input.write_bytes(json.dumps([REACTION, dict(REACTION, step_id=" step-1 ")]).encode() + b"\n")
        self.cli(expected=1)
        process = self.read("process.json")
        self.assertEqual((process["status"], process["stage"]), ("invalid_input", "input_validation"))
        self.assertIn("duplicate target/step ID", process["error"])
        raw = self.input.read_bytes()
        self.assertEqual((self.out / "input.json").read_bytes(), raw)
        self.assertEqual(self.read("protocol.json")["input_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(set(process["artifacts"]), {"input.json", "protocol.json"})
        self.assertEqual(process["artifacts"]["input.json"],
                         {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
        self.assertFalse((self.out / "results.json").exists())

    def test_invalid_reaction_syntax_is_rejected_before_worker(self):
        for index, reaction in enumerate(("C>O>CO", "C.>>CO", "C>>", "C C>>CO", "C.C.C.C.C.C>>CO")):
            with self.subTest(reaction=reaction):
                self.out = self.base / f"invalid-{index}"
                self.input.write_text(json.dumps([dict(REACTION, reaction_smiles=reaction)]), encoding="utf-8")
                self.cli(expected=1)
                self.assertEqual(self.read("process.json")["status"], "invalid_input")
                self.assertFalse((self.out / "stdout.log").exists())

    def test_missing_assets_and_bad_worker_launch_leave_diagnostics(self):
        self.cli(expected=1)
        self.assertEqual(self.read("process.json")["stage"], "asset_validation")
        self.assertIn("--source", self.read("process.json")["error"])
        self.create_asset_layout()
        self.out = self.base / "launch-error"
        self.input.write_text(json.dumps([REACTION, dict(REACTION, target="other")]), encoding="utf-8")
        self.cli(expected=1)
        self.assertEqual(self.read("process.json")["stage"], "worker_launch")
        self.assertEqual(self.read("protocol.json")["input_count"], 2)
        self.assertTrue((self.out / "stderr.log").is_file())

    def test_existing_output_is_untouched(self):
        self.out.mkdir()
        sentinel = self.out / "sentinel"
        sentinel.write_bytes(b"previous run")
        process = self.cli(expected=2)
        self.assertIn("cannot create new output directory", process.stderr)
        self.assertEqual(list(self.out.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"previous run")

    def test_worker_timeout_is_bounded_and_recorded(self):
        self.create_asset_layout()
        with (
            patch.object(predict_askcos.subprocess, "Popen") as spawn,
            patch.object(predict_askcos, "stop_worker") as stop,
        ):
            worker = spawn.return_value
            worker.wait.side_effect = subprocess.TimeoutExpired("worker", 240)
            worker.returncode = 1
            self.assertEqual(predict_askcos.main(self.options()), 1)
        worker.wait.assert_called_once_with(timeout=240)
        self.assertIs(stop.call_args.args[0], worker)
        process = self.read("process.json")
        self.assertEqual(process["status"], "timeout")
        self.assertEqual(set(process["artifacts"]), {"input.json", "protocol.json", "stdout.log", "stderr.log"})
        self.assertEqual(self.read("protocol.json")["timeout_seconds"], 240)

    def test_final_process_binds_exact_output_bytes_and_exposes_same_size_tampering(self):
        self.create_asset_layout()
        worker_files = {
            "input-audit.json": b"[]\n", "results.json": b'[{"status":"success"}]\n',
            "manifest.json": b'{"source_files":{}}\n', "asset-manifest.json": b'{"model_files":{}}\n',
            "worker-result.json": b'{"status":"completed"}\n',
            "stdout.log": b"worker output\r\n", "stderr.log": b"",
        }

        def finish_worker(args, out):
            self.assertFalse((out / "process.json").exists())
            for name, content in worker_files.items():
                (out / name).write_bytes(content)
            (out / "results.json.tmp").write_bytes(b"partial write")
            return {"status": "completed", "returncode": 0}

        with patch.object(predict_askcos, "supervise", side_effect=finish_worker):
            self.assertEqual(predict_askcos.main(self.options()), 0)

        recorded = self.read("process.json")["artifacts"]
        self.assertEqual(set(recorded), set(worker_files) | {"input.json", "protocol.json"})
        for name, expected in recorded.items():
            data = (self.out / name).read_bytes()
            self.assertEqual(expected, {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
        results = self.out / "results.json"
        modified = results.read_bytes().replace(b"success", b"changed")
        results.write_bytes(modified)
        committed = self.read("process.json")["artifacts"]["results.json"]
        self.assertEqual(committed["bytes"], len(modified))
        self.assertNotEqual(committed["sha256"], hashlib.sha256(modified).hexdigest())

    def test_timeout_with_unconfirmed_worker_exit_leaves_no_artifact_commit(self):
        self.create_asset_layout()
        with (
            patch.object(predict_askcos.subprocess, "Popen") as spawn,
            patch.object(predict_askcos, "stop_worker", side_effect=OSError("cannot terminate worker")),
        ):
            worker = spawn.return_value
            worker.wait.side_effect = subprocess.TimeoutExpired("worker", 240)
            worker.returncode = None
            self.assertEqual(predict_askcos.main(self.options()), 1)
        process = self.read("process.json")
        self.assertEqual(process["status"], "timeout")
        self.assertEqual(process["termination_error"], "cannot terminate worker")
        self.assertEqual(process["artifacts"], {})

    def test_fingerprints_use_the_configured_checkpoints_and_variable_files(self):
        self.create_asset_layout()
        config = SimpleNamespace(reagents_path=self.models / "stage0" / "encoder.json")
        config.reagents_path.write_bytes(b"encoder")
        for field in ("reagents_model_path", "temperature_model_path",
                      "reagent_quantity_model_path", "reactant_quantity_model_path"):
            model = self.models / field
            variables = model / "variables"
            variables.mkdir(parents=True)
            (model / "saved_model.pb").write_bytes(b"saved model")
            (variables / "variables.index").write_bytes(b"index")
            (variables / "variables.data-00000-of-00001").write_bytes(b"model variables")
            setattr(config, field, model)
        (self.models / "unrelated.bin").touch()
        inventory = predict_askcos.model_assets(self.models, config)
        self.assertEqual(len(inventory), 13)
        self.assertEqual(inventory["stage0/encoder.json"]["sha256"], hashlib.sha256(b"encoder").hexdigest())
        self.assertEqual(inventory["reagents_model_path/variables/variables.data-00000-of-00001"]["bytes"], 15)
        (config.temperature_model_path / "saved_model.pb").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "Missing SavedModel file"):
            predict_askcos.model_assets(self.models, config)


if __name__ == "__main__":
    unittest.main()
