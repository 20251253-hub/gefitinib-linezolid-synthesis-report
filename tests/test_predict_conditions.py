import unittest
from argparse import Namespace
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from scripts.predict_conditions import audit_inputs, finish, parent, SUCCESS_ARTIFACTS, validate_inputs


class FixtureTokenizer:
    unk_token_id = 0

    def tokenize(self, reaction):
        return {
            "C.O>>CO": ["C", ".", "O", ">>", "C", "O"],
            "C[13CH2]O>>CO": ["C", "[13CH2]", "O", ">>", "C", "O"],
            "C?O>>CO": ["C", "O", ">>", "C", "O"],
            "CCC>>CCC": ["C", "C", "C", ">>", "C", "C", "C"],
        }[reaction]

    def convert_tokens_to_ids(self, tokens):
        return [0 if token == "[13CH2]" else 1 for token in tokens]

    def num_special_tokens_to_add(self, pair):
        return 2

class ConditionInputTests(unittest.TestCase):
    def test_duplicate_steps_and_supplied_agents_rejected(self):
        row={'target':'x','step_id':'a','reaction_smiles':'C.O>>CO'}
        with self.assertRaises(ValueError): validate_inputs([row,row])
        with self.assertRaises(ValueError): validate_inputs([dict(row,reaction_smiles='C>O>CO')])

    def test_same_step_name_on_different_targets_is_not_lost(self):
        row={'target':'x','step_id':'a','reaction_smiles':'C.O>>CO'}
        validate_inputs([row,dict(row,target='y')])

    def test_invalid_schema(self):
        for rows in [[],None,[{}],[{'target':'x','step_id':'a','reaction_smiles':'>>CO'}]]:
            with self.assertRaises(ValueError): validate_inputs(rows)

    def test_audit_retains_occurrences_and_rejects_tokenization_failures(self):
        raw = ["C.O>>CO", "O.C>>CO", "C[13CH2]O>>CO", "C?O>>CO", "CCC>>CCC", "invalid"]
        inputs = [{"target": "fixture", "step_id": str(i), "reaction_smiles": value}
                  for i, value in enumerate(raw)]
        canonicalize = lambda value: {"O.C>>CO": "C.O>>CO", "invalid": ""}.get(value, value)
        audit, inference = audit_inputs(inputs, canonicalize, FixtureTokenizer(), 8)
        self.assertEqual(inference, ["C.O>>CO"])
        self.assertEqual([row["step_id"] for row in audit], [str(i) for i in range(6)])
        self.assertEqual([row["inference_index"] for row in audit], [1, 1, None, None, None, None])
        self.assertEqual([row["reason"] for row in audit],
                         [None, None, "unknown_token", "incomplete_tokenization", "token_limit",
                          "invalid_reaction"])
        self.assertEqual(audit[2]["unknown_tokens"], ["[13CH2]"])

    def test_completion_hashes_exact_bytes_and_refuses_incomplete_success(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            out = Path(directory)
            for name in SUCCESS_ARTIFACTS[:-1]:
                (out / name).write_bytes(name.encode())
            self.assertNotEqual(finish(out, "success", 0, time.monotonic()), 0)
            process = json.loads((out / "process.json").read_bytes())
            self.assertEqual((process["schema_version"], process["status"]), (2, "failed"))
            csv = b"exact raw CSV\r\n"
            (out / "conditions.csv").write_bytes(csv)
            self.assertEqual(finish(out, "success", 0, time.monotonic()), 0)
            process = json.loads((out / "process.json").read_bytes())
            self.assertEqual(set(process["artifacts"]), set(SUCCESS_ARTIFACTS))
            self.assertEqual(process["artifacts"]["conditions.csv"],
                             {"sha256": hashlib.sha256(csv).hexdigest(), "bytes": len(csv)})

    def test_invalid_input_keeps_original_bytes_and_failure_record(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            root = Path(directory)
            input_path = root / "invalid.json"
            raw = b'{"broken"\r\n'
            input_path.write_bytes(raw)
            out = root / "run"
            result = parent(Namespace(input=input_path, out=out))
            self.assertNotEqual(result, 0)
            self.assertEqual((out / "input.json").read_bytes(), raw)
            process = json.loads((out / "process.json").read_bytes())
            self.assertEqual(process["status"], "invalid_input")
            self.assertEqual(process["artifacts"]["input.json"]["sha256"],
                             hashlib.sha256(raw).hexdigest())

if __name__=='__main__': unittest.main()
