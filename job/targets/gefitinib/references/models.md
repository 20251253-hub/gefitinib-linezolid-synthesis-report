# 모델 출처와 역할

아래는 과제에서 제시한 후보 원 저장소다. 목록에 있다는 사실은 설치·실행·성능 검증을 뜻하지 않는다. 실행 manifest에는 실제 사용한 commit/version, checkpoint URL·SHA256, 라이선스, 설정, 입력/출력 경로를 채운다.

| 역할 | 원 저장소 | 적용·기록 원칙 |
|---|---|---|
| 경로 | https://github.com/MolecularAI/aizynthfinder | MCTS·정책·stock 설정을 함께 기록. 목표 stock 포함과 수동 추가 공개 |
| 경로 | https://github.com/schwallergroup/synthex/tree/submission | submission branch를 고정 commit으로 기록. 자율 탐색/seeded critique/offline replay 구별 |
| 조건 | https://gitlab.com/mlpds_mit/askcosv2/context_recommender | v2 FP와 구형 v1 모델을 혼동하지 않음. 온도 단위와 출력 스키마 확인 |
| 조건 | https://github.com/wangxr0526/Parrot | 공개 USPTO checkpoint의 slot 의미 확인. 온도 미지원이면 미지원 표기 |
| 수율 | https://github.com/rxn4chemistry/rxn_yields | 선택 checkpoint의 반응군과 데이터 분할 확인. 수업 BH checkpoint를 범용으로 표시하지 않음 |
| 수율 표현 | https://github.com/reymond-group/drfp | DRFP는 fingerprint. 수율 추론에는 별도 학습 회귀기·데이터·분할 정보 필요 |

과제의 두 약물은 보건·치료 권고 대상이 아닌 합성 경로 분석 대상이다. 모델 예측은 실험적으로 검증된 합성법과 구별한다.
