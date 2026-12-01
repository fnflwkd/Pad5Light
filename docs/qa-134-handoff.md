# DS5Light 1.3.4 기반 QA 수정본 인계 기준

2026-12-01(KST). **단독 DS5Light의 오프라인/Windows 검증본**을 이후 별도 통합 단계에 넘기기 위한 문서다. 공개된 새 릴리스나 실기 인증본이 아니다. 현재 통합 프로젝트 `E:/work/xinputlight`는 수정하지 않았다.

전체1,224개 회귀와 source/frozen GUI 각27개, 정상EXE 설정복원·자동저장·작은창접근·정상종료 및 바이너리/소스 대응 검증을 완료했다. 인계 ZIP의 최종 SHA와 전체 source commit은 아래 sidecar/manifest를 따른다.

## 정확한 소스 선택

개발 디렉터리: `E:/work/DS5Light-1.3.4-qa-20261201/source`, 로컬 branch `codex/qa-134`.

| 구분 | 식별 |
|---|---|
| 사용자가 전달한 로컬1.3.4 원본 | commit `b5eb353ab71e4e6c45ca3c367482b499e53fb50f`, tree `b8b685a56fa3a8b42199726589a94fd1ccf74023` |
| 앞 단계 기능수정본 | `c8bd2fb0481b5f9cba7ad33fbd245b8bdb0cd7c7` |
| 이번 제품코드 고정본 | **`b3ca21d92df22f3c27a28eec8c4be84f444d7a88`** |
| QA도구/보고서까지 포함한 전체 인계 commit | ZIP 밖에 함께 제공하는 `reports/qa-134-final/delivery.json`의 `source_commit`, ZIP 안 `final-source-manifest.json`의 `commit` |
| 원시파일·생성물 정확한 대응 | `final-source-manifest.json` tracked SHA + `build-verification.json`의 `source_sha256`/`source_tree_sha256`/`artifacts` |

제품코드 고정본 이후 변경은 QA도구/검사/문서만이다. 버전 문자열과 PE는1.3.4다. Git text정규화와 실제파일 bytes를 구분하며, archive를 사용할 때는 rawSHA를 우선한다. 공개main은 앞 단계 조회당시 `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`였고 공개1.3.4 태그/릴리스는 없었다. 이 로컬QA커밋을 공개1.3.4 원본으로 취급하지 않는다.

## 옮길 변경과 보존할 경계

- 결함 커밋 `87eeb8bbec12b74055c8bb69dada561b51a60cc4`: `mute_shortcut.py`, `task_exclusion.py`, `studio_ui.py`. 실패한 실제HID owner와 key release오류 보존, 새작업차단, 명시적재시도. live shortcut의 기존 병용과 수동Recovery 입구 유지.
- 최적화 커밋 `2cd96b2e295c23bab8f67eee00910ed76114b50e`: vendor의 정상complete-frame front두채널byte추출만 개선. 원문fixture/hash/예외fallback/수정고지와 새독립회귀를 함께 옮긴다. `.gitattributes`의 해당fixture `-text`가 원문rawSHA를 유지한다.
- 결함 커밋 `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`: `ui_viewport.py`의 ctypes 타입만재사용. 모니터좌표조회는매번수행, Win32 ABI/fallback/DPI전략 유지.
- 앞 단계 CAP/L/GUI 수정은 이미c8에포함된다. 이번3커밋만 오래된공개소스에붙여서 동일QA본이라고부르지않는다. 앞단계는 `docs/qa-134-report.md` 참조.
- DSP수식/계수/양자화/필터240frame·캡처480frame·기존리샘플packet·설정의미·RuntimeGuard/PID/장치보호는 유지한다. 통합앱의 owner/보조작업barrier 구조에 맞춘 검토는 이후 별도요청 범위이며 이번에 수행하지 않았다.

## 산출물과 확인

- 검증 실행파일: `dist-qa134-final/DS5Light/DS5Light.exe`. **_internal을 포함한 폴더 전체**가 필요하다.
- portable: `dist-qa134-final/DS5Light-1.3.4-QA-final-20261201-Windows-x64.zip`.
- 대응소스·회귀·보고서: `dist-qa134-final/DS5Light-1.3.4-QA-final-20261201-source.zip`.
- 지문sidecar: `dist-qa134-final/SHA256SUMS-QA134-final.txt`, `reports/qa-134-final/delivery.json`.
- EXE/PYZ의 실제69개앱모듈과소스code객체, PE x64GUI/버전, runtimeDLL/helper와동결copy, nativeABI/17입력/대응소스, 자산·기본설정·고지를 `build-verification.json`으로 묶는다. 실제검증결과/파일수는 그receipt를 기준으로 한다.
- `helper-build.json`은 컴파일직전 CS·compiler·실제명령·생성후helper를 묶으며 이전바이너리의단순사후hash가아니다. native manifest는별도 DLL/compiler/소스17개/대응소스 지문이다.
- sourceZIP은 Git/venv/toolchaincache를 제외한 실제소스inventory·생성runtime·원문fixture·라이선스와 앞/이번단계보고서를 포함한다. 자기참조를피하기위해 delivery.json은ZIP밖에 두고 hashsidecar로연결한다. portable의 모든 artifact와 source inventory에 속한 ZIP entry를 읽어 receipt SHA와 다시 대조한다. 추가 보고서·AGENTS·STATUS는 최종 ZIP 전체 SHA로 묶는다.
- 이전단계 `dist-qa134`, `reports/qa-134`는 별도보존했다. 이전EXE와최종EXE를혼용하지않는다. 이름만같은 오래된DLL/helper/실행파일로대체하지않는다.

## 재현 명령

Tcl/Tk가 포함된 Python3.12 x64로 새venv를 만들고 `requirements-qa134.txt`를 설치한다. Zig0.13.0 공식Windows x86_64 ZIP SHA는 `d859994725ef9402381e557c60bb57497215682e355204d754ee3df75ee3c158`; 정확한 준비 절차/소스는 `docs/qa-134-build.md`를 따른다. 이전PC의venv/ignored폴더를가져오지않는다.

```powershell
$qaPython = (Resolve-Path .venv/Scripts/python.exe).Path
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONHOME = ''
$env:PYTHONPATH = ''
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD 'work/zig-cache-global'
$env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD 'work/zig-cache-local'
& $qaPython -m pip check
.\build.ps1 -PythonExe $qaPython -DistPath dist-qa134-final -QaReportDir reports/qa-134-final
& $qaPython scripts/verify_qa134_build.py dist-qa134-final/DS5Light --report-dir reports/qa-134-final
& $qaPython scripts/check_qa134_windows.py
```

build.ps1은native새빌드→격리전체suite→helper새컴파일→PyInstaller→고지포장 순서다. 기존인계폴더에서재실행하면증거를바꾸므로 별도작업copy에서재현한다. 최종ZIP작성도구 `scripts/package_qa134_final.py`는-O/-OO 및기존delivery/manifest/ZIP/checksum덮어쓰기를거부한다. 다른동시세션이소스를수정하지않는상태에서소스/EXE검증을완료하고localcommit을고정한뒤사용한다.

측정실행기는 `scripts/benchmark_qa134_dsp.py`, `scripts/benchmark_qa134_gui.py`, `scripts/soak_qa134_engine.py`이며 실행별실제명령·반복표본·소스/harnessSHA를reports에남겼다. 전체suite숫자를각부분검사숫자와합산하지않는다.

## 인계 한계와 종료 기준

최종범위/재현·수정·성능전후/Windows실행은 `docs/qa-134-final.md`, 세독립상세보고서, 실행JSON/log를따른다. 실제controller호환성·청감·물리지연·실기드라이버/UAC/펌웨어·다시간/절전복귀·Windows20348+실제gamecapture는미검증이다. 120초GUI와180초Engine/가속PCM시험을실기장시간검증으로표현하지않는다. 이번요청범위만완료하고통합/새기능/추가광범위최적화로자동확장하지않는다.
