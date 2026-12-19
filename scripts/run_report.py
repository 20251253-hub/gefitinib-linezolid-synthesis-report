"""게피티닙·리네졸리드 보고서를 한 번에 만든다.

저장된 경로·조건·수율 근거로 작업을 준비하고, 선언 입력을 검증한 뒤,
Solar Pro 4가 skill을 읽고 보고서를 작성하게 하고, DOCX와 PDF로 내보낸다.

  python scripts/run_report.py                      준비와 검증까지만 한다
  python scripts/run_report.py --opencode <경로>     보고서 작성과 내보내기까지 한다

작성에는 본인의 승인된 Upstage 연결이 설정된 네이티브 OpenCode가 필요하다.
PDF 내보내기에는 현재 Windows 사용자로 실행되는 데스크톱 Word가 필요하다.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True

PROJECT = Path(__file__).resolve().parent.parent
SCRIPTS = PROJECT / "scripts"
TOTAL_STEPS = 4


class StepError(RuntimeError):
    """실행을 더 진행할 수 없는 상태."""


def announce(number, text):
    print(f"\n[{number}/{TOTAL_STEPS}] {text}", flush=True)


def run_step(arguments, *, what):
    """스크립트를 실행하고 마지막 출력 줄을 돌려준다."""
    result = subprocess.run([sys.executable, "-B", *[str(part) for part in arguments]],
                            cwd=PROJECT, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    output = (result.stdout or "").strip()
    if output:
        print(output, flush=True)
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        raise StepError(f"{what} 실패: " + (detail[-1] if detail else f"종료 코드 {result.returncode}"))
    return output.splitlines()[-1] if output else ""


def opencode_version(executable):
    """네이티브 OpenCode가 보고하는 버전. 확인할 수 없으면 None."""
    try:
        result = subprocess.run([str(executable), "--version"], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    found = re.search(r"(\d+\.\d+\.\d+)", (result.stdout or "") + (result.stderr or ""))
    return found.group(1) if found else None


def find_opencode():
    """흔한 설치 위치에서 네이티브 OpenCode를 찾는다."""
    candidates = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "npm/node_modules/@opencode/cli/bin/opencode.exe")
    candidates.append(PROJECT / "tools/opencode/opencode.exe")
    located = shutil.which("opencode")
    if located:
        candidates.append(Path(located))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def missing_export_packages():
    """DOCX·PDF 내보내기에 필요한데 설치되지 않은 패키지 이름."""
    missing = []
    for module, package in (("docx", "python-docx"), ("pypdf", "pypdf")):
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    return missing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, help="새 출력 폴더. 생략하면 runs/report-<시각>")
    parser.add_argument("--opencode", type=Path,
                        help="네이티브 OpenCode 실행 파일. 생략하면 흔한 위치에서 찾는다")
    parser.add_argument("--opencode-version", metavar="VERSION",
                        help="검사할 OpenCode 버전. 생략하면 실행 파일이 보고하는 값을 쓴다")
    parser.add_argument("--prepare-only", action="store_true",
                        help="모델을 호출하지 않고 준비와 검증까지만 한다")
    parser.add_argument("--section-format", choices=("pretty", "compact"), default="pretty",
                        help="연구 자료 표기. OpenCode는 pretty, Pi는 compact")
    parser.add_argument("--timeout", type=int, default=3600, help="작성 제한 시간(초)")
    parser.add_argument("--skip-pdf", action="store_true", help="Word가 없을 때 PDF 단계를 건너뛴다")
    args = parser.parse_args(argv)

    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    out = (args.out or PROJECT / "runs" / f"report-{stamp}").resolve()
    job = out / "job"
    writer_out = out / "writer"

    try:
        if out.exists():
            raise StepError(f"출력 폴더가 이미 있다. 새 경로를 지정한다: {out}")

        executable = None
        version = None
        if not args.prepare_only:
            executable = args.opencode.resolve() if args.opencode else find_opencode()
            if executable is None:
                print("OpenCode를 찾지 못했다. 준비와 검증까지만 진행한다.\n"
                      "작성까지 하려면 --opencode 로 실행 파일 경로를 지정한다.", flush=True)
            else:
                version = args.opencode_version or opencode_version(executable)
                if version is None:
                    raise StepError(f"OpenCode 버전을 확인하지 못했다: {executable}")

        announce(1, "저장된 근거로 작업을 준비한다")
        run_step([SCRIPTS / "prepare_enriched_examples.py",
                  "--section-format", args.section_format, "--out", job], what="작업 준비")

        announce(2, "선언된 입력을 검증한다")
        run_step([SCRIPTS / "verify_solar_inputs.py", "--job", job], what="입력 검증")

        if executable is None:
            print(f"\n준비 완료: {job}")
            print("Solar 작성까지 하려면 아래를 실행한다.")
            print(f"  python scripts/run_report.py --opencode <OpenCode 실행 파일 경로>")
            return 0

        missing = missing_export_packages()
        if missing and not args.skip_pdf:
            raise StepError("내보내기에 필요한 패키지가 없다: " + ", ".join(missing)
                            + "  (pip install " + " ".join(missing) + ")")

        announce(3, f"Solar Pro 4가 skill을 읽고 보고서를 작성한다 (OpenCode {version})")
        print("몇 분에서 수십 분이 걸린다. 사용량 한도에 걸리면 즉시 멈추고 기록을 남긴다.", flush=True)
        writer_arguments = [SCRIPTS / "run_solar_writer.py", "--job", job, "--out", writer_out,
                            "--opencode", executable, "--opencode-version", version,
                            "--timeout", str(args.timeout), "--correction-attempts", "2",
                            "--review-draft"]
        if os.name == "nt" and not args.skip_pdf:
            writer_arguments.append("--check-pdf")
        run_step(writer_arguments, what="보고서 작성")

        status = writer_out / "attempt-status.json"
        generation = writer_out / "generation.json"
        if status.is_file() and not generation.is_file():
            print(f"\n사용량 한도로 작성이 중단됐다. 기록: {status}")
            print("한도가 풀린 뒤 새 출력 폴더로 다시 실행한다.")
            return 2
        if not generation.is_file():
            raise StepError("작성 기록(generation.json)이 만들어지지 않았다")

        announce(4, "DOCX와 PDF로 내보낸다")
        export_arguments = [SCRIPTS / "export_report.py", "--markdown", writer_out / "job/report.md",
                            "--generation-manifest", generation, "--output", out / "report.docx"]
        if not args.skip_pdf:
            export_arguments += ["--pdf", out / "report.pdf"]
        run_step(export_arguments, what="내보내기")

        print(f"\n완료: {out}")
        print(f"  보고서 DOCX  {out / 'report.docx'}")
        if not args.skip_pdf:
            print(f"  보고서 PDF   {out / 'report.pdf'}")
        print(f"  작성 기록    {generation}")
        return 0
    except StepError as error:
        print(f"\n중단: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n사용자가 중단했다.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
