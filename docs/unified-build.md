# 통합 앱 빌드와 패키지

현재 Bridge 실제 Windows 전송과 readonly observer도 동결 코드에 포함한다.
`bridge_live_self_test.py`는 실제 제품 경로에 OS API/장치만 가짜로 주입하여 검사한다.
선택/수동 확인이 없는 시작은 계속 차단되며 실기 출력 검사가 아니다. 현재 결과는
`reports/bridge-live/build-final/`와 [status.md](../status.md)를 따른다. 아래 이전 빌드 설명의
전체 Bridge 차단은 실제 전송 추가 이전의 정책이다.

DS5 1.3.4 QA 반영 뒤 빌드는 부분 검사 대신 `scripts/run_unified_qa.py`의 격리 전체 discovery를 수행한다. `-QaReportDir`로 실행 증거를 분리할 수 있다. helper 컴파일 receipt와 통합 profile 3, `version_info.txt`, `scripts/verify_unified_qa134.py`의 실제 내장 코드 검증이 추가됐다. 기존 profile 1/2 receipt는 새 패키징에 사용하지 않는다. 기반 QA 반영은 [QA본 통합 보고서](ds5-qa-integration.md), 현재 세 출력 빌드는 [최종 재검토](unified-final-review.md)을 따른다. 동결 검사 자식 프로세스는 import 전에 APPDATA/LOCALAPPDATA를 격리한다. Bridge worker·기본 시작 차단·세 출력 전환을 합성 입력/가짜 backend로 검사하며 실제 장치 출력은 없다.

2026-12-01. 사용자 실행 진입점은 `unified_app.py`이며 동결 실행 파일은
`dist-unified/DS5Light/DS5Light.exe`다. 기존 `app.py`와 `xinput_app.py`는
재사용 및 회귀 검증을 위해 유지한다. 빌드·정적 검사만으로 실제 컨트롤러
호환성, Studio 동글 동작, Flydigi 트리거 지원을 주장하지 않는다.

```powershell
.\build_unified.ps1
.\.venv\Scripts\python.exe scripts/unified_build_provenance.py verify dist-unified/DS5Light
.\.venv\Scripts\python.exe scripts/package_unified.py dist-unified/DS5Light --portable
```

빌드에는 기존 Python 3.12 환경과 `requirements-build.txt`, 고정 Zig 0.13.0,
Windows .NET Framework C# 컴파일러가 필요하다. 기존 도구 위치는
`work/native_toolchain/zig-windows-x86_64-0.13.0`이다. 빌드는 드라이버를
설치하거나 장치 출력을 시작하지 않는다. 이 문서의 명령은 실행 결과 자체가
아니며, 이번 실제 결과는 `status.md`와 `reports/unified-build/`를 확인한다.

`build_unified.ps1`은 먼저 Tcl 초기화가 가능한지 확인한다. 제한된 실행 환경이
`init.tcl`에 접근하지 못하면 PyInstaller가 tkinter를 조용히 제외하므로, 이 경우
동결을 진행하지 않고 오류를 보고한다. Tcl/Tk 설치에 접근 가능한 Windows
환경에서 빌드해야 한다.

이후 Studio runtime/reference DLL과 기존 DS5Light의 ABI 2
ViGEm client/test DLL을 빌드하고, 통합 테스트와 기존 XInput/native 테스트,
C# ProcessCapture helper 빌드를 거친다. 기존 DS5Light의 assets/vendor
전체와 XInput Studio runtime을 함께 포함한다. 사용자용 실행 파일은 하나이며
`_internal`의 DLL/helper/자산 폴더를 함께 보관해야 한다. helper와 기존 선택적
드라이버 설치 파일을 별도의 사용자 앱으로 실행하도록 안내하지 않는다.

`DS5Light.exe --self-test REPORT.json --gui-smoke`는 합성 입력/모의 엔진 및
Tk GUI 검사에 사용한다. 실제 캡처·게임·장치 검증과 분리하며, 테스트 설정은
임시 경로를 사용한다. 결과의 `passed`, `frozen`, `gui_widgets_created`가 모두
참이어야 빌드가 완료된다.

## 입력과 동결 파일의 대응

`scripts/unified_build_provenance.py`는 기존 `scripts/build_provenance.py`의
수치 runtime/소스/환경 검증을 재사용하면서 통합 프로필을 추가한다. 기존
XInput 빌드 receipt를 통합 앱 receipt로 받아들이지 않는다.

- 루트 runtime Python, ProcessCapture C#, Studio C++/DLL/helper, Python
  의존성 버전의 기존 검사를 유지한다.
- vendor 전체(공식 설치 파일·외부 고지·로컬 ViGEm DLL·대응소스 포함),
  assets 전체, native ViGEm 원문, 빌드/패키지 스크립트와 기본 설정 템플릿을
  추가 지문으로 고정한다.
- ViGEm ABI 2/고정 컴파일러·DLL 지문·현재 native 소스 목록·배포 대응소스
  복사본이 일치해야 snapshot을 만든다.
- 동결 vendor/assets와 원본이 같은지 확인하고 EXE, 실행 파일 옆에서 실제로
  읽는 `default_config.json`, `_internal`의 전체
  지문을 receipt에 기록한다. 이후 변경이나 파일 목록 차이가 있으면
  재포장을 거부하고 재빌드를 요구한다.

이 보호는 실수로 다른 버전의 코드와 EXE를 묶는 일을 막는 검사이며 디지털
서명이나 악의적 변조에 대한 보안 보증은 아니다. 문서/테스트 갱신은 runtime
재빌드로 기록하지 않는다. 실제 runtime 변경 시 반드시 재빌드한다.

## 고지와 대응소스

`scripts/package_unified.py`는 지문 검증을 먼저 수행한 후 기존
`package_notices.collect`로 실제 동결 패키지의 외부 고지를 수집한다.
Studio 유래 파일별 MPL/MIT 고지와 ViGEm 고지, 원본 DS5Light 문서를
보존한다. `UNIFIED_README.md`가 통합 앱의 현재 사용 범위 안내다.

`DS5Light-source.zip`에는 현재 Python/native 소스, 테스트/문서/빌드 도구,
UI 자산, vendor와 외부 고지가 들어간다. 소스 ZIP과 `build-manifest.json`에
파일별 SHA-256을 기록한다. 사용자 `config.json`이나 로컬 앱 데이터의 실제
설정은 source archive 대상이 아니다. portable ZIP은 `DS5Light` 폴더 전체를
포함하며 생성 후 ZIP 무결성을 검사한다.

게임 기본 진동 획득/API 및 Flydigi 트리거 전송은 미구현이다. 기존 DS5Light의
Studio 전용 ViGEm 자산 포함은 XInputLight의 게임 진동 입력 구현 완료를
뜻하지 않는다. Space Station 종료·제어권 탈취·장치 모드 변경이나 새로운
드라이버 설치는 빌드/실행의 기본 동작으로 추가하지 않는다.
