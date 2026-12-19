import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time as real_time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import run_solar_writer as writer
from scripts.export_report import verify_manifest


SKILL_PATH = "skills/synthesis-report/SKILL.md"
FIGURES = "figures/manifest.json"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6v0AAAAASUVORK5CYII="
)
MOCK_CLI = """
import json, sys
from pathlib import Path

job = Path.cwd()
out = job.parent
args = sys.argv[1:]
sid = 'ses_offline_fixture'
fixture = Path(__file__).with_name('fixture.json')
setup = json.loads(fixture.read_bytes())
if args == ['--version']:
    print(setup.get('cli_version', '2.0.18'))
elif args[:2] == ['run', '--standalone']:
    variant = args[args.index('--model') + 1].split('#')[-1]
    variant = 'default' if variant == 'upstage/solar-pro4' else variant
    report = job / 'report.md'
    def part(name, inputs, offset, metadata=None):
        return {'type': 'tool', 'name': name,
                'time': {'created': offset, 'ran': offset + 1, 'completed': offset + 2},
                'state': {'status': 'completed', 'input': inputs, 'metadata': metadata or {}}}
    def message(offset, item):
        recorded = setup.get('variant', variant)
        content = [item]
        if recorded == 'high':
            content.insert(0, {'type': 'reasoning', 'text': 'private reasoning fixture',
                           'state': {'reasoningField': 'reasoning'},
                           'time': {'created': offset, 'completed': offset + 1}})
        return {'type': 'assistant', 'agent': args[args.index('--agent') + 1],
                'model': {'providerID': 'upstage', 'id': 'solar-pro4',
                 'variant': recorded},
                'time': {'created': offset, 'streamed': offset + 1, 'completed': offset + 3},
                'content': content}
    export_path = out / 'mock-export.json'
    if '--session' in args:
        assert args[args.index('--session') + 1] == sid
        export = json.loads(export_path.read_bytes())
        texts = setup['corrections']
        index = sum(m['type'] == 'idle' for m in export['messages']) - 1
        text = texts[index]
        offset = 50 + index * 10
        prompt = args[-1]
        user_turn = setup.get('user_turn')
        if user_turn == 'different':
            prompt += ' Extra instructions.'
        if user_turn != 'unquoted':
            prompt = '"' + prompt + '"'
        user = {'type': 'user', 'id': f'msg_correction{index}', 'time': {'created': offset - 1},
                'text': prompt, 'files': []}
        if setup.get('agent_marker'):
            marker = {'type': 'agent-switched', 'id': f'msg_selection{index}',
                      'time': {'created': offset - 2}, 'agent': args[args.index('--agent') + 1],
                      'previous': args[args.index('--agent') + 1]}
            if setup['agent_marker'] == 'different':
                marker['previous'] = 'other-agent'
            export['messages'].append(marker)
            if setup['agent_marker'] == 'duplicate':
                export['messages'].append({**marker, 'id': f'msg_extra{index}'})
        if user_turn != 'missing':
            export['messages'].append(user)
        if user_turn == 'intervening':
            export['messages'].append({**user, 'id': 'msg_unrelated', 'text': 'Unrelated instructions.'})
        if setup.get('review_no_edit'):
            assert text == report.read_bytes().decode()
            export['messages'].append(message(offset, part('read', {'path': 'report.md'}, offset)))
        else:
            export['messages'].append(message(offset, part('edit', {
                'path': 'report.md', 'oldString': report.read_bytes().decode(), 'newString': text,
            }, offset)))
        if setup.get('rewrite_history'):
            export['messages'][0]['id'] = 'changed'
    else:
        text = setup['report']
        skill = json.loads((job / 'job-manifest.json').read_bytes())['skill']
        export = {'info': {'id': sid, 'location': {'directory': setup.get('recorded_directory', str(job))}},
                  'messages': [
            message(10, part('skill', {'id': 'synthesis-report'}, 10, {
                'name': 'synthesis-report', 'directory': str((job / skill).parent)})),
            message(20, part('write', {'path': setup.get('recorded_path', str(report)),
                                       'content': setup.get('recorded_report', text)}, 20)),
        ]}
        if setup.get('other_write'):
            export['messages'].append(message(30, part('write',
                {'path': str(out / 'other.md'), 'content': 'outside target'}, 30)))
    end = setup.get('finish', 'stop')
    export['messages'][-1].update(finish=end, rawFinish=end)
    export['messages'].append({'type': 'idle', 'outcome': 'succeeded'})
    report.write_bytes(text.encode())
    if setup.get('mutate'):
        (job / setup['mutate']).write_text('changed')
    export_path.write_text(json.dumps(export), encoding='utf-8')
    event_sid = 'ses_unrelated' if '--session' in args and setup.get('wrong_resume_session') else sid
    print(json.dumps({'type': 'step_finish', 'sessionID': event_sid}))
elif args == ['session', 'export', '--standalone', sid]:
    sys.stdout.buffer.write((out / 'mock-export.json').read_bytes())
else:
    raise SystemExit(3)
"""


class SolarWriterTests(unittest.TestCase):
    def test_prompt_prevents_noop_edits_during_same_session_review(self):
        self.assertIn("Only edit a passage when the review identifies a concrete, evidence-supported correction.",
                      writer.PROMPT)
        self.assertIn("If no correction is needed, do not call edit; run the final check and finish.", writer.PROMPT)
        self.assertIn("Never submit an edit whose old and new text are identical.", writer.PROMPT)

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "prepared"
        self.source.mkdir()
        self.out = self.root / "new-run"
        self.mock = self.root / "mock_opencode.py"
        self.mock.write_text(MOCK_CLI, encoding="utf-8")

    def bundle(self, *, mode="report", targets=(), analysis_images=(), review_guide=False):
        files = {}

        def put(name, data):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            files[name] = {"sha256": sha256(data).hexdigest(), "bytes": len(data)}

        def figures(prefix):
            if mode == "diagnostic_only":
                data = {"target": None, "steps": [], "outputs": {}}
            else:
                images = ("target.png", "step.png")
                for image in images:
                    put(prefix + "figures/" + image, PNG)
                data = {"target": {"image": images[0]}, "steps": [{"image": images[1]}],
                        "outputs": {image: sha256(PNG).hexdigest() for image in images}}
            put(prefix + FIGURES, json.dumps(data).encode())

        manifest = {
            "format": "combined-solar-report-job" if targets else "solar-report-job",
            "schema_version": 1, "status": "prepared", "max_pdf_pages": 20,
            "task": "task.md", "requested_output": "report.md", "requested_model": "Solar Pro 4",
            "skill": f"targets/{targets[0]}/{SKILL_PATH}" if targets else SKILL_PATH,
            "files": files,
        }
        put("task.md", b"# Task\n")
        put(manifest["skill"], b"# Skill\n")
        if review_guide:
            put("references/draft-review.md", b"Review only this session's draft and declared evidence.\n")
        if targets:
            manifest["targets"] = {}
            for name in targets:
                prefix = f"targets/{name}/"
                figures(prefix)
                put(prefix + "task.md", b"# Child directions\n")
                put(prefix + "context/raw/merge-input/past.json", b"{}")
                manifest["targets"][name] = {"figure_manifest": prefix + FIGURES}
        else:
            figures("")
            manifest.update(job_mode=mode, figure_manifest=FIGURES)
        put("research/supplement.png", PNG)
        if analysis_images:
            put(writer.RESEARCH_FACTS, json.dumps({
                "additional_analysis_figures": [{"image": name} for name in analysis_images],
            }).encode())
            for name in analysis_images:
                put(name, PNG)
        (self.source / "job-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def prepare(self, variant="default", additional=()):
        return writer.prepare(self.source, self.out, variant, additional, False)

    def test_enriched_preflight_rejects_actual_compact_sections_and_accepts_pretty(self):
        from scripts.prepare_enriched_examples import PROJECT, assemble

        examples = PROJECT / "examples/enriched"
        compact = self.root / "compact"
        pretty = self.root / "pretty"
        assemble(examples, compact)
        with self.assertRaisesRegex(ValueError, r"prepare enriched with --section-format pretty"):
            writer.prepare(compact, self.out, "high", (), False)
        self.assertFalse(self.out.exists())

        assemble(examples, pretty, section_format="pretty")
        _, _, protocol = writer.prepare(pretty, self.out, "high", (), False)
        self.assertEqual(len(protocol["required_images"]), 7)

    def test_research_line_limit_counts_utf16_units_and_only_checks_declared_sections(self):
        self.bundle()
        manifest_path = self.source / "job-manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        name = "report-facts/research-sections/test.json"
        path = self.source / name
        path.parent.mkdir(parents=True)

        def save_line(suffix):
            data = (chr(0x1F600) * 999 + suffix + "\r\n").encode("utf-8")
            path.write_bytes(data)
            manifest["files"][name] = {"sha256": sha256(data).hexdigest(), "bytes": len(data)}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        manifest["research_sections"] = [name]
        save_line("ab")
        with self.assertRaisesRegex(ValueError, r"test\.json:1.*--section-format pretty"):
            self.prepare()
        self.assertFalse(self.out.exists())
        save_line("a")
        writer.prepare(self.source, self.root / "short-line", "default", (), False)

        del manifest["research_sections"]
        save_line("ab")
        self.prepare()

    def run_mock(self, layout, report, *, correction_attempts=0, review_draft=False, calls=None, after_logged=None, **overrides):
        (self.root / "fixture.json").write_text(json.dumps({"report": report, **overrides}), encoding="utf-8")
        real_logged = writer.logged

        def substitute(command, *args, **kwargs):
            if calls is not None:
                calls.append((command, args))
            if command[0] == self.mock:
                command = [sys.executable, "-B", self.mock, *command[1:]]
            result = real_logged(command, *args, **kwargs)
            if after_logged is not None:
                after_logged(args[2])
            return result

        with patch.object(writer, "logged", side_effect=substitute):
            writer.run_writer(self.mock, *layout, timeout=20, correction_attempts=correction_attempts,
                              review_draft=review_draft)

    def test_review_prompt_requests_ordered_declared_evidence_and_diagnostic_fallback(self):
        prompt = writer.REVIEW_PROMPT
        sections = (
            "chemical_interpretation", "structure_class_facts", "required_model_results", "target_physical_properties",
            "physical_control", "required_method_sources", "harness_comparison", "approach_geometry",
            "supplementary_assessment", "yield_input_distinction",
        )
        self.assertIn("actual manifest-declared paths", prompt)
        self.assertIn("For an absent section, use available declared evidence", prompt)
        self.assertIn("For a diagnostic_only job, reread the declared evidence", prompt)
        self.assertIn("actual read-tool continuation offsets until each file is complete", prompt)
        draft = prompt.index("First read the whole current root report.md.")
        comparison = prompt.index("Compare the draft's facts")
        edit = prompt.index("Edit only supported passages")
        check = prompt.index("exact shell command python -B check_report.py")
        for section in sections:
            basename = f"{section}.json"
            self.assertEqual(prompt.count(basename), 1)
            self.assertLess(draft, prompt.index(basename))
            self.assertLess(prompt.index(basename), comparison)
        self.assertLess(comparison, edit)
        self.assertLess(edit, check)

    def test_review_follows_success_in_exact_session_with_distinct_prompt(self):
        self.bundle(mode="diagnostic_only", review_guide=True)
        layout = self.prepare("high")
        original, reviewed = "# Report\n\nDraft.\n", "# Report\n\nReviewed.\n"
        calls = []
        self.run_mock(layout, original, review_draft=True, corrections=[reviewed], calls=calls)
        runs = [command for command, _ in calls if command[1] == "run"]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[1][-3:], ["--session", "ses_offline_fixture", writer.REVIEW_PROMPT])
        prompt = (self.out / "attempt-02/prompt.txt").read_bytes()
        self.assertEqual(prompt, writer.REVIEW_PROMPT.encode("utf-8"))
        self.assertEqual((self.out / "attempt-01/report-original.md").read_text(), original)
        self.assertEqual((self.out / "report-original.md").read_text(), reviewed)
        generation = json.loads((self.out / "generation.json").read_bytes())
        self.assertEqual(generation["same_session_review"]["status"], "completed_turn")
        self.assertEqual(generation["same_session_review"]["prompt_sha256"], sha256(prompt).hexdigest())
        self.assertEqual(generation["same_session_review"]["read_order"], "not_attested")
        self.assertEqual(generation["scientific_review"], "pending")
        self.assertEqual(verify_manifest(self.out / "generation.json", layout[0] / "report.md", reviewed.encode()), {})

    def test_review_can_use_bounded_citation_correction_after_review(self):
        self.bundle(mode="diagnostic_only", review_guide=True)
        calls = []
        self.run_mock(self.prepare(), "# Draft\n", review_draft=True, correction_attempts=1,
                      corrections=["# Draft\n\n`[source](https://example.test)`\n",
                                   "# Draft\n\n[source](https://example.test)\n"], calls=calls)
        runs = [command for command, _ in calls if command[1] == "run"]
        self.assertEqual([command[-1] for command in runs],
                         [writer.PROMPT, writer.REVIEW_PROMPT, writer.CORRECTION_PROMPT])
        self.assertTrue((self.out / "attempt-03/session-export.json").is_file())

    def test_review_can_finish_without_editing_the_verified_draft(self):
        self.bundle(mode="diagnostic_only", review_guide=True)
        report = "# Report\n\nUnchanged after review.\n"
        self.run_mock(self.prepare(), report, review_draft=True, corrections=[report], review_no_edit=True,
                      agent_marker="same")
        self.assertEqual((self.out / "report-original.md").read_bytes(), report.encode())
        self.assertEqual(json.loads((self.out / "generation.json").read_bytes())[
            "same_session_review"]["status"], "completed_turn")

    def test_review_rejects_changed_or_repeated_agent_selection(self):
        self.bundle(mode="diagnostic_only", review_guide=True)
        for marker in ("different", "duplicate"):
            with self.subTest(marker=marker):
                self.out = self.root / f"marker-{marker}"
                with self.assertRaisesRegex(ValueError, "agent selection|exact submitted user turn"):
                    self.run_mock(self.prepare(), "# Draft\n", review_draft=True,
                                  corrections=["# Reviewed\n"], agent_marker=marker)
                self.assertFalse((self.out / "generation.json").exists())

    def test_review_does_not_start_after_shared_deadline(self):
        self.bundle(mode="diagnostic_only", review_guide=True)
        clock = SimpleNamespace(now=0, sleep=real_time.sleep)
        clock.monotonic = lambda: clock.now

        def after_logged(stdout):
            if stdout == "final-check.log":
                clock.now += 20

        calls = []
        with patch.object(writer, "time", clock), self.assertRaisesRegex(ValueError, "time budget exhausted"):
            self.run_mock(self.prepare(), "# Report\n", review_draft=True,
                          corrections=["# Reviewed\n"], calls=calls, after_logged=after_logged)
        self.assertEqual(sum(command[1] == "run" for command, _ in calls), 1)
        self.assertFalse((self.out / "generation.json").exists())

    def test_review_rejects_changed_user_turn_and_abnormal_first_stop(self):
        self.bundle(mode="diagnostic_only", review_guide=True)
        for index, (extra, error) in enumerate((
            ({"user_turn": "different"}, "exact submitted user turn"),
            ({"finish": "length"}, "normal stop before review"),
        )):
            with self.subTest(extra=extra):
                self.out = self.root / f"review-reject-{index}"
                with self.assertRaisesRegex(ValueError, error):
                    self.run_mock(self.prepare(), "# Draft\n", review_draft=True,
                                  corrections=["# Reviewed\n"], **extra)
                self.assertFalse((self.out / "generation.json").exists())

    def test_review_requires_declared_guide_before_any_model_call(self):
        self.bundle(mode="diagnostic_only")
        calls = []
        with self.assertRaisesRegex(ValueError, "declared readable review guide"):
            self.run_mock(self.prepare(), "# Draft\n", review_draft=True, calls=calls)
        self.assertEqual(calls, [])

    def test_review_guide_rejects_lookalikes_and_unreadable_inputs(self):
        for index, name in enumerate(("notreferences/draft-review.md", "raw/merge-input/references/draft-review.md")):
            with self.subTest(name=name):
                self.bundle(mode="diagnostic_only", review_guide=True)
                manifest_path = self.source / "job-manifest.json"
                manifest = json.loads(manifest_path.read_bytes())
                source = self.source / "references/draft-review.md"
                target = self.source / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes())
                manifest["files"][name] = manifest["files"].pop("references/draft-review.md")
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                self.out = self.root / f"invalid-guide-{index}"
                calls = []
                with self.assertRaisesRegex(ValueError, "declared readable review guide"):
                    self.run_mock(self.prepare(), "# Draft\n", review_draft=True, calls=calls)
                self.assertEqual(calls, [])

    def test_prepare_only_review_requires_readable_guide(self):
        self.bundle(mode="diagnostic_only")
        self.assertEqual(writer.main(["--job", str(self.source), "--out", str(self.out),
                                      "--prepare-only", "--review-draft"]), 1)
        self.assertFalse((self.out / "protocol.json").exists())

    def test_correction_resumes_pinned_session_and_preserves_initial_evidence(self):
        self.bundle(mode="diagnostic_only")
        layout = self.prepare("high")
        failing = "# Report\n\n`[source](https://example.test)`\n"
        fixed = "# Report\n\n[source](https://example.test)\n"
        calls = []
        self.run_mock(layout, failing, correction_attempts=1, corrections=[fixed], calls=calls)
        runs = [(command, args) for command, args in calls if command[1] == "run"]
        self.assertEqual(len(runs), 2)
        pin = [self.mock, "run", "--standalone", "--model", "upstage/solar-pro4#high",
               "--agent", writer.AGENT, "--format", "json"]
        self.assertEqual(runs[0][0], [*pin, "--title", "Solar synthesis report", writer.PROMPT])
        self.assertEqual(runs[1][0], [*pin, "--session", "ses_offline_fixture", writer.CORRECTION_PROMPT])
        self.assertEqual(runs[0][1][0], runs[1][1][0])
        self.assertLess(runs[1][1][4], runs[0][1][4])
        for index, expected in enumerate((failing, fixed), 1):
            attempt = self.out / f"attempt-{index:02d}"
            self.assertEqual((attempt / "report-original.md").read_bytes(), expected.encode())
            self.assertEqual(json.loads((attempt / "process.json").read_bytes())["report_sha256"],
                             sha256(expected.encode()).hexdigest())
            self.assertTrue(all((attempt / name).is_file() for name in (
                "events.jsonl", "stderr.log", "session-export.json", "final-check.log")))
        initial_export = json.loads((self.out / "attempt-01/session-export.json").read_bytes())
        final_export = (self.out / "session-export.json").read_bytes()
        self.assertEqual(final_export, (self.out / "attempt-02/session-export.json").read_bytes())
        final_messages = json.loads(final_export)["messages"]
        self.assertEqual(final_messages[:len(initial_export["messages"])], initial_export["messages"])
        self.assertEqual(final_messages[len(initial_export["messages"])]["text"], f'"{writer.CORRECTION_PROMPT}"')
        self.assertEqual((self.out / "report-original.md").read_bytes(), fixed.encode())
        generation = self.out / "generation.json"
        self.assertEqual(json.loads(generation.read_bytes())["assistant_messages_checked"], 3)
        self.assertEqual(verify_manifest(generation, layout[0] / "report.md", fixed.encode()), {})

    def test_correction_stops_at_requested_limit(self):
        self.bundle(mode="diagnostic_only")
        failing = "# Report\n\n`[source](https://example.test)`\n"
        with self.assertRaisesRegex(ValueError, "Final report check failed"):
            self.run_mock(self.prepare(), failing, correction_attempts=2,
                          corrections=[failing + "Still failing.\n", failing + "Still failing again.\n"],
                          user_turn="unquoted")
        self.assertEqual(sorted(path.name for path in self.out.glob("attempt-*")),
                         ["attempt-01", "attempt-02", "attempt-03"])
        self.assertFalse((self.out / "generation.json").exists())
        self.assertFalse((self.out / "report-original.md").exists())

    def test_default_does_not_continue_a_recognized_format_failure(self):
        self.bundle(mode="diagnostic_only")
        report = "# Report\n\n`[source](https://example.test)`\n"
        with self.assertRaisesRegex(ValueError, "Final report check failed"):
            self.run_mock(self.prepare(), report)
        self.assertEqual((self.out / "report-original.md").read_bytes(), report.encode())
        self.assertTrue((self.out / "session-export.json").exists())
        self.assertFalse(list(self.out.glob("attempt-*")))
        self.assertFalse((self.out / "generation.json").exists())

    def test_correction_rejects_other_checker_errors_and_unsafe_runs(self):
        self.bundle(mode="diagnostic_only")
        coded = "# Report\n\n`[source](https://example.test)`\n"
        for index, (report, extra, error) in enumerate((
            ("# Report\n\nee 101%\n", {}, "Final report check failed"),
            (coded, {"finish": "length"}, "Final report check failed"),
            (coded, {"mutate": "task.md"}, "mismatch"),
            (coded, {"recorded_report": "# Unauthored\n"}, "Replay bytes differ"),
            (coded, {"variant": "high"}, "Recorded assistant variant differs"),
        )):
            with self.subTest(extra=extra):
                self.out = self.root / f"ineligible-{index}"
                with self.assertRaisesRegex(ValueError, error):
                    self.run_mock(self.prepare(), report, correction_attempts=2, **extra)
                self.assertFalse((self.out / "attempt-02").exists())
                self.assertFalse((self.out / "generation.json").exists())

    def test_correction_rejects_changed_session_or_history(self):
        self.bundle(mode="diagnostic_only")
        coded = "# Report\n\n`[source](https://example.test)`\n"
        for extra, error in (
            ("wrong_resume_session", "Correction changed OpenCode session identity"),
            ("rewrite_history", "Correction export did not extend the verified session history"),
        ):
            with self.subTest(extra=extra):
                self.out = self.root / extra
                with self.assertRaisesRegex(ValueError, error):
                    self.run_mock(self.prepare(), coded, correction_attempts=2,
                                  corrections=["# Fixed\n"], **{extra: True})
                self.assertTrue((self.out / "attempt-02/process.json").exists())
                self.assertFalse((self.out / "attempt-03").exists())
                self.assertFalse((self.out / "generation.json").exists())

    def test_correction_requires_exact_uninterrupted_user_turn(self):
        self.bundle(mode="diagnostic_only")
        coded = "# Report\n\n`[source](https://example.test)`\n"
        for user_turn, error in (
            ("missing", "exact submitted user turn"),
            ("different", "exact submitted user turn"),
            ("intervening", "intervening turns"),
        ):
            with self.subTest(user_turn=user_turn):
                self.out = self.root / user_turn
                with self.assertRaisesRegex(ValueError, error):
                    self.run_mock(self.prepare(), coded, correction_attempts=2,
                                  corrections=["# Fixed\n"], user_turn=user_turn)
                self.assertTrue((self.out / "attempt-02/session-export.json").exists())
                self.assertFalse((self.out / "attempt-02/final-check.log").exists())
                self.assertFalse((self.out / "attempt-03").exists())
                self.assertFalse((self.out / "generation.json").exists())

    def test_elapsed_checks_can_exhaust_correction_budget_before_launch(self):
        self.bundle(mode="diagnostic_only")
        clock = SimpleNamespace(now=100, monotonic=lambda: clock.now, sleep=real_time.sleep)

        def after_logged(name):
            if name == "final-check.log":
                clock.now += 20

        calls = []
        with patch.object(writer, "time", clock), self.assertRaisesRegex(ValueError, "time budget exhausted"):
            self.run_mock(self.prepare(), "# Report\n\n`[source](https://example.test)`\n",
                          correction_attempts=1, calls=calls, after_logged=after_logged)
        self.assertEqual(sum(command[1] == "run" for command, _ in calls), 1)
        self.assertFalse((self.out / "generation.json").exists())

    def test_mock_high_run_publishes_export_compatible_generation(self):
        self.bundle()
        job, out, protocol = self.prepare("high", ["research/supplement.png"])
        config = json.loads((job / writer.CONFIG).read_bytes())
        self.assertEqual(config["providers"], {"upstage": {"models": {"solar-pro4": {"body": {"temperature": 0.2}}}}})
        self.assertEqual(config["model"], "upstage/solar-pro4#high")
        self.assertEqual(protocol["requested_temperature"], 0.2)
        report = "# Report\n\n" + "\n\n".join(f"![figure]({img})" for img in protocol["required_images"]) + "\n"
        self.run_mock((job, out, protocol), report, cli_version="opencode v2.0.18", recorded_path="report.md")
        manifest = out / "generation.json"
        result = json.loads(manifest.read_bytes())
        self.assertEqual(result["variants"], ["high"])
        self.assertEqual(result["assistant_messages_checked"], 2)
        self.assertEqual(result["markdown_sha256"], sha256(report.encode()).hexdigest())
        self.assertEqual(result["pdf_layout_check"], "not_run")
        self.assertEqual(result["writer_input_verification_order"], "not_checked")
        expected_images = {name: sha256(PNG).hexdigest() for name in protocol["required_images"]}
        self.assertEqual(result["image_sha256"], expected_images)
        self.assertEqual(verify_manifest(manifest, job / "report.md", report.encode()), expected_images)
        self.assertEqual((out / "report-original.md").read_bytes(), report.encode())
        self.assertFalse((self.source / "report.md").exists())

    def test_private_generation_does_not_claim_publication_clearance(self):
        self.bundle()
        job, out, protocol = self.prepare("high")
        report = "# Report\n\nDiagnostic location: C:/SyntheticPrivate/notes.txt.\n\n"
        report += "\n\n".join(f"![figure]({img})" for img in protocol["required_images"]) + "\n"
        self.run_mock((job, out, protocol), report)
        generation = json.loads((out / "generation.json").read_bytes())
        self.assertTrue(generation["publication_review_required"])
        self.assertEqual(generation["scientific_review"], "pending")
        self.assertEqual(generation["markdown_sha256"], sha256(report.encode()).hexdigest())
        self.assertFalse((out / "authorship-excerpt.json").exists())
        self.assertTrue((out / "events.jsonl").is_file())
        self.assertTrue((out / "session-export.json").is_file())

    def test_combined_manifest_derives_all_image_paths_and_denies_ancestor_inputs(self):
        self.bundle(targets=("one", "two"))
        job, _, protocol = self.prepare()
        self.assertEqual(protocol["required_images"], [
            f"targets/{target}/figures/{img}" for target in ("one", "two")
            for img in ("target.png", "step.png")
        ])
        cfg = json.loads((job / "opencode.json").read_bytes())
        reads = [r["resource"] for r in cfg["agents"][writer.AGENT]["permissions"] if r["action"] == "read"]
        self.assertNotIn("targets/one/task.md", reads)
        self.assertNotIn("targets/two/context/raw/merge-input/past.json", reads)
        self.assertIn("targets/two/figures/step.png", reads)

    def test_supplemental_figures_are_optional_unless_selected(self):
        images = ["targets/one/research/view-a.png", "targets/one/research/view-b.png"]
        self.bundle(targets=("one", "two"), analysis_images=images)
        layout = self.prepare()
        route_images = [f"targets/{target}/figures/{img}" for target in ("one", "two")
                        for img in ("target.png", "step.png")]
        self.assertEqual(layout[2]["required_images"], route_images)
        report = "# Report\n\n" + "\n\n".join(f"![figure]({name})" for name in route_images) + "\n"
        self.run_mock(layout, report)
        self.assertEqual(json.loads((self.out / "generation.json").read_bytes())["image_sha256"],
                         {name: sha256(PNG).hexdigest() for name in route_images})

        self.out = self.root / "selected-supplement"
        layout = self.prepare(additional=[images[0]])
        self.assertEqual(layout[2]["required_images"], route_images + [images[0]])
        selected_report = report + f"\n![figure]({images[0]})\n"
        self.run_mock(layout, selected_report)
        self.assertIn(images[0], json.loads((self.out / "generation.json").read_bytes())["image_sha256"])

    def test_writer_stops_after_first_provider_rate_limit_event(self):
        self.out.mkdir()
        event = {"type": "retry", "attempt": 1,
                 "error": {"type": "provider.rate-limit", "status": 429}}
        code = "import json,time; print(json.dumps(" + repr(event) + "), flush=True); time.sleep(30)"
        result = writer.logged([sys.executable, "-c", code], self.source, self.out,
                               "events.jsonl", "stderr.log", 10, os.environ.copy(),
                               stop_on_rate_limit=True)
        self.assertEqual(result["status"], "rate_limited")
        self.assertEqual(result["rate_limit_event"]["attempt"], 1)
        self.assertLess(result["elapsed_seconds"], 5)

    def test_substitute_opencode_version_is_recorded_in_the_protocol(self):
        self.bundle()
        pinned = writer.VERSION
        try:
            self.assertEqual(writer.main(["--job", str(self.source), "--out", str(self.out),
                                          "--prepare-only", "--opencode-version", "2.5.1"]), 0)
            self.assertEqual(writer.VERSION_OUTPUTS, ("2.5.1", "opencode v2.5.1"))
            protocol = json.loads((self.out / "protocol.json").read_bytes())
            self.assertEqual(protocol["required_harness_version"], "2.5.1")
        finally:
            writer.set_harness_version(pinned)
        self.assertEqual(writer.VERSION_OUTPUTS, (pinned, f"opencode v{pinned}"))

    def test_malformed_opencode_version_is_rejected_before_any_change(self):
        self.bundle()
        self.assertEqual(writer.main(["--job", str(self.source), "--out", str(self.out),
                                      "--prepare-only", "--opencode-version", "latest"]), 1)
        self.assertEqual(writer.VERSION, "2.0.18")
        self.assertFalse(self.out.exists())

    def test_rejects_unindexed_supplemental_image_selection(self):
        self.bundle()
        with self.assertRaisesRegex(ValueError, "declared in research facts"):
            self.prepare(additional=["research/not-listed.png"])
        self.assertFalse(self.out.exists())

    def test_rejects_research_index_image_missing_from_job_manifest(self):
        name = "research/undeclared.png"
        self.bundle(analysis_images=[name])
        path = self.source / "job-manifest.json"
        manifest = json.loads(path.read_bytes())
        del manifest["files"][name]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Missing declared input"):
            self.prepare()
        self.assertFalse(self.out.exists())

    def test_diagnostic_wrapper_allows_no_images_and_rejects_an_image(self):
        self.bundle(mode="diagnostic_only")
        job, _, protocol = self.prepare()
        self.assertEqual(protocol["required_images"], [])
        verify_run = subprocess.run([sys.executable, "-B", job / "verify_inputs.py"], cwd=job,
                                    capture_output=True)
        self.assertEqual(verify_run.returncode, 0, verify_run.stderr)
        self.run_mock((job, self.out, protocol), "# Diagnostic\n\nInput failed.\n")
        self.assertEqual(json.loads((self.out / "generation.json").read_bytes())["variants"], ["default"])
        (job / "report.md").write_text("# Diagnostic\n\n![figure](research/supplement.png)\n", encoding="utf-8")
        check = subprocess.run([sys.executable, "-B", job / "check_report.py"], cwd=job, capture_output=True)
        self.assertEqual(check.returncode, 1)
        self.assertIn(b"Diagnostic report must not include images", check.stderr)

    def test_duplicate_placements_do_not_satisfy_missing_required_figure(self):
        self.bundle()
        layout = self.prepare()
        report = "# Report\n\n![one](figures/target.png)\n\n![repeat](figures/target.png)\n"
        with self.assertRaisesRegex(ValueError, "Final report check failed"):
            self.run_mock(layout, report)
        self.assertFalse((self.out / "generation.json").exists())
        self.assertIn(b"figures/step.png", (self.out / "final-check.log").read_bytes())

    def test_rejects_wrong_variant_and_unreplayable_report(self):
        for index, override in enumerate(({"variant": "high"}, {"recorded_report": "# Different\n"})):
            with self.subTest(override=override):
                if index == 0:
                    self.bundle(mode="diagnostic_only")
                self.out = self.root / f"trial-{index}"
                with self.assertRaisesRegex(ValueError, "differs|differ"):
                    self.run_mock(self.prepare(), "# Report\n", **override)
                self.assertFalse((self.out / "generation.json").exists())

    def test_relative_report_does_not_bypass_session_or_mutation_scope(self):
        self.bundle(mode="diagnostic_only")
        cases = (
            ({"recorded_directory": str(self.source)}, "Export session or job identity mismatch"),
            ({"other_write": True}, "Recorded successful write or edit outside the runtime report"),
        )
        for index, (override, error) in enumerate(cases):
            with self.subTest(override=override):
                self.out = self.root / f"path-trial-{index}"
                with self.assertRaisesRegex(ValueError, error):
                    self.run_mock(self.prepare(), "# Report\n", recorded_path="report.md", **override)
                self.assertFalse((self.out / "generation.json").exists())

    def test_rejects_changed_runtime_wrapper_before_export(self):
        self.bundle(mode="diagnostic_only")
        with self.assertRaisesRegex(ValueError, "Runtime helper or configuration changed"):
            self.run_mock(self.prepare(), "# Report\n", mutate="check_report.py")
        self.assertFalse((self.out / "session-export.json").exists())

    def test_wrappers_use_the_stage_time_checker_snapshot(self):
        self.bundle(mode="diagnostic_only")
        checkout = self.root / "source-checker"
        checkout.mkdir()
        for name in writer.CHECKER_FILES:
            (checkout / name).write_bytes((writer.SCRIPTS / name).read_bytes())
        source = checkout / "check_report.py"
        stage_bytes = source.read_bytes() + b"\n# stage-time fixture\n"
        source.write_bytes(stage_bytes)
        with patch.object(writer, "SCRIPTS", checkout):
            job, out, protocol = self.prepare()
        staged = out / writer.CHECKER_DIR / source.name
        self.assertEqual(staged.read_bytes(), stage_bytes)
        self.assertEqual(protocol["checker_source_sha256"][source.name], sha256(stage_bytes).hexdigest())
        source.write_bytes(b"raise SystemExit('unrelated later source change')\n")
        self.run_mock((job, out, protocol), "# Diagnostic\n\nInput failed.\n")
        self.assertTrue((out / "generation.json").exists())

    def test_rejects_tampered_checker_snapshot_before_launching_writer(self):
        self.bundle(mode="diagnostic_only")
        layout = self.prepare()
        (self.out / writer.CHECKER_DIR / "check_report.py").write_bytes(b"# Unexpected change\n")
        with self.assertRaisesRegex(ValueError, "Staged checker source changed"):
            self.run_mock(layout, "# Diagnostic\n")
        self.assertFalse((self.out / "events.jsonl").exists())

    def test_rejects_wrong_cli_version_before_starting_writer(self):
        self.bundle(mode="diagnostic_only")
        for index, version in enumerate(("opencode v2.0.19", "opencode v2.0.18-beta",
                                         "shim opencode v2.0.18", "opencode v2.0.18\nextra")):
            with self.subTest(version=version):
                self.out = self.root / f"wrong-version-{index}"
                with self.assertRaisesRegex(ValueError, "Expected OpenCode"):
                    self.run_mock(self.prepare(), "# Report\n", cli_version=version)
                self.assertFalse((self.out / "events.jsonl").exists())
                self.assertFalse((self.out / "generation.json").exists())

    def test_rejects_existing_report_configuration_output_and_mutated_input(self):
        self.bundle()
        for name in ("report.md", "opencode.json", "opencode.jsonc"):
            with self.subTest(name=name):
                path = self.source / name
                path.touch()
                with self.assertRaisesRegex(ValueError, "already contains"):
                    self.prepare()
                path.unlink()
        self.out.mkdir()
        with self.assertRaisesRegex(ValueError, "new output directory"):
            self.prepare()
        self.out.rmdir()
        (self.source / "task.md").write_bytes(b"# Changed\n")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.prepare()

    def test_timeout_stops_only_the_spawned_child(self):
        command = [sys.executable, "-B", "-c", "import time; time.sleep(30)"]
        with subprocess.Popen(command) as independent:
            try:
                result = writer.logged(command, self.root, self.root, "child.log", "child.stderr.log", 0.1, None)
                self.assertEqual(result["status"], "timeout")
                self.assertIsNotNone(result["returncode"])
                self.assertIsNone(independent.poll())
            finally:
                independent.terminate()


if __name__ == "__main__":
    unittest.main()
