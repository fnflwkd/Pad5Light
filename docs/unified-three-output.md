# 세 출력 통합과 검증 — 2026-12-01

이 문서는 최초 세 출력 통합 배포의 기록이다. 이후 정리 worker 수정은 [최종 재검토](unified-final-review.md), 후속 실제 전송은 [Bridge 구현](bridge-live-transport.md), 현재 배포 지문은 [status.md](../status.md)를 따른다.

기준은 `work/pc-baseline`, HEAD `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`와 기존 미커밋 QA/Bridge 트리다. DS5Light 1.3.4 최종 QA 반영본과 검증된 Bridge 캡처 엔진을 재사용했다. 시작 대조에서 이전 Bridge 산출물 11개와 종료 status 지문이 모두 일치했다(`reports/unified-three-output/start-state.json`). 원 인계본·기존 수정분을 초기화하지 않았다.

사용자 진입점은 기존 `unified_app.py`의 `UnifiedApp(App)` 하나이며 패키지의 `DS5Light.exe`로 실행한다. 새 GUI를 만들지 않았다. [실제 호출 경로 다이어그램](unified-architecture.md)은 제품 기본값과 테스트 전용 모의 경로를 구별한다.

## 지원 구분

| 출력/기능 | 구현 상태 | 검증 한계 |
|---|---|---|
| DS5Light: Studio / DualSense | 기존 운영 경로 지원. GUI·Studio 보호·리맵·Xbox/ViGEm·복구/종료 기능 재사용 | 이번 검사는 합성/가짜 장치와 실제 Tk. 실기 호환성·전환·체감 미검증 |
| XInputLight: XInput / Flydigi | 기존 오디오 단독 운영 경로 지원. 슬롯·모터 정책은 독립 설정 | APEX 5/VADER 5 Pro 실제 호환·체감 미검증. 두 모델의 전용 기능을 동일시하지 않음 |
| DS5BridgeLight: Bridge | 선택·설정 보존·전용 worker·캡처/DSP/어댑터 연결 구현. **실제 transport 미구현, 제품 시작 차단** | 모의 I/O 전환·수명주기만 검증. full-neutral 확인·조건부 restore·소유 firmware/BT queue flush ACK 미해결 |
| 게임별 캡처 | 조건부: Windows build 20348 이상 및 현재 PID identity 확인 | 현재 Windows 10 build 19045에서 실제 게임별 캡처 미검증. 실패 시 전체 캡처 fallback 없음 |
| XInput 게임 진동 입력·혼합·Flydigi 트리거 | 실제 경로 미구현. 선행 모의 계약 보존 | DS5 Studio 전용 ViGEm 피드백과 다름 |
| Space Station 인계·실제 Bridge 출력·물리 지연/장시간 안정성 | 이번 범위 밖/실기 미검증 | 자동 종료·장치 mode 변경·제어권 탈취·추측 프로토콜 없음 |

## 전환·정지·오류

선택은 다음 명시적 시작의 대상이며 현재 활성을 바꾸지 않는다. `UnifiedSession`은 수락한 전환에서 이전 lease와 늦은 요청을 즉시 무효화하고, 기존 backend 종료와 DS5 보조 작업 barrier를 모두 확인한 뒤 새 backend를 생성한다. 버퍼 폐기·0/정리 확인 실패는 owner를 보존하고 다음 출력을 막는다. 새 대상·설정·계약은 해당 엔진의 prepare/start에서 다시 확인한다. 시작 실패는 오류로 정지하며 다른 출력으로 바꾸지 않는다.

같은 활성 출력 재요청과 시작/종료 중 연속 요청은 대기열에 쌓지 않고 거절한다. 전체 정지는 pending 전환·이전 lease를 취소한다. 늦은 barrier 완료·재연결은 자동 재시작 권한이 없다. 정리 재시도와 종료 취소는 출력을 다시 시작하지 않는다.

Bridge worker는 `BridgeCaptureEngine`의 생성/prepare/start/step/close를 소유한다. 입력이 없어도 step을 실행하여 만료와 binding 변경을 검사한다. 원래 QPC/perf_counter `captured_at`을 유지하며 새 처리 시각으로 바꾸지 않는다. 캡처 read/DSP/transport/정리는 Tk에서 실행하지 않는다. 취소 요청은 상태만 무효화하고 실제 정리 완료는 worker 종료로 확인한다. I/O가 계속 막히면 제한 시간 join은 실패를 반환하며 기존 owner를 보존한다. 강제 I/O 종료를 보장하지 않는다.

제품 기본 Bridge backend는 캡처 생성·장치 조회 전에 미지원 사유로 실패한다. 설정 파일로 모의 transport를 활성화할 수 없다. 테스트의 `engine_factory` 명시적 주입만 모의 실행을 허용한다. UI에서도 실제 transport 미구현 사유를 표시한다.

## 설정과 UI

기존 DS5 `last_settings.json` v1/v2·프리셋·기능/장치 설정을 유지한다. 캡처·채널·PC 억제만 공통 의미로 공유한다. Studio 출력 destination·장치 설정, Bridge DSP/실험 시간 계약, XInput DSP/슬롯/모터 설정은 서로 변환하지 않는다. Mix/Replace/Native는 DSP 처리 모드이며 출력 종류나 firmware/host mode가 아니다. PC 필터 OFF도 전체 오디오햅틱 OFF가 아니다.

통합 설정 v2는 Bridge subtree를 추가한다. v1을 읽으면 무출력 메모리 복원만 수행하며 첫 저장 전에 원래 bytes를 `unified_settings.v1.backup.json`에 보존한다. 기존 백업이 다르거나 원본이 로드 후 바뀌면 저장을 거절한다. 손상/미래 버전/잘못된 타입·범위·NaN/무한대는 원본을 보존하며 오류를 표시한다. 기존 XInput 파일은 출력별 값만 가져오고 전체 원본 metadata를 보존한다. 되돌리기는 앱 종료 후 백업을 원래 이름으로 복사한다. 다시 열어도 자동 시작하지 않는다.

상단 선택과 실제 활성/오류를 분리한다. 선택 행과 시작/전체 정지 행을 분리하여 작은 창·큰 글꼴에서도 정지 버튼을 유지한다. Bridge/XInput 소유 중에는 선택만 Studio로 바꾸어도 Studio 보조 장치 작업을 허용하지 않는다. 캡처 popup도 실제 owner에 맞춰 잠근다.

DSP는 기존 실제 경로만 재사용한다. DS5에 PC Studio DSP를 추가하지 않았으며 Bridge는 CapturePacket마다 BridgePipeline 한 번만 호출한다. Bridge 출력 endpoint를 입력으로 재캡처하는 명백한 loop는 기존 계약으로 거부한다. 실제 Windows topology/mirror 연쇄 전체의 탐지는 구현하지 않았다.

## 실제 검증 증거

최종 전체 QA는 **1,811개 통과**, unittest 278.688초/격리 wrapper 280.760초, exit 0, 시작/종료 소스 지문 일치다. 증거는 `reports/unified-three-output/build/full-suite.json`과 `.log`다. 단일 실행의 전체 개수이며 중간 186개/viewport 12개 실행을 추가로 합산하지 않는다.

`build/frozen-selftest.json`은 **passed=true/frozen=true**다. 실제 Tk 640×400, 가짜 세 backend의 여섯 방향 전환, 정리 실패·재시도·닫기 취소, 설정 보존, 제품 Bridge 시작 차단이 통과했다. 실제 Bridge 엔진+모의 I/O는 480프레임/3,840bytes를 처리했고 원래 QPC, DSP 1회, 입력 부재 step/만료, lease만 취소한 늦은 캡처 차단, 이전 토큰 거부, worker 정리가 통과했다. `actual_capture=false`, `controller_output=false`다.

`build/final-build-verification.json`은 **91개 동결 앱 모듈**, 별도 내장 Bridge 모의 fixture, **1,133개 동결 파일**, helper/DLL/vendor/기본 설정·자산을 검증했다. EXE는 9,870,474bytes, SHA256 `c1b7833ba15c314346e627204df5a8c3590246fa887440c113b23a23ff2f3311`이다. 최종 ZIP/대응 소스·고지는 `reports/unified-three-output/delivery.json`을 따른다.

중간에 발견한 문제는 취소 후 캡처 반환과 조정자 정리 사이의 경합, 고DPI 최소 창의 정지 버튼 축소였다. 메모리 전용 lease 취소 hook으로 엔진/어댑터를 즉시 무효화하고 버튼 행을 분리했다. 독립 재현에서 취소 후 DSP 0/출력 0을 확인했다. Tk 96/144/192 DPI 모의 검사 12개가 통과했으며 PNG/좌표는 `reports/unified-three-output/viewport/`에 있다.

최종 수치와 실행 파일 지문은 [status.md](../status.md)에도 요약한다. 아래는 실제 수행한 빌드·패키지 명령이다.

```powershell
.\build_unified.ps1 -QaReportDir reports/unified-three-output/build
.\.venv\Scripts\python.exe scripts/unified_build_provenance.py verify dist-unified/DS5Light
.\.venv\Scripts\python.exe scripts/package_unified.py dist-unified/DS5Light --portable
```

- 전체 discovery: import 전에 APPDATA/LOCALAPPDATA 격리. DS5/XInput 기존 기능 및 Bridge 연결·여섯 방향 전환·중복/연속 요청·초기화 중 정지·늦은 요청·장치 부재/재연결/mode 변경·정리 실패 owner·보조 작업 barrier·설정 원본 복원 검사.
- 실제 Tk: 최소 640×400, 팝업·오류·실제 활성, 출력별 값 보존. DPI 검사는 Tk scaling으로 글꼴/배치를 모의하는 검사이며 실제 다중 모니터 DPI 변경 검증이 아니다.
- 동결 `--self-test --gui-smoke`: 합성 PCM·가짜 세 backend의 여섯 방향 전환, 실제 Bridge 엔진/DLL+명시적 모의 I/O의 QPC/단일 DSP/무입력 만료/늦은 토큰·정리, 제품 기본 Bridge 시작 차단. 실제 캡처·장치 출력 없음.
- receipt profile 3: runtime 소스·DLL·helper build receipt·vendor·기본 설정·자산과 전체 동결 파일 지문 대조. 동결 Python code object와 현재 source를 비교. source ZIP의 bytes/manifest를 빌드 입력과 대조하고 외부 고지·수정 고지를 포함.

기존 Bridge/Studio 독립 수치 조사와 장시간 benchmark를 새로 만들거나 반복하지 않았다. 기존 결과는 [Bridge 캡처 검증](bridge-capture-validation.md)의 당시 증거이며 이번 모의 연결 검사를 독립 DSP 동등성 또는 실기 지원으로 설명하지 않는다.
