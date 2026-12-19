# 새 물질 처리 순서

압축을 풀고 이 문서와 함께 `scripts/`가 있는 저장소 루트에서 PowerShell 명령을 실행한다. [보고서용 Python 준비](model-setup.md#보고서용-python-준비)에서 `$ProjectPython`을 설정한다. 새 표적과 진단 작업에는 RDKit·Pillow가 필요하고, 보고서 준비·검사에는 `python-docx`·`pypdf`가 필요하다. 경로·조건·수율 모델은 각각 별도 환경과 검증된 자산을 사용한다. [모델 설정](model-setup.md)

저장된 게피티닙·리네졸리드 근거로 통합 작업을 준비하려면 저장 근거 예시 재현 가이드를 사용한다. 아래 절차는 새 입력에서 모델 근거를 얻을 때 사용한다. [저장 근거 예시 재현](enriched-examples.md)

## 경로와 조건

1. [target-input](target-input.md)에 따라 원래 이름·CAS·CID 또는 SMILES를 해석한다. 예시는 이름을 사용한다. 해석 결과를 보존하고 `handoff_ready: true`일 때만 선택된 구조를 전달한다.

   ```powershell
   $RouteLabel = 'Gefitinib'
   $IdentityRun = 'runs/target-identity'
   & $ProjectPython -B scripts/resolve_target.py --name $RouteLabel --out $IdentityRun
   $Identity = Get-Content -LiteralPath (Join-Path $IdentityRun 'resolution.json') -Raw -Encoding UTF8 | ConvertFrom-Json
   if ($Identity.handoff_ready -ne $true) { throw 'Use the resolver diagnostic path below.' }
   $TargetSmiles = $Identity.selected.isomeric_smiles
   ```

   CID나 SMILES 예시를 사용했다면 결과를 읽기 전에 `$IdentityRun`을 해석 명령의 실제 `--out` 경로로 설정한다. 경로 보고서에 표시할 이름이 없으면 `$RouteLabel = $null`로 설정한다.

2. [AiZynthFinder 설치와 자산 준비](model-setup.md)를 마친 뒤 `$AiZynthPython`에 모델 환경의 실행 파일, `$AiZynthAssets`에 검증된 네 자산의 폴더를 지정한다. 아래 명령은 표시 이름을 지정한 경우에만 `--name`을 전달한다.

   ```powershell
   $RouteArgs = @('--smiles', $TargetSmiles, '--assets', $AiZynthAssets, '--out', 'runs/target-route')
   if (-not [string]::IsNullOrWhiteSpace($RouteLabel)) { $RouteArgs += @('--name', $RouteLabel) }
   & $AiZynthPython -B scripts/predict_route.py @RouteArgs
   ```

3. `& $ProjectPython -B scripts/build_report_context.py --route-run runs/target-route --out runs/target-context`로 맥락을 만든다. 조건·수율 실행의 입력은 이 폴더의 `condition-input.json`이다. 다른 경로를 선택하면 두 맥락 생성 명령에 같은 0부터 시작하는 `--route-index` 값을 사용하고, 선택한 경로의 입력을 모든 모델에 전달한다.
4. 선택한 반응이 있고 Parrot 환경·자산을 준비했다면 `$ParrotPython`과 `$ParrotRoot`를 지정한다. `& $ProjectPython -B scripts/predict_conditions.py --python $ParrotPython --vendor $ParrotRoot --input runs/target-context/condition-input.json --out runs/target-parrot`를 실행한다. [Parrot 설치와 재생](parrot-replay.md)
5. `$Context = 'runs/target-context/solar-context.json'`으로 시작한다. 연결할 Parrot 실행이 있으면 `& $ProjectPython -B scripts/build_report_context.py --route-run runs/target-route --condition-run runs/target-parrot --out runs/target-enriched`로 새 맥락을 만든 뒤 `$Context = 'runs/target-enriched/solar-context.json'`으로 바꾼다.
6. 자산을 준비한 모델에만 동일한 `runs/target-context/condition-input.json`을 전달한다. [ASKCOS 실행](askcos-runner.md)은 `--python`, `--source`, `--models`와 새 `--out runs/target-askcos`를 사용한다. [Yield-BERT 실행](yield-runner.md)은 `--python`, `--checkpoint`와 새 `--out runs/target-yield`를 사용한다.
7. 연결할 보조 실행이 있으면 `& $ProjectPython -B scripts/merge_auxiliary.py --context $Context --askcos-run runs/target-askcos --yield-run runs/target-yield --out runs/target-merged`를 실행한다. 실행하지 않은 모델의 옵션은 빼고, 병합이 성공하면 `$Context = 'runs/target-merged/solar-context.json'`으로 바꾼다. 연결할 실행이 없으면 지금의 `$Context`를 그대로 사용한다. [병합 기준](auxiliary-merge.md)
8. `& $ProjectPython -B scripts/render_context.py --context $Context --out runs/target-figures`로 그림을 만든다.
9. 그림과 같은 맥락으로 `& $ProjectPython -B scripts/prepare_solar_job.py --context $Context --figures runs/target-figures --skill skills/synthesis-report/SKILL.md --out runs/target-solar-job`를 실행한다. 문헌과 추가 분석은 `--reference`로 제공하고, 묶음에 없는 로컬 인용은 먼저 보완한다. [단일 작업 준비](solar-job.md) · [통합 작업 준비](combined-solar-job.md)

구조 그림의 `manifest.json`에는 반응 ID와 그림 파일, 분기 선행 단계, 입력 해시가 있다. 그림은 연결 구조를 보여주며 반응 기작·원자수지·성공 여부를 입증하지 않는다. `render_structures.py`는 초기 두 약물 파일 형식용이며, 새 물질은 `render_context.py`를 사용한다.

`build_report_context.py`가 경로와 Parrot를, `merge_auxiliary.py`가 ASKCOS와 YieldBERT를 연결한다. 각 단계에서 `evidence.json`을 검증한다. ASKCOS 결과를 Parrot 후보의 누락된 온도처럼 채워 넣지 않는다. 수율은 범위 검토 후 탐색 예측인지 유효한 대조가 있는지 표시하고, 없는 값은 null로 남긴다. 적용성 미확인 수율 숫자는 원시 진단 결과로만 보존하며, 검증된 수율 예측 표에는 포함하지 않는다.

### 실패와 반응이 없는 경우

각 결과 폴더는 새 경로여야 한다. 해석기가 `handoff_ready: false`로 종료하면 [진단 작업 준비 절차](target-input.md#prepare-a-diagnostic-only-job)에 따라 `resolution.json`의 실패와 후보를 그대로 보존한다. 후보를 선택하지 않고, 경로·조건·수율 예측과 7번 병합을 건너뛴다. 해석 맥락에서 빈 그림 목록을 만든 뒤, 같은 맥락과 그림 목록으로 `diagnostic_only` 작업을 준비한다.

명시적으로 입력한 SMILES의 파싱 실패를 **경로 실행 기록**으로 남겨야 하는 경우에는 원본의 유효하지 않은 SMILES를 그대로 2번의 `--smiles`에 전달한다. RDKit가 있는 경로 실행 환경에서 입력 검증은 모델 자산 확인이나 탐색보다 먼저 실행된다. `result.json`에서 `status: failed`, `stage: input_validation`, `error.code: invalid_smiles`를 확인하고 3번에서 맥락을 만든다. 이름·CAS·CID 또는 해석기의 미확정 후보를 이 경로에 전달하지 않는다.

이미 경로를 실행했으나 실패했거나 선택된 반응이 없으면 `result.json`을 보존하고 3번에서 맥락을 만든다. 4~7번을 건너뛰고 `$Context = 'runs/target-context/solar-context.json'`으로 설정한 뒤 8~9번을 진행한다. 작업 manifest의 `job_mode`는 검증된 구조 근거가 없으면 `diagnostic_only`, 검증된 `evidence.json`이 있으면 `report`다. `solar-context.json`의 `errors`에 자료 무결성 오류가 기록되어 있으면 원본 연결과 해시를 확인하고 다시 맥락을 생성한다.

## Solar 보고서

먼저 `& $ProjectPython -B scripts/verify_solar_inputs.py --job runs/target-solar-job`로 선언 입력을 확인한다. 모델 호출 없이 OpenCode 작업 환경을 살펴보려면 `& $ProjectPython -B scripts/run_solar_writer.py --job runs/target-solar-job --out runs/target-prepare --prepare-only`를 사용한다.

실제 OpenCode 작성은 승인된 Upstage 연결과 설치한 네이티브 OpenCode 2.0.18이 필요하다. `$OpenCode`에 해당 실행 파일을 지정한다. 아래 `--check-pdf`와 PDF 내보내기에는 현재 Windows 사용자에서 실행할 수 있는 데스크톱 Word가 필요하다.

```powershell
& $ProjectPython -B scripts/run_solar_writer.py --job runs/target-solar-job --out runs/target-solar-run --opencode $OpenCode --variant high --check-pdf
```

작성기가 만든 검증된 `generation.json`과 같은 실행의 `job/report.md`를 내보내기에 넘긴다.

```powershell
& $ProjectPython -B scripts/export_report.py --markdown runs/target-solar-run/job/report.md --generation-manifest runs/target-solar-run/generation.json --output runs/target-solar-run/report.docx --pdf runs/target-solar-run/report.pdf
```

Solar Pro 4가 `skills/synthesis-report/SKILL.md`, 위 맥락 JSON, 그림 manifest와 그림, 검증된 문헌 및 추가 분석을 읽게 한다. 실제 읽기·작성 도구 기록, 모델 식별자, 입력/skill 해시, 최종 Markdown 해시를 저장한다. [출력 형식](report-export.md)에 맞춰 Markdown을 생성한다.

선택한 하네스의 작성 절차에 따라 새 세션을 시작하고 내보내기용 작성 기록을 남긴다. 저장 근거 통합 예시는 OpenCode용으로 `--section-format pretty`, Pi용으로 `--section-format compact`를 지정해 준비한다. 과거 017 비교에서는 두 하네스가 해시가 일치하는 선언 입력 293개와 Solar Pro 4 High를 사용했고, 두 초안 모두 과학 검토에서 수정이 필요했다. [저장 근거 예시 재현](enriched-examples.md#prepare-a-job) · [OpenCode 작성 절차](solar-writer.md) · [Pi 실행 절차](pi-harness.md) · [017 비교 기록](../examples/enriched/research/controls/harness-comparison.json)

본문 검토에서 수정이 필요하면 skill 또는 연결 프롬프트를 고쳐 Solar로 다시 생성한다. 원시 데이터 오류는 데이터를 고치고 검증한 뒤 다시 생성한다. 사람이 최종 문장을 고친 결과를 Solar 생성물로 제출하지 않는다.

`export_report.py`로 DOCX를 만들고 `export_pdf.ps1` 또는 검증된 Word PDF 경로로 PDF를 생성한다. 실제 Solar 생성 근거가 없을 때는 `--draft`만 사용한다. 최대 20쪽과 그림·표 가독성을 실제 PDF에서 확인한다. 실행 환경 및 모델 자산이 다른 새 환경에서의 전체 재현과 실제 Solar 작성은 별도 검증 항목이다.
