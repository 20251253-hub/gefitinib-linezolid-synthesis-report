# Windows CPU 모델 재현 설정

_2026-12-01 KST · 기존 실행과 공개 배포 자산을 연결하는 기술 참조_

---

## 보고서용 Python 준비

저장소 루트에서 모델 환경과 별도의 보고서 환경을 만든다. 저장 근거 통합 작업의 조립도 문서 검사 모듈을 불러오므로 `python-docx`와 `pypdf`를 먼저 설치한다.

```powershell
py -3.12 -m venv .venv-report
$ProjectPython = (Resolve-Path .venv-report/Scripts/python.exe).Path
& $ProjectPython -m pip install python-docx pypdf
& $ProjectPython -m pip check
& $ProjectPython -B -c "import docx, pypdf"
```

새 표적 해석·그림 생성이나 빈 그림 목록을 만드는 진단 경로에는 같은 환경에 RDKit과 Pillow도 설치한다.

```powershell
& $ProjectPython -m pip install rdkit Pillow
& $ProjectPython -m pip check
& $ProjectPython -B -c "from rdkit import Chem; from PIL import Image; assert Chem.MolFromSmiles('CCO') is not None"
```

저장 근거로 보고서를 준비할 때는 아래 모델 환경이나 가중치가 필요하지 않다. 새 입력에서 예측을 실행할 때는 사용할 모델만 아래 절차로 준비한다. 문서 작성·PDF 변환에 필요한 하네스와 Word는 해당 [작성](solar-writer.md)·[Pi](pi-harness.md) 가이드를 따른다.

## 🧰 재현 환경

아래 버전은 기존 Windows x64 CPU 환경에서 관찰한 값이다. [verified-assets.json](verified-assets.json)은 그 설치 메타데이터·자산 대조 기록에서 파생한 로컬 검증 인벤토리다. 새 PC 설치 검증 결과나 원본 실행 manifest로 사용하지 않는다. 공식 다운로드와 해시는 인벤토리와 아래 절차에 있으며, 재생에 필요한 모델별 실행 지침은 이 저장소에 있다. 모델마다 해당 버전의 Python으로 환경을 구성하고 실행기에 그 `python.exe`를 넘긴다. [^venv] [^verified]

| 역할 | 사용한 Python | 재현에 필요한 주요 버전 |
| --- | --- | --- |
| AiZynthFinder | 3.12.10 | `aizynthfinder==4.4.1`, `onnxruntime==1.23.2`, `rdkit==2023.9.6`, `rdchiral==1.1.0`, `tables==3.11.1`, `numpy==1.26.4`, `pandas==2.3.3`, `networkx==2.8.8`, `psutil==7.2.2` |
| Parrot | 3.8.20 | `torch==1.13.1`, `transformers==4.18.0`, `simpletransformers==0.63.6`, `rxnfp==0.1.0`, `rdkit==2023.9.6`, `numpy==1.21.6`, `pandas==1.3.5`, `tokenizers==0.12.1`, `PyYAML==6.0.3` |
| ASKCOS v2 FP-small | 3.11.18 | `tensorflow==2.15.1` 및 `tensorflow-intel==2.15.1`, `keras==2.15.0`, `rdkit==2023.9.6`, `numpy==1.26.4` |
| Yield-BERT | 3.8.20 | `torch==1.5.1+cpu`, `rxn-yields==0.0.1`, `rxnfp==0.0.7`, `simpletransformers==0.34.4`, `transformers==2.11.0`, `rdkit==2023.9.6`, `pandas==1.3.5` |
| DRFP + RF | 3.12.10 | `drfp==0.3.7`, `scikit-learn==1.7.2`, `rdkit==2026.9.1`, `numpy==2.5.4`, `pandas==2.3.3` |

Parrot의 보조 패키지 핀과 다운로드에 사용한 `gdown==5.2.0`은 인벤토리의 `environments.parrot.packages`에 있다. 각 모델의 `environments` 값은 관찰된 주요 버전이다. 완전한 의존성 잠금 파일과 Windows wheel 묶음은 제출본에 포함되지 않는다. 새 환경에서는 해당 버전을 설치한 뒤 `-m pip check`와 실행기의 작은 입력으로 확인한다. [^verified] [^parrotcpu]

Parrot의 Windows CPU 설치는 [해시 고정 설치와 재실행](parrot-replay.md), ASKCOS는 [환경 설치와 체크포인트 확인](askcos-replay.md#prepare-the-source-and-checkpoint), Yield-BERT는 [기록된 설치 자산으로 환경 준비](yield-replay.md#install-from-the-recorded-artifacts)를 따른다. 각 실행기에 그 모델의 Python과 로컬 자산 폴더를 넘긴다.

## 🧪 AiZynthFinder 4.4.1

### 새 독립 환경에서 확인한 설치 범위

2026-12-01에 같은 Windows 컴퓨터의 별도 가상환경을 새로 만들고 두 약물을 각각 100회 탐색했다. 리네졸리드 14개, 게피티닙 7개의 저장 경로를 얻었으며, 두 대상의 구조·경로·자산 목록 파일이 기존 검증 실행과 바이트 단위로 일치했다. 기존 Python 3.12.10과 모델 자산은 재사용했으므로 다른 컴퓨터의 전체 재현과 구별한다. [재실행 요약과 패키지 목록](aizynth-replay.json)

첫 설치는 `pip check`를 통과했지만 pyarrow 26.0.1의 NumPy 2 이상 요구 때문에 실제 모델 import가 실패했다. NumPy 1.26.4를 유지하고 `pyarrow==17.0.0`, `dask==2024.8.2`로 맞춘 뒤 실제 탐색까지 통과했다. `dask-expr==1.1.13`이 함께 선택되었다. 설치 성공만으로 모델 실행 성공을 판단하지 않는다.

아래는 Python 3.12가 설치된 Windows에서 저장소 루트를 기준으로 사용하는 예다. [관찰된 패키지 제약 파일](aizynth-replay-pins.txt)은 이번 환경의 버전 목록이며, 운영체제 간 호환이나 wheel 해시까지 보장하는 잠금 파일은 아니다. 다른 모델 환경에는 적용하지 않는다.

```powershell
py -3.12 -m venv .venv-aizynth
& .venv-aizynth/Scripts/python.exe -m pip install --no-compile -c references/aizynth-replay-pins.txt aizynthfinder==4.4.1 onnxruntime==1.23.2 rdkit==2023.9.6 numpy==1.26.4 pandas==2.3.3 tables==3.11.1 networkx==2.8.8 pyarrow==17.0.0 dask==2024.8.2
& .venv-aizynth/Scripts/python.exe -m pip check
```

이후 아래 네 자산을 준비하고 [경로 실행기](route-runner.md)로 실제 탐색을 확인한다. 외장하드 설치에서는 작은 파일 쓰기가 오래 걸렸고, 첫 설치의 600초 제한 이후 `--no-compile`을 사용해 이어 설치했다. 시간 제한 도달과 화학적 탐색 실패는 별도로 기록한다.

### 소스와 의존성

PyPI `aizynthfinder==4.4.1`의 Python 요구 범위는 `>=3.10,<3.13`이다. 기본 배포에는 ONNX Runtime이 포함된다. 릴리스 태그 `v4.4.1`은 `9859f5bc6c04c342b828aff20001504c238d7ac1`을 가리키며, 설치본 `aizynthfinder/tools/download_public_data.py`와 해당 커밋의 파일이 LF로 정규화한 뒤 일치했다. 프로젝트 경로 실행에서 두 ONNX 모델은 `CPUExecutionProvider`를 사용했다. [^aizpypi] [^aiztag] [^aizdeps] [^aizdownload] [^verified]

### 자산 네 개 받기

1. 자산 전용 폴더 하나를 만들고 아래 링크에서 파일을 받는다. **저장 이름**을 그대로 사용한다. 프로젝트 실행기의 `--assets`에 그 폴더를 지정한다.
2. PowerShell에서 `Get-FileHash -Algorithm SHA256 -LiteralPath <파일>`로 각 파일을 검증한다. 4개를 합쳐 약 775 MB가 필요하다. 표의 SHA-256은 실제 로컬 파일에서 다시 계산해 실행 manifest와 대조했고, MD5와 크기는 Zenodo·Figshare 공식 메타데이터와 모두 일치했다. [^aizdownload] [^zenonnx] [^zentemplate] [^figstock] [^verified]

| 프로젝트 저장 이름 | 공식 다운로드 | 바이트 | 공식 MD5 | 프로젝트 SHA-256 |
| --- | --- | ---: | --- | --- |
| `uspto_model.onnx` | [USPTO 확장 모델](https://zenodo.org/records/7797465/files/uspto_model.onnx?download=1) | 91,518,243 | `b466a436b6a8eceaba8c14ef5e2a88c8` | `bd0a3cb74cd7068de474c8fb789a00a66bc42c75636d66510ccac585ebe928f8` |
| `uspto_unique_templates.csv.gz` | [쌍을 이루는 USPTO 템플릿](https://zenodo.org/records/7341155/files/uspto_unique_templates.csv.gz?download=1) | 3,313,598 | `e8fb29d4dcd54073658000e212b7845a` | `a4f1945e90cfa195538320833d68aed38f14e2fcc2f8afb5d958bc920edcafbe` |
| `uspto_filter_model.onnx` | [USPTO 빠른 필터](https://zenodo.org/records/7797465/files/uspto_filter_model.onnx?download=1) | 16,788,859 | `ab0df54b62a0aeceecd68051f8dc3f2e` | `ad29aa32bdfcbe37065045546493806cf04899c55386c438905d83fb14bb6320` |
| `zinc_stock.hdf5` | [ZINC 스냅샷, upstream 이름 zinc_stock_17_04_20.hdf5](https://ndownloader.figshare.com/files/23086469) | 663,232,280 | `00de71724ec1d4a8463c1b0d8a5d0941` | `99d39a6f807c3e815487500bafc2b4a9dc66a31af189e3b1776874fb0d4a188d` |

공식 `download_public_data <이미 존재하는 폴더>`는 위 네 파일과 RingBreaker 두 파일을 내려받아 `config.yml`을 만든다. 이때 USPTO 템플릿을 `uspto_templates.csv.gz`로 저장하므로, 프로젝트 실행기에 그 디렉터리를 줄 때는 파일명만 `uspto_unique_templates.csv.gz`로 맞추거나 표대로 별도 폴더에 받는다. 자동 생성 `config.yml`을 계속 사용할 경우 템플릿 경로도 함께 맞춘다. 프로젝트 실행은 위 네 자산으로 자체 설정을 만든다. [^aizdownload] [^aizcli] [^routeconfig] [^routerunner]

코드는 MIT이다. Zenodo의 ONNX·템플릿 레코드는 각각 **CC BY 4.0**으로 표시된다. Figshare의 ZINC 파일이 속한 레코드는 **MIT**로 표시된다. 이 스냅샷의 상위 ZINC 데이터에 대한 별도 권리는 조사하지 않았다. 인용과 자산 출처를 보존한다. [^aizlicense] [^zenonnx] [^zentemplate] [^figstock]

## ⚗️ Parrot USPTO-Condition

### 고정 소스와 Windows CPU

기존 체크아웃의 Git HEAD는 `0fb2325567e21011589641544e32427c8244e2a9`다. 해당 커밋의 README와 USPTO 추론 YAML을 로컬 파일과 대조했다. 저자 README의 운영체제 테스트는 Linux이며, 자체 CPU 예제는 `--gpu -1`을 받는다. `envs_cpu.yaml`은 upstream 환경 예시다. Windows에서는 위 표의 기존 검증 버전 조합을 기준으로 삼고 로컬 설치를 별도로 확인한다. 프로젝트 실행기는 Parrot Python과 체크아웃 경로를 인자로 받는다. [^parrotreadme] [^parrotcpu] [^parrotconfig] [^parrotrunner] [^verified]

새 체크아웃을 만들 때 작업 위치에서 다음 명령을 사용한다. 이후 ZIP 저장 위치를 그 체크아웃 기준으로 맞춘다.

```powershell
git clone https://github.com/wangxr0526/Parrot.git Parrot
git -C Parrot checkout --detach 0fb2325567e21011589641544e32427c8244e2a9
```

### 체크포인트와 라벨맵 받기

| 필요한 배포물 | 공식 다운로드 | 푸는 위치와 결과 |
| --- | --- | --- |
| `Parrot_train_in_USPTO_Condition_enhance.zip`, 100,979,102 bytes | [README의 checkpoint Drive 다운로드](https://drive.google.com/uc?id=1gFV2KdVKaLCTeb3nrzopyYHXbM0G_cr_) · [Drive 파일 페이지](https://drive.google.com/file/d/1gFV2KdVKaLCTeb3nrzopyYHXbM0G_cr_/view) | 체크아웃의 `outputs/`에 푼다. `outputs/Parrot_train_in_USPTO_Condition_enhance/` 아래에 `pytorch_model.bin`, `config.json`, `model_args.json`, `vocab.txt`, `special_tokens_map.json`, `tokenizer_config.json`이 있어야 한다. |
| `USPTO_condition_final.zip`, 535,725,467 bytes | [README의 dataset Drive 다운로드](https://drive.google.com/uc?id=1aX70qzZrJ9TZ9KpqnvUVR8WBxiTwXOsI) · [Drive 파일 페이지](https://drive.google.com/file/d/1aX70qzZrJ9TZ9KpqnvUVR8WBxiTwXOsI/view) | 체크아웃의 `dataset/source_dataset/`에 푼다. 추론에 필요한 파일은 `dataset/source_dataset/USPTO_condition_final/USPTO_condition_alldata_idx.pkl` 한 개다. |

브라우저에서 위 두 ZIP을 저장한다. Drive가 큰 파일 확인 화면을 표시하면 파일명과 저장 크기를 확인한 뒤 다운로드한다. `$ParrotRoot`에 체크아웃의 절대경로, `$CheckpointZip`과 `$DatasetZip`에 각각 ZIP의 절대경로, `$ParrotPython`에 Parrot Python 절대경로를 넣은 후 다음을 실행할 수 있다. 두 번째 명령은 데이터 ZIP에서 라벨맵 한 개만 추출한다.

```powershell
Expand-Archive -LiteralPath $CheckpointZip -DestinationPath (Join-Path $ParrotRoot 'outputs')
& $ParrotPython -c "import sys, zipfile; z = zipfile.ZipFile(sys.argv[1]); z.extract('USPTO_condition_final/USPTO_condition_alldata_idx.pkl', sys.argv[2]); z.close()" $DatasetZip (Join-Path $ParrotRoot 'dataset/source_dataset')
```

`configs/config_inference_use_uspto.yaml`의 `best_model_dir`, `dataset_root`, `database_fname`에서 이 경로들이 정해진다. `database_fname: USPTO_condition.csv`는 `inference_load`에서 라벨맵 파일명의 접두어를 얻는 데 사용된다. 실행에 필요한 최소 파일 기준으로 위 두 배포물이 충분하다. upstream `preprocess_script/download_data.py`는 학습용 묶음을 포함해 ZIP 5개를 받고 `unzip`을 호출한다. 이 USPTO 체크포인트에는 `use_temperature: false`가 설정돼 있다. [^parrotdownload] [^parrotconfig] [^parrotloader] [^verified]

| 무결성 검증 대상 | 관찰값과 검증 수준 |
| --- | --- |
| 로컬 checkpoint ZIP | SHA-256 `ecd8d06cf76a66f8d59cc0259d90f9a8083f0851ff693fda4d09554b8b35610c`. 익명 Range로 읽은 공식 ZIP의 크기, 마지막 65,536바이트, 중앙 디렉터리의 각 항목 크기·CRC32·위치가 로컬 ZIP과 일치했다. ZIP 전체의 공식 SHA-256은 확보하지 않았다. |
| `pytorch_model.bin` | 40,247,861 bytes. 로컬 ZIP에서 읽은 SHA-256 `f226fcea2f9bbb510e9a2053991f50374fd3a2427391bdc0b4c7e0b59974f816`가 실행 manifest와 일치했다. 공식 ZIP 중앙 디렉터리의 CRC32는 `80f1f160`이다. 원격 가중치 본문 전체를 해싱하지 않았다. |
| `USPTO_condition_alldata_idx.pkl` | 9,660 bytes. 공식 ZIP에서 이 항목의 압축 데이터 4,473바이트만 Range로 읽어 해제했다. 원격 항목의 SHA-256 `aa8c4327b7a3729039cdba40e58ed51243a430f9f10aea67a2be552c0ce899f4`가 로컬 파일 및 실행 manifest와 일치했다. |

위 대응은 공식 README에 등록된 ZIP의 익명 Drive 요청과 로컬 체크아웃·실행 기록을 대조한 결과다. 압축 해제 후 체크포인트와 라벨맵의 지문을 [공개용 검증 인벤토리](verified-assets.json)의 `models.parrot_uspto_condition.assets`와 비교한다. 저자 논문은 공개 코드의 MIT를 명시한다. Drive 체크포인트와 dataset·라벨맵에 적용되는 별도 재배포 라이선스는 이 조사에서 확인하지 못했다. 배포 위치는 저자의 링크로 인용한다. [^parrotreadme] [^parrotlicense] [^parrotpaper] [^verified]

## 🧬 ASKCOS v2 FP-small 및 수율 모델

- **ASKCOS v2 FP-small.** 공식 GitLab `context_recommender`의 로컬 체크아웃은 `6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4`다. 고정 다운로드 스크립트에서 **v2 블록**의 공개 Dropbox 주소를 사용한다. 전체 스크립트는 v1과 v2를 모두 받는다. 프로젝트 실행기의 `--models`에는 `stage0`–`stage3`가 들어 있는 추출된 `v2` 폴더를 넘긴다. 로컬 `v2.tar.gz` 2,233,152,940 bytes의 SHA-256 `128fa5ef4a03f7bae971c1b72be563dfe3c8b7f0636c46a873d7b1d6431e82bc`는 다운로드 기록과 일치했다. 원격 URL은 그 스크립트와 동일했고, Range 응답의 전체 크기와 마지막 65,536바이트도 같았다. 배포처의 전체 SHA-256은 확보하지 않았다. FP-small에 필요한 아카이브 경로와 추출 파일별 지문은 인벤토리의 `models.askcos_v2_fp_small`에 있다. 공식 README는 **모델에도 코드와 같은 MIT**가 적용된다고 명시한다. [^askdownload] [^asklicense] [^askreadme] [^verified] [^askrunner]
- **Yield-BERT USPTO.** [수율 실행기 지침](yield-runner.md)에 맞춰 `checkpoint-30204-epoch-2` 폴더에 `pytorch_model.bin`, `config.json`, `model_args.json`, `vocab.txt`를 받는다. 파일별 직접 URL·바이트 수·SHA-256은 인벤토리의 `models.yield_bert_uspto.assets`에 있다. 출판된 원수율 밀리그램 무작위 분할용 환산식은 `100 × (z × 0.2665823839605277 + 0.5682449635048635)`다. `data/uspto/milligram_train_random_split.tsv`의 공개 학습 파일 241,632행에서 이 평균과 표본 표준편차를 구했다. 공식 시험 파일은 `yields_below_200622.tsv`에서 `random_split == 'test'` 행을 골라 `rxn`과 `scaled_yield = calc_yield_below / 100`으로 구성하며, 상대 경로는 `data/uspto/milligram_test_random_split.tsv`다. 추론에는 체크포인트 네 파일과 반응 입력을 넣는다. 학습·시험 TSV는 환산 재계산과 문헌 평가 재현에 사용한다. [^yieldcheckpoint] [^yieldtraining] [^yielddata] [^verified]
- **Yield-BERT BH 대조.** `FullCV_01_split_2768/checkpoint-1730-epoch-10`과 공식 workbook `FullCV_01`의 0기준 홀드아웃 행 2768을 사용한 기존 비교다. 인벤토리는 고정 URL의 바이트 지문과, 줄바꿈 때문에 달라진 경우 Windows 체크아웃 지문을 함께 제공한다. 공개 실행기는 위 USPTO 체크포인트를 대상으로 하며 기존 BH 대조 실행 기록과 도구는 제출본에 포함되지 않는다. [^yieldbheval] [^verified]
- **DRFP + RF.** 위 표의 Python 3.12 환경과 공식 `az_no_rdkit.csv`로 입력 자산을 확보할 수 있다. 원격 CSV 전체의 SHA-256이 기존 실행 입력과 일치했다. 공개 평가기는 기존 분할과 평가 절차를 제공하며, 원본 CSV·학습한 forest·행 단위 예측 결과는 제출본에서 제외한다. [DRFP 평가 재현 절차](drfp-evaluator.md) [^drfpdata] [^verified]

## ✅ 새 PC에서 확인할 항목

1. Windows x64에서 모델별 Python 실행 파일과 일치하는 패키지 버전, 네이티브 wheel의 가용성을 확인한다. 현재 기록은 기존 환경의 실행 근거다. 다른 PC의 전체 재현은 아직 검증하지 않았다. 같은 PC의 새 환경 재실행 및 공개용 관찰 버전 기록은 아래 재현 자료를 확인한다. [^verified] [^aizpypi] [^parrotcpu]
2. 자산 폴더, Parrot·ASKCOS 소스 체크아웃, 필요한 입력과 모델별 자산을 확보한다. 로컬 자산 경로를 해당 실행기에 인자로 전달하고 위 획득·해시 기준을 적용한다. 프로젝트 디렉터리만 복제하면 외부 환경과 자산은 별도로 준비해야 한다. [^routerunner] [^parrotrunner] [^askrunner] [^yieldrunner]
3. 새로운 출력 폴더에서 작은 입력으로 실행한 뒤 `environment.json` 또는 `manifest.json`, 자산 해시, 완료 상태와 오류 로그를 보존한다. AiZynthFinder는 ONNX `CPUExecutionProvider`와 stock 로딩을, Parrot은 체크포인트와 라벨맵 로딩 및 조건 CSV를 확인한다. ASKCOS는 FP-small 모델 로딩, Yield-BERT는 고정 체크포인트와 입력을 확인한다. 자산 검증과 실제 새 PC 실행 여부를 기록에서 구분한다. [^routerunner] [^parrotrunner] [^askrunner] [^yieldrunner]

[^venv]: [Python 3.12 공식 venv 문서](https://docs.python.org/3.12/library/venv.html)
[^aizpypi]: [AiZynthFinder 4.4.1 PyPI 배포](https://pypi.org/project/aizynthfinder/4.4.1/)
[^aiztag]: [공식 v4.4.1 릴리스](https://github.com/MolecularAI/aizynthfinder/releases/tag/v4.4.1) · [고정 커밋](https://github.com/MolecularAI/aizynthfinder/commit/9859f5bc6c04c342b828aff20001504c238d7ac1)
[^aizdeps]: [MolecularAI/aizynthfinder@9859f5bc6c04c342b828aff20001504c238d7ac1:pyproject.toml:L28-L58](https://github.com/MolecularAI/aizynthfinder/blob/9859f5bc6c04c342b828aff20001504c238d7ac1/pyproject.toml#L28-L58)
[^aizdownload]: [MolecularAI/aizynthfinder@9859f5bc6c04c342b828aff20001504c238d7ac1:aizynthfinder/tools/download_public_data.py:L10-L48](https://github.com/MolecularAI/aizynthfinder/blob/9859f5bc6c04c342b828aff20001504c238d7ac1/aizynthfinder/tools/download_public_data.py#L10-L48)
[^aizcli]: [다운로더의 저장·설정 생성 동작, L65–L98](https://github.com/MolecularAI/aizynthfinder/blob/9859f5bc6c04c342b828aff20001504c238d7ac1/aizynthfinder/tools/download_public_data.py#L65-L98)
[^aizlicense]: [고정 AiZynthFinder 코드 LICENSE](https://github.com/MolecularAI/aizynthfinder/blob/9859f5bc6c04c342b828aff20001504c238d7ac1/LICENSE)
[^zenonnx]: [Zenodo ONNX v1 레코드](https://doi.org/10.5281/zenodo.7797465) · [크기·MD5·라이선스 메타데이터](https://zenodo.org/api/records/7797465)
[^zentemplate]: [Zenodo 템플릿 v1 레코드](https://doi.org/10.5281/zenodo.7341155) · [크기·MD5·라이선스 메타데이터](https://zenodo.org/api/records/7341155)
[^figstock]: [Figshare ZINC v1 레코드](https://doi.org/10.6084/m9.figshare.12334577.v1) · [파일 23086469 메타데이터](https://api.figshare.com/v2/articles/12334577)
[^routeconfig]: [AiZynthFinder 4.4.1 공식 설정 문서](https://molecularai.github.io/aizynthfinder/configuration.html)
[^routerunner]: [프로젝트 AiZynthFinder 실행기](route-runner.md)
[^parrotreadme]: [고정 Parrot README, 요구사항·두 Drive ID·CPU 플래그](https://github.com/wangxr0526/Parrot/blob/0fb2325567e21011589641544e32427c8244e2a9/README.md#L34-L99)
[^parrotcpu]: [Parrot upstream CPU 환경 예시](https://github.com/wangxr0526/Parrot/blob/0fb2325567e21011589641544e32427c8244e2a9/envs_cpu.yaml)
[^parrotdownload]: [wangxr0526/Parrot@0fb2325567e21011589641544e32427c8244e2a9:preprocess_script/download_data.py:L16-L34](https://github.com/wangxr0526/Parrot/blob/0fb2325567e21011589641544e32427c8244e2a9/preprocess_script/download_data.py#L16-L34)
[^parrotconfig]: [wangxr0526/Parrot@0fb2325567e21011589641544e32427c8244e2a9:configs/config_inference_use_uspto.yaml:L1-L36](https://github.com/wangxr0526/Parrot/blob/0fb2325567e21011589641544e32427c8244e2a9/configs/config_inference_use_uspto.yaml#L1-L36)
[^parrotloader]: [wangxr0526/Parrot@0fb2325567e21011589641544e32427c8244e2a9:models/utils.py:L151-L160](https://github.com/wangxr0526/Parrot/blob/0fb2325567e21011589641544e32427c8244e2a9/models/utils.py#L151-L160)
[^parrotlicense]: [고정 Parrot 코드 LICENSE](https://github.com/wangxr0526/Parrot/blob/0fb2325567e21011589641544e32427c8244e2a9/LICENSE)
[^parrotpaper]: [Wang et al., Research 2023, Code and Data Availability](https://doi.org/10.34133/research.0231)
[^parrotrunner]: [프로젝트 Parrot 실행기](condition-runner.md)
[^askdownload]: [고정 ASKCOS v2 공식 다운로드 블록, L12–L19](https://gitlab.com/mlpds_mit/askcosv2/context_recommender/-/blob/6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4/scripts/download_trained_models.sh#L12-19)
[^askreadme]: [고정 ASKCOS 공식 README의 모델 라이선스](https://gitlab.com/mlpds_mit/askcosv2/context_recommender/-/blob/6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4/README.md#L2)
[^asklicense]: [고정 ASKCOS MIT LICENSE](https://gitlab.com/mlpds_mit/askcosv2/context_recommender/-/blob/6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4/LICENSE)
[^askrunner]: [프로젝트 ASKCOS v2 실행기](askcos-runner.md)
[^yieldrunner]: [프로젝트 Yield-BERT 실행기](yield-runner.md)
[^verified]: [공개용 파생 로컬 검증 인벤토리](verified-assets.json)
[^yieldcheckpoint]: [공식 USPTO 밀리그램 무작위 분할 체크포인트](https://github.com/rxn4chemistry/rxn_yields/tree/d9e6b87ce1b881978490d68bfc00021e3b48127a/trained_models/uspto/uspto_milligram_random_test_epochs_2_pretrained/checkpoint-30204-epoch-2)
[^yieldtraining]: [고정 USPTO 학습 라벨 표준화 소스](https://github.com/rxn4chemistry/rxn_yields/blob/d9e6b87ce1b881978490d68bfc00021e3b48127a/training_scripts/launch_uspto_training.py#L90-L99)
[^yielddata]: [공식 USPTO 전처리](https://rxn4chemistry.github.io/rxn_yields/uspto_data_exploration/#prepare-the-data) · [공개 학습 TSV](https://ibm.ent.box.com/v/uspto-yields-data/file/683197754004)
[^yieldbheval]: [공식 BH 대조 평가 문서](https://rxn4chemistry.github.io/rxn_yields/results_evaluation_of_buchwald_hartwig_yields_prediction/)
[^drfpdata]: [DRFP 저자의 고정 AZ ELN 데이터](https://github.com/reymond-group/drfp/blob/f3b713446a3c869d56d1f40ae4884e5ade796c83/data/az/az_no_rdkit.csv)


## 새 환경의 대표 반응 재실행

[Parrot 재실행](parrot-replay.md)과 [ASKCOS 재실행](askcos-replay.md)은 같은 PC의 새 가상환경에서 기존 대표 반응 출력과 정확히 일치했다. 기존 base Python과 모델 자산을 재사용했으며, 관찰 버전 목록은 모든 플랫폼에 적용되는 잠금 파일이 아니다.

[Yield-BERT 재실행](yield-replay.md)도 같은 PC의 새 환경에서 대표 반응의 정확한 문자열과 성분 순서를 보존하여 기존 탐색적 출력과 일치했다. 검증된 약물 수율은 여전히 null이다.
