# 통합 앱 QA — 2026-12-01

이 문서는 QA본 이식 **이전** 통합 QA 기록이다. 이후 로컬 DS5Light 1.3.4 최종 QA본 반영 및 새 실행 파일 검증은 [QA본 통합 보고서](ds5-qa-integration.md)를 따른다. 아래 기존 검사 수·지문을 새 빌드 결과로 사용하지 않는다.

기준은 `work/pc-baseline`, HEAD `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`와 선행 통합의 미커밋 작업 트리다. 기존 receipt·배포 지문·status를 `reports/unified-qa/baseline/`에 보존했다. 실제 컨트롤러 없이 코드·가짜 장치·임시 사용자 설정·실제 Windows Tk와 동결 패키지를 검증하는 작업이다. 이전 단독 앱 QA 기록과 구별한다.

## 확인한 문제와 수정

| 경계 | 문제와 수정 | 회귀 근거 |
|---|---|---|
| XInput 시작 | Thread.start 실패 뒤 미시작 thread가 남아 close와 재시작이 영구 실패. 생성 실패를 되돌리고 오류 보존. | `test_unified_qa_core` |
| DS5 준비 상태 | 과거 open 이력/닫힌 process stream으로 재연결 중 준비 완료 표시. 현재 살아 있는 입력·출력 쌍으로 확인. | `test_unified_qa_core`, `test_unified_session` |
| XInput 정지 | 첫 비영 전송과 뒤이은 0 모두 실패했는데 초기 sent=0으로 정리 성공 판단. `zero_pending`을 성공/확인된 부재까지 보존. 부재는 0 전달 성공과 다름. | `test_unified_qa_core`, `test_xinput_output` |
| 자동 저장 | 50ms poll의 같은 채널 값 재설정이 800ms 지연 저장을 계속 취소. 실제 값이 달라질 때만 Tk 변수 변경. | `test_unified_qa_ui` |
| UI 잠금 | XInput 실행 중 연결 popup 및 게임 조회 조작 가능, 목록 조회 중 시작 가능. 실제 owner/transition으로 잠그고 games_busy 조건 보존. | `test_unified_qa_ui`, `test_unified_qa_ds5` |
| DS5 설정 읽기 | 통합 poll이 stop 후 예약 읽기를 소비하지 않음. 정리 후 한 번 실행, 새 의도로 무효화하고 늦은 다른 출력 callback 거절. | `test_unified_qa_ui` |
| 보조 정리 예외 | preview 등 한 함수의 예외로 Xbox/shortcut 정지가 누락. 모든 소유자의 정지를 시도하고 오류를 barrier에 보존. | `test_unified_qa_ui`, `test_unified_desktop` |
| 복구·닫기 | 보존된 DS5 정리 오류가 복구 버튼도 차단. 별도 복구 gate와 종료 취소 제공. 닫기 의도는 복구에 즉시 latch, worker를 반환까지 보유하며 취소 후 재개하지 않음. | `test_unified_qa_ui`, `test_unified_qa_ds5`, 기존 recovery 검사 |
| 늦은 DS5 popup 작업 | 출력 선택 후 기존 Xbox popup/probe가 설치 동의/후속 작업을 요청. 진입과 응답 gate 적용, 이미 완료된 작업의 재부팅·정리 결과는 보존. | `test_unified_qa_ds5`, 기존 Xbox 검사 |
| 기존 진단 | 통합 tick에서 선택 장치 배터리 경로와 관리 작업 중 guard 보류 조건 누락. 기존 경로/배타 조건 복원. | `test_unified_qa_ui` |
| 설정 접근 오류 | Path.exists의 PermissionError가 GUI 생성 밖으로 탈출. 현재/legacy 읽기 오류 경계로 포함하고 원본 보존. | `test_unified_qa_settings` |
| 패키지 지문 | 실제 시작 시 읽는 EXE 옆 default_config.json이 동결 inventory에서 누락. receipt 전에 복사하고 원본·동결 지문 검증. | `test_unified_qa_settings`, `test_unified_build` |

초기 실패 증거는 `core-reproduction.log`, `ui-reproduction.log`, `settings-before-fix.log`다. 추가로 식별한 관리/닫기 경계는 새 회귀 검사에 포함했다. 실패 테스트와 후속 통과 테스트를 더해 고유 검사 개수로 주장하지 않는다.

## 검증 방법

`scripts/run_unified_qa.py`는 새 Python 프로세스의 `LOCALAPPDATA`와 `APPDATA`를 임시 디렉터리로 바꾼 뒤 전체 `unittest discover -v`를 실행한다. 사용자 설정과 복구 journal을 쓰지 않으며 종료 후 임시 profile을 삭제한다. 시작/종료 소스 지문도 대조한다. 로그와 결과는 `reports/unified-qa/full-suite.log`, `full-suite.json`이다.

전체 discovery의 장치·설치·출력 경계는 모의 처리임을 조사했다(`settings-test-inventory.json`). 실제 Tk 테스트를 위해 Python Tcl/Tk에 접근 가능한 Windows 환경에서 실행한다. native 검사는 합성 입력/잘못된 핸들, helper crash 검사는 테스트가 만든 임시 자식 프로세스만 사용한다. 실제 캡처 smoke나 드라이버 설치를 실행하지 않는다.

첫 전체 실행은 1,483개 중 새 GUI 테스트 teardown에서 오류 1개가 발생했다. Tcl/ttk 소유 timer의 script가 list여서 Tkinter의 Python command 삭제와 맞지 않는 테스트 정리 문제였다. timer 취소를 Tcl에 맡기고 Python command는 root.destroy가 정리하도록 수정했다. 첫 실행 증거는 `full-suite-initial.log/json`으로 보존했다.

수정 후 전체 재실행은 **1,483개 모두 통과, 207.133초**, wrapper exit 0, 시작/종료 소스 지문 일치다. 이번 신규 QA 검사는 42개이며 전체 개수에 포함된다. 기존 Tk 테스트 일부에는 파괴된 root의 `ttk::ThemeChanged` 진단이 로그에 남지만 unittest 오류는 없으며 통합 GUI의 callback 오류 수집 검사는 통과했다. 통합 소스 자체 검사도 640×400과 오류/재시도 경계를 통과했다(`source-selftest.json`).

`scripts/run_offline_review.py`는 PC baseline·독립 원문 DSP 비교·계수 영향·Gate·Gain·블록 경계를 순차 실행한다. `known_raw_host_difference`는 기존 고정 호스트 계수의 `2^-24` 차이만 인정하며 실제 raw host exact 통과로 바꾸지 않는다. 전체 체인의 최종 DLL 비교는 재빌드 후 `verify_xinput_chain.py`로 별도 수행한다.

이번 전체 오프라인 재검토는 `reports/offline-review/20261130T194116952042Z/review.json`에서 필수 검사 통과, 프로토콜 16/16, 보고서 소스 지문 39개 일치를 확인했다. 보호 경계 40개 별도 비교도 모두 baseline과 같다(`preserved-boundaries.json`).

동결 `DS5Light.exe --self-test REPORT --gui-smoke`는 합성 PCM과 가짜 backend로 무출력 시작, 양방향 전환, 늦은 lease 차단, 초기화 실패/no fallback, 정리 실패 owner 보존·재시도, 종료 취소, 설정 보존, 640×400 조작부·긴 오류 표시를 검사한다. 최종 실행 수치와 산출물 지문은 `status.md`와 `reports/unified-qa/delivery.json`에 기록한다.

최종 빌드는 exit 0으로 완료했다. 빌드 중 통합 131개와 기존 XInput/native 140개 검사 통과, 새 동결 EXE의 강화된 self-test도 통과했다. 최종 DLL 독립 체인은 12설정·84패킷·35,256프레임, 최대 모터 오차 0이다(`reports/xinput-build/chain-20261130T195528829940Z.json`). EXE와 기본 설정을 포함한 동결 1,133파일이 receipt에 일치한다. 세부 검증은 `reports/unified-qa/final-build-verification.json`에 있다.

## 보존과 한계

DSP 수식·계수·양자화·패킷/채널/리샘플링 경계를 수정하지 않았다. DS5는 PC 억제 후 동글 DSP, XInput은 PC Studio DSP 후 모터 변환이라는 [기존 통합 경계](unified-architecture.md)를 유지한다. 선행 다중 입력/게임 진동/트리거 코드는 오프라인 계약이며 실제 backend 미구현 상태를 바꾸지 않았다.

실제 Studio/DualSense와 APEX 5/VADER 5 Pro의 전환·종료·재연결, 실제 게임 진동/트리거, Space Station 공존/인계, 물리 지연·체감·장시간 안정성은 미검증이다. Windows build 19045에서 게임별 캡처(20348 이상)도 실측하지 않았다. 진행 중 native 호출은 반환/close/join까지 기다리며 강제 종료나 정지 지연 상한은 보장하지 않는다. 드라이버·장치 모드·Space Station 상태를 변경하지 않았다.
