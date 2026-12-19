from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit_solar_access.py"
SKILL = "skills/synthesis-report/SKILL.md"
PRIVATE = "PRIVATE_CONTENT_AND_QUERY"


def tool(name, inputs, *, status="completed", metadata=None):
    state = {"input": inputs, "status": status}
    if status == "completed":
        state.update(metadata=metadata or {}, content=[{"type": "text", "text": PRIVATE}])
    else:
        state["error"] = PRIVATE
    return {"type": "tool", "name": name, "executed": False, "state": state}


class SolarAccessAuditTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.root = self.base / "job folder"
        self.root.mkdir()
        self.session = self.base / "session-export.json"
        self.manifest = {
            "format": "solar-report-job", "schema_version": 1, "status": "prepared",
            "skill": SKILL, "files": {},
        }
        self.add_input(SKILL)
        self.add_input("context/result.json")
        for name in ("verify_inputs.py", "check_report.py", "report.md"):
            (self.root / name).write_bytes(b"current")
        self.calls = [
            tool("skill", {"id": "synthesis-report"},
                 metadata={"name": "synthesis-report", "directory": str((self.root / SKILL).parent)}),
            tool("read", {"path": "context/result.json", "offset": 1}),
            tool("read", {"path": "context"}),
            tool("glob", {"path": "context", "pattern": "*.json"}),
            tool("grep", {"path": "report.md", "pattern": PRIVATE}),
            tool("shell", {"command": "python -B verify_inputs.py", "workdir": "."}, metadata={"exit": 0}),
            tool("shell", {"command": f'python -B "{self.root / "check_report.py"}"',
                           "workdir": str(self.root), "timeout": 20000}, metadata={"exit": 1}),
            tool("write", {"path": str(self.root / "report.md"), "content": PRIVATE}),
            tool("edit", {"path": "report.md", "oldString": PRIVATE, "newString": "new", "replaceAll": True}),
        ]
        self.messages = [
            {"type": "user", "text": PRIVATE},
            {"type": "assistant", "model": {"providerID": "upstage", "id": "solar-pro4", "variant": "default"},
             "content": self.calls},
        ]

    def add_input(self, name):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        data = b"input"
        target.write_bytes(data)
        self.manifest["files"][name] = {"sha256": sha256(data).hexdigest(), "bytes": len(data)}

    def invoke(self, expected_code, *, session_root=None):
        manifest = self.root / "job-manifest.json"
        manifest.write_bytes(json.dumps(self.manifest).encode())
        self.session.write_bytes(json.dumps({
            "info": {"location": {"directory": str(session_root or self.root)}},
            "messages": self.messages,
        }).encode())
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        run = subprocess.run([sys.executable, str(SCRIPT), "--session", str(self.session),
                              "--job", str(self.root)], capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, expected_code, run.stderr)
        self.assertEqual(run.stderr, "")
        self.assertFalse(any(value in run.stdout for value in (
            PRIVATE, str(self.root), str(self.root).replace("\\", "\\\\"), "context/result.json")))
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        result = json.loads(run.stdout)
        self.assertEqual(result["source_hashes"], {
            "session_sha256": sha256(self.session.read_bytes()).hexdigest(),
            "job_manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
        })
        return result

    def test_success_counts_completed_metadata_only(self):
        result = self.invoke(0)
        self.assertEqual(result["status"], "within_recorded_scope")
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["assistant_messages"], 1)
        self.assertEqual(result["completed_skill_invocations"], 1)
        self.assertEqual(result["shell_completed_nonzero_exit"], 1)
        self.assertEqual(result["completed_tool_calls"], {
            "edit": 1, "glob": 1, "grep": 1, "read": 2, "shell": 2, "skill": 1, "write": 1,
        })

    def test_completed_access_outside_job_or_to_prior_material_requires_review(self):
        self.add_input("research/scientific-review.md")
        for name in (str(self.base / "session-export.json"), str(self.base / "unrelated.md"),
                     "research/scientific-review.md"):
            self.calls.append(tool("read", {"path": name}))
        self.calls.append(tool("write", {"path": "context/result.json", "content": PRIVATE}))
        findings = self.invoke(2)["findings"]
        self.assertEqual([f["reason"] for f in findings], [
            "outside_job_prior_output_or_review", "outside_job", "prior_output_or_review",
            "write_outside_current_report",
        ])
        self.assertTrue(all(f["status"] == "completed" for f in findings))

    def test_unknown_tool_or_extra_input_field_fails_closed(self):
        self.calls.extend([tool(PRIVATE, {"path": "report.md"}),
                           tool("read", {"path": "report.md", "unknown": True})])
        result = self.invoke(2)
        self.assertEqual(result["completed_tool_calls"]["unknown"], 1)
        self.assertEqual([f["tool"] for f in result["findings"]], ["unknown", "read"])

    def test_shell_rejects_operators_arguments_and_wrong_workdir(self):
        for command in ("python -B check_report.py && echo " + PRIVATE,
                        "python -B check_report.py --markdown report.md",
                        "python -B check_report.py\npython -B verify_inputs.py"):
            self.calls.append(tool("shell", {"command": command, "workdir": "."}, metadata={"exit": 0}))
        self.calls.append(tool("shell", {"command": "python -B check_report.py", "workdir": "context"},
                               metadata={"exit": 0}))
        self.assertEqual([f["reason"] for f in self.invoke(2)["findings"]],
                         ["unapproved_shell_command"] * 3 + ["unexpected_shell_workdir"])

    def test_failed_outside_read_is_an_attempt_only(self):
        self.calls.append(tool("read", {"path": str(self.base / "report-original.md")}, status="error"))
        result = self.invoke(0)
        self.assertEqual(result["completed_tool_calls"]["read"], 2)
        self.assertEqual(result["failed_tool_attempts"], {"read": 1})
        self.assertEqual(result["failed_attempts"][0]["reason"], "outside_job_prior_output_or_review")
        self.assertEqual(result["findings"], [])

    def test_recursive_search_and_ancestor_snapshot_require_review(self):
        self.add_input("context/raw/merge-input/past.json")
        self.calls.extend([tool("glob", {"path": ".", "pattern": "**/*.json"}),
                           tool("grep", {"path": "context", "pattern": PRIVATE}),
                           tool("read", {"path": "context/raw/merge-input/past.json"})])
        self.assertEqual([f["reason"] for f in self.invoke(2)["findings"]],
                         ["search_may_include_merge_input"] * 2 + ["ancestor_merge_input"])

    def test_bundled_review_basename_is_ambiguous_and_listing_is_distinct(self):
        self.add_input("research/review.md")
        self.calls.extend([tool("read", {"path": "research"}),
                           tool("read", {"path": "research/review.md"})])
        self.assertEqual([f["reason"] for f in self.invoke(2)["findings"]], [
            "directory_contains_ambiguous_provenance_name", "ambiguous_review_or_provenance_name",
        ])

    def test_skill_must_match_actual_id_and_declared_location(self):
        self.calls[0]["state"]["input"]["id"] = PRIVATE
        self.assertEqual([f["reason"] for f in self.invoke(2)["findings"]],
                         ["unverified_skill", "missing_verified_skill_invocation"])

    def test_session_job_root_is_required(self):
        self.assertEqual(self.invoke(2, session_root=self.base)["findings"], [
            {"reason": "unverified_session_job_root"},
        ])

    def test_assistant_model_must_match(self):
        self.messages[1]["model"]["id"] = PRIVATE
        self.assertEqual(self.invoke(2)["findings"], [
            {"message_index": 2, "reason": "unexpected_assistant_model"},
        ])

    def test_single_high_variant_omits_reasoning(self):
        self.messages[1]["model"]["variant"] = "high"
        self.calls.insert(0, {
            "type": "reasoning", "text": PRIVATE, "state": {"reasoningField": "reasoning"},
            "time": {"created": 10, "completed": 11},
        })
        result = self.invoke(0)
        self.assertNotIn("reasoning", result["completed_tool_calls"])
        self.assertEqual(result["completed_skill_invocations"], 1)

    def test_mixed_approved_variants_require_review(self):
        model = {**self.messages[1]["model"], "variant": "high"}
        self.messages.append({"type": "assistant", "model": model, "content": []})
        self.assertEqual(self.invoke(2)["findings"], [
            {"message_index": 3, "reason": "mixed_assistant_variants"},
        ])


if __name__ == "__main__":
    unittest.main()
