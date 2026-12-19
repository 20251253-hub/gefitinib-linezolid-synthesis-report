import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from scripts import predict_yield


SCRIPT = Path(predict_yield.__file__).resolve()
ROW = {"target": "fixture", "step_id": "root.r0", "reaction_smiles": "CO.C>>COC"}


class YieldAdapterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.checkpoint = self.root / "checkpoint"
        self.out = self.root / "run"
        self.source = self.root / "source.json"

    def invoke(self, data):
        self.source.write_bytes(data)
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--python", str(self.root / "unavailable-python"),
                               "--input", str(self.source), "--checkpoint", str(self.checkpoint), "--out", str(self.out)],
                              capture_output=True, text=True, timeout=20)

    def manifest(self):
        return json.loads((self.out / "manifest.json").read_bytes())

    def test_invalid_json_preserves_exact_input_and_failure_before_worker(self):
        malformed = b'[{"target": "x"'
        self.assertEqual(self.invoke(malformed).returncode, 1)
        manifest = self.manifest()
        self.assertEqual((manifest["status"], manifest["error"]["code"]), ("failed", "invalid_input"))
        self.assertEqual((self.out / "input.json").read_bytes(), malformed)
        self.assertEqual(manifest["artifacts"]["input.json"]["sha256"], hashlib.sha256(malformed).hexdigest())
        self.assertFalse((self.out / "stdout.log").exists())

    def test_reaction_field_rejects_agents_and_empty_components(self):
        for reaction in ("CO>O>COC", "CO.>>COC", "CO>>", "CO.C>>COC extra"):
            with self.subTest(reaction=reaction):
                with self.assertRaises(predict_yield.RunError) as error:
                    predict_yield.validate_inputs([dict(ROW, reaction_smiles=reaction)])
                self.assertEqual(error.exception.code, "invalid_reaction_format")

    def test_repeat_step_ids_allowed_only_across_targets(self):
        second = dict(ROW, target="different")
        self.assertEqual(predict_yield.validate_inputs([ROW, second]), [ROW, second])
        with self.assertRaises(predict_yield.RunError) as error:
            predict_yield.validate_inputs([ROW, ROW])
        self.assertEqual(error.exception.code, "duplicate_step")

    def test_uncalibrated_checkpoint_never_reaches_worker_or_scaling(self):
        self.checkpoint.mkdir()
        (self.checkpoint / "pytorch_model.bin").write_bytes(b"unverified weights")
        self.assertEqual(self.invoke(json.dumps([ROW]).encode()).returncode, 1)
        self.assertEqual(self.manifest()["error"]["code"], "checkpoint_hash_mismatch")
        for name in ("protocol.json", "raw-predictions.json", "stderr.log"):
            self.assertFalse((self.out / name).exists())

    def test_existing_output_is_preserved(self):
        self.out.mkdir()
        previous = self.out / "manifest.json"
        previous.write_bytes(b"original")
        self.assertEqual(self.invoke(b"[]").returncode, 2)
        self.assertEqual(previous.read_bytes(), b"original")

    def test_tokenizer_rejections_never_call_inference(self):
        for pieces, ids, reaction, expected in (
            (["C", ">>", "O"], [1, 2, 3], "C^>>O", "token_coverage"),
            (["[Xe]", ">>", "O"], [0, 2, 3], "[Xe]>>O", "out_of_vocabulary"),
            (["C"] * 299 + [">>", "C"], [1] * 301, "C" * 299 + ">>C", "sequence_too_long"),
        ):
            with self.subTest(expected=expected):
                tokenizer = Mock(tokenize=Mock(return_value=pieces), convert_tokens_to_ids=Mock(return_value=ids), unk_token_id=0)
                inference = Mock()
                result = predict_yield.predict_row(dict(ROW, reaction_smiles=reaction),
                                                   SimpleNamespace(tokenizer=tokenizer, predict=inference))
                inference.assert_not_called()
                self.assertEqual((result["status"], result["error"]["code"]), ("failed", expected))
                self.assertIsNone(result["validated_yield_percent"])
                self.assertNotIn("diagnostic", result)

    def test_numeric_output_is_exploratory_and_unclipped(self):
        tokens = ["C", "O", ".", "C", ">>", "C", "O", "C"]
        tokenizer = Mock(tokenize=Mock(return_value=tokens), convert_tokens_to_ids=Mock(return_value=[1] * 8), unk_token_id=0)
        inference = Mock(return_value=(2.0, None))
        result = predict_yield.predict_row(ROW, SimpleNamespace(tokenizer=tokenizer, predict=inference))
        inference.assert_called_once_with(["CO.C>>COC"])
        self.assertEqual((result["status"], result["applicability"], result["token_count_with_special_tokens"]),
                         ("exploratory", "unknown", 10))
        self.assertIsNone(result["validated_yield_percent"])
        self.assertAlmostEqual(result["diagnostic"]["unclipped_model_percent"], 110.14097314259189)
        self.assertIs(result["diagnostic"]["outside_0_to_100"], True)
