# Parrot 조건 예측 실행

검증 대상은 공식 Parrot USPTO checkpoint이며 온도 예측을 사용하지 않는다. 별도 Python 환경에 Parrot의 호환 의존성이 있어야 한다. 이 도구는 학습·다운로드·설치를 실행하지 않는다.

```powershell
python scripts/predict_conditions.py --python <Parrot환경/python.exe> --vendor <Parrot저장소> --input reactions.json --out <새결과폴더>
```

입력은 `[{"target":"대상명","step_id":"s1","reaction_smiles":"반응물SMILES>>생성물SMILES"}]` 형식이다. 문자열은 실제 검증된 구조로 바꾼다. 각 target/step_id 쌍은 유일해야 한다. 분기 경로에도 고유ID를 쓴다.

`configs/config_inference_use_uspto.yaml`이 지정한 checkpoint 및 label mapping 파일을 읽는다. 모두 학습모델의 신뢰할 수 있는 공식 배포/검증된 자산이어야 한다. 최대 실행 시간은 240초다. `input.json`에는 전달받은 원본 바이트를 보존한다.

각 입력의 `target`과 `step_id`를 `input-audit.json`에 유지한다. 동일한 canonical reaction은 처음 나타난 순서의 `inference_index`를 공유하고 한 번만 추론한다. 원본 반응을 정규화할 수 없거나, 토큰이 누락되거나, vocabulary 밖의 토큰이 있거나, 길이 제한을 초과하면 해당 행과 사유를 audit에 기록한다. 배치는 `input_rejected`와 종료 코드 3으로 끝나며 후보 CSV를 생성하지 않는다.

CSV는 각 반응 그룹 첫 행에만 reaction SMILES가 있고 나머지 후보 행은 비어 있을 수 있다. 입력 순서만 믿지 말고 `input-audit.json`의 canonical input으로 매핑한다. catalyst/solvent/reagent slot과 beam score를 보존한다. 온도·시간·당량·수율은 이 checkpoint의 예측값이 아니다.

새 출력 폴더를 사용한다. HF offline 모드를 사용하며 유료 API를 호출하지 않는다. 의존성/모델 문제와 화학적 적용성 문제는 별도로 보고한다. 최종 skill의 실행 모델 선택은 가용 자산과 명시된 한계를 근거로 한다.

## 완료 기록 v2

실행이 끝난 뒤 `process.json`에 `schema_version: 2`, 상태, worker 종료 코드, 그리고 보존한 최상위 파일의 SHA-256 및 바이트 수를 기록한다. 성공하려면 worker 종료 코드 0과 지문이 기록된 원본 입력, protocol, audit, manifest, CSV가 모두 필요하다. 실패한 실행에는 생성된 입력, audit, 로그 및 부분 출력이 남는다. 맥락 빌더에서 조건 후보를 사용하려면 v2 실행 기록이 필요하다. 이전 산출물은 원래의 pilot 경로에서 보존하고, 새 맥락으로 병합할 때는 조건 예측을 다시 실행한다.
