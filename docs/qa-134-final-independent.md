# 1.3.4 기반 독립 최종 QA

2026-12-01. 기준은 단독 작업본의 이전 기능 QA commit **c8bd2fb0481b5f9cba7ad33fbd245b8bdb0cd7c7**이다. 공개 1.3.4 원본이라고 부르지 않는다. 이전 CAP/수명주기/GUI 구현과 보고서를 읽은 뒤, 별도 담당자가 실패 주입·실제 Windows Tk 시나리오를 설계했다. 제품 변경 전 재현 결과를 보존하고 확정된 단축키 결함만 수정했다.

## 범위와 실행 경계

- 실제 Windows Python 3.12.14/Tk를 사용했다. 사용자 설정과 분리된 source/work 임시 폴더를 APPDATA/LOCALAPPDATA로 **새 프로세스 실행 전** 지정했다. 새 테스트는 이 경계를 검사하며 실제 사용자 AppData에서 실행을 거부한다.
- 실제 HID/키 주입/PortAudio/Studio/드라이버/게임 프로세스 작업은 수행하지 않았다. 가짜 장치·엔진·시계·스레드 시작 실패를 사용했다. UI 테스트는 실제 App/Tk, 장치 I/O는 모의다.
- 전체 성능 계측과 겹치지 않는 슬롯에서 실행했다. 이 문서의 회귀 실행 시간은 성능 전후 지표나 물리 지연이 아니다.
- 소유한 제품 수정은 mute_shortcut.py, task_exclusion.py, studio_ui.py다. remap_ui.py나 통합 E:/work/xinputlight는 수정하지 않았다. 신규 검사는 test_qa134_final_adversarial.py의 24개다.
- 전체 discovery, 동결 EXE 빌드/검사와 최종 소스/바이너리 대응은 상위 최종 QA 보고서에서 따로 기록한다. 여기서 수행했다고 합산하지 않는다.

## 확정 문제와 수정

| 항목 | 재현·관찰 | 원인 | 수정·회귀 |
|---|---|---|---|
| FINAL-SHORTCUT-01 | 단축키 관찰 worker의 HID close가 OSError를 내면, 이후 stop()이 True/OFF를 반환하고 다른 장치의 새 worker도 시작한다. 수정 전 2개 FAIL. | finally 지역 변수 d만 핸들을 소유했다. close 실패 뒤 소유자가 남지 않았고 finish_stop은 키 상태만 검사했다. | 정확한 pending_device를 보존한다. worker 종료 확인 뒤 같은 핸들을 재시도하며 성공한 close 뒤에만 해제한다. stop=False면 새 Event/Thread 생성 전에 반환한다. 동일 핸들 성공 재시도→새 worker 시작까지 통과. |
| FINAL-SHORTCUT-02 | KeyInjector.cleanup 예외를 주입하면 HID close 호출이 0회다. 수정 전 1개 FAIL. | 키 정리와 HID close가 같은 finally의 순차 명령이어서 앞 예외가 뒤 정리를 건너뛴다. | release_inputs에서 두 owner 정리를 독립 시도하고 두 오류를 함께 유지한다. 키/HID 동시 실패→각 재시도→모두 성공 후 OFF까지 통과. 새 잠금이나 키 주입 정책은 추가하지 않았다. |
| FINAL-SHORTCUT-03 | 핸들 보존만 적용한 중간본에서 입력 테스트 start가 호출되고 Studio discovery가 readonly query를 제출한다. 복구 blocker는 엉뚱한 입력 테스트 정리로 표시한다. 중간본 3개 FAIL. | 기존 공유 gate와 preview는 살아 있는 shortcut thread/held key만 알았다. Studio invalidate도 stop=False를 무시한 채 조회를 진행했다. 조회 worker는 journal 복구를 포함할 수 있다. | device_cleanup_pending을 공유 gate의 일반/readonly 경계에 연결했다. 명시적 Studio discovery는 pending일 때 같은 owner를 먼저 정리하며 실패 시 task를 제출하지 않는다. recovery_blockers도 정확한 단축키 owner를 표시한다. |

새 gate는 **보존된 실패 핸들만** 대상으로 한다. 정상 작동 중인 단축키의 기존 병용과 HID 잠금 순서는 유지한다. 명시적 Recovery.request는 여전히 진입 가능하며, stop phase에서 기존 owner가 정리되기 전 새 reset을 실행하지 않는다. 실패 대기→중복 요청 차단→동일 핸들 성공→복구 진행 시나리오를 실제 App 경로로 검사했다. 단축키 정리 실패 상태에서 종료 취소→새 오디오 시작 차단→명시적 종료 재시도도 실제 Tk에서 확인했다.

이 변경은 기능 결함 수정이며 성능 최적화로 추적하지 않는다. DSP 수식/계수/양자화/패킷 경계와 RuntimeGuard는 수정하지 않았다.

## 독립 시나리오와 실패 기준

| 시작 조건·순서 | 기대·실패 기준 | 실제 결과 |
|---|---|---|
| CaptureCleanup worker 시작 자체 실패→오류 기록도 실패→재시도 | owner 정리 성공으로 처리하거나 busy에 고착되면 실패 | 실패 대화상자에 기록 실패 표시, busy 해제, 다음 요청에서 1회 정리 성공 |
| 같은 pending audio owner에 두 스레드가 동시 recover_pending | terminate 중복 또는 owner 유실이면 실패 | close 1회, 결과 1/0, registry 비움 |
| 성공 context와 실패 context가 섞인 cleanup→두 번 retry | 이미 정리한 context를 다시 닫거나 실패 owner를 버리면 실패 | 실패 context만 유지, 성공 뒤 재호출은 0 |
| Recovery worker.start 실패 | reset/retained-output release가 실행되거나 active 고착이면 실패 | 장치 작업 0, done/active=False, 오류 표시 |
| 만료된 Recovery에 다른 path의 성공 결과 주입 | 늦은 성공/다른 장치를 refresh하면 실패 | refresh 0, 원래 path 유지, snapshot 무효화 |
| cold filter 준비 예약→stop→늦은 준비 완료 | 중지 뒤 controls/processor 활성화면 실패 | 원래 bypass controls 유지, ready 없음 |
| Battery worker 시작 실패→즉시 tick→수동 refresh | 즉시 폭주 재시도 또는 영구 busy이면 실패 | 주기 전 추가 시작 없음, 수동 refresh 후 30% 모의 sample 소비 |
| Battery 작업 예약→close/resume 4회→이전 완료→다음 완료 | 이전 Event/세대가 읽기나 새 상태 덮기를 허용하면 실패 | 이전 열거/read 0, 다음 세대 1회 read, busy 해제 |
| v1 preset/session→backup 생성 권한 실패→재시도 | 원본/메모리 변경 또는 백업 바이트 손실이면 실패 | 원본과 메모리 보존, 성공 재시도 뒤 v1 백업 원문 일치 |
| NaN/Infinity/bool/범위 밖 strength를 가진 session | 손상 원본 덮어쓰기면 실패 | read error 보존, save 거절, 원문 바이트 유지 |
| 빈 설정→Engine thread.start 실패→반복 stop/설정 변경/저장 | engine 잔류·자동 출력·설정 불일치면 실패 | engine=None, 17% 저장, stopping=False |
| legacy pure·사라진 endpoint/game 설정→App 시작→수동 Start | 자동 출력·불명확한 장치 채택·초기 파일 덮어쓰기면 실패 | 복원값 유지, 엔진 생성 0, 시작 안내, 파일 불변 |
| 일시적 UI polling 예외→종료취소 4회→다음 tick | polling 소실/중복 또는 출력 재개면 실패 | timer 1개 유지, engine 없음 |
| 저장 replace 실패→nested close 클릭→retry | 원문 훼손·중복 close_callback·종료 우회면 실패 | 원문 유지, nested 재진입 차단, 재시도 성공 후 callback 1회 |
| 단축키 key/HID 정리 실패·기능 교차 | 위 확정 문제의 재현 및 성공 재시도 기준 | 최종 해당 신규 검사 전부 통과 |

## 실제 실행 기록과 분류

| 실행 증거 (reports/qa-134-final/) | 결과 | 해석 |
|---|---|---|
| independent-before.log/json | 17개, 제품 3 FAIL + 테스트 fixture ERROR 1, 2.691초 | 단축키 원본 결함 3개와 teardown 자체 오류를 분리 |
| independent-before-fixture-corrected.log/json | 17개, 제품 3 FAIL, 2.445초 | 제품을 고치기 전에 fixture만 수정하여 세 결함 재확인 |
| independent-cross-before.log/json | 24개, 기능 연결/표시 3 FAIL, 3.897초 | 단축키 owner 보존 수정은 통과했으나 gate/조회 연결이 누락된 중간 상태 |
| independent-after.log/json | **179개 OK, 34.962초**, 신규24개 포함, skip 없음 | 단축키·GUI·수명주기·입력 테스트·복구 관련 회귀. 실행기 wall 35.651초. 계측 대상 소스 전후 지문 동일 |

처음의 fixture ERROR는 테스트 teardown이 모든 Tcl/ttk 타이머를 Python after_cancel로 처리하면서 Tcl tuple script를 만나 발생했다. 제품이 소유한 특정 timer의 결함으로 분류하지 않는다. teardown만 Tcl의 after cancel로 바꿨고, 동일 제품에서 17개를 재실행해 ERROR가 사라지고 제품 3 FAIL만 남는 것을 확인했다. 해당 최초 로그를 보존했다. 첫 두 JSON의 started_utc는 실행기 기록 시점이 종료 직후였으므로 정확한 시작 시각으로 사용하지 않는다. 이후 기록은 started_utc/completed_utc를 구분했다.

실제 수정 후 명령의 모듈 목록·환경·source SHA256는 independent-after.json에 있다. 179개는 전체 discovery/다른 보고서와 중복될 수 있으므로 합산하지 않는다. 관련 회귀는 test_review_regressions, test_autonomous_validation, test_flow_review_20261122, test_handoff, test_qa134_gui, test_qa134_lifecycle, test_input_lifecycle, test_review_cleanup, test_flow_cleanup, test_final_flow_fixes, test_disconnect_recovery다.

## 교차 검토와 남은 경계

DSP 담당이 mute_shortcut 초기 diff를 독립 읽기검토하여 worker-alive barrier, 동일 owner 등록, 키/HID 독립 정리, 새 worker 이전의 stop=False 차단을 확인했다. 이 검토에서 추가 반례는 발견하지 못했으며, 해당 담당이 이 회귀를 실행했다고 기록하지 않는다. 공유 gate/Studio 조회 보완은 root 담당에게 범위와 수동 복구 진입 보존을 검토받은 뒤 구현했다.

root의 soak_qa134_engine.py는 읽기검토만 수행했다. 실제 Engine/legacy 경로와 모의 PortAudio/Guard의 구분은 타당했고, harness/간접 입력 지문, 실패 시 partial report, Windows thread enumeration 실패 검출 보완을 제안했다. 이 문서의 담당자가 soak를 실행한 것은 아니다.

실제 HID close 실패의 물리 원인, 실제 키 해제 성공, 물리 컨트롤러/Studio 호환성, 드라이버/UAC/Watchdog, 실제 OS 절전·복귀, endpoint/Game WASAPI activation, 청감·종단 지연은 확인하지 않았다. source/Tk 모의 결과는 **오프라인/Windows 검증**이며 실기 결과가 아니다. 동결 실행 파일 검증은 상위 보고서의 별도 실행 증거를 따른다.

## 후속 패키징 보호 회귀와 화면 수정 교차 검토

root 담당의 helper receipt/report-dir 전달 및 최종 package 도구를 읽기검토했다. build→test report→helper receipt→frozen verifier의 경로 연결은 일관됐다. package 검증의 assert가 -O에서 생략되는 점과, 기존 ZIP 존재 확인 전에 source manifest를 덮어쓰는 순서를 지적했다. root가 -O/-OO 입구 거부, 모든 출력의 선행 존재 검사, manifest/ZIP의 exclusive 생성을 적용했다.

별도 신규 test_qa134_final_package.py 2개와 test_qa134_build.py 기존11개를 새 격리 프로세스에서 실행해 **13개 OK, 2.371초**를 확인했다. package-guards.log/json에 명령·환경·입력 지문을 남겼으며 전후 지문은 동일했다. 각 fixture는 source/work 임시 폴더와 가짜 EXE 바이트만 사용하며 실제 인계 파일을 변경하거나 가짜 EXE를 실행하지 않는다.

- portable ZIP, source ZIP, source manifest, delivery JSON, checksum 파일 각각이 이미 있는 5가지 경우에서 임시 폴더 전체 파일 바이트가 그대로 유지되고 새 파일이 생기지 않음을 확인했다.
- 실제 Python -O 및 -OO 하위 프로세스에서 guard 오류로 중단하고 기존 source/delivery manifest를 보존했다. 검증용 ROOT는 임시 경로로 치환했고 -B로 pycache 쓰기도 막았다.
- helper source 변경·compiler 실패·이전 receipt 분리·frozen 대응 등 기존11개도 함께 통과했다. 가짜 compiler의 계약 검증이며 실제 새 helper 빌드는 상위 최종 빌드 기록을 따른다.

ui_viewport.py 메모리 수정도 최종 diff를 읽기검토했다. 구조체 클래스와 POINTER 타입만 재사용하고, wm_frame/MonitorFromWindow/GetMonitorInfoW와 info 인스턴스는 매번 새로 조회·생성한다. 실제 모니터 결과를 캐시하지 않는다. 기존 DWORD/RECT/RECT/DWORD 필드, HWND/HANDLE/BOOL 선언, 화면 크기 fallback은 동일하다. 이 담당은 viewport 성능/회귀를 실행하지 않았으며 해당 담당의 실행 근거와 구분한다.

13개 패키징 관련 검사와 앞 179개 제품 회귀는 별도 실행이다. 전체 discovery에 다시 포함되므로 합산하여 독립 품질 점수로 표현하지 않는다. 실제 최종 ZIP 생성·동결 EXE·소스 대응 검증은 root의 별도 최종 기록을 따른다.
