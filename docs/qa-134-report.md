# DS5Light 1.3.4 단독 기능 QA 보고서

2026-12-01(KST). 대상은 **사용자가 제공한 로컬 1.3.4 원본에 이번 QA 수정을 적용한 단독 작업본**이다. 공개 1.3.4로 부르지 않으며 앱/PE 버전은 1.3.4를 유지한다. 원격 push·릴리스 게시·통합 프로젝트 적용은 수행하지 않았다.

## 기준과 새 PC 재현

- 독립 작업 위치: `E:/work/DS5Light-1.3.4-qa-20261201/source`. 인계 원본과 `E:/work/xinputlight`는 보존했다.
- GitHub main 실제 조회: `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`. 공개 태그·릴리스는 v1.2까지이며 공개 1.3.4 커밋/태그가 없다. [원격 main](https://github.com/fnflwkd/DS5Light/tree/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd), [공개 릴리스](https://github.com/fnflwkd/DS5Light/releases/tag/v1.2).
- 인계 manifest의 **302개 파일 전부 크기·SHA-256 일치**. 그중 source 276개를 새 디렉터리에 복사했다. Git 기준 트리 `b8b685a56fa3a8b42199726589a94fd1ccf74023`도 실제 일치했다.
- 원본을 기록한 로컬 baseline 커밋: `b5eb353ab71e4e6c45ca3c367482b499e53fb50f`. 이 커밋은 QA 추적용이며 공개 개발 커밋이 아니다.
- 외부 ZIP checksum 텍스트는 전달 폴더에서 찾지 못했다. 실제 ZIP 지문 `630ac28eb0df2b77e4e90cd8749536ce96ce9ab53a7067abbc018488b9c068a9`를 기록했으며, 이것만으로 별도 발신자 인증을 주장하지 않는다.
- 공개 Git archive와 인계 바이트를 직접 비교: 추가10·삭제7·내용변경61. Git의 LF 정규화 때문에 원시 바이트 변경216 중155는 줄바꿈만 다르다. 인계의 체크아웃 비교75개 중14개 줄바꿈 차이와 실질 변경61개는 일치한다.
- 제공된 기존 실행 ZIP도 별도로 펼쳐 **내장69개 Python 모듈·네이티브17개 입력·자산·버전/ABI 대응**을 실제 검사했다. 원본 실행 파일은 실행하지 않았다.
- 새 venv: Python3.12.14 x64/Tcl8.6.12, Windows10 build19045. 인계 PC의 Python3.12.10/Tcl8.6.15와 차이를 기록했다. 고정 wheel 버전 설치·pip check 통과. 공식 지문이 일치한 Zig0.13.0 ZIP을 새로 풀고 DLL을 재생성했다. 과거 venv/DLL/helper/사용자 설정을 복사하지 않았다.
- Git에 없는 필수 수정/신규 파일은 인계 source 전체와 공개 차이 목록으로 보존됐다. assets·vendor 원문·드라이버 배포 파일·라이선스·fixture는 입력이며 DLL/helper·venv·캐시·reports는 재생성물이다. 직접 native 빌드가 과거 PC venv 경로를 참조하는 문제는 재현·수정했다.
- 재현 명령과 입력 분류: [빌드 안내](qa-134-build.md). 기준 증거: [baseline.json](../reports/qa-134/baseline.json), [원격 조회](../reports/qa-134/public-source.json), [공개→인계 비교](../reports/qa-134/public-to-handoff-delta.json), [기존 EXE 검사](../reports/qa-134/original-package-verification.log).

## 1.3.4 변경 의도와 운영 경로

1.3.3 자체 Git 커밋은 제공되지 않았으므로, CHANGELOG_134와 실제 운영 코드/테스트를 연결하고 공개 main과의 누적 차이를 구분했다.

| 인계 1.3.4 의도 | 실제 호출 경로/기존 근거 | 이번 QA |
|---|---|---|
| 종료와 설정 제출 경쟁 차단 | XboxUI → XboxInput → DeviceJobs submit/run/cancel; test_xbox_live_settings | 큐 잠금·실행별 stop_event와 이전 작업 폐기 회귀. 정리 실패 owner 별도 보완 |
| 실제 선택 Pico 단절 구별 | RuntimeGuard, input_preview, remap_ui, device_binding; test_disconnect_recovery | 다른 Pico/동일 endpoint/PID 보호, 관측 오류와 단절 구분을 모의 검증 |
| Xbox·단축키·입력 관찰 전환 | app/xbox_ui/xbox_preview/keyboard_preview; test_xbox_preview, test_keyboard_preview | 관찰 전용 계약·모드 전환/정지·늦은 callback 회귀 |
| 가상 패드 정리 뒤 숨김 복구 | xbox_backend, hidhide, watchdog_service, studio_ui; test_hidhide_coexist | 실패 소유권·외부 변경·journal 보존. 실제 드라이버/서비스 변경 없음 |
| 진동 정지·필터 준비 경쟁 | xbox_rumble/xbox_input, Engine.request_controls/apply_pending_controls | 기존 0 전송 순서·최신 옵션 의미 유지. 물리 전송 성공은 모의로만 확인 |

## 기능 목록과 검증 범위

모든 행은 실제 App/worker 운영 경로에 존재하는 기능이다. 보조 클래스만 있는 기능은 제품 기능으로 세지 않았다.

| 기능 | 운영 연결 | 수행한 검증과 한계 |
|---|---|---|
| 장치 전체 캡처/출력 | App.start → Engine → vendor run → PortAudio Stream | synthetic PCM/fake streams로 초기화·정지·재연결·부분 정리 실패. 실제 endpoint 캡처/Studio 출력 미실시 |
| 게임별 캡처/프로세스 목록·정렬 | process_list/process_identity → RuntimeGuard → ProcessCaptureStream/helper | PID 재사용·종료·stale 데이터·fallback 차단·helper 빌드. build20348 이상 API 실측은 이 PC19045에서 미검증 |
| 채널 합산·리샘플링·PC 필터 | ChannelMixer → vendor resample_stereo → StereoDuplicator → OutputProcessor | 2/6/8채널, 선택 채널, hard/soft, bypass, 240-frame 경계와 원문 fixture 비교. helper StreamingResampler를 운영 경로로 주장하지 않음 |
| Studio 출력·조회·슬롯·강도 | RuntimeGuard/StudioWindow → studio_slots/remapping/device_settings | target/형식/RAM AH 보호·슬롯 불일치/미지원·부분 실패 회귀. 전체 Studio DSP 재현/실기 펌웨어 동등성 주장은 없음 |
| PC 프리셋·자동저장·이전 복원 | App ↔ PresetStore/SessionStore/FeatureStore | 실제 Tk+임시파일, v1/v2·손상·권한 오류·원본 보존·부분성공·독립 게임 링크 |
| 일반 리맵·PC 저장·임시 RAM·Studio 저장 | RemapPanel → temporary_remap/common_remap/device jobs | 적용·취소·충돌·외부 변경·동일 target·journal 보존·단절 후 수동 재시작. 실제 슬롯 저장 지속성 미검증 |
| 입력 테스트·키 조합·터보/토글 | InputPreview/XboxPreview/keyboard_preview/xbox_source_remap | 오디오 OFF 관찰·Raw Input 등록 정리·PS/Mute와 독립 source 합성·중립/종료 회귀. 실제 게임 미검증 |
| 단축키·배터리 | ShortcutMonitor/BatteryMonitor | 정리 실패, 세대별 늦은 결과, 5분/최소화 휴식, 종료취소 복귀. 실제 배터리 장치 응답 미검증 |
| 기존 Xbox 호환/복구 | XboxUI → XboxInput → ViGEm native, HidHide/recovery | ABI2 모의 DLL, start/stop 반복·리맵 복원 순서·handle owner·오류 보존. 설치/UAC/Watchdog/실제 가상패드는 미실시 |
| 종료/재실행·화면 접근 | App close/tick + CaptureCleanup + Viewport | 실제 Tk, 640×400, scaling1/2, 키보드 focus/switch, 종료취소/재시도/중복예약. 물리 DPI 모니터 전환·OS절전 미실시 |
| 실행 파일·자산·고지 | build.ps1 → native/helper/PyInstaller/package_notices | 전체 소스 빌드·원본 및 수정 EXE 대응·모듈/자산/고지 지문. portable 전체 폴더 필요 |

## 페르소나 시나리오

상상 점수 대신 조건·조작·기대·관찰·실패 기준을 사용했다. 상세 테스트 이름과 실제 관찰값은 [캡처/DSP](../reports/qa-134/capture-review.md), [GUI/설정](../reports/qa-134/gui-review.md), [수명주기/Xbox](../reports/qa-134/lifecycle-review.md)에 있다.

| 관점 | 시작 조건 → 조작 | 기대/관찰 | 실패 기준 |
|---|---|---|---|
| 처음 설치 | 빈 격리 AppData → App 생성·기본 옵션 조회 → 닫기 | 저장된 장치 쓰기/출력 자동 시작 없음; source Tk 및 frozen smoke로 기본 위젯/옵션 확인 | 새 Engine/장치 쓰기, 기본값/실행 상태 불일치 |
| 기존 사용자 | legacy 설정/프리셋 → 읽기·변경·저장·재실행 | 저장 형식/의미 유지, 손상·접근 거부 원본 보존, 별도 feature 링크 실패 시 PC 저장 성공을 화면에 표시 | 원본 훼손·저장 성공 은폐·오래된 링크 적용 |
| 반복 조작 | 설정 읽기 → 가짜 오디오 시작 → 설정 변경 → 정지 → 재시작 | live 옵션 적용과 초기화/실행/정지 구분, stop 후 새로운 출력 없음 | 이전 작업 재활성화·준비 중 running 표시 |
| 불안정 연결 | 활성 stream → 전송/close 실패 → 재연결/다른 Engine 시작 → retry | 실패한 동일 owner 유지, cleanup 성공 전 새 output 차단; 이후 명시적 재시작 | close 실패 owner 소실·다른 장치 채택·미확인 성공 처리 |
| 게임 프로세스 불안정 | PID identity 확인 → helper 생성 중 PID 교체 | output open0회, helper 종료, PID 원인 표시 | 다른 프로세스 채택·전체 캡처 fallback·진단 소실 |
| Xbox/리맵 연속 사용 | 25회 가짜 Xbox start/stop; 임시리맵·숨김·입력 테스트·오디오 겹침과 실패 | ownership/중립/장치 정리·복구 순서 유지, 다른 장치에 복구 쓰기 없음 | 가상/물리 owner 유실·미완료 journal 삭제·늦은 작업 실행 |
| 작은 화면/키보드 | 실제 Tk640×400/scaling1·2 → Tab/Space·스크롤·popup | 주요 조작·상태 접근, callback 오류 없음 | focus/scroll로 접근 불가·크기 밖 고정·callback 예외 |
| 종료/복귀 반복 | 복구 worker 대기 → 닫기 → stop/close 실패 → 취소 → 늦은 결과 → 재시도 | 모든 owner에 정지 요청, 취소 후 출력 자동 재개 없음, 이전 복구 폐기, polling1개 | 한 예외가 나머지 정지 생략·중복 tick·이전 battery/worker 반영 |
| 장시간 사용 관점 | 가짜 시계·반복 lifecycle·stale 입력·battery 주기 | 시간 경계와 반복 계약은 회귀 통과 | 실제 장시간/절전 복귀를 수행했다고 해석하면 안 됨 |

개별 검사와 함께 설정→시작→변경→정지→복구/종료취소→재시도→설정복원 흐름을 실제 App 및 가짜 장치의 운영 경로에서 검증했다. 모든 기능을 실제 장치 하나에 연결한 단일 실기 end-to-end 실행은 수행하지 않았다.

## 문제 목록과 수정·회귀 연결

| ID/분류 | 재현·원인 | 수정와 확인 |
|---|---|---|
| CAP-01/확정 제품 결함 | PyAudio 생성 뒤 host API 열거 예외: context 종료 누락 | 생성 직후 owner 등록, finally 정리; capture-before FAIL → capture 회귀 PASS |
| CAP-02/확정 제품 결함 | stream/terminate 실패를 vendor가 삼킨 뒤 새 output 시작 | wrapper가 성공한 정리만 해제, 실패 context/stream 보존, 다음 실행 barrier와 명시적 retry |
| CAP-03/확정 진단 결함 | helper 생성 중 PID 교체: 실제 출력은 차단했으나 정상 정지로 표시 | guard 원인과 legacy 정상-return 상태까지 보존 |
| CAP-04/교차 검토 결함 | helper 첫 close 실패가 registry retry를 생략하고 앞 오류 덮음 | 모든 cleanup 독립 시도·확인된 완료만 해제·미확인 오류 합산 |
| L01/확정 제품 결함 | Xbox 최초 open/재연결의 close 실패 handle 소실 | 동일 handle 유지·재시작 차단·명시적 복구 재시도; reopen 전후 실패도 별도 로그 |
| L02/확정 진단 결함 | 숨김/슬롯 복구 성공이 rumble/device 정리 오류까지 삭제 | 실제 정리 근거가 있는 종류만 해제. 장치 부재·0 전달 성공을 동일시하지 않음 |
| L03/확정 제품 결함 | 복구 시작의 shortcut stop 예외가 다른 owner stop 생략 | 모든 owner에 정지 요청하고 오류/드레인 상태 유지 |
| L04/확정 제품 결함 | 종료취소와 늦은 복구 tick/worker가 겹침 | close 의도 즉시 latch, 살아 있는 worker 소유, 이전 결과 폐기·중복 controller 차단 |
| L05/정리 정책 보완 | 캡처/출력 정리 미확인 상태에서 종료 대화상자 취소가 앱을 종료 | 취소는 종료취소로 처리, owner/오류 보존, 출력 재개 없이 retry |
| GUI-01/확정 제품 결함 | PC preset 파일 저장/삭제 성공 뒤 game link prune 실패: 화면은 이전 값/전체 실패 | 저장 성공 즉시 슬롯 갱신, 독립 링크 실패 별도 안내, 손상 링크 파일 보존 |
| GUI-02/확정 표시 결함 | input/output 준비 전 engine 존재만으로 실행 중 표시 | 실제 pair·phase·stop·pending에 맞는 badge |
| GUI-03/확정 제품 결함 | 종료 stop/cancel 예외 하나가 후속 owner 정지 생략 | 출력 stop event 우선, 모든 정지 요청, 실패별 재시도와 종료취소 |
| GUI-04/수정 중 추가 검증 | 종료취소 후 이전 battery event·tick 예약이 재사용/중복될 수 있음 | 작업별 event/세대, poll timer 단일 소유; 부분 수정에서 발견한 누락을 새 회귀로 보완 |
| BUILD-01/확정 환경 결함 | native 기본 Python이 이전 PC ignored work 경로 | source .venv 기본값·실행 파일 사전 확인. native-default-before 실패 → after 성공 |
| BUILD-02/검증 도구 결함 | helper 현재 CS 지문만 기록해 compile 시점과 연결되지 않음; test native DLL 지문 누락 | 컴파일 전후 source/EXE receipt와 native 입력 지문을 검증 경계에 포함 |

수정 전 실패 로그, 중간 불완전 수정 로그, 최종 통과 로그를 덮어쓰지 않고 보존했다. 기존 테스트의 '무관한 복구가 rumble 경고를 삭제', 'cleanup 취소는 미정리 종료' 기대는 새 오류 보존/종료취소 계약에 맞게 수정했다. 제품 결함 재현과 테스트 기대 수정은 구분한다.

## 실제 검증 결과

| 실행 | 결과 | 실제 증거 |
|---|---|---|
| 원본 새 환경 전체 baseline | **1,126개 OK**, 201.213초, skip 없음 | baseline-suite.log / baseline.json |
| 수정본 첫 전체 검사 | 1,175개 중 기존 AST Stream fixture의 owner 인수 누락 ERROR1. 제품 fallback 없이 fixture 수정 | build-suite-initial.log/json, capture-fixture-regression.log |
| 최종 전체 회귀/빌드 입력 확인 | **1,185개 OK**, unittest 211.726초, 신규59개 포함, skip 없음. 실행 전후 source/native input 지문 동일 | build-suite.log/json (runner 전체213.152초) |
| DSP 독립 fixture | **490,500 frames / 1,800 blocks**, float·PCM 동일 | baseline 및 최종 전체 log, capture-evidence.json |
| 원인별 부분 회귀 | capture71, lifecycle111, GUI106, packaging10 OK. 전체/서로 중복 | 각 *-review.md/json, 최종 부분 로그 |
| 새 DLL/helper/EXE 빌드 | 성공. Zig0.13.0, C#4.8.9232.0, PyInstaller6.22.3. 의존성 고지6개 그룹/네이티브 바이너리135개 inventory | build.log, helper-build.json |
| source/frozen 실제 Tk smoke | 각각 **27개 Boolean 검사 통과**, 오디오 시작 없음, 바깥 위젯 목록 빈 배열. frozen exit0 | source-smoke.json, frozen-smoke.json |
| 실제 Windows EXE 창 탐색 | 오디오/리매핑 화면·자산·미조회 장치 조작 비활성·상단 스크롤 접근·키보드 메뉴·Alt+F4 후 창/프로세스 소멸 확인 | desktop-observations.json, desktop-launch.json; computer-use 실제 화면 |
| 동결 산출물 대응 | **69개 Python 모듈·17개 native 입력·1,201개 패키지 파일**, x64/1.3.4/ABI2, helper compile receipt·자산·고지 일치 | build-verification.json / frozen-verification.log |
| 통합 프로젝트 보존 | 소스·기존 EXE 등378개 지문 동일 | integration-unchanged.json |

PyInstaller는 설치된 SciPy1.17.1 wheel에도 없는 optional hidden import `scipy.special._cdflib` 경고를 냈다. 실제 설치 wheel의 module spec이 None임을 확인했으며 빌드·source DSP 비교·frozen GUI import/동작은 통과했다. 이를 전 SciPy 기능 검증으로 확대하지 않는다. 수동 창 크기 drag에서는 크기 변경이 확인되지 않아 작은 frozen 창 통과로 기록하지 않았다. 640×400/scaling1·2 결과는 실제 source Tk 자동 시나리오의 결과다.

전체 pass 수는 검사 범위 내 결과이며 전체 품질·실기 호환성의 점수가 아니다. 부분 회귀는 전체 discovery와 중복되므로 합산하지 않는다. 테스트·빌드·GUI는 사용자 설정을 자동 테스트 대상으로 사용하지 않았다.

## 보존과 정확한 인계 기준

- DSP 수식/계수·PC 필터·양자화·패킷 경계는 변경하지 않았다. 원문/fixture/주요 capture 및 DSP 파일 지문과 read/write/controls AST 보존은 [capture-evidence.json](../reports/qa-134/capture-evidence.json), 수치 기준은 기존 독립 fixture 비교로 확인했다.
- RuntimeGuard의 device/형식/PID 보호는 유지했고 PID 변경 진단을 추가 보존했다. 새 기능·Bridge 지원·통합 GUI·새 드라이버 경로를 추가하지 않았다.
- 외부 원문·파일별 라이선스·수정 고지와 바이너리 대응 소스/고지를 보존했다. 아이콘/사용자 자산은 요청된 비공개 단독 QA에서 유지했으며 게시하지 않았다.
- `reports/qa-134/build-verification.json`: 실제 source·DLL·helper·EXE·패키지 파일 지문과 내장 코드 대응.
- `reports/qa-134/delivery.json`: 최종 로컬 소스 커밋·QA diff·source/portable ZIP 지문. 이 조합이 다음 최적화 단계의 기준이다.
- `reports/qa-134/integration-unchanged.json`: 통합 프로젝트 소스·기존 실행 파일 등 보호 대상378개 전후 지문 비교.
- 실행 파일은 `dist-qa134/DS5Light/DS5Light.exe`; `_internal` 등 폴더 전체가 필요하다. 정확한 산출물 링크는 STATUS와 delivery 기록을 따른다.

## 미해결·미검증 및 다음 단계 후보

1. 실제 Studio/Pico/DualSense, 장시간 Xbox read error의 물리 원인, PS/Mute+터보/토글의 실제 게임 결과, 슬롯/키보드 리맵 저장 지속성은 미검증이다. 모의 검사 통과로 해결을 주장하지 않는다.
2. Windows build20348 이상 게임별 캡처 activation, 실제 endpoint 분리/재연결, UAC/드라이버/HidHide/Watchdog 설치·서비스 변경, Windows 강제종료/절전·복귀, 다중 모니터 실제 DPI 이동은 미실시다. 일반 Windows10은 장치 전체 캡처 설명을 유지한다.
3. 성능·청감·물리 지연·장시간 안정성 측정은 하지 않았다. 단독 App의 동일 channel.set 반복은 통합본과 poll 간격이 달라 idle 자동저장 영구 지연으로 재현되지 않았으며 결함으로 이식하지 않았다. 다음 최적화에서 측정할 후보로만 남긴다.

다음 후보는 (a) 이 정확한 수정본의 성능 계측, (b) 준비된 실기별 제한된 검증, (c) 별도 승인된 통합 반영이다. 이번 작업에서 자동으로 진행하지 않는다.

