# DS5Light 1.3.4 기반 최종 QA·성능 검증

2026-12-01(KST). **오프라인/Windows 검증본이며 실기 검증본이 아니다.** 사용자가 제공한 로컬1.3.4의 앞 단계 기능 수정본에서 시작해, 측정 병목1곳과 추가 확정 결함을 수정했다. 공식 버전/PE는1.3.4를 유지하며 원격push·릴리스 게시·통합 앱 수정은 하지 않는다.

요청한 측정·수정·독립 최종 QA·전체 회귀·Windows 빌드 검증을 완료했다. 검증된 제품 소스를 고정하고 인계 ZIP과 지문을 함께 제공한다.

## 기준·환경·비교 방법

- 앞 단계 기능 수정본: `c8bd2fb0481b5f9cba7ad33fbd245b8bdb0cd7c7`. 이전 raw manifest287파일과 다시 대조한 뒤 `work/qa134-final/baseline-source`에 불변 사본을 만들었다. `reports/qa-134-final/baseline-source.json` 참조.
- 제품 수정 고정 commit: `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`. 아래 세 로컬 커밋으로 결함과 성능 변경을 분리했다. QA 도구/문서까지 포함한 전체 인계 commit은 `reports/qa-134-final/delivery.json`의 `source_commit`과 `final-source-manifest.json`으로 특정한다.
- 원본 인계 commit `b5eb353ab71e4e6c45ca3c367482b499e53fb50f`, tree `b8b685a56fa3a8b42199726589a94fd1ccf74023`. 앞 단계 조회 당시 공개main은 `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`, 공개1.3.4 태그/릴리스는 없었다. 이번 수정본을 “공개1.3.4 원본”이라고 부르지 않는다.
- Windows10 x64 build19045, Python3.12.14/Tcl8.6.12, 논리CPU8. pinned `requirements-qa134.txt`, pip check 통과. DSP NumPy2.4.4/SciPy1.17.1, Zig0.13.0, .NET C#4.8.9232.0, PyInstaller6.22.3. 상세 실제 환경은 `reports/qa-134-final/environment.json` 및 helper/native receipt.
- APPDATA/LOCALAPPDATA는 제품 import 전에 work 하위 임시 경로에 격리했다. 실제 사용자 설정/journal, 드라이버/펌웨어/타 앱 프로세스는 검사 대상으로 사용하지 않았다.
- CPU 측정은 다른 담당의 부하 검사를 멈추고 순차 수행했다. 같은 입력·설정·harness의 반복분포를 보존했고 DSP는 동일 프로세스 AB/BA 교대, GUI는 c8에서 viewport1파일만 바꾼 사본과 추가ABBA를 사용했다. 실제 OS/GUI 스케줄링 분산을 숨기지 않았다.

## 수정·회귀 연결

| 분류 | 재현·원인 | 수정 | 회귀 근거 |
|---|---|---|---|
| 결함 FINAL-SHORTCUT-01/02/03 | HID close 실패 뒤 정상OFF/새작업 허용, 키 해제 예외가 HID close 생략, retained handle을 입력테스트/조회가 무시 | 같은 handle 보존·키/HID 독립 정리·stop False 차단·공유 작업 gate·명시적 조회/복구 재시도 | 신규24개 포함179개 통과. 원인별 수정 전FAIL과 수정 후 로그는 [독립 QA](qa-134-final-independent.md) |
| 결함 F02 | work_area250호출마다 ctypes 타입cache250개 잔류 | MONITORINFO/POINTER 타입만 재사용; 실제 모니터정보는 매번 조회 | 수정 전4중1FAIL→4/4PASS, 실제Tk 전후120초/할당30초. [GUI 보고서](qa-134-final-gui.md) |
| 최적화 P01 | 실제 vendor front 두 채널 추출 Python loop 약260~270µs/block | 완전frame/정상byte buffer만 NumPy raw byte 추출, 나머지는 원문fallback | 동일프로세스9쌍·11조건 출력지문, 신규8개 포함21개 회귀. [DSP 보고서](qa-134-final-dsp.md) |
| 검증 도구 | 이전 단계 보고서 overwrite 위험, 최종 포장의 -O 검증생략/기존manifest 선행쓰기 | report/receipt 경로 옵션·최적화모드 거부·모든 인계출력 존재 검사 후 exclusive 생성 | helper/build11개+package2개=13개 통과, 실제-O/-OO subprocess 및 충돌5경우 바이트보존 |

- `87eeb8bbec12b74055c8bb69dada561b51a60cc4`: 단축키 결함 수정.
- `2cd96b2e295c23bab8f67eee00910ed76114b50e`: 측정된 채널 추출 최적화.
- `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`: 모니터조회 타입 메모리 결함 수정.

DSP 수식/계수/양자화·240-frame 필터 경계·480-frame 캡처·기존44.1k→522frame 패킷·RuntimeGuard/장치/PID 보호를 바꾸지 않았다. vendor 실행 AST는 추출 if와 수정고지 외 동일함을 검사한다. 원문 SHA `b5a76b746e952ecb736dd424f3306e93c962d5a67174b4b4cb2a17422ea2e390`를 fixture와 Git blob에서 보존했고 MIT/출처/로컬 수정 고지를 유지했다.

## 성능 전후

| 관측 | 기준 | 수정본 | 해석 |
|---|---:|---:|---|
| 6ch hard48k 전체 처리 중앙값 | 1.51800ms/block | 1.27626ms/block | AB/BA9쌍 감소율 중앙값15.83%, σ2.02pp, 모든쌍12.32~18.52%개선 |
| 8ch soft48k 전체 처리 중앙값 | 1.54291ms/block | 1.32558ms/block | 9쌍15.09%, σ3.93pp, 모든쌍7.65~21.26%개선 |
| 6/8ch 추출 stage | 약260~270µs | 약9.5~9.7µs | 실제 Stream/mixer/vendor/OutputProcessor 경로, fake transport |
| DSP500block traced retained/peak | 67,642/415,531B | 64,156/345,251B | 초기deque 증가 포함, 누수 판정으로 사용하지 않음 |
| 실제Tk120초 private 증가 | 2,674,688B | 421,888B | 수정후 마지막30초72,900,608B 일정 |
| 실제Tk30초 traced retained | 422,851B | 88,237B | viewport 기여334,253→608B, 별도trace구간 |

11조건 입력SHA/96block 누적 출력SHA가 전후 같고 독립 원문+mixer/filter92,160frames 및 기존490,500frames/1,800blocks의 수치·PCM도 일치했다. 동일 코드인 stereo의 순차 전후 시간에도±3~10%변동이 있어 최적화효과는 교대paired 결과로 판단했다. **오프라인 처리 비용은 실제 음향→진동 종단 지연이 아니다.**

GUI baseline 원코어CPU 평균±표본표준편차는 idle2.689±0.642%, 모의active3.470±0.886%, 약3회/초 start-stop 부하53.865±7.915%였다. viewport수정후 분리배치 cycles64.287±3.884%로 높아 추가ABBA를 시행했다. CPU/cycle은 첫쌍 .19777→.22105초, 두번째쌍 .18750→.18661초로 일정한 CPU 개선/회귀 효과를 확정하지 못했다. GUI CPU 개선을 주장하지 않으며 직접 재현한 메모리 결함만 수정했다. 원코어100%와8논리CPU 전체 비율을 혼동하지 않는다.

동일channel.set 제거는 **채택하지 않았다**. active36초의 save36회가 실제atomic write0회, 합계9.738ms에 불과했다. 큰 비용인 core/SciPy DSP와 mixer의 광범위 재작성, peak meter/duplicate의 작은 비용 변경도 시행하지 않았다.

## 실제 Engine·GUI 자원 관측

`scripts/soak_qa134_engine.py`의 동일 harness로 전후 각각 실제 Engine/legacy loop를 실행했다. 가짜 PortAudio가 고정480frame 입력을 제공하고 guard만 모의한다. 각100회 시작/정지,180초 nominal10ms대기 실행(30초마다 bypass/filter5회전환),120,000block 가속실행을 모두 완료했다. input/output open·정리·Processor/Stream 처리 코드는 운영 경로다.

| 자원/처리 관측 | c8 기준 | 최종 제품 |
|---|---:|---:|
| 180초 실제 wall / 처리block | 180.043s /9,941 | 180.024s /10,473 |
| 가속120,000block wall / process CPU | 204.350s /208.281s | 165.214s /168.484s |
| 가속처리 PCM 양 | 1,200초분 | 1,200초분 |
| 실제통계 deque 상한 | times12,000 / capture2,048 / write2,048 | 동일 |
| 15,000block 이후 private 범위 | 115,458,048~115,523,584B | 115,773,440~115,838,976B |
| 마지막8표본 private | 115,523,584B 일정 | 115,838,976B 일정 |
| 실행중 handle / Python threads | 225 /2 | 225 /2 |
| 생성→정리 context / stream | 103→103 /206→206 | 동일 |
| GC 뒤 살아있는 모의owner | 0 | 0 |
| 종료후 handles / Python / native threads | 220 /1 /3 | 220 /1 /3 |
| 100회 stop p50 / max | 1.998 /6.239ms | 1.250 /4.517ms |

초기native threads7개는 Windows 메타데이터 등의 runtime thread를 포함하며 종료후3개를 제품잔류worker로 오인하지 않는다. 실행후반native threads2~4개이며 제품Engine thread는종료했다. warmup 이후allocator/계측deque 초기성장과 지속누수를 구분한다. 마지막표본은5초간격이며, 확인한시간창에서지속성장이없었다. raw `engine-before.json`, `engine-after.json`, 집계 `engine-comparison.json`, 실행log/소스8개/harnessSHA에 근거한다.

nominal10ms wait는 처리비용·Windows예약을 포함하므로180초 wall이180초 PCM이라는 뜻이 아니다(99.41/104.73초분 PCM). 가속처리1,200초분 역시20분 wall 실행이 아니다. queue값은고정fake입력과bounded운영telemetry의검사이며 실제 WASAPI/장치queue·underrun 검증이 아니다. 이1회 장기처리시간 차이를9쌍 DSP 효과측정 대신사용하지 않는다.

GUI120초는 기준352회/수정348회 모의 시작을 수행했다. 수정후 queue6개 최대0, timer4~8·Python thread1~2, close후 fakeEngine0·Python thread1이었다. heartbeat 최대136.965ms, render최대10.78ms/tick42.55ms. 종료콜백 직전 timer에는 App.tick/ttk progressbar/계측 watchdog가 포함되며 Tk파괴/프로세스종료와 구분한다. 초기baseline의 after_destroy handle은 메타데이터 조회 영향이 있어 누수 판정에서 제외했다. callback명과 후속 재측정은 GUI 보고서에 있다.

## 최종 기능·패키징 범위

새 native DLL/test DLL을 빌드한 뒤 **전체 discovery1,224개,217.467초 OK, skip0**. 앞 단계1,185개보다 신규39개가 포함된다. import 전격리·검사입력전후SHA동일(`source_unchanged=true`)이며 `reports/qa-134-final/build-suite.log/.json`에전체명령·환경·결과를보존했다. 부분179/21/13/4개와중복되므로합산하지않는다. DSP 독립fixture 두종류도이전체실행에서다시통과했다.

| 기능/흐름 | 이번 확인 범위 | 구분 |
|---|---|---|
| 캡처·채널·리샘플링·PC억제·Studio PCM출력 | 원문 독립oracle, 실제 Engine/legacy loop 합성PCM, full회귀의capture/guard/PID/cleanup변형 | 소스/모의, 물리출력아님 |
| 장치전체/게임별 캡처·프로세스식별 | 기존 보호 전체회귀, PID재사용/실패/부분정리/무단fallback차단 | 실제20348+ application-loopback 미실시 |
| 설정·프리셋·자동저장·이전복원 | 빈설정·v1복원/백업실패재시도·손상값원본보존·rapidchanges/debounce·종료실패저장재시도 | 격리저장/실제Tk |
| Studio조회·프로필·리맵·입력테스트·단축키·배터리 | 새shortcuts retained-owner 교차차단/복구, stale battery/filter callback, 기존동작전체회귀 | 모의HID/키API |
| Xbox·복구·종료 | 이전owner경계회귀, thread시작실패·중복요청·시간초과/늦은결과·close취소·수동재시도 | 드라이버/UAC실행없음 |
| GUI/DPI/포장 | 새viewport cache/fallback/모니터값변화, 기존small-screen/scaling/keyboard회귀, source/frozen실행 | 실제WindowsTk와 아래동결검사 |

실제 Windows source/frozen 내장 GUI smoke는 **각27개 체크 통과**, audio_started=false, widgets_outside_window=[]이며 두프로세스정상종료를 확인했다. `windows-smoke-summary.json`, `source-smoke.json`, `frozen-smoke.json`에실제명령/격리경로/시간/EXE SHA가 있다.

정상모드 최종EXE를 추가로3회실행했다. 빈임시설정 시작→기본값/OFF·조회전상태→정상종료저장, 통제된이전v1설정 ON73%/rear·LFE OFF/center ON/soft복원→리맵/오디오탭→스크롤→외곽647×433까지축소→시작/정지/상태표시접근→1920×1040최대화→마우스로filter OFF→Tab→자동저장→Alt+F4→재실행에서OFF73%복원→정상종료까지 확인했다. 실제오디오 시작은누르지않았으며 테스트PID3개가모두종료했다. `frozen-manual-validation.json`과각launch JSON이증거다.

초기원격입력장애/포커스문제와Tab timeout은통과로세지않았다. 사용자가 Parsec 문제해결을알린뒤실제마우스·키보드·resize·close를재검사하여성공했다. 물리모니터/DPI변경은미실시이며 source Tk640×400/scaling1·2기존회귀와동결작은창관찰을구분한다.

정상EXE의추가30초유휴관측(10초×3)은원코어CPU4.986/2.967/2.343%,private68,665,344B·handles353·native threads6으로일정했다(`frozen-idle.json`). 원격desktop가시성조건을완전히고정한A/B가아니므로보조관측으로만사용한다.

새 DLL/helper/EXE 빌드 완료. 실제 동결앱69모듈의 code객체, native17개입력/대응소스, 패키지1,201파일, helper생성시점receipt·x64GUI/ABI2/버전1.3.4·자산/기본설정/고지를검증했다. EXE SHA256은 `b5e4b9e5d1143d02f48e29b569192ccb67e4ee16509930ebbb1c322b04fbb989`이다. 실행파일하나만떼어쓰지말고 `_internal` 포함폴더/portable ZIP을사용한다.

fullsuite가끝난뒤 helper를새컴파일한변화와 최종문서만갱신한차이를 `validation-input-diff.json`에기록한다. 제품·테스트·실행도구는전체검사후변경하지않았고제품freeze지문과동결코드를다시대조했다. 최종문서포함source inventory는최종 `build-verification.json`, 전체인계commit/rawSHA/ZIP SHA는 `delivery.json`과sidecar가특정한다. 원본인계와통합프로젝트보호378파일은변함없음을마지막에재확인했다.

## 중간 실패와 검증 한계

- 최초10-stack DSP tracemalloc 계측은 과도한 시간 때문에 자기계측 프로세스를 Ctrl+C로 중단했다. 중간 timing/profile/harness를 보존하고 완료baseline에서 제외했으며 bounded baseline을 다시 완료했다.
- 최적화 후보의 empty bytes+초대형channel 반례는 원문b'' 대신ValueError를 내는1FAIL이었다. total>0 fastpath조건을 추가하고 원문fallback으로 보존,21개회귀PASS. 이전 제품 결함과 구분한다.
- 첫 독립/GUI pilot의 Tcl timer tuple 취소 오류는 테스트 teardown 결함이었다. raw Tcl after cancel로 고쳤고 원본실패로그·보정baseline·수정후결과를 각각 보존했다.
- 확인한 소스/모의 결함의 미수정 항목은 없다. 실제장치 문제 전반이 해결됐다고 주장하지 않는다. GUI high-frequency CPU분산의 세부Win32 paint원인은 미확정이며 추가최적화하지 않았다.
- 컨트롤러/Studio/Pico/DualSense 호환성, 실제키해제·진동0/장치close 성공, 실제capture/output underrun·외부endpoint buffer증가, 청감·물리 지연, 다시간실기·실제절전/복귀는 미검증이다. Windows10 build19045에서는20348+ 게임별실제API를 검증하지 못했다. 실제드라이버설치/제거·펌웨어·UAC/HidHide/Watchdog 조작은 하지 않았다.

정확한 인계/재현/산출물 대응은 [qa-134-handoff.md](qa-134-handoff.md), 앞 단계 기능 범위는 [qa-134-report.md](qa-134-report.md)를 따른다. 이번 단계 이후 통합이나 새 최적화를 자동 진행하지 않는다.
