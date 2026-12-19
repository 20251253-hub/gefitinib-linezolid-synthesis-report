from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import export_authorship_excerpt as authorship


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_authorship_excerpt.py"
MODEL = {"id": "solar-pro4", "providerID": "upstage", "variant": "default"}
PRIVATE = "PRIVATE_COURSE_AND_TOOL_PAYLOAD"
ORIGINAL = "# 제목\r\n\r\nOriginal prose.\r\n"
FINAL = "# 제목\r\n\r\nSolar prose.\r\n"


def tool(name, inputs, offset, status="completed", metadata=None):
    return {
        "type": "tool",
        "name": name,
        "executed": False,
        "time": {"created": offset + 1, "ran": offset + 2, "completed": offset + 3},
        "state": {"status": status, "input": inputs, "content": [{"text": PRIVATE}],
                  "metadata": metadata or {}},
    }


def assistant(offset, *parts):
    return {
        "type": "assistant",
        "model": MODEL.copy(),
        "time": {"created": offset, "streamed": offset + 3, "completed": offset + 4},
        "content": list(parts),
    }


class AuthorshipExcerptTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.session = self.folder / "session-export.json"
        self.report = self.folder / "report-original.md"
        self.target = self.folder / "report.md"
        self.output = self.folder / "excerpt.json"
        self.info = {"title": PRIVATE, "location": {"directory": str(self.folder)}}
        self.report.write_bytes(FINAL.encode())
        self.messages = [
            {"type": "user", "text": PRIVATE},
            assistant(10, tool("skill", {"id": "synthesis-report"}, 10)),
            assistant(20, tool("read", {"path": str(self.folder / PRIVATE)}, 20)),
            assistant(30, tool("write", {"path": str(self.target), "content": ORIGINAL}, 30)),
            assistant(40, tool("write", {"path": str(self.folder / "other" / self.target.name),
                                        "content": PRIVATE}, 40)),
            assistant(50, tool("edit", {"path": str(self.target), "oldString": "Original",
                                       "newString": PRIVATE}, 50, "error")),
            assistant(60, tool("edit", {"path": str(self.target), "oldString": "Original",
                                       "newString": "Solar"}, 60)),
            assistant(70, {"type": "text", "text": PRIVATE}),
        ]

    def session_bytes(self):
        return json.dumps({
            "info": self.info,
            "messages": self.messages,
        }).encode()

    def invoke(self, *options, authored_report=True):
        self.session.write_bytes(self.session_bytes())
        target_args = ["--authored-report", str(self.target)] if authored_report else []
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--session", str(self.session),
             "--report", str(self.report), "--out", str(self.output), *target_args, *options],
            capture_output=True, text=True, check=False,
        )

    def assert_rejected(self, diagnostic, **options):
        result = self.invoke(**options)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertNotIn(str(self.folder), result.stderr)
        self.assertFalse(self.output.exists())

    def test_literal_replay_and_public_allowlist(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        public = self.output.read_text(encoding="utf-8")
        self.assertNotIn(str(self.folder).replace("\\", "\\\\"), public)
        self.assertNotIn(PRIVATE, public)
        excerpt = json.loads(public)
        self.assertEqual(excerpt["session_sha256"], sha256(self.session.read_bytes()).hexdigest())
        self.assertEqual(excerpt["report_sha256"], sha256(FINAL.encode()).hexdigest())
        self.assertEqual(excerpt["replay"], "utf8-byte-exact")
        self.assertEqual(len(excerpt["assistant_messages"]), 7)
        self.assertTrue(all(row["model"] == MODEL for row in excerpt["assistant_messages"]))
        self.assertEqual(excerpt["skill_invocations"][0]["status"], "completed")
        write, edit = excerpt["report_actions"]
        self.assertEqual(write["input"], {"path": "report.md", "content": ORIGINAL})
        self.assertEqual(edit["input"], {"path": "report.md", "oldString": "Original",
                                         "newString": "Solar"})
        self.assertEqual(edit["match"], "literal")

    def test_private_verification_returns_only_metadata_for_exact_replay(self):
        private_path = "C:/synthetic-fixture/private/report.md"
        write = self.messages[3]["content"][0]["state"]["input"]
        edit = self.messages[6]["content"][0]["state"]["input"]
        write["content"] = ORIGINAL.replace("Original", private_path)
        edit["oldString"] = private_path
        raw = self.session_bytes()
        result = authorship.verify_authorship(raw, FINAL.encode(), self.target)
        self.assertEqual(set(result), {
            "schema", "session_sha256", "report_sha256", "replay", "assistant_messages",
            "skill_invocations", "report_action_count",
        })
        self.assertEqual(result["schema"], "opencode-authorship-verification-v1")
        self.assertEqual(result["session_sha256"], sha256(raw).hexdigest())
        self.assertEqual(result["report_sha256"], sha256(FINAL.encode()).hexdigest())
        self.assertEqual(result["replay"], "utf8-byte-exact")
        self.assertEqual(result["report_action_count"], 2)
        self.assertEqual(result["assistant_messages"], [
            {"message_index": index, "model": MODEL, "time": row["time"]}
            for index, row in enumerate(self.messages[1:], 2)
        ])
        self.assertEqual(result["skill_invocations"], [{
            "message_index": 2, "part_index": 1, "tool": "skill",
            "status": "completed", "time": self.messages[1]["content"][0]["time"],
            "skill": "synthesis-report",
        }])
        self.assert_rejected("Potential absolute path in authored text")

    def test_private_verification_rejects_byte_mismatch_and_foreign_target(self):
        raw = self.session_bytes()
        with self.assertRaisesRegex(authorship.ExcerptError, "Replay bytes differ"):
            authorship.verify_authorship(raw, ORIGINAL.encode(), self.target)
        with self.assertRaisesRegex(authorship.ExcerptError, "No initial write on the exact authored report"):
            authorship.verify_authorship(raw, FINAL.encode(), self.folder / "foreign.md")

    def test_private_verification_rejects_foreign_skill_and_model(self):
        skill = self.messages[1]["content"][0]["state"]["input"]
        skill["id"] = "foreign-skill"
        with self.assertRaisesRegex(authorship.ExcerptError, "No completed synthesis-report skill"):
            authorship.verify_authorship(self.session_bytes(), FINAL.encode(), self.target)
        skill["id"] = "synthesis-report"
        self.messages[-1]["model"]["id"] = "foreign-model"
        with self.assertRaisesRegex(authorship.ExcerptError, "Expected upstage/solar-pro4"):
            authorship.verify_authorship(self.session_bytes(), FINAL.encode(), self.target)

    def test_replays_exact_relative_report_path_from_recorded_directory(self):
        for index in (3, 6):
            self.messages[index]["content"][0]["state"]["input"]["path"] = "report.md"
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        public = self.output.read_text(encoding="utf-8")
        self.assertNotIn(str(self.folder).replace("\\", "\\\\"), public)
        excerpt = json.loads(public)
        self.assertEqual(excerpt["replay"], "utf8-byte-exact")
        self.assertEqual(excerpt["report_sha256"], sha256(FINAL.encode()).hexdigest())
        self.assertEqual([action["tool"] for action in excerpt["report_actions"]], ["write", "edit"])

    def test_rejects_relative_report_without_a_matching_recorded_directory(self):
        self.messages[3]["content"][0]["state"]["input"]["path"] = "report.md"
        for location in (None, {"directory": None}, {"directory": "."},
                         {"directory": str(self.folder / "foreign")}):
            with self.subTest(location=location):
                self.info["location"] = location
                self.info["directory"] = str(self.folder)
                self.assert_rejected("Unsupported report tool path")

    def test_rejects_other_relative_paths_with_matching_recorded_directory(self):
        initial = self.messages[3]["content"][0]["state"]["input"]
        for path in ("../report.md", "./report.md", "C:report.md", "other/report.md"):
            with self.subTest(path=path):
                initial["path"] = path
                self.assert_rejected("Unsupported report tool path")

    def select_whitespace_edit(self, patch_text):
        self.messages[3]["content"][0]["state"]["input"]["content"] = "A\n\nOld text\n"
        self.messages[6]["content"][0]["state"]["input"].update(
            oldString="A\n \nOld text", newString="A\n\nNew text")
        self.messages[6]["content"][0]["state"]["metadata"] = {"files": [{
            "file": "report.md", "status": "modified", "patch": patch_text,
        }]}
        self.report.write_bytes(b"A\n\nNew text\n")

    def test_whitespace_edit_requires_recorded_patch_and_preserves_raw_strings(self):
        self.select_whitespace_edit(
            "Index: report.md\n=====\n--- report.md\n+++ report.md\n"
            "@@ -1,3 +1,3 @@\n A\n \n-Old text\n+New text\n")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        edit = json.loads(self.output.read_bytes())["report_actions"][-1]
        self.assertEqual(edit["match"], "whitespace")
        self.assertEqual(edit["input"]["oldString"], "A\n \nOld text")
        self.assertNotIn("patch", edit)

    def test_rejects_whitespace_edit_when_patch_disagrees(self):
        self.select_whitespace_edit(
            "Index: report.md\n=====\n--- report.md\n+++ report.md\n"
            "@@ -1,3 +1,3 @@\n A\n \n-Old text\n+Other text\n")
        self.assert_rejected("differs from the recorded patch")

    def test_rejects_newline_only_byte_mismatch(self):
        self.report.write_bytes(FINAL.replace("\r\n", "\n").encode())
        self.assert_rejected("Replay bytes differ")

    def test_rejects_wrong_model_on_nonwriting_assistant(self):
        self.messages[-1]["model"]["id"] = "other-model"
        self.assert_rejected("Expected upstage/solar-pro4")

    def test_high_variant_is_preserved_for_every_assistant_message(self):
        for message in self.messages[1:]:
            message["model"]["variant"] = "high"
        self.messages[1]["content"].insert(0, {
            "type": "reasoning", "text": PRIVATE + " /home/private/reasoning",
            "state": {"reasoningField": "reasoning"}, "time": {"created": 10, "completed": 11},
        })
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        public = self.output.read_bytes()
        self.assertNotIn(PRIVATE.encode(), public)
        self.assertNotIn(b"reasoning", public)
        excerpt = json.loads(public)
        self.assertEqual(
            [row["model"] for row in excerpt["assistant_messages"]],
            [{**MODEL, "variant": "high"}] * (len(self.messages) - 1),
        )
        self.assertEqual(excerpt["replay"], "utf8-byte-exact")

    def test_unknown_high_reasoning_schema_is_rejected(self):
        for message in self.messages[1:]:
            message["model"]["variant"] = "high"
        self.messages[1]["content"].insert(0, {
            "type": "reasoning", "text": PRIVATE, "state": {"reasoningField": "unknown"},
            "time": {"created": 10, "completed": 11},
        })
        self.assert_rejected("Unsupported assistant content part")

    def test_rejects_mixed_approved_variants(self):
        self.messages[-1]["model"]["variant"] = "high"
        self.assert_rejected("Mixed Solar Pro 4 variants")

    def test_rejects_unsupported_model_metadata(self):
        for metadata in (
            {**MODEL, "variant": "medium"}, {**MODEL, "variant": ["high"]},
            {**MODEL, "providerID": "other-provider"}, {**MODEL, "extra": PRIVATE},
        ):
            with self.subTest(fields=tuple(metadata)):
                self.messages[-1]["model"] = metadata
                self.assert_rejected("Expected upstage/solar-pro4")

    def test_rejects_missing_successful_skill(self):
        self.messages[1]["content"][0]["state"]["status"] = "error"
        self.assert_rejected("No completed synthesis-report skill")

    def test_rejects_unknown_edit_fields(self):
        self.messages[6]["content"][0]["state"]["input"]["unknownOption"] = True
        self.assert_rejected("Unsupported edit inputs")

    def test_replays_all_literal_matches_and_preserves_true_flag(self):
        self.messages[3]["content"][0]["state"]["input"]["content"] = ORIGINAL * 2
        self.messages[6]["content"][0]["state"]["input"]["replaceAll"] = True
        self.report.write_bytes((FINAL * 2).encode())
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        excerpt = json.loads(self.output.read_bytes())
        edit = excerpt["report_actions"][-1]
        self.assertEqual(edit["match"], "literal-all")
        self.assertIs(edit["input"]["replaceAll"], True)
        self.assertEqual(excerpt["report_sha256"], sha256((FINAL * 2).encode()).hexdigest())

    def test_replays_explicit_false_flag_as_a_single_edit(self):
        self.messages[6]["content"][0]["state"]["input"]["replaceAll"] = False
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        edit = json.loads(self.output.read_bytes())["report_actions"][-1]
        self.assertEqual(edit["match"], "literal")
        self.assertIs(edit["input"]["replaceAll"], False)

    def test_rejects_non_boolean_replace_all(self):
        edit = self.messages[6]["content"][0]["state"]["input"]
        for value in ("true", 1, None):
            with self.subTest(value=value):
                edit["replaceAll"] = value
                self.assert_rejected("Unsupported edit inputs")

    def test_rejects_global_edit_without_literal_match_even_with_whitespace_patch(self):
        self.select_whitespace_edit(
            "Index: report.md\n=====\n--- report.md\n+++ report.md\n"
            "@@ -1,3 +1,3 @@\n A\n \n-Old text\n+New text\n")
        self.messages[6]["content"][0]["state"]["input"]["replaceAll"] = True
        self.assert_rejected("Global report edit has no literal match")

    def select_overlapping_global_edits(self, second_line):
        self.messages[3]["content"][0]["state"]["input"]["content"] = "A X\nMiddle\nA X\n"
        parts = self.messages[6]["content"]
        first = parts[0]
        first["state"]["input"].update(oldString="A", newString="B", replaceAll=True)
        first["time"]["completed"] = 66
        headers = "Index: report.md\n=====\n--- report.md\n+++ report.md\n"
        first["state"]["metadata"] = {"files": [{
            "file": "report.md", "status": "modified",
            "patch": headers + "@@ -1,1 +1,1 @@\n-A X\n+B X\n@@ -3,1 +3,1 @@\n-A X\n+B X\n",
        }]}
        parts.append(tool("edit", {"path": str(self.target), "oldString": "B X",
                                   "newString": "C Y", "replaceAll": True}, 63, metadata={"files": [{
            "file": "report.md", "status": "modified",
            "patch": headers + f"@@ -1,3 +1,3 @@\n-B X\n+{second_line}\n Middle\n-B X\n+C Y\n",
        }]}))
        parts[-1]["time"]["completed"] = 67
        self.report.write_bytes(b"C Y\nMiddle\nC Y\n")

    def test_replays_overlapping_global_edits_with_corroborating_patches(self):
        self.select_overlapping_global_edits("C Y")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        edits = json.loads(self.output.read_bytes())["report_actions"][1:]
        self.assertEqual([e["match"] for e in edits], ["literal-all", "literal-all"])

    def test_rejects_overlapping_global_edits_when_patch_disagrees(self):
        self.select_overlapping_global_edits("D Z")
        self.assert_rejected("Overlapping global report edit differs from the recorded patch")

    def select_overlapping_literal_edits(self):
        self.messages[3]["content"][0]["state"]["input"]["content"] = "Before\n"
        parts = self.messages[6]["content"]
        parts.clear()
        for old, new, offset, completed in (
            ("Before", "Between", 60, 66),
            ("Between", "After", 63, 67),
        ):
            patch = ("Index: report.md\n=====\n--- report.md\n+++ report.md\n"
                     f"@@ -1,1 +1,1 @@\n-{old}\n+{new}\n")
            parts.append(tool("edit", {"path": str(self.target), "oldString": old, "newString": new},
                              offset, metadata={"files": [
                                  {"file": "report.md", "status": "modified", "patch": patch},
                              ]}))
            parts[-1]["time"]["completed"] = completed
        self.report.write_bytes(b"After\n")
        return parts

    def test_replays_overlapping_literal_edits_with_corroborating_patches(self):
        self.select_overlapping_literal_edits()
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        excerpt = json.loads(self.output.read_bytes())
        self.assertEqual(excerpt["report_sha256"], sha256(b"After\n").hexdigest())
        self.assertEqual([row["match"] for row in excerpt["report_actions"][1:]], ["literal", "literal"])

    def test_rejects_overlapping_literal_edits_across_messages(self):
        parts = self.select_overlapping_literal_edits()
        self.messages.insert(7, assistant(63, parts.pop()))
        self.assert_rejected("Report tool actions overlap or are out of order")

    def test_rejects_overlap_without_strictly_increasing_start_and_completion(self):
        for time in (
            {"created": 60, "ran": 62, "completed": 67},
            {"created": 60, "ran": 61, "completed": 67},
            {"created": 63, "ran": 65, "completed": 66},
            {"created": 63, "ran": 65, "completed": 65},
        ):
            with self.subTest(time=time):
                self.select_overlapping_literal_edits()[1]["time"] = time
                self.assert_rejected("Report tool actions overlap or are out of order")

    def test_rejects_overlap_without_both_exact_patches(self):
        for index in (0, 1):
            for missing in (True, False):
                with self.subTest(index=index, missing=missing):
                    state = self.select_overlapping_literal_edits()[index]["state"]
                    if missing:
                        state.pop("metadata")
                        self.assert_rejected("no single-file patch for corroboration")
                    else:
                        file = state["metadata"]["files"][0]
                        file["patch"] = file["patch"].replace(
                            "+" + state["input"]["newString"], "+Tampered")
                        self.assert_rejected("differs from the recorded patch")

    def test_rejects_overlap_with_nonliteral_or_ambiguous_replacement(self):
        parts = self.select_overlapping_literal_edits()
        parts[1]["state"]["input"]["oldString"] = " Between "
        self.assert_rejected("Report tool actions overlap or are out of order")
        self.messages[3]["content"][0]["state"]["input"]["content"] = "Before Before\n"
        self.assert_rejected("Ambiguous literal report edit")

    def test_rejects_overlap_with_mixed_replace_all_flags(self):
        for index in (0, 1):
            with self.subTest(index=index):
                self.select_overlapping_literal_edits()[index]["state"]["input"]["replaceAll"] = True
                self.assert_rejected("Report tool actions overlap or are out of order")

    def test_rejects_overlapping_literal_replay_with_different_final_bytes(self):
        self.select_overlapping_literal_edits()
        self.report.write_bytes(b"After\r\n")
        self.assert_rejected("Replay bytes differ")

    def test_private_verification_checks_overlapping_edit_order_and_patches(self):
        parts = self.select_overlapping_literal_edits()
        verified = authorship.verify_authorship(self.session_bytes(), self.report.read_bytes(), self.target)
        self.assertEqual(verified["report_action_count"], 3)
        patch = parts[0]["state"]["metadata"]["files"][0]
        patch["patch"] = patch["patch"].replace("+Between", "+Tampered")
        with self.assertRaisesRegex(authorship.ExcerptError, "differs from the recorded patch"):
            authorship.verify_authorship(self.session_bytes(), self.report.read_bytes(), self.target)
        parts = self.select_overlapping_literal_edits()
        parts[1]["time"]["completed"] = parts[0]["time"]["completed"]
        with self.assertRaisesRegex(authorship.ExcerptError, "overlap or are out of order"):
            authorship.verify_authorship(self.session_bytes(), self.report.read_bytes(), self.target)

    def test_does_not_guess_the_authored_path_from_a_snapshot(self):
        self.assert_rejected("No initial write on the exact authored report path",
                             authored_report=False)
        self.report = self.target
        self.report.write_bytes(FINAL.encode())
        result = self.invoke(authored_report=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_path_in_a_write_even_if_later_overwritten(self):
        initial = self.messages[3]["content"][0]["state"]["input"]
        original = initial["content"]
        self.messages.insert(4, assistant(35, tool("write", initial.copy(), 35)))
        for path in (str(self.folder / "private"), "/home/example/private",
                     "file:///private", "\\\\server\\share", "//server/share"):
            with self.subTest(path_kind=path[:2]):
                initial["content"] = f"{original}{path}"
                self.assert_rejected("Potential absolute path in authored text")

    def test_preserves_verified_slash_notation_in_write_and_edit(self):
        initial = self.messages[3]["content"][0]["state"]["input"]
        edit = self.messages[6]["content"][0]["state"]["input"]
        old = ("`#/0` `#/1/candidates/2` `/1/candidates/2` `#/0/candidates/...`\n"
               "| #/0/candidates/0 | `#/1/candidates/0/reagents` | `#/N/candidates/0` |")
        new = (
            "`targets/<target>/context/raw/condition/conditions.csv`, "
            "`targets/<slug>/context/raw/askcos/results.json`, "
            "`targets/<target>/context/raw/yield/raw-predictions.json`, "
            "`targets/<slug>/figures/<image>`, "
            "`#/2/candidates/0/reagents`, `#/N/candidates/0`, "
            "65%/30%는, 14′/14, 카보닐-/페놀-산염기"
        )
        initial["content"] = f"# 제목\n\n{old}\n"
        edit.update(oldString=old, newString=new)
        self.report.write_bytes(f"# 제목\n\n{new}\n".encode())
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        write, edit = json.loads(self.output.read_bytes())["report_actions"]
        self.assertEqual(write["input"]["content"], initial["content"])
        self.assertEqual(edit["input"]["oldString"], old)
        self.assertEqual(edit["input"]["newString"], new)

    def test_verified_notation_does_not_hide_private_paths_or_unknown_suffixes(self):
        edit = self.messages[6]["content"][0]["state"]["input"]
        for suspect in (
            r"C:\synthetic-fixture\private\note.md", "D:/private/note.md", "/home/private/note.md",
            "`#/0/candidates/1/private`", "`/1`", "65%/30%/private.md",
            "`targets/<target>/context/raw/yield/private.json`",
            "/0/candidates/0", "#/0/candidates/0/private", "#/0/candidates/0.json",
            "/figures/private.png", "`targets/<slug>/figures/<image>/private`",
            "`#/1/candidates/0/reagents/private`", "`#/N/candidates/0/private`",
            "`#/1/candidates/1/reagents`", "``#/1/candidates/0/reagents``",
            "#/1/candidates/0/reagents", "#/N/candidates/0", "`/1/candidates/0/reagents`",
            "`file:///C:/private/report.md`", r"`\\server\share\private.md`",
        ):
            with self.subTest(suspect=suspect):
                edit["newString"] = f"`#/1/candidates/0/reagents` `#/N/candidates/0` 65%/30% {suspect}"
                self.assert_rejected("Potential absolute path in authored text")

    def test_preserves_bounded_json_source_citations_and_askcos_locators(self):
        citations = (
            "JSON 포인터(#/배열인덱스/candidates/배열인덱스)로 표시한다.\n"
            "report-facts json(/runs/0/model_version)에 기록되었다.\n"
            "targets/gefitinib/research/controls/drfp-versions.json(/versions/drfp)에 기록되었다.\n"
            "#/0/candidates/0(G1), #/1/candidates/0(G2)\n"
            "#/0/candidates/0(L1), #/1/candidates/0(L2), #/2/candidates/0(L3)\n"
            "(targets/gefitinib/research/geometry/accessibility-probe.json, /rdkit_version, /method)."
        )
        initial = self.messages[3]["content"][0]["state"]["input"]
        edit = self.messages[6]["content"][0]["state"]["input"]
        initial["content"] = f"{ORIGINAL}\n{citations}\n"
        self.report.write_bytes(f"{FINAL}\n{citations}\n".encode())
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        excerpt = json.loads(self.output.read_bytes())
        self.assertEqual(excerpt["report_actions"][0]["input"]["content"], initial["content"])
        self.assertEqual(excerpt["report_sha256"], sha256(self.report.read_bytes()).hexdigest())

        self.output.unlink()
        edit.update(oldString=citations, newString="Citations removed.")
        self.report.write_bytes(f"{ORIGINAL}\nCitations removed.\n".encode())
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        action = json.loads(self.output.read_bytes())["report_actions"][-1]
        self.assertEqual(action["input"]["oldString"], citations)

    def test_json_source_citation_masks_reject_nearby_paths(self):
        edit = self.messages[6]["content"][0]["state"]["input"]
        for suspect in (
            "#/배열인덱스/candidates/배열인덱스/private",
            "JSON 포인터(#/배열인덱스/candidates/배열인덱스)/private",
            "/0/candidates/0(G1)", "#/0/candidates/0(G1)/private", "#/0/candidates/0(G1).json",
            "#/0/candidates/0(G2)", "#/0/candidates/0(G9)", "#/0/candidates/1(G1)",
            "/runs/0/model_version", "/versions/drfp", "/rdkit_version", "/method",
            "note.json(/runs/0/model_version)에 기록",
            "report-facts json(/runs/0/model_version/private)에 기록",
            r"\\server\share\drfp-versions.json(/versions/drfp)",
            *[prefix + "targets/gefitinib/research/controls/drfp-versions.json(/versions/drfp)에 기록"
              for prefix in ("/", "D:/", "//server/share/", "file:///")],
            "(targets/gefitinib/research/geometry/accessibility-probe.json, /rdkit_version, /method/private)",
        ):
            with self.subTest(suspect=suspect):
                edit["newString"] = suspect
                self.assert_rejected("Potential absolute path in authored text")

    def test_preserves_parent_relative_markdown_links_bound_to_declared_references(self):
        names = ("references/export.md", "targets/alpha/research/linked/018/pilot.out")
        files = {}
        for name in names:
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = b"declared source\n"
            path.write_bytes(data)
            files[name] = {"bytes": len(data), "sha256": sha256(data).hexdigest()}
        (self.folder / "job-manifest.json").write_text(json.dumps({
            "format": "combined-solar-report-job", "schema_version": 1, "status": "prepared", "files": files,
        }), encoding="utf-8")
        old = f"[Guide](../{names[0]}) [Pilot](../{names[1]})"
        initial = self.messages[3]["content"][0]["state"]["input"]
        edit = self.messages[6]["content"][0]["state"]["input"]
        initial["content"] = f"# Report\n\n{old}\n"
        edit.update(oldString=old, newString="Rewritten without links.")
        self.report.write_bytes(b"# Report\n\nRewritten without links.\n")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        write, action = json.loads(self.output.read_bytes())["report_actions"]
        self.assertEqual(write["input"]["content"], initial["content"])
        self.assertEqual(action["input"]["oldString"], old)
        self.output.unlink()
        (self.folder / names[1]).write_bytes(b"changed source\n")
        self.assert_rejected("Potential absolute path in authored text")

    def test_rejects_undeclared_parent_relative_markdown_link(self):
        self.messages[6]["content"][0]["state"]["input"]["newString"] = "[Guide](../references/private.md)"
        self.assert_rejected("Potential absolute path in authored text")

    def test_refuses_existing_output(self):
        self.output.write_bytes(b"existing")
        result = self.invoke()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Output file already exists", result.stderr)
        self.assertEqual(self.output.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
