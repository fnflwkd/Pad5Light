# DS5Light 기반 단일 GUI와 세 출력 세션

현재 배포의 품질·전환 재검토는 [시스템 품질 검토](system-quality-review.md)와 [status.md](../status.md)를 따른다. [선행 최종 재검토](unified-final-review.md)는 이전 배포 기록이다. Bridge 정리 재시도 worker 생성/시작 실패는 실패한 thread 핸들만 되돌리며 같은 engine/정리 owner를 유지하고 다음 명시적 정지에서 다시 시도한다.

2026-12-01 실제 Bridge 전송 추가: 기존 Studio 방식의 WASAPI renderer와 읽기 전용 Bridge observer를 연결했다. **명시적 출력 선택·매 시작 raw 수동 확인을 요구하는 조건부 구현이며 실기 미검증**이다. 현재 계약·지원 범위는 [실제 Bridge 전송](bridge-live-transport.md)을 따른다. 선행 [세 출력 검증](unified-three-output.md)은 transport 추가 이전의 기록이다.

현재 DS5 기반은 로컬 1.3.4 최종 QA `64b77a5`를 반영했다. [반영 보고서](ds5-qa-integration.md)의 파일별 근거를 따른다. 아래 출력 구조는 유지하며 추가 정리 registry·단축키 실패 barrier·종료 취소 timer·늦은 Xbox 후속 작업 세대 보호를 결합했다.

2026-12-01 (Asia/Seoul). 기준은 DS5Light HEAD `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`와 선행 미커밋 작업 트리다. 기존 GUI를 기반으로 `unified_app.py`를 엔트리로 추가했다. 기존 단독 엔트리는 보존하지만 사용자용 통합 패키지는 `DS5Light.exe` 하나의 GUI로 시작한다. 실제 검사 결과와 지문은 [status.md](../status.md), 빌드는 [unified-build.md](unified-build.md)에 있다.

## 호출 경로와 책임

```mermaid
flowchart TD
  UI["기존 DS5Light GUI + 세 출력 선택 + 출력별 설정"] --> S["UnifiedSession: 선택 / 활성 / 세대 / 단일 소유권"]
  UI --> D["DesktopResources: Studio 작업·preview·shortcut·기존 Xbox 종료"]
  D -->|"정리 완료 또는 실패 barrier"| S
  S -->|"하나만 소유"| DS["DS5Backend → 기존 audio.Engine"]
  S -->|"하나만 소유"| XI["XInputBackend → 기존 XInputEngine"]
  S -->|"하나만 소유"| BR["BridgeBackend: 전용 worker"]
  BR --> BC["LiveBridgeCaptureEngine: 입력 조회 + 기존 prepare/start/step/close"]
  BC --> CAP["기존 CaptureSession → 원래 QPC CapturePacket"]
  CAP --> BP["BridgePipeline → StudioPipeline → Bridge PCM"]
  BP --> BA["BridgeLiveOutputAdapter: 취소 / 만료 / host 정리"]
  BA --> BT["BridgeDeviceTransport"]
  BT --> PR["BridgeAudioTransport: PyAudio WASAPI 4ch PCM"]
  BT --> MON["별도 감시 스레드: 완료 시각 / 오류 캐시"]
  MON --> OB["BridgeControlObserver: STATUS / IDENTITY 읽기 전용"]
  MON --> CA["CoreAudio endpoint / 형식 확인"]
  PR --> BHW["Bridge USB / firmware / BT: 실기 미검증"]
  DS --> CP1["기존 캡처·채널 처리·리샘플링·PC 억제"]
  XI --> CP2["기존 캡처·채널 처리·리샘플링·PC 억제"]
  CP1 --> PCM["Studio 확인 / RAM AH / 4채널 PCM 출력"]
  PCM --> HW["Studio 동글 DSP → DualSense"]
  CP2 --> DSP["PC Studio 유래 분석·Gate·파형"]
  DSP --> M["독립 모터 변환 → RumbleOutput → XInput"]
  OFF["선행 HapticSession / AudioHapticsAdapter / CaptureHapticsEngine"] -. "모의 혼합·트리거 계약 보존, 실전송 미연결" .-> XI
```

| 파일 | 실제 책임 |
|---|---|
| `unified_app.py` | 기존 `app.App` subclass. UI 설정 snapshot, 명시적 시작·정지·전환 요청, 선택/활성 분리, 640×400에도 고정된 transport. Tk 스레드가 DSP·장치 전송을 실행하지 않는다. |
| `unified_session.py` | 조정 worker 하나가 backend 생성·종료를 직렬화. 선택 상태와 실행 확인을 분리하고 세션 lease를 일방향 무효화한다. |
| `unified_backends.py` | 기존 DS5/XInput 엔진에 위임. DS5 RuntimeGuard를 XInput 시작 조건으로 사용하지 않는다. |
| `unified_bridge_backend.py` | worker가 Bridge 엔진 생성·입력 조회·준비·시작·step·정리·재시도를 소유한다. UI poll은 캐시만 읽는다. 입력 부재에도 step을 수행하며 timeout/정리 실패 owner를 유지한다. 기본 factory는 `bridge_live_device.create_live_engine`이다. |
| `bridge_live_device.py` / `bridge_control.py` | 같은 ContainerId의 실제 Bridge interface와 입력/출력 선택을 확인한다. read-only observer와 renderer의 정리 부채를 함께 유지한다. 전체 중립 readback·firmware flush를 제공하지 않는다. |
| `bridge_audio_transport.py` / `bridge_live_output.py` | 기존 Studio 방식의 PyAudio WASAPI 전송, 명시적 endpoint/형식 대응과 token/만료/취소/host 정리. 모의 계약은 별도 `bridge_output.py`에 보존한다. |
| `unified_routes.py` | 세 출력의 표시 문구와 Studio 장치 기능 접근 구분. 전환·장치 정책은 조정자와 backend에 남긴다. firmware/host mode 또는 DSP 모드를 출력 선택과 동일시하지 않는다. |
| `unified_desktop.py` | Tk가 소유한 DS5 작업의 정리 상태만 보고한다. 시작/전환 정책은 조정자에 남긴다. 기존 Xbox 오류는 새 출력 전에 확인한다. |
| `unified_settings.py` | 출력별 설정 파일·legacy XInput 가져오기·검증. 기존 XInput 위젯/프로필 import helper를 재사용한다. |
| `audio.py` 변경 | 기존 legacy의 예외를 삼키는 close 경로에서도 stream/PortAudio owner를 보존한다. 종료 성공 뒤에만 해제하며 새 출력 전 재시도한다. 장치 open 경계의 취소 확인을 보완했다. |
| `xinput_engine.py` 변경 | 기존 자체 취소와 통합 lease의 외부 취소를 함께 확인한다. 초기화와 arm 중 전체 정지를 잃지 않는다. |
| `runtime_guard.py` 입력 보호 | 명시적 입력의 초기 endpoint/형식 snapshot을 확인한다. 입력과 Studio 출력의 endpoint가 같으면 이름 변경 여부와 관계없이 차단한다. 기존 AUTO 최초 탐색 의미는 유지한다. |
| `input_resampler.py` | 세 경로의 입력 선형 보간 위상·경계 샘플을 세션별로 유지한다.48k bytes identity, 재시작 reset, 이전 샘플의 원QPC 만료를 보존한다. |
| 기존 GUI hook | `task_exclusion`, `xbox_ui`, `remap_ui`, `connection_recovery`에서 다른 출력/전환 중 DS 장치 작업 진입을 막는다. `remap_audio_pause`는 내부 오디오 일시정지와 전체 정지를 구별한다. 단독 DS5 앱에는 기존 동작이 유지된다. |

캡처 스레드를 하나로 추출하지 않았다. 기존 `ChannelMixer`, `Processor`, `suppress_stereo_pcm`을 재사용한다. 세 경로의 입력 resampler만 `input_resampler.StreamingStereoResampler`로 연결해 비48k 입력의 분수 위상과 경계 샘플을 보존한다. vendor 원문은 보존하고48k 입력은 byte identity다. 캡처480프레임과 PC 내부240프레임 처리 규칙은 유지하되 비48k의 출력 블록 길이는 누적 비율에 맞게 달라진다. Studio 분석·Gate·파형 수식은 바꾸지 않았다. DS5 경로에는 PC의 StudioRuntime을 넣지 않았다. Studio의 설정 강도 곡선, carrier 이후 tanh/Mix 제한, XInput 모터 변환은 계속 별개다.

## 선행 기능의 실제 상태

기존 오디오 단독 `XInputEngine`/`RumbleOutput`은 실행·만료 watchdog·실패 정리가 구현된 운영 경로다. `HapticSession`의 소스/세션/연결 세대, 게임 상태 유지와 오디오 만료 분리, 모의 혼합·트리거 정리 계약, `AudioHapticsAdapter`와 `CaptureHapticsEngine`의 합성 PCM 연결도 구현되어 있다. 이 코드는 복제하거나 이전 구조로 되돌리지 않았다.

그러나 실제 게임 요청 획득/API/PID 귀속, 물리 장치 대응, Flydigi 트리거 전송·해제, 실장치 capability, Space Station 인계는 구현되지 않았다. 오프라인 step 기반 엔진에는 실제 스케줄러/watchdog 결합도 없다. 따라서 이번 통합은 검증된 기존 오디오 운영 엔진을 감싸며, 미완료 backend를 모의 sink로 대체해 활성 기능처럼 표시하지 않는다. 게임 입력·트리거는 GUI에 **미구현/모의 계약**으로 명시한다. 이후 실제 입력을 붙일 때 새 세션의 소스 핸들을 다시 획득해야 하며 이전 세션 요청의 시각·세대를 새 입력으로 바꾸면 안 된다.

기존 DS5의 Studio 전용 Xbox/ViGEm 경로는 계속 사용할 수 있다. 이는 XInputLight의 게임 입력 구현이 아니다. 새 드라이버·후킹·가상 장치나 DualSense 에뮬레이션을 통합의 필수 조건으로 추가하지 않았다. Space Station 종료·모드 변경·제어권 탈취는 하지 않는다.

## 전환과 오류 정책

1. 출력 선택은 다음 요청의 대상만 바꾸며 현재 활성 출력을 바꾸지 않는다.
2. 시작/전환을 수락하면 이전 lease와 예약 재개를 무효화한다. DS5 보조 작업을 취소하고 필요하면 기존 Xbox 입력/피드백도 종료한다.
3. 조정 worker가 기존 backend의 요청 수용을 중단하고 close/join한다. DS5 stream·PortAudio·프로세스 캡처·guard, XInput 몸체 0·출력 thread·캡처 정리를 각 엔진 계약대로 확인한다.
4. Tk 보조 소유자의 정리 barrier도 충족되어야 새 backend를 만든다. 실패 시 대상을 자동 시작하거나 다른 출력으로 fallback하지 않는다.
5. 새 엔진의 실제 준비 상태를 확인한 후에만 `active`를 표시한다. DS5는 입출력 open과 실행 phase, XInput은 실제 output 객체의 armed 상태를 확인한다.

`starting`/`stopping` 중 시작·전환은 거절하며 큐에 보관하지 않는다. 선택 UI도 이 동안 잠근다. **전체 정지/Esc가 우선**하며 pending 전환을 제거한다. 늦게 온 barrier 완료만으로 새 시작을 만들 수 없다. 이미 진행 중인 장치 호출은 해당 owner의 close/join으로 회수하고, 그 종료가 확인되기 전 다른 엔진을 시작하지 않는다. OS/드라이버가 영구 정체된 상황에서 강제 종료 성공을 주장하지 않는다.

| 상황 | 결과 |
|---|---|
| 앱 시작·설정 복원·선택 변경 | 출력 없음 또는 기존 활성 경로 유지. 자동 시작 없음. |
| 이전 정리 실패 | `cleanup_failed`, owner 유지, 새 시작 차단. 정리 재시도로 다시 확인. |
| 엔진 내부 정리 실패 직후 wrapper close | 실패를 먼저 조정자에 보고하며 자동 재시도로 숨기지 않음. 명시적 전체 정지로 재시도. |
| 명시적 시작/전환 중 저장 실패 | 원본 오류 표시, 이전 출력 정리, 새 출력 시작 차단. 일반 저장은 활성 snapshot을 유지. |
| 새로운 초기화 실패 | 활성 출력 없음, 오류 표시, 부분 생성 자원 정리. 자동 fallback 없음. |
| 확인된 XInput endpoint 부재 | 재시작 없이 종료. 전달할 수 없었던 0을 성공으로 기록하지 않음. |
| 일반 XInput 전송/0 실패 | 마지막 실제 값·오류와 정리 owner 보존. 부재로 추측하지 않음. |
| DS5 Xbox rumble 해제 미확인 | 전환 차단. 추측한 전송을 추가하지 않고 기존 복구 경로로 확인해야 함. |
| 내부 DS5 리맵 일시정지 | 오디오 조정자만 정지, Xbox binding 유지. 전체 정지/선택 변경은 늦은 재개를 취소. |
| 연결 복구 성공 직후 UI 재조회 | 통합 정리 확인 뒤 원래 장치만 조회. gate를 우회하지 않음. |

명시적 DS5 연결 복구의 진입 조건은 일반 장치 설정과 구분한다. 잔류 Xbox 정리 오류 자체가 그 오류를 복구할 버튼을 막지 않는다. XInput 소유자·오디오 정리 실패·전환 중에는 복구 쓰기를 허용하지 않는다. 복구는 오디오 owner가 해제된 뒤 기존 reset 절차를 실행한다. 닫기 요청은 복구 cancel을 즉시 latch하고 기존 worker 반환을 기다린다. **종료 취소**는 창을 유지할 뿐, 이전 복구나 출력을 재개하지 않는다.

보조 정리 요청은 각 소유자에게 독립적으로 전달한다. 한 정리 함수의 예외가 나머지 소유자의 정지 요청을 생략하지 않으며, 예외는 새 시작을 차단하는 오류로 보존한다. DS5 준비 확인은 현재 열려 있는 입출력 stream 쌍을 사용한다. 과거 open 횟수나 닫힌 process stream을 현재 준비 완료로 간주하지 않는다. XInput 첫 전송부터 0 전달이 미확인된 경우도 별도 `zero_pending`으로 보존한다.

실제 trigger transport가 없어 통합 XInput 종료에 가상의 “트리거 해제 성공”을 기록하지 않는다. 선행 모의 계약의 몸체 0과 트리거 해제는 독립 상태로 그대로 유지된다.

## 설정과 UI 보존

통합 GUI03 영역의 Gain/Intensity만 실시간 갱신할 수 있다. UnifiedSession이 활성
방식·선택·세대·lease를 확인한 뒤 backend별 GainMailbox에 최신 값 하나를 보관한다.
XInput/Bridge의 실제 pipeline wrapper가 다음 process 진입에서 두 필드만 교체한다.
UI는 DSP 락을 잡거나 device I/O를 수행하지 않는다. 분석·Gate·파형·모터 상태를
재생성하지 않고 원QPC를 유지한다. 정지/전환 뒤 이전 mailbox는 취소된 lease로
갱신을 버리며 출력 종료 안전성은 기존 worker의 전송 전 취소 검사로 유지한다.

Bridge는 lease에 메모리 전용 취소 hook을 등록한다. lease 무효화가 캡처 read/DSP 도중 일어나도 조정자의 다음 poll을 기다리지 않고 엔진과 어댑터의 취소 상태에 전달한다. 취소 hook은 I/O나 join을 실행하지 않으며, 실제 buffer 정리·restore·capture close는 worker가 확인한다. 늦게 등록된 hook도 이미 취소된 lease를 다시 활성화하지 않는다.

기존 DS5 `last_settings.json` version 1/2, 프리셋, 기능/장치 파일은 그대로 사용한다. 공통 의미의 캡처·채널·PC 억제는 DS5 GUI를 기준으로 공유한다. DS 출력 destination과 Studio 설정은 XInput 슬롯/Studio 유래 설정/모터 정책으로 변환하지 않는다.

별도 `unified_settings.json` version 2는 `selected_output`, `xinput {studio,motors,slot}`, 독립 `bridge {studio,input_timeout_ms,max_packet_frames,step_interval_ms}`, 보존용 `legacy_xinput`/`legacy_unified`를 가진다. 기존 version 1은 읽기만으로 v2 메모리 snapshot에 복원하며 첫 저장 전에 `unified_settings.v1.backup.json`에 원래 bytes를 보존한다. 백업 충돌·백업 실패·원본 변경은 덮어쓰기를 막는다. 기존 XInput version 1에서 출력별 값만 가져온다. 이전 공통 설정·입력 선택·알 수 없는 필드는 원본 파일과 metadata에 보존하고 DS5 공통 값을 덮어쓰지 않는다. NaN/무한대/잘못된 모드·타입·범위는 거부한다. 잘못된 현재 파일은 덮어쓰지 않고, 유효 snapshot만 atomic write한다. 실제 자동 검사는 임시 경로를 쓴다.

사용자용 한 창은 기존 오디오햅틱·Studio·리맵을 유지하고 XInput 및 Bridge 설정 탭을 추가했다. 고정 상단은 선택과 실제 활성·오류를 구분한다. 긴 오류는 요약을 고정 영역에, 전체 문구를 기존 스크롤 영역에 표시한다. Studio 기능은 Bridge/XInput 선택·소유 상태에서 이유를 보여 주고 비활성화하며 callback 진입도 차단한다. 기존 DS5 보조 기능은 원래 출력으로 돌아가면 다시 접근할 수 있다.

실행 중 캡처 설정 잠금은 연결 popup에도 적용한다. 게임 목록 조회 중에는 시작 snapshot을 만들지 않으며, 상태 poll은 변하지 않은 채널 값을 다시 쓰지 않아 설정 지연 저장을 방해하지 않는다. 실행 중 DS5 설정 읽기는 전체 정리 후 한 번 수행하고, 후속 정지·선택 변경·새 시작·닫기는 이전 예약을 무효화한다. 배터리 조회는 선택된 Studio 경로를 유지하며 관리 작업 중 배터리/guard 조회를 보류한다.

## 검증 범위

- `test_unified*`: 가짜 엔진/소유자/시계와 임시 설정으로 양방향 전환, 정지 우선, 초기화 취소, 늦은 callback, 중복 요청, 정리 실패·재시도, 연결 해제 구별, 설정 복원·오류, 경로 분리.
- `unified_app.py --self-test ... --gui-smoke`: 합성 PCM + 실제 Tk UI + 가짜 세 backend와 명시적으로 주입한 Bridge 모의 I/O. 무출력 시작, 선택/활성 구별, 여섯 방향 전환, 전체 정지, 설정 보존, 640×400 transport 접근. 실제 하드웨어 경로 시작은 아님.
- 기존 DS5 GUI/설정/리맵/엔진 회귀 및 PC baseline, 독립 Python/원문 호스트 기준의 `verify_xinput_chain.py`. 독립 DSP 기준을 통합 구현으로 치환하지 않음.
- 동결 EXE도 같은 synthetic/Tk 검사를 수행하고 provenance가 source/DLL/helper/vendor/assets/frozen 파일을 대조한다. 라이선스·출처·대응 소스를 함께 포장한다.

실제 Studio 동글·DualSense와 Flydigi 간 전환, 종료·재연결·모드 변경, Space Station 공존/인계, 실제 게임 진동·트리거 동시 동작, 물리 지연·체감·장시간 안정성은 실기기가 없어 미검증이다. 최신 캡처 정책은 빌드 번호 사전 차단 대신 공통 helper 초기화 결과로 판단한다.19045.6466에서 자체 프로세스 대상 초기화/정리를 확인했으며 실제 게임 음원 분리는 미검증이다. 알려진 raw host 계수 차이는 통합으로 해결되었다고 주장하지 않는다.
