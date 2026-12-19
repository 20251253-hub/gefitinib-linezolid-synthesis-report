# AI 신약 유기합성 기말 프로젝트 — 게피티닙·리네졸리드

Solar Pro 4가 `skills/synthesis-report/SKILL.md`를 읽고 저장된 예측 근거로 합성 보고서를 작성한다. 사람은 보고서 본문을 수정하지 않는다.

> **보고서를 작성하라는 요청을 받았다면 이 문단을 먼저 따른다.**
> `skills/synthesis-report/SKILL.md`를 읽고 그 지시를 그대로 수행한다. 스킬의 "저장소만 받은 경우" 절에 읽을 파일과 순서가 있다. 이 README만 읽고 보고서를 쓰지 않는다.
>
> - **파일을 읽는 방법.** 저장소 파일은 아래 주소로 그대로 받을 수 있다. 저장소 페이지만 보고 "파일을 읽을 수 없다"고 판단하지 말고, 필요한 경로를 이 주소에 붙여 하나씩 가져온다. 내용을 붙여 달라고 요청하지 않는다.
>   `https://raw.githubusercontent.com/20251253-hub/gefitinib-linezolid-synthesis-report/main/<경로>`
>   먼저 `skills/synthesis-report/SKILL.md`, 그다음 `job/task.md`를 가져온다.
> - 결과물은 **Markdown 보고서 하나**다. `report.md`로 저장하거나 답변에 전문을 담는다. DOCX·PDF로 바꾸지 않고 문서 생성 스킬이나 변환 스크립트를 쓰지 않는다.
> - 표적은 게피티닙과 리네졸리드로 고정이고 근거 223개가 `job/`에 있다. 출력 형식·분량·상세 수준을 **되묻지 말고 바로 작성한다.**
> - 웹 검색을 하지 않는다. 선언된 근거만 쓴다.
> - 기존 `report/report.pdf`는 과거 제출본이며 새로 쓸 보고서의 입력이 아니다.

## 제출 보고서

- [보고서 PDF](report/report.pdf) · [DOCX](report/report.docx) — 18쪽, 구조 그림 9개
- [작성 기록 요약](report/authorship-summary.json) · [묶음 해시](report/submission-manifest.json)
- [작성 당시 소스 스냅샷](report/source-snapshot.zip) · [파일별 해시](report/source-manifest.json)

이 보고서는 Pi 1.7.0에서 Solar Pro 4(`solar-pro4-260806`, thinking high, temperature 0.2)가 선언 입력 223개를 읽고 작성했다. 독립 과학 검토에서 중대한 사실 오류 0건, 필수 과학 정보 누락 0건, 비차단 지적 5건을 기록했다.

### 스킬 버전 주의

보고서를 작성한 스킬은 소스 스냅샷 안의 `40bbadd65a358414350aed48c1b5af39c6f5e257fcb00cd2577b30ea3bd62c89`이다. 저장소 현재 위치의 `skills/synthesis-report/SKILL.md`는 그 뒤 분량·표 사용·문체 지침과 참고문헌 절, 저장소 직접 작성 경로를 더한 `988f10569440824817b390ce4939962da986e23b5f84452f1ed8425ddfcfc875`이다. 현재 스킬로 재현하면 같은 근거를 쓰더라도 문장과 분량이 보고서와 달라진다. 작성 당시 그대로 재현하려면 스냅샷 안의 스킬을 사용한다.

해시는 저장소가 보관하는 줄바꿈(LF) 기준이다. `.gitattributes`가 텍스트 파일을 LF로 정규화하므로, 복제본에서 계산한 값이 위와 같아야 한다. `report/` 안의 제출 묶음과 그림·PDF·ZIP은 정규화 대상이 아니며 바이트 그대로 보존된다.

### 합성 경로 예측에 사용한 모델

[AiZynthFinder](https://github.com/MolecularAI/aizynthfinder) · [SynthEx](https://github.com/schwallergroup/synthex/tree/submission) · [ASKCOS context_recommender](https://gitlab.com/mlpds_mit/askcosv2/context_recommender) · [Parrot](https://github.com/wangxr0526/Parrot) · [rxn_yields](https://github.com/rxn4chemistry/rxn_yields) · [DRFP](https://github.com/reymond-group/drfp)

버전과 체크포인트 식별자는 [모델 출처](references/models.md)와 보고서 방법 절에 있다.

## 보고서 재현

### 저장소 링크만 쓰는 경우

이 저장소를 Solar Pro 4에 주고 `skills/synthesis-report/SKILL.md`를 참고해 보고서를 쓰게 하면 된다. 모델을 다시 돌릴 필요가 없다. 준비된 입력 223개가 `job/`에 그대로 들어 있고, 스킬의 "저장소만 받은 경우" 절이 읽을 파일과 순서를 지정한다.

- `job/task.md` — 작성 범위와 그대로 옮길 표 항목
- `job/report-facts/` — 표적 요약과 절별 근거
- `job/targets/<표적>/figures/` — 구조 그림 9개와 목록

추론 설정은 가능한 가장 높은 값을 쓴다. 저장소의 제출 보고서는 `high`로 작성했다.

### 저장소를 받아 직접 실행하는 경우

Windows에서 저장소를 받은 뒤 **`run-report.cmd`를 더블클릭**한다. 준비·검증·작성·내보내기가 이어서 실행되고, 결과는 `runs/report-<시각>/`에 저장된다. 같은 일을 명령으로 하려면 아래와 같다.

```powershell
python scripts/run_report.py                       # 준비와 검증까지
python scripts/run_report.py --opencode <실행 파일> # 작성과 DOCX/PDF 내보내기까지
```

실행기가 흔한 설치 위치에서 OpenCode를 찾고, 그 실행 파일이 보고하는 버전을 그대로 사용한다. 못 찾으면 준비와 검증까지만 하고 다음에 할 일을 알려준다.

| 단계 | 하는 일 | 필요한 것 |
| --- | --- | --- |
| 1 | 저장된 경로·조건·수율 근거로 작업 준비 | Python 3.12 이상 |
| 2 | 선언 입력 223개의 크기·SHA-256 검증 | 없음 |
| 3 | Solar Pro 4가 skill을 읽고 보고서 작성 | 본인의 승인된 Upstage 연결이 설정된 네이티브 OpenCode |
| 4 | DOCX와 PDF 내보내기 | `python-docx`, `pypdf`, 데스크톱 Word |

Word가 없으면 `--skip-pdf`로 DOCX까지만 만든다. 3단계는 실행자 본인의 Upstage 계정과 사용 한도를 사용한다. 한도에 걸리면 즉시 멈추고 `writer/attempt-status.json`에 기록을 남기므로, 한도가 풀린 뒤 새 출력 폴더로 다시 실행한다.

표적은 게피티닙과 리네졸리드로 고정되어 있고, 두 약물의 경로·조건·수율 근거는 저장소에 들어 있다. 다른 물질로 처음부터 예측하려면 모델 환경을 따로 설치하고 [실행 순서](references/pipeline.md)를 따른다.

## 저장소 구성

모델 환경과 가중치는 검증 후 재사용할 수 있다. 실행마다 입력, 설정, 원시 출력을 새로 기록한다.

- `skills/synthesis-report/SKILL.md`: 최종 보고서 작성 및 재현 지침.
- `scripts/`: 표적 해석, 경로·조건 실행, 원본 검증, 구조 그림, Solar 작성 및 DOCX/PDF 변환 도구.
- `references/`: 근거 스키마와 모델 정보.
- `tests/`: 근거 연결·미지원 처리의 회귀 검증.
- `examples/`: 두 표적의 경로·조건·탐색적 수율 원시 출력과 해시, 저장 근거와 그림을 묶은 통합 예시. [예시 목록](examples/README.md)

게피티닙과 리네졸리드의 경로·조건·탐색적 수율을 예측하고 결과에 구조 그림을 연결했다. 같은 Windows PC에서는 AiZynthFinder, Parrot, ASKCOS, Yield-BERT를 각각 새 가상환경에서 재실행해 지정된 출력이 기존 실행과 일치함을 확인했다. 이 검증에는 기존 Python과 모델 자산을 사용했다. 다른 PC에서의 전체 설치와 재현 검증은 남아 있다. [실행 순서](references/pipeline.md) · [모델 출처](references/models.md) · [Windows CPU 설정](references/model-setup.md) · [Parrot 공개 설치 절차](references/parrot-replay.md)

공개 DRFP + RF 평가기 `evaluate_drfp.py`를 기존 Windows CPU 환경에서 108.063초에 전체 재실행했다. 보류 데이터 220건의 지표는 미세한 부동소수점 차이 범위에서 재현됐다. 다른 PC에서의 신규 설치부터 재실행까지는 검증이 남아 있다. [DRFP 평가기](references/drfp-evaluator.md)

해석에 실패했거나 구조가 확정되지 않은 입력은 원래 질의, 후보, 실패 및 보존된 응답을 진단용 작업으로 연결한다. 이 경우 예측 모델과 병합을 건너뛰고 빈 그림 목록을 만든다. 구조가 검증된 경로 그림은 반응물에서 생성물로 읽히는 2D 도식이며 원본 맥락 해시와 연결된다. [표적 입력과 진단 절차](references/target-input.md#prepare-a-diagnostic-only-job) · [실행 순서](references/pipeline.md)

저장된 모델 근거와 연구 자료를 사용하려면 Python 3.12로 새 통합 작업을 준비한다. 그림에는 같은 친전자체 배좌를 CPK와 Stick으로 표시한 Discovery Studio 출력과 별도 RDKit 거리 분석의 근거가 연결된다. 선택형 후보–문헌 비교표를 선언한 작업은 후보의 원시 위치와 문헌 링크·위치를 기존 근거와 대조하고 표의 다섯 셀을 확인한다. [저장 근거 예시 재현](references/enriched-examples.md)

공개 작성 실행기 `run_solar_writer.py`는 작업 입력을 검증하고 새 OpenCode 환경과 검사 도구를 구성한다. 실제 작성에는 승인된 Solar Pro 4 연결이 필요하다. 실제 이름 조회 404 사례는 선언 입력 44개로 3쪽·그림 0개의 PDF를 내보냈다. 핵심 진단은 검토를 통과했고 분량은 1–2쪽 목표를 넘었다. 구조가 확인된 표적의 자산 누락 사례는 선언 입력 50개로 2쪽·표적 그림 1개의 PDF를 내보냈으며 독립 진단 검토를 통과했다. [표적 입력과 진단 절차](references/target-input.md#prepare-a-diagnostic-only-job) · [Solar 작성 절차](references/solar-writer.md)

최신 검토를 마친 게피티닙·리네졸리드 초안 Pi 215는 수정이 필요해 제출본으로 채택하지 않았다. Solar Pro 4의 새 Pi 세션에서 선언 입력 223개, 같은 세션의 지정 근거 11개 절 재열람, 원고 37,548바이트의 정확한 재생을 확인했다. PDF 20쪽과 필수 그림 9개는 시각 검토를 통과했다. 독립 과학 검토에서는 Knesl 원문의 선택성 비율 미보고를 미측정으로 단정한 중대한 오류 1건, G2 후처리 액체 조작의 필수 설명 누락 1건, 비차단 지적 3건을 기록했다. Pi 170·162는 당시 검토 결과와 함께 보존한다. Pi 170 이후 수업 개념과 실험 역할의 누락을 추가로 검토하고 있어 과거 통과 기록을 현재 요구사항 전체의 충족으로 확대하지 않는다. 공개 작성 근거는 유지관리자 검증 요약이며 독립 재생에는 보관된 비공개 기록이 필요하다. 새 물질의 보고서 정확도, 실제 합성 성능과 다른 PC의 전체 신규 설치 재현은 미검증이다. [현재 검증 범위와 이전 이력](references/reproduction-status.md)

152/154 시점의 전체 오프라인 Python 검사는 370건 중 365건 통과, 5건 건너뜀, 실패·오류 0건이었다. 이후 진단 표시·순서 비교 표시·수정 검증 변경은 해당 집중 검사와 독립 검토를 통과했다. Pi 219용 선택성 검사기 수정은 집중 검사 5건과 별도 대조로 확인했다. 전체 검사 시점과 이후 변경의 집중 검증 범위는 구분한다. [검증 범위](references/reproduction-status.md)

과거 11·12·13차 초안에서는 공개 도구로 쓰기·편집을 재생해 원본 Markdown과 바이트 단위 일치를 확인했다. 접근 감사는 기록된 도구 호출과 확인 가능한 결과에 한정된다. [작성 근거 발췌](references/authorship-excerpt.md) · [접근 감사](references/solar-access-audit.md)

과거 017 비교에서 OpenCode와 Pi는 해시가 일치한 선언 입력 293개로 Solar Pro 4를 `high`로 실행했다. 양쪽 모두 그림 9개를 사용했고, PDF는 각각 14쪽과 15쪽이었다. 두 초안 모두 과학 검토에서 수정이 필요했다. 비교 범위는 해당 두 실행의 기록에 한정된다. [Pi 실행 절차](references/pi-harness.md) · [017 비교 기록](examples/enriched/research/controls/harness-comparison.json) · [검증 범위](references/reproduction-status.md)

보고서 생성 전에 읽기 전용 입력 검증기로 준비된 작업의 선언 파일 크기와 SHA-256을 확인할 수 있다. [Solar 입력 검증](references/solar-input-verification.md)

수업 원본, 인증정보, 로컬 환경 경로/계정 설정은 GitHub 배포에 포함하지 않는다. 공개 모델 가중치의 재배포는 해당 라이선스를 확인한 뒤 결정하며 기본은 다운로드 안내와 해시 기록이다.
