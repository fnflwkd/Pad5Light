# DS5Light 1.3.4 QA 빌드 재현

이 디렉터리는 공개 릴리스가 아닌, 사용자가 제공한 로컬 1.3.4에 QA 수정을 적용한 단독 소스다. 공식 버전은 그대로 1.3.4다. 현재 PC에서 확인한 환경은 Python 3.12.14 x64 / Tcl 8.6.12 / Windows 10 19045이며, 인계 PC의 Python 3.12.10 / Tcl 8.6.15와 다르다. 이전 venv와 DLL/helper는 재사용하지 않았다.

## 입력과 환경

- 원본: 인계 source 276개, Git 정규화 트리 `b8b685a56fa3a8b42199726589a94fd1ccf74023`.
- 공개 main: `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`; 공개 1.3.4 태그/릴리스 없음.
- Python은 Tcl/Tk와 venv를 제공하는 3.12 x64 설치를 사용한다. 이 PC에는 py launcher가 없어 실제 base Python의 절대 경로로 새 venv를 만들었다. 아래 첫 경로는 새 PC에 설치된 Python으로 지정한다.
- 고정 의존성: `requirements-qa134.txt`. `pip check` 결과와 실제 버전은 `reports/qa-134/environment-*.txt` 및 `baseline.json`.
- Zig 0.13.0 Windows x86_64 공식 ZIP: SHA-256 `d859994725ef9402381e557c60bb57497215682e355204d754ee3df75ee3c158`. 이번에는 로컬에 있던 ZIP의 이 공식 지문을 확인하고 독립 폴더에 새로 풀었다. 기존에 설치된 compiler 디렉터리나 DLL을 복사하지 않았다.
- C# compiler: Windows .NET Framework x64 `%WINDIR%/Microsoft.NET/Framework64/v4.0.30319/csc.exe`.
- 필수 입력은 assets, vendor 원문/드라이버 배포 파일, native 소스, licenses, tests/fixtures, 기본 설정, 버전 자료다. venv/work/build/dist/reports/ProcessCapture.exe 및 생성되는 ViGEm DLL/대응소스/고지/manifest는 재생성물이다.

## 실행

PowerShell에서 소스 디렉터리로 이동한 다음 실행한다. 테스트는 장치 설치·제거, 펌웨어 변경, 실기 출력 없이 수행한다.

```powershell
$qaBasePython = 'C:/path/to/Python312/python.exe'
& $qaBasePython -m venv .venv
$qaPython = (Resolve-Path .venv/Scripts/python.exe).Path
& $qaPython -m pip install -r requirements-qa134.txt
& $qaPython -m pip check

# 공식 ZIP을 다운로드하고 위 지문 확인 후 여기에 새로 압축 해제:
# work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD 'work/zig-cache-global'
$env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD 'work/zig-cache-local'
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONPATH = ''
$env:PYTHONHOME = ''
.\build.ps1 -PythonExe $qaPython -DistPath dist-qa134
& $qaPython scripts/verify_qa134_build.py dist-qa134/DS5Light
```

`native/build-vigem.ps1`의 기본 Python은 이제 소스의 `.venv/Scripts/python.exe`다. 이전 PC의 `work/ui8_review_20261115/venv` 의존을 제거하고 미존재 실행 파일은 컴파일 전에 오류로 표시한다. 직접 실행할 때도 `-PythonExe`를 지정할 수 있다.

`build.ps1`의 전체 검사는 `scripts/run_qa134.py --label build-suite`가 실행한다. 새 테스트 프로세스에 import 전에 LOCALAPPDATA/APPDATA를 임시 디렉터리로 지정하고 사용자 site/PYTHONPATH/PYTHONHOME을 격리한다. 부모 셸의 사용자 설정 위치는 변경하지 않는다. -O/-OO는 거부한다. 결과 JSON은 실행 전후 소스 지문, 실제 명령, 환경, 소요 시간과 exit code를 기록한다. 단독 재검사는 `& $qaPython scripts/run_qa134.py`로 실행한다.

## GUI와 산출물

- `dist-qa134/DS5Light/DS5Light.exe`는 `_internal`, 기본 설정, 자산/고지를 포함한 폴더 전체로 실행해야 한다.
- 기존 `--smoke-test REPORT --preset-test-path TEMP_PRESETS`는 실제 Tk와 합성 UI 상태를 검사하며 오디오를 시작하지 않는다. 실행 시 LOCALAPPDATA/APPDATA도 새 임시 폴더로 지정한다.
- 실제 장치 출력이 없는 GUI 검사를 게임 캡처, Studio/DualSense 호환성, 물리 지연, 청감 또는 장시간 실기 검증으로 해석하지 않는다.
- `scripts/verify_qa134_build.py`는 EXE의 실제 내장 Python 코드, Windows x64/버전, 생성 helper/DLL 바이트, ABI/대응 네이티브 소스, 자산/설정/고지와 전 산출물 지문을 확인한다.
- 빌드 도중/이후 런타임 소스가 바뀌면 재빌드한다. 상세 결과와 이번 수정본의 정확한 소스 지문은 `qa-134-report.md`와 `reports/qa-134/build-verification.json`을 따른다.


## Helper와 native 입력의 생성 시점 증거

C# helper는 scripts/build_qa134_helper.py가 임시 출력으로 컴파일한다. 컴파일 직전 CS·compiler 지문과 실제 명령을 기록하고, 생성 후 CS 불변·새 EXE 존재·출력 지문을 확인한 뒤에만 성공 receipt를 남긴다. 실패하면 이전 성공 receipt를 무효화하며 기존 바이너리를 새로운 빌드 성공으로 취급하지 않는다. reports/qa-134/helper-build.json과 frozen helper를 함께 대조한다.

전체 검사 지문에는 런타임 DLL/EXE와 work/native_toolchain/DS5LightViGEmClient-test.dll도 포함한다. 최종 검증기의 소스 목록 수집은 .git 존재를 요구하지 않으며 생성 캐시·보고서·dist를 제외한 독립 source 디렉터리에서 동작한다. 검증 전용 PC에는 원 컴파일러 설치를 요구하지 않고 빌드 당시 지문을 보존한다.