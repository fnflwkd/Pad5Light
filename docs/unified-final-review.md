# 통합 배포본 최종 재검토 — 2026-12-01

이 문서는 Bridge 실제 전송 추가 이전 배포의 재검토 기록이다. 후속 구현과 현재 지원 구분은
[실제 Bridge 전송](bridge-live-transport.md), 최신 배포 지문은 [status.md](../status.md)를 따른다.

사용자 요청 범위는 배포된 세 출력 통합본의 전환·전체 정지·정리 실패·설정 보존·GUI·기존 DS5Light/XInput 회귀 재검토와 발견 문제 수정이다. 실제 Bridge transport는 이번에 구현하지 않았으며, [해결 선택지](bridge-transport-options.md)를 별도로 검토했다.

## 기준과 배포본 대조

HEAD `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd` + 기존 미커밋 작업 트리. 직전 배포 EXE SHA256은 `c1b7833ba15c314346e627204df5a8c3590246fa887440c113b23a23ff2f3311`이다. `reports/final-unified-review/start-state.json`에서 직전 delivery의 EXE/portable/source ZIP/receipt/manifest/status/문서 지문 전부 일치, 대응 소스508개·고지64개·동결 파일1,133개 일치를 확인했다.

수정 전 배포 EXE도 import 전 APPDATA/LOCALAPPDATA를 임시 경로로 설정한 새 프로세스에서 합성/Tk self-test를 실행했다. `delivered-frozen-selftest.json`은 passed=true/frozen=true이며 가짜 세 출력의 방향 있는 전환6개와 제품 기본 Bridge 시작 차단이 통과했다. 이 성공만으로 검토를 마치지 않고 예외 경로를 추가 검사했다.

## 발견 문제와 수정

**Bridge 정리 재시도 worker 생성 실패 후 정리를 재시도할 수 없던 문제를 수정했다.** 기존 정리 실패 owner가 남은 상태에서 `Thread.start()`가 실패하면 시작되지 않은 Thread가 저장됐다. 이후 전체 정지/정리 재시도도 이 Thread를 join하여 계속 실패했다. 원래 정리 미확인 상태를 보존하는 것은 맞지만, 새 worker로 재시도할 길도 사라졌다.

`unified_bridge_backend.py`는 worker 생성·시작 예외 시 실패한 thread 핸들만 되돌린다. 같은 engine·capture/transport 정리 owner와 원래 오류는 그대로 유지하며 다음 명시적 정지에서 새 정리 worker를 생성한다. 실패를 정리 완료로 바꾸거나 다른 출력으로 fallback하지 않는다. 실제 Bridge transport는 계속 차단된다.

- `test_unified_final_lifecycle.py`: 직접 backend와 UnifiedSession 경계의 재현2개. 수정 전 실패, 수정 후 통과. 관련 기존 수명주기 회귀69개 통과. `lifecycle-before.*`, `lifecycle-after.*` 참조.
- `unified_bridge_self_test.py`: 실제 BridgeCaptureEngine + 모의 transport의 discard 확인 실패, 정리 worker 시작 실패, owner 보존, 다음 명시적 성공 재시도를 포함한다. 소스 실행의 `cleanup_worker_start_failure_retained_and_retried=true` 확인. 동결 실행 결과는 최종 보고서와 함께 확인한다.

기존 DS5/Bridge/XInput DSP 수식·계수·PCM 경계·모터 정책을 재작성하지 않았다. 미해결 Bridge capability를 성공으로 위장하는 코드를 추가하지 않았다.

## GUI·설정 재검토 경계

선택과 실제 owner, 정리 실패 중 Studio/popup 잠금, 잘못된 비활성 출력 설정, PC pure와 Studio Native/Replace 구분, 대상 검증 실패 후 설정 보존, v1 백업 충돌, 정지 뒤 늦은 프로필 응답을 추가 검토했다. `test_unified_final_ui.py`의 신규6개가 통과했고 추가 제품 결함은 확인하지 못했다. `ui-settings-confirmed.json`은 source_unchanged=true다. 동시 편집 중 수행한 이전52개 대상 실행도 테스트 자체는 통과했지만 wrapper 지문이 달라 최종 근거로 사용하지 않았다.

공통 파일과 출력별 파일은 서로 독립된 저장소다. 출력별 값이 잘못된 경우 출력별 파일을 보존하고 시작을 차단하지만, 이미 유효한 공통 설정은 별도 저장될 수 있다. 현재 구현은 두 파일의 원자적 transaction을 약속하지 않으며 이것만으로 데이터 유실이라고 판정하지 않았다.

## 검증과 산출물

최종 실행 증거는 `reports/final-unified-review/`와 [status.md](../status.md)에 기록했다.

| 검사 | 결과 |
|---|---|
| 격리 전체 QA | **1,819개 통과**, unittest278.487초/wrapper280.519초. exit0, 시작/종료 소스 지문 일치. `build/full-suite.json`/`.log` |
| 동결 EXE 합성/Tk | **passed=true/frozen=true**. 세 출력 전환6개·전체 정지·실패 owner 보존/재시도·설정·640×400·Bridge 기본 차단 확인. `build/frozen-selftest.json` |
| 이번 수정의 동결 회귀 | `bridge_worker.cleanup_worker_start_failure_retained_and_retried=true`. 실제 BridgeCaptureEngine+모의 I/O의 실패 owner를 유지한 정리 재시도 확인 |
| DSP/시각/취소 연결 | 기존 Bridge 모의 self-test의 QPC 보존·단일 DSP·무입력 만료·늦은 lease/token 차단 유지. 완료된 별도 DSP 조사/장시간 benchmark는 반복하지 않음 |
| 동결 source/asset | **91개 앱 모듈**+내장 Bridge 모의 fixture code object, **1,133개 동결 파일**, DLL/helper/vendor/default config 일치. `build/final-build-verification.json` |
| 의존성·빌드 | pip check 통과, Tcl8.6.12, DLL/helper/EXE 재빌드 성공 |
| 최종 ZIP/고지 | 대응 source ZIP과 build receipt·manifest·고지 검증, portable CRC 검사. 최종 크기·SHA256은 `delivery.json` |

EXE는9,871,933bytes, SHA256 `ce6a0f2c36d77cc7c4154451e480441fc26971a69c77151f83e082f6849244d4`다. 격리 전체 regression, 실제 Tk/모의 DPI, 합성 PCM/가짜 backend의 동결 실행, 소스·자산 검사를 구별한다. 실제 장치·체감·USB/BT·게임별 캡처 성공으로 해석하지 않는다.

```powershell
.\build_unified.ps1 -QaReportDir reports/final-unified-review/build
.\.venv\Scripts\python.exe scripts/unified_build_provenance.py verify dist-unified/DS5Light
.\.venv\Scripts\python.exe scripts/package_unified.py dist-unified/DS5Light --portable
```

사용자 진입은 `dist-unified/DS5Light/DS5Light.exe` 하나이며 배포에는 폴더 전체가 필요하다. 실제 Bridge 전송, 새 드라이버/에뮬레이션, firmware 변경/flash, companion 종료·제어권 탈취, 다음 기능 구현은 수행하지 않는다.
