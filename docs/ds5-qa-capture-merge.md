# DS5 QA134 캡처·DSP 반영 근거

2026-12-01(KST). 기준은 공개 파일 비교점 `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`, 로컬 인계 기준 `b5eb353ab71e4e6c45ca3c367482b499e53fb50f`, 최종 QA `64b77a57030bb89b42beb09fd3260bfd6acd7a8b` 및 작업 전 통합본이다. 두 저장소의 실제 Git 공통 조상을 주장하지 않는다. 작업 전 통합본은 `reports/ds5-qa-integration/integrated-before.zip`과 manifest로 보존했다. 공개→인계→QA와 공개→통합의 파일별 diff를 읽고 필요한 구간만 수정했다.

## 파일별 처리

| 파일/변경 의도 | 판정 | 반영·보존 근거 |
|---|---|---|
| `audio.py`의 live 필터 설정 경쟁 | 반영 | 로컬 1.3.4의 `controls_lock`을 요청과 준비된 필터 적용 양쪽에 적용. 최신 controls와 중지 검사를 같은 임계 구역에서 확인한다. |
| `audio.py` CAP-01 PyAudio 열거 실패 owner | 동등한 수정 존재 | 통합본은 이미 `PyAudio()` 직후 `_owned_pa`에 등록하고 `_worker` finally에서 회수했다. 등록 위치를 보존한다. |
| `audio.py` CAP-02 stream/context 정리 실패와 다음 시작 차단 | 통합 전용 조정 | 기존 `_owned_streams`, `_owned_pa`, `cleanup_resources`, `cleanup_pending`, `transport_ready`를 유지한다. QA의 중복 owner 목록으로 치환하지 않는다. 실패한 context만 전역 registry에도 보존하여 단독 App의 정리/재시도와 서로 다른 Engine 시작을 보호한다. |
| `audio.py` 장치 목록 조회 context 정리 실패 | 반영 | `devices()`의 실패한 raw PyAudio owner를 전역 registry에 보존한다. `pending_cleanup`/`recover_pending`을 기존 종료/복구 경로에서 사용할 수 있다. |
| `audio.py` CAP-03 PID 변경 진단 | 반영 | legacy가 정상 return하더라도 `guard.error`를 종료 상태에 포함한다. `_run` 종료에서 stop event를 latch한다. |
| `audio.py` CAP-04 게임 캡처 최종 정리 | 반영 | 첫 `process_stream.close` 실패와 관계없이 pending helper 회수를 시도한다. 회수 성공 증거를 확인하고 기존 오디오 오류에 미확인 helper 오류를 덧붙인다. |
| `audio.py` 준비 상태·중복 정리 | 통합 전용 조정 | 실제 열린 입출력 쌍에서만 running이 된다. closing stream은 ready에서 제외하고 실패 owner로 남긴다. 성공한 close/terminate는 idempotent이며 재시도에서 raw owner를 중복 종료하지 않는다. |
| `audio.py` registry 동시 재시도 | 통합 전용 조정 | registry lock을 잡은 채 engine lock을 기다리지 않는다. 별도 retry lock으로 raw inventory owner의 동시 중복 terminate를 막는다. 활성·정상 owner는 전역 registry에 등록하지 않는다. |
| `audio.py` 공통 PC 억제 호출 | 미적용과 이유 | QA의 직접 240-frame loop로 되돌리지 않는다. 기존 `suppress_stereo_pcm` 공통 경로를 유지하며 원문·기존 PCM matrix로 동등성을 검증한다. |
| `runtime_guard.py` 선택 Pico 단절/PID 식별 | 반영 | 다른 Pico의 존재를 선택 장치 연결 증거로 사용하지 않는다. PID 변경 원인을 `error`에 보존한다. 형식·프로세스·장치 binding과 무단 fallback 금지는 유지한다. |
| `vendor/ds5audio_original.py` 정상 frame 추출 | 반영 | `2cd96b2e295c23bab8f67eee00910ed76114b50e`의 완전 frame·정상 byte buffer fast path와 `total > 0`, NumPy 부재/비정상 입력의 원문 fallback을 구간 patch로 반영했다. 파형·resampling·mapping·양자화는 바꾸지 않는다. |
| `tests/fixtures/ds5audio_before_qa134.py` | 반영 | 새 fixture를 원시 bytes 그대로 보존. SHA256 `b5a76b746e952ecb736dd424f3306e93c962d5a67174b4b4cb2a17422ea2e390`. 새 구현을 기대값으로 쓰지 않는다. |
| `.gitattributes`, `SOURCES.md` | 반영 | fixture의 `-text`와 원문 MIT/출처/로컬 수정 고지를 보존했다. |
| `ui_viewport.py` 모니터 구조체 누적 | 반영 | `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`의 ctypes 구조체/포인터 type만 재사용한다. 모니터 값은 매번 읽고 ABI/fallback/DPI 경로는 유지한다. |
| `test_compat.py` 원문 기준 | 반영 | 최적화한 vendor 자체가 아닌 위 불변 fixture를 독립 oracle로 사용하도록 두 관련 구간만 수정했다. |
| `test_qa134_capture.py`, `test_qa134_final_dsp.py`, `test_qa134_final_viewport.py` | 반영 | 최종 QA에서 해당 신규 회귀 파일을 그대로 가져왔다. 통합 환경의 소스/모의 회귀로 새 실행했다. |
| `test_ds5_qa_capture_integration.py` | 통합 전용 조정 | 실패한 close의 readiness 해제·동일 owner 유지·다른 Engine 차단·shared retry 후 재활성화 없음과 concurrent inventory 정리의 1회 종료를 추가 검증한다. |

기존 `cleanup_resources`의 bool 반환/owner 보존을 유지하기 때문에 DS5Backend의 종료 확인과 UnifiedSession의 단일 owner 정책을 그대로 적용할 수 있다. `audio_contexts`/`cleanup_audio`라는 별도 owner 구조는 중복 도입하지 않는다. 새 전역 registry는 정리 실패만 보관하고, 실제 통합 전환 barrier는 기존 조정자의 책임이다. DS5는 PC 억제 후 동글 DSP, XInput은 PC Studio 유래 DSP와 모터 변환이라는 구분을 변경하지 않았다.

## 이 작업에서 실행한 검증

`LOCALAPPDATA`/`APPDATA`를 import 전 `work/ds5-qa-capture-profile`에 지정하고 `PYTHONUTF8=1`로 실행했다. 실제 캡처·컨트롤러·키 입력·장치 설정은 사용하지 않았다.

- 초기 범위 99개 통과, 12.785초: `reports/ds5-qa-integration/capture-regression-initial.log`.
- 확장 실행의 잘못된 모듈명 `test_runtime_guard`는 import 오류로 실패했다. 제품 실패와 구분하며 `capture-regression-invalid-module.log`에 보존했다.
- 올바른 guard/capture 모듈로 확장한 127개 중 실제 Tk 생성 1개는 sandbox의 `init.tcl` 접근 제한으로 실패했다. `capture-regression-tcl-blocked.log`에 보존했다. 실제 Tk 전체 검사는 통합 QA 실행 결과를 따른다.
- Tcl 창을 요구하지 않는 정확한 대상 126개는 12.119초에 모두 통과했다: `capture-regression.log`. QA의 원문 vendor+mixer/filter 비교 **92,160 input frames exact**, 기존 Engine PCM matrix·양방향 session/정리 계약·guard reconnect·helper recovery가 포함된다.
- 부분 검사 수는 전체 discovery와 중복되며 합산하지 않는다. 이 부분 실행만으로 전체 앱·최종 실행 파일·실장치 호환성을 통과했다고 주장하지 않는다.

QA의 과거 성능 측정값을 이번 통합본의 새 실측 결과로 재사용하지 않는다. 이번 작업은 최적화 구간과 독립 수치 회귀의 보존을 확인했으며, 실제 체감·물리 지연·장시간 장치 동작은 별도 미검증이다.
