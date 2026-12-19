# Windows CPU Parrot 재현

기존 Windows x86-64 호스트에 CPython 3.8.20 가상환경을 새로 만들고, 보유한 Parrot 소스·USPTO 체크포인트·라벨 매핑으로 gefitinib 경로의 한 단계를 재실행했다. 저장된 실행과 비교한 결과 후보 15개의 순위, 조건 슬롯, 점수가 모두 일치했다. 검증 범위는 이 호스트와 반응 한 건이다. [검증 요약](parrot-replay.json)

## 공개 패키지로 Windows 환경 구성

[관찰된 버전 목록](parrot-replay-pins.txt)은 Windows x86-64의 CPython 3.8.20에서 확인한 런타임 배포판 147개의 버전이다. [공개 다운로드 목록](parrot-replay-windows-cp38-download.txt)은 그중 PyPI wheel 142개의 고정 URL과 SHA-256을 담고 있다. 아래 명령은 나머지 5개를 해시가 고정된 공개 소스 배포본으로 빌드하고, 이번에 준비한 wheel 147개로 설치용 잠금 파일을 만든다. 기존 PC에서의 재실행 결과는 위 검증 요약에 있다. 공개 자료만으로 다른 PC에서 설치·추론하는 전 과정은 아직 검증하지 않았다. [pip 해시 확인 설치](https://pip.pypa.io/en/stable/topics/secure-installs/)

### 1. Python과 pip 준비

Windows x86-64의 새 PowerShell 세션에서 프로젝트 루트를 기준으로 실행한다. `uv` 0.11.8 이상이 필요하다. Python.org의 CPython 3.8.20은 소스 배포이며, 아래 명령은 Astral의 Windows x64 빌드를 별도 디렉터리에 받는다. 출력에 표시된 `uv` 버전과 Python 실행 파일의 SHA-256을 이번 실험 기록에 남긴다. [Python 3.8.20 배포 정보](https://www.python.org/downloads/release/python-3820/), [uv의 Python 배포 방식](https://docs.astral.sh/uv/concepts/python-versions/), [uv 레지스트리 설정](https://docs.astral.sh/uv/reference/environment/#uv_python_no_registry)

```powershell
$ErrorActionPreference = 'Stop'
$refs = (Resolve-Path 'references').Path
$pins = Join-Path $refs 'parrot-replay-pins.txt'
$root = Join-Path $env:TEMP ('parrot-replay-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$wheelhouse = Join-Path $root 'wheels'
$sources = Join-Path $root 'source'
$buildWheels = Join-Path $root 'build-wheels'
New-Item -ItemType Directory -Force -Path $root, $wheelhouse, $sources, $buildWheels | Out-Null

function Invoke-Checked {
    param([string]$Executable, [Parameter(ValueFromRemainingArguments=$true)][string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with $LASTEXITCODE" }
}
function Get-VerifiedArtifact([string]$Record, [string]$Directory) {
    $url, $sha = $Record -split '\|', 2
    $file = Join-Path $Directory ([uri]$url).Segments[-1]
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $sha) {
        throw "SHA-256 mismatch for $file"
    }
    $file
}

$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'python'
$env:UV_PYTHON_NO_REGISTRY = '1'
$env:UV_CACHE_DIR = Join-Path $root 'uv-cache'
$env:PIP_CACHE_DIR = Join-Path $root 'pip-cache'
$env:PIP_CONFIG_FILE = 'NUL'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:PIP_NO_INPUT = '1'
Remove-Item Env:PIP_EXTRA_INDEX_URL, Env:PIP_FIND_LINKS -ErrorAction SilentlyContinue
Invoke-Checked uv --version
Invoke-Checked uv --no-config python install --no-bin --no-registry 3.8.20
$base = Invoke-Checked uv --no-config python find --managed-python 3.8.20
Invoke-Checked $base -IB -c 'import sys, sysconfig; assert sys.version_info[:3] == (3, 8, 20); assert sysconfig.get_platform() == ''win-amd64'''
Get-FileHash -LiteralPath $base -Algorithm SHA256

$buildEnv = Join-Path $root 'build'
$runtime = Join-Path $root 'runtime'
$builder = Join-Path $buildEnv 'Scripts\python.exe'
$parrotPython = Join-Path $runtime 'Scripts\python.exe'
Invoke-Checked $base -IB -m venv $buildEnv
Invoke-Checked $base -IB -m venv $runtime

$pipArtifact = 'https://files.pythonhosted.org/packages/07/51/2c0959c5adf988c44d9e1e0d940f5b074516ecc87e96b1af25f59de9ba38/pip-23.0.1-py3-none-any.whl|236bcb61156d76c4b8a05821b988c7b8c35bf0da28a4b614e8d6ab5212c25c6f'
foreach ($interpreter in @($builder, $parrotPython)) {
    $pipVersion = Invoke-Checked $interpreter -IB -m pip --version
    if ($pipVersion -notmatch '^pip 23\.0\.1 ') {
        $pipWheel = Join-Path $buildWheels 'pip-23.0.1-py3-none-any.whl'
        if (-not (Test-Path -LiteralPath $pipWheel)) {
            $pipWheel = Get-VerifiedArtifact $pipArtifact $buildWheels
        }
        Invoke-Checked $interpreter -IB -m pip install --no-index --no-deps --force-reinstall $pipWheel
    }
    Invoke-Checked $interpreter -IB -m pip --version
}
```

### 2. 공개 wheel과 소스 아카이브 받기

`pip download`가 공개 wheel 142개의 해시를 대조한다. 소스 아카이브와 빌드 전용 wheel 두 개도 다운로드 직후 해시를 대조한다. Torch는 PyPI의 `torch-1.13.1-cp38-cp38-win_amd64.whl`을 사용한다. 이 wheel은 배포 버전이 `1.13.1`이며, 같은 PC의 검증에서 `torch.__version__`은 `1.13.1+cpu`, `torch.version.cuda`는 `None`이었다. [pip download](https://pip.pypa.io/en/stable/cli/pip_download/), [PyPI Torch 배포 파일](https://pypi.org/project/torch/1.13.1/#files)

```powershell
$sourceRecords = @(
    'https://files.pythonhosted.org/packages/6d/f3/103f7e6d0189812b2719826a6293f55964857036e2cb178c0a0f76bfb57b/pandarallel-1.6.3.tar.gz|699068b765e8d5cf93048f703084fe8097c9efd8f3bb989bcff04bf366042eeb'
    'https://files.pythonhosted.org/packages/e7/7f/470d6fcdf23f9f3518f6b0b76be9df16dcc8630ad409947f8be2eb0ed13a/pathtools-0.1.2.tar.gz|7c35c5421a39bb82e58018febd90e3b6e5db34c5443aaaf742b3f33d4655f1c0'
    'https://files.pythonhosted.org/packages/cf/9c/fb5d48abfe5d791cd496e4242ebcf87a4bb2e0c3dcd6e0ae68c11426a528/promise-2.3.tar.gz|dfd18337c523ba4b6a58801c164c1904a9d4d1b1747c7d5dbf45b693a49d93d0'
    'https://files.pythonhosted.org/packages/9d/2d/233c79d5b4e5ab1dbf111242299153f3caddddbb691219f363ad55ce783d/seqeval-1.2.2.tar.gz|f28e97c3ab96d6fcd32b648f6438ff2e09cfba87f05939da9b3970713ec56e6f'
    'https://files.pythonhosted.org/packages/49/b0/6b8a516c5a9e9630bd5293db78314ac012f690305fe93beadea388626efb/setproctitle-1.3.8.tar.gz|cafe209d064a6efb88cb45a03e97981ff8832802b2b5d009dde0197a3b7b41c8'
)
$archives = @($sourceRecords | ForEach-Object { Get-VerifiedArtifact $_ $sources })
$publicWheelManifest = Join-Path $refs 'parrot-replay-windows-cp38-download.txt'
Invoke-Checked $builder -IB -m pip download --no-index --no-deps --require-hashes --only-binary=:all: --dest $wheelhouse -r $publicWheelManifest
$torchWheel = Join-Path $wheelhouse 'torch-1.13.1-cp38-cp38-win_amd64.whl'
if ((Get-FileHash -LiteralPath $torchWheel -Algorithm SHA256).Hash -ne '5e1e722a41f52a3f26f0c4fcec227e02c6c42f7c094f32e49d4beef7d1e213ea') {
    throw 'Torch does not match the replay CPU wheel'
}

$buildRecords = @(
    'https://files.pythonhosted.org/packages/a0/b9/1906bfeb30f2fc13bb39bf7ddb8749784c05faadbd18a21cf141ba37bff2/setuptools_scm-8.1.0-py3-none-any.whl|897a3226a6fd4a6eb2f068745e49733261a21f70b1bb28fce0339feb978d9af3'
    'https://files.pythonhosted.org/packages/97/75/10a9ebee3fd790d20926a90a2547f0bf78f371b2f13aa822c759680ca7b9/tomli-2.0.1-py3-none-any.whl|939de3e7a6161af0c887ef91b7d41a53e7c5a1ca976325f429cb46ea9bc30ecc'
)
$buildRecords | ForEach-Object { Get-VerifiedArtifact $_ $buildWheels | Out-Null }
```

### 3. 소스 배포판 5개를 wheel로 빌드

다운로드가 끝나면 네트워크를 차단한 환경에서 빌드와 설치를 진행할 수 있다. 빌드 전용 가상환경에 해시로 고정한 도구 여섯 개를 설치한다. `seqeval`은 `setuptools-scm`을 사용하며, 이 버전의 `setuptools-scm`은 Python 3.8에서 `tomli`와 `typing-extensions`를 사용한다. [pip wheel](https://pip.pypa.io/en/stable/cli/pip_wheel/), [setuptools-scm 8.1.0 메타데이터](https://pypi.org/pypi/setuptools-scm/8.1.0/json)

`setproctitle` 빌드는 먼저 C 확장을 시도하고 빌드에 실패하면 순수 Python으로 이어진다. 같은 PC에서 검증한 wheel은 `setproctitle-1.3.8-py3-none-any.whl`이었다. MSVC로 `setproctitle-1.3.8-cp38-cp38-win_amd64.whl`을 만들었다면 그 wheel로 설치를 진행할 수 있다. 네이티브 빌드는 `source-build.json`에 `windows-native`로 기록한다. `wheel-build.log`와 새 해시를 보존하고 아래 가져오기 및 단일 반응 대조를 이번 환경에서 실행한 뒤 결과를 기록한다. 네이티브 wheel의 Parrot 실행은 아직 검증하지 않았다. [고정 setproctitle 빌드 소스](https://github.com/dvarrazzo/py-setproctitle/blob/2e7124295edef1d84a1e1416290fdeaae9ba6eab/setup.py#L88-L138)

```powershell
$buildLock = Join-Path $root 'build-lock.txt'
@'
setuptools==68.2.2 --hash=sha256:b454a35605876da60632df1a60f736524eb73cc47bbc9f3f1ef1b644de74fd2a
wheel==0.45.1 --hash=sha256:708e7481cc80179af0e556bbf0cc00b8444c7321e2700b8d8580231d13017248
packaging==26.2 --hash=sha256:5fc45236b9446107ff2415ce77c807cee2862cb6fac22b8a73826d0693b0980e
typing-extensions==4.13.2 --hash=sha256:a439e7c04b49fec3e5d3e2beaa21755cadbbdc391694e28ccdd36ca4a1408f8c
setuptools-scm==8.1.0 --hash=sha256:897a3226a6fd4a6eb2f068745e49733261a21f70b1bb28fce0339feb978d9af3
tomli==2.0.1 --hash=sha256:939de3e7a6161af0c887ef91b7d41a53e7c5a1ca976325f429cb46ea9bc30ecc
'@ | Set-Content -LiteralPath $buildLock -Encoding ASCII
Invoke-Checked $builder -IB -m pip install --no-index --no-deps --no-compile --force-reinstall --require-hashes --only-binary=:all: --find-links $wheelhouse --find-links $buildWheels -r $buildLock
$buildLog = Join-Path $root 'wheel-build.log'
Invoke-Checked $builder -IB -m pip wheel --no-index --no-deps --no-build-isolation --use-pep517 --no-cache-dir --verbose --log $buildLog --wheel-dir $wheelhouse @archives
$setproctitleVariant = 'pure-python-fallback'
$provenance = foreach ($record in $sourceRecords) {
    $url, $sourceHash = $record -split '\|', 2
    $stem = ([uri]$url).Segments[-1] -replace '\.tar\.gz$', ''
    $built = @(Get-ChildItem -LiteralPath $wheelhouse -File -Filter "$stem-*.whl")
    if ($built.Count -ne 1) { throw "Expected one built wheel for $stem" }
    $variant = 'pure-python'
    if ($stem -eq 'setproctitle-1.3.8') {
        $variant = switch ($built[0].Name) {
            "$stem-py3-none-any.whl" { 'pure-python-fallback' }
            "$stem-cp38-cp38-win_amd64.whl" { 'windows-native' }
            default { throw "Unexpected setproctitle wheel tag: $($built[0].Name)" }
        }
        $setproctitleVariant = $variant
    } elseif ($built[0].Name -ne "$stem-py3-none-any.whl") {
        throw "Unexpected wheel tag: $($built[0].Name)"
    }
    [pscustomobject]@{
        source_url = $url
        source_sha256 = $sourceHash
        wheel = $built[0].Name
        wheel_sha256 = (Get-FileHash -LiteralPath $built[0].FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        build_variant = $variant
    }
}
ConvertTo-Json -InputObject @($provenance) | Set-Content -LiteralPath (Join-Path $root 'source-build.json') -Encoding UTF8
```

아래 SHA-256은 같은 PC에서 관찰한 산출물의 지문이다. 새 빌드는 `source-build.json`의 실제 산출물 해시를 사용한다.

| 소스 배포판 | 당시 `py3-none-any` wheel SHA-256 |
| --- | --- |
| `pandarallel==1.6.3` | `3d38da9ede2cf9c3f1078017a12823be041cf4a65bf7b73d4fab53def1634325` |
| `pathtools==0.1.2` | `b84dac70687fccdcb9bfa3196c863f9b99a6c994ce3fbb3ddd440c612e243ebc` |
| `promise==2.3` | `13354727723ab938d4c0863852f900fa308d371bfd3ad8200085c4b9d353db16` |
| `seqeval==1.2.2` | `557f52f91fbfba680aec00ce60e6af5e61f05e53d6303a85878cdb736fc201d6` |
| `setproctitle==1.3.8` | `a2e4ee6a2d152c1d3d1377c1c9623f7625e021d519fbc2e8f677b8ee9adbae4b` |

### 4. 설치용 잠금 파일 만들기

wheel의 배포판 이름과 버전을 관찰된 147개 핀과 대조한 뒤 이번 wheel의 바이트로 잠금 파일을 만든다. 같은 파일로 런타임 가상환경을 설치하고 `pip check`를 실행한다. `runtime-lock.txt`, `source-build.json`, `wheel-build.log`, `pip-install-report.json`을 새 실행 기록에 보존한다. [wheel 메타데이터 규격](https://packaging.python.org/en/latest/specifications/binary-distribution-format/), [pip 설치 결과 규격](https://pip.pypa.io/en/stable/reference/installation-report/)

```powershell
$makeLock = Join-Path $root 'make-runtime-lock.py'
@'
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZipFile


def normalize(name):
    return re.sub(r'[-_.]+', '-', name).lower()


pins, wheelhouse, lock = map(Path, sys.argv[1:])
expected = {}
for line in pins.read_text(encoding='utf-8-sig').splitlines():
    line = line.strip()
    if line and not line.startswith('#'):
        name, version = line.split('==', 1)
        expected[normalize(name)] = version
if len(expected) != 147:
    raise SystemExit(f'Expected 147 runtime pins, found {len(expected)}')

built = {}
for wheel in wheelhouse.glob('*.whl'):
    with ZipFile(wheel) as archive:
        metadata, = [entry for entry in archive.namelist() if entry.endswith('.dist-info/METADATA')]
        fields = BytesParser().parsebytes(archive.read(metadata), headersonly=True)
    name, version = normalize(fields['Name']), fields['Version']
    if name in built or expected.get(name) != version:
        raise SystemExit(f'Unexpected or duplicate wheel: {wheel.name}')
    digest = sha256()
    with wheel.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    built[name] = f'{name}=={version} --hash=sha256:{digest.hexdigest()}'
if set(expected) != set(built):
    raise SystemExit(f'Missing wheels: {sorted(set(expected) - set(built))}')
lock.write_text(''.join(built[name] + '\n' for name in sorted(built)), encoding='ascii')
'@ | Set-Content -LiteralPath $makeLock -Encoding ASCII

$hashLock = Join-Path $root 'runtime-lock.txt'
Invoke-Checked $builder -IB $makeLock $pins $wheelhouse $hashLock
Invoke-Checked $parrotPython -IB -m pip install --no-index --no-compile --force-reinstall --require-hashes --only-binary=:all: --find-links $wheelhouse -r $hashLock --report (Join-Path $root 'pip-install-report.json')
Invoke-Checked $parrotPython -IB -m pip check
$attempt = $root
```

## 같은 PC의 설치 기록

첫 900초 설치 시도는 오프라인 pip 설치 단계에서 종료됐다. 그 시점에 목표 배포판 139개의 버전과 설치 `RECORD`가 확인됐다. pip 부모와 자식 프로세스가 모두 종료됐는지 확인한 뒤 같은 가상환경에서 검증된 wheelhouse로 설치를 재개했다. 재시도에는 별도 출력 폴더와 1,800초 전체 제한을 적용했다. 이전 로그와 해시는 보존했다.

## 가져오기 확인

`pip check`에 이어 실제 Python 프로세스에서 모델과 토크나이저를 가져오고, CPU Torch와 NumPy 연동, pandas 연산, RDKit의 SMILES 읽기와 반응 정규화를 확인한다. 체크포인트와 라벨 파일 배치는 모델 설정의 Parrot 절을 따른다. `$vendor`는 그 절차를 따른 소스 체크아웃이다. [모델 설정](model-setup.md), [고정 Parrot README](https://raw.githubusercontent.com/wangxr0526/Parrot/0fb2325567e21011589641544e32427c8244e2a9/README.md)

```powershell
$env:MPLCONFIGDIR = Join-Path $attempt 'matplotlib'
$env:HF_HOME = Join-Path $attempt 'hf-cache'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:WANDB_MODE = 'disabled'
$smoke = @'
import importlib
import sys
import numpy as np
import pandas as pd
import setproctitle
import torch
from rdkit import Chem
from rxnfp.models import SmilesTokenizer
sys.path.insert(0, sys.argv[1])
from models.parrot_model import ParrotConditionPredictionModel
from models.utils import caonicalize_rxn_smiles
assert isinstance(setproctitle.getproctitle(), str)
if sys.argv[2] == 'windows-native':
    importlib.import_module('setproctitle._setproctitle')
assert torch.__version__ == '1.13.1+cpu' and torch.version.cuda is None
assert torch.from_numpy(np.array([2, 3])).sum().item() == 5
assert pd.DataFrame({'checked': [True]}).checked.iloc[0]
assert Chem.MolToSmiles(Chem.MolFromSmiles('CCO')) == 'CCO'
assert caonicalize_rxn_smiles('CCO>>CC=O') == 'CCO>>CC=O'
'@
Invoke-Checked $parrotPython -IB -c $smoke $vendor $setproctitleVariant
```

## 공유 네임스페이스 파일 확인

`backports.tarfile`과 `backports.zoneinfo`의 wheel은 각각 같은 경로인 `backports/__init__.py`를 `RECORD`에 기록했다. 두 파일의 내용은 다르지만 양쪽 모두 `pkgutil.extend_path`를 호출한다. 설치본의 81바이트와 SHA-256은 `backports.tarfile` wheel 원본과 일치했고, 두 모듈 모두 이 가상환경에서 로드됐다.

공유 파일은 각 wheel의 `RECORD`와 내부 파일 바이트를 대조한 뒤, 설치본이 확인된 소유자 중 하나와 정확히 일치하는지 확인했다. 나머지 29,211개 파일에는 `RECORD` 크기 검사를 적용했다. 두 원본과 설치본의 지문은 검증 JSON의 `checks.shared_files`에 있다. [설치 파일 기록 규격](https://packaging.python.org/en/latest/specifications/recording-installed-packages/)

## 단일 반응 재실행과 대조

프로젝트 루트에서 아래 명령을 실행하면 JSON에 있는 한 건의 반응을 원래 실행과 같은 CRLF 바이트로 직렬화한다. 새 출력 폴더의 `conditions.csv`를 같은 PC에서 검증한 결과의 공개 SHA-256과 대조한다.

```powershell
$inputPath = Join-Path $attempt 'gefitinib-input.json'
$newOutput = Join-Path $attempt 'gefitinib-single'
$writeInput = @'
import json
from pathlib import Path
import sys
record = json.loads(Path('references/parrot-replay.json').read_bytes())['replay']['selected_input']
data = (json.dumps(record, indent=2) + '\n').replace('\n', '\r\n').encode('utf-8')
Path(sys.argv[1]).write_bytes(data)
'@
Invoke-Checked $parrotPython -B -c $writeInput $inputPath
$env:PYTHONPROFILEIMPORTTIME = '1'
Invoke-Checked $parrotPython -B scripts/predict_conditions.py --python $parrotPython --vendor $vendor --input $inputPath --out $newOutput
$conditions = Join-Path $newOutput 'conditions.csv'
$expectedSha = '31e95d2ee58a0e4876436dbd9450376233e924817513fa25f5c899ae4a217a9e'
if ((Get-Item -LiteralPath $conditions).Length -ne 621 -or
    (Get-FileHash -LiteralPath $conditions -Algorithm SHA256).Hash -ne $expectedSha) {
    throw 'conditions.csv differs from the verified same-PC replay'
}
```

첫 재실행은 실행기의 240초 제한에 걸렸고 입력 audit와 후보 CSV가 생성되기 전이었다. 다음 실행에서는 import 확인에 사용한 `MPLCONFIGDIR`을 재사용하고 import 시간을 stderr에 기록했다. 새 출력 폴더의 실행은 139.48초에 완료됐다.

`process.json`에서 v2 성공 상태, 종료 코드 0, 산출물 SHA-256과 바이트 수를 확인한다. `input-audit.json`에서 `route-0.root.r0.m1.r0`의 canonical reaction을 찾고 후보 15행이 해당 반응에 속하는지 확인한다. 첫 행의 reaction SMILES가 뒤따르는 빈 SMILES 행의 그룹을 식별한다. 관찰된 후보 15행은 점수 문자열까지 같았고 최대 절대 점수 차이는 `0.00000`이었다. [실행기 규격](condition-runner.md), [대조 지문과 결과](parrot-replay.json)
