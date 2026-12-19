import os
from pathlib import Path
from shutil import copyfile
import subprocess
import tempfile
import unittest


VERIFIER = Path(__file__).resolve().parents[1] / "harnesses" / "pi" / "verifier"
POWERSHELL = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
WORD_STUB = r"""
function Trace-WordTest([string]$Event) {
    [IO.File]::AppendAllText($env:PI_WORD_TEST_TRACE, $Event + [Environment]::NewLine)
}

$script:testActivated = $false
$script:testWindow = [pscustomobject]@{ Kind = 'window' }
$script:testDocument = [pscustomobject]@{ Kind = 'document'; FullName = '' }
$script:testDocuments = [pscustomobject]@{ Kind = 'documents'; Count = 0 }
$script:testProtected = [pscustomobject]@{ Kind = 'protected'; Count = 0 }
$script:testWord = [pscustomobject]@{ Kind = 'application' }
$script:testProcess = [pscustomobject]@{ Id = 222 }

$script:testWord | Add-Member ScriptProperty Documents {
    Trace-WordTest 'get-documents'
    $script:testDocuments
}
$script:testWord | Add-Member ScriptProperty ProtectedViewWindows {
    Trace-WordTest 'get-protected'
    $script:testProtected
}
$script:testDocument | Add-Member ScriptProperty ActiveWindow {
    Trace-WordTest 'get-active-window'
    $script:testWindow
}
$script:testDocuments | Add-Member ScriptMethod Open {
    param($Filename)
    Trace-WordTest 'open'
    $script:testDocuments.Count = 1
    $script:testDocument.FullName = $Filename
    $script:testDocument
}
$script:testDocument | Add-Member ScriptMethod ExportAsFixedFormat {
    param($Filename)
    Trace-WordTest 'export'
    if ($env:PI_WORD_TEST_CASE -like 'export-error*') { throw 'Original fixture export error' }
    [IO.File]::WriteAllText($Filename, 'stub PDF')
}
$script:testDocument | Add-Member ScriptMethod Close {
    Trace-WordTest 'close'
    $script:testDocuments.Count = 0
    if ($env:PI_WORD_TEST_CASE -eq 'busy') { $script:testProtected.Count = 1 }
}
$script:testWord | Add-Member ScriptMethod Quit { Trace-WordTest 'quit' }
$script:testProcess | Add-Member ScriptProperty Handle {
    Trace-WordTest 'pin-handle'
    [IntPtr]123
}
$script:testProcess | Add-Member ScriptProperty HasExited {
    Trace-WordTest 'check-handle'
    $env:PI_WORD_TEST_CASE -eq 'stale'
}
$script:testProcess | Add-Member ScriptMethod WaitForExit {
    param($Milliseconds)
    Trace-WordTest "wait:$Milliseconds"
    if ($env:PI_WORD_TEST_CASE -eq 'export-error-wait-error') { throw 'Secondary fixture wait error' }
    return $env:PI_WORD_TEST_CASE -notlike '*timeout'
}
$script:testProcess | Add-Member ScriptMethod Dispose { Trace-WordTest 'dispose' }

function Get-Process {
    [CmdletBinding()]
    param([string]$Name)
    if ($Name -ne 'WINWORD') { throw 'Unexpected process lookup' }
    [pscustomobject]@{ Id = 111 }
    if ($script:testActivated) { $script:testProcess }
}
function New-Object {
    [CmdletBinding()]
    param([string]$ComObject)
    if ($ComObject -ne 'Word.Application') { throw 'Unexpected COM object' }
    Trace-WordTest 'activate-stub'
    $script:testActivated = $true
    $script:testWord
}
function Get-WordWindowProcessId($Application) {
    Trace-WordTest "hwnd:$($Application.Kind)"
    if ($env:PI_WORD_TEST_CASE -eq 'unowned') { return 111 }
    return 222
}
function Release-WordComReference($Reference) {
    if ($null -ne $Reference) { Trace-WordTest "release:$($Reference.Kind)" }
}
"""


def fold_stderr(text):
    # Windows PowerShell can wrap inside a word when the script path is long.
    return "".join(text.split())


class WordShutdownDiagnosticTests(unittest.TestCase):
    def test_fold_stderr_rejoins_split_export_method_and_error(self):
        wrapped = 'Exception calling "Exp\r\n    ortAsFixedFormat": "Original fix\r\n    ture export error"'
        self.assertEqual(fold_stderr(wrapped), 'Exceptioncalling"ExportAsFixedFormat":"Originalfixtureexporterror"')


@unittest.skipUnless(os.name == "nt" and POWERSHELL.is_file(), "Windows PowerShell 5.1 required")
class PiWordShutdownTests(unittest.TestCase):
    def run_helper(self, case):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            helper = root / "export_temporary_pdf.ps1"
            copyfile(VERIFIER / helper.name, helper)
            (root / "word_window_pid.ps1").write_text(WORD_STUB, encoding="utf-8")
            docx, pdf, trace = root / "check.docx", root / "check.pdf", root / "trace.txt"
            original = b"synthetic scratch DOCX"
            docx.write_bytes(original)
            env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
            env.update(PI_WORD_TEST_TRACE=str(trace), PI_WORD_TEST_CASE=case)
            result = subprocess.run(
                [str(POWERSHELL), "-NoProfile", "-NonInteractive", "-STA", "-File", str(helper),
                 "-Docx", str(docx), "-Pdf", str(pdf)],
                cwd=root, env=env, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(docx.read_bytes(), original)
            return result, trace.read_text().splitlines(), pdf.is_file()

    def test_releases_child_references_once_then_quits_waits_and_disposes(self):
        result, trace, has_pdf = self.run_helper("success")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(has_pdf)
        self.assertEqual(result.stderr, "")
        self.assertRegex(result.stdout, r"OwnedWordPid=222\s+WordPostQuitElapsedMs=\d+")
        self.assertEqual(trace, [
            "activate-stub", "pin-handle", "get-documents", "get-protected", "open", "get-active-window",
            "hwnd:window", "release:window", "check-handle", "export", "close", "release:document",
            "release:protected", "release:documents", "quit", "release:application", "wait:20000", "dispose",
        ])

    def test_timeout_preserves_retry_and_disposes_the_pinned_handle(self):
        result, trace, has_pdf = self.run_helper("timeout")
        self.assertEqual(result.returncode, 75, result.stderr)
        self.assertTrue(has_pdf)
        self.assertIn("Owned Word PID 222 remained after Quit (20-second grace).", result.stderr)
        self.assertEqual(trace[-4:], ["quit", "release:application", "wait:20000", "dispose"])

    def test_export_exception_still_waits_after_quit_and_preserves_the_export_error(self):
        for case in ("export-error", "export-error-timeout", "export-error-wait-error"):
            with self.subTest(case=case):
                result, trace, has_pdf = self.run_helper(case)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(has_pdf)
                stderr = fold_stderr(result.stderr)
                self.assertIn("ExportAsFixedFormat", stderr)
                self.assertIn(fold_stderr("Original fixture export error"), stderr)
                self.assertNotIn(fold_stderr("Secondary fixture wait error"), stderr)
                self.assertNotIn(fold_stderr("remained after Quit"), stderr)
                self.assertEqual(trace[-4:], ["quit", "release:application", "wait:20000", "dispose"])
                self.assertRegex(result.stdout, r"OwnedWordPid=222\s+WordPostQuitElapsedMs=\d+")

    def test_a_remaining_protected_view_skips_quit_and_wait(self):
        result, trace, has_pdf = self.run_helper("busy")
        self.assertEqual(result.returncode, 75, result.stderr)
        self.assertTrue(has_pdf)
        self.assertIn("Quit was skipped for owned Word PID 222", result.stderr)
        self.assertNotIn("WordPostQuitElapsedMs", result.stdout)
        self.assertEqual(trace[-5:], ["release:document", "release:protected", "release:documents",
                                     "release:application", "dispose"])
        self.assertNotIn("quit", trace)
        self.assertNotIn("wait:20000", trace)

    def test_a_wrong_hwnd_or_stale_handle_never_quits_or_waits(self):
        for case in ("unowned", "stale"):
            with self.subTest(case=case):
                result, trace, has_pdf = self.run_helper(case)
                self.assertEqual(result.returncode, 75, result.stderr)
                self.assertFalse(has_pdf)
                self.assertNotIn("OwnedWordPid=", result.stdout)
                self.assertIn("did not bind to new PID 222", result.stderr)
                self.assertIn("release:window", trace)
                self.assertIn("close", trace)
                self.assertNotIn("quit", trace)
                self.assertNotIn("wait:20000", trace)
                self.assertEqual(trace[-1], "dispose")


if __name__ == "__main__":
    unittest.main()
