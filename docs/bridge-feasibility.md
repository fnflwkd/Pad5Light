# DS5BridgeLight 구현 가능성과 호환성 전략

조사일: **2026-12-01 (Asia/Seoul)**. 범위는 SundayMoments/DS5_Bridge의 소스·공개 릴리스와 현재 QA 통합본 비교다. 제품 backend/GUI, 장치 열거·출력, companion 실행, 펌웨어 빌드·플래시를 수행하지 않았다. 아래에서 **확인**은 고정 소스 또는 명시한 오프라인 검사 결과, **제안**은 아직 구현하지 않은 지원 계약을 뜻한다.

## 1. 결정

**소스·오프라인 조사를 마쳤으며, 공통 Studio 파형 처리부와 Bridge용 PCM 파이프라인의 첫 제품 구현을 시작할 근거를 확보했다. 새 세션의 정확한 범위와 완료 기준은 §13이다. 실제 장치에 연결하는 backend는 중립 상태 인계·소유권·정지 계약을 해결하기 전까지 보류한다.**

이유는 다음과 같다.

- PC에는 이미 `StudioRuntime`과 `StudioWaveform`이 있다. 재사용할 것은 signed stereo 파형이며 XInput의 두 모터 강도가 아니다.
- Bridge에는 4채널/48kHz/PCM16 USB render 경로가 있고, 앞 두 채널은 speaker, 뒤 두 채널은 haptics다. 뒤 채널의 reactive DSP 우회도 있다.
- 우회해도 48k→3k 리샘플링, haptic gain, signed int8 양자화, packet queue·Bluetooth 전송, 컨트롤러 actuator 모드가 남는다. Studio의 float 합성 뒤에 없던 PC→USB PCM16 양자화도 추가된다.
- `reactive OFF + gain 100%`만으로는 충분하지 않다. session/suppress 상태, classic rumble ownership, 게임의 haptic low-pass 설정, companion의 재적용과 다른 audio writer를 포함해야 한다.
- 최신 공개 protocol에는 **전체 중립 상태 readback, raw waveform 전용 capability, 클라이언트별 소유권 lease, 내가 쓴 햅틱만 정지했다는 확인**이 없다. 장치 이름이나 firmware semver가 이를 대신하지 못한다.
- 추가 오프라인 체인에서는 기존 PC 처리와 같은 PCM16을 받은 downstream이 exact였다. 원래 Studio float 경로와는 추가 양자화 때문에 최종 int8 차이가 관측됐다. 원문 수명주기 fixture에서는 USB close 뒤에도 partial haptic batch가 남았다. 이 둘을 각각 수치 계약과 실제 출력 전제조건으로 분리한다.

따라서 가설 중 **Studio 전용 설정 프로토콜 의존 감소**는 타당한 설계 방향이다. **설정 프로토콜 의존 완전 제거, 모든 Bridge 버전 호환, native rumble·speaker와의 무조건 공존, Studio와 동일 체감**은 현재 근거로 승인할 수 없다. 후보 이름 `DS5BridgeLight`는 새 출력 방식의 작업명이며 현재 앱에 존재하지 않는다.

## 2. 실제 통합 기준 고정

Git HEAD만 사용하지 않았다. 조사 시작 시 `status.md`, `reports/ds5-qa-integration/delivery.json`, 실제 배포물, 대응 source ZIP 전체를 대조했다. 새 증거는 [baseline.json](../reports/bridge-feasibility/baseline.json), 호출 경로의 상세 근거는 [baseline-studio-notes.md](../reports/bridge-feasibility/baseline-studio-notes.md)다.

| 기준 | 고정 값 / 실제 결과 |
|---|---|
| 통합 Git | `work/pc-baseline`, HEAD `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd` **+ 기존 미커밋 QA 통합 트리** |
| 반영 QA | 전체 commit `64b77a57030bb89b42beb09fd3260bfd6acd7a8b`, 제품 commit `b3ca21d92df22f3c27a28eec8c4be84f444d7a88` |
| EXE SHA256 | `9b313fe8fb73e8db2cd9206c14b575c49044322c1c2ac5efde224591b5c12f93` — delivery와 실제 일치 |
| portable ZIP SHA256 | `23697dc63d43b15d48dbb1fedb7f82abea44700d3ca8126256d4dac76ed967ce` — 일치 |
| source ZIP SHA256 | `3a1afbbf4aed1f22f4df0ed8e66732493e5f30515af13fbccded07ec5ac67286` — 일치 |
| 전체 source 비교 | ZIP 464 entries = manifest + 463파일. manifest·archive·현재 파일 모두 일치, 누락/차이 0 |
| source inventory SHA256 | `01d54af476363f885de277d07e2658dfe1aff9c1901f04dc05f9749ff620c7e9` — delivery 일치 |
| Studio 원문 | `artzox/DS5Dongle-Studio` commit `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`; 현재 포함된 reference와 고지를 기준으로 사용 |

기존 QA의 1,649개 회귀, 합성 PCM/Tk/동결 검증은 이전 실행 결과다. 이번에는 지문을 새로 확인했으며 전체 QA를 다시 돌렸다고 기록하지 않는다. 문서·조사 harness 추가는 EXE 재빌드/재포장이 아니다. 기존 배포 ZIP은 이 조사 전 기준 그대로 보존한다. 조사 완료 시 재대조는 [implementation-readiness.json](../reports/bridge-feasibility/implementation-readiness.json)을 따른다. `final-check.json`은 첫 조사 결과를 보존한 과거 지문이다.

현재 `unified_session.py:55`의 출력은 DS5Light/XInputLight 둘이다. `audio.py:80`의 **`bridge_conflict()`는 다른 Python 프로세스의 `ds5audio.py` 실행을 검사**한다. SundayMoments Bridge firmware나 companion을 탐지·협상하는 코드가 아니다. 이 검사를 새 Bridge 지원으로 설명하거나 제거할 근거는 없다.

## 3. 조사 대상과 입출력

정확한 대상은 [SundayMoments/DS5_Bridge][repo]다. 최신 공개 안정 release는 [v2.0.1][release201], 태그와 조사 당시 main은 `ba839b5104ffb775a4f20a3f5426be98b387c1a8`다. 공개 firmware/companion 소스를 조사용 `work/bridge-research/DS5_Bridge`에 복제했다. 원격 실행물은 실행하지 않았다.

Bridge는 **Windows USB ↔ Pico 2 W 또는 Waveshare RP2350B-Plus-W ↔ Bluetooth 실제 DualSense/Edge**를 잇는다. 물리 패드 종류와 Windows에 보이는 host persona(DS/Edge/DS4/Xbox)는 별개다. 이 저장소의 새 Bridge 경로는 Flydigi APEX 5/VADER 5 Pro용이 아니다. Pico W 일반형·다른 RP2040 보드를 지원한다고 확장하지 않는다. 보드별 UF2도 교환 가능한 것으로 취급하지 않는다.

```mermaid
flowchart LR
  G[게임 / Windows 원본 오디오] --> C[기존 캡처·채널 처리·PC 억제]
  C --> S[PC Studio 분석·Gate·파형·AA]
  S --> P[4ch PCM16: 0,0,hL,hR]
  P --> U[Windows render / Bridge USB Audio]
  U --> B[Bridge: rear 처리·3k 변환·int8·queue]
  B --> T[Bluetooth 0x39 / 제어 상태]
  T --> D[실제 DualSense / Edge]
  N[게임 native haptic / speaker] --> U
  H[게임 HID rumble / trigger] --> T
  M[Bridge companion: mirror / 설정] --> U
  M --> B
```

그림의 PC Studio→Bridge 연결은 **제안**이다. 게임 HID가 T로 직통한다는 뜻은 아니며 실제로 Bridge의 persona 변환·output state/scheduler를 거친다. native haptic은 같은 USB 뒤 채널에 들어오는 파형, classic rumble은 별도 HID 상태다. 두 개념을 합치지 않는다.

## 4. 현재 DS5/Studio와 PC 재사용 경계

실제 DS5 운영 경로는 `DS5Backend → audio.Engine → vendor/ds5audio_original.run()`의 runtime wrapper다. 기존 캡처/채널 처리/리샘플링 뒤 PC 억제와 PCM16 경계를 거쳐 `[L,R,L,R]` 4채널/48kHz를 쓴다. 동글 Studio가 분석·파형·AA·3k 변환/BT를 수행한다. PC 필터만으로 전체 Studio 경로가 끝나는 구조가 아니다.

| 부분 | 재사용 판단 | 반드시 남길 경계 |
|---|---|---|
| 기존 캡처·ChannelMixer·PC 억제 | 우선 재사용 | 형식/채널배치/PID 보호, 캡처 패킷·240프레임 통계, 기존 PCM16 반올림/클램프 |
| `StudioRuntime` | 재사용 가능 | 48kHz float32 stereo LPF/split/Envelope/Gate; 기존 고정밀 계수와 연산 순서 |
| `StudioWaveform` | 이미 구현됨 | 90Hz carrier→설정 gain→tanh→Mix/Replace→AA→clamp. 현재 운영 목적은 XInput 에너지 분석 |
| `HapticsPipeline` | 처리 순서를 근거로 사용 | 현재 반환은 모터 요청이다. 차기 변경은 `MotorAdapter` **앞** 파형 경계 분리가 필요 |
| XInput `MotorAdapter` | Bridge에 사용 불가 | 에너지로 축약된 두 WORD 값을 signed 햅틱 파형으로 복원할 수 없음 |
| `UnifiedSession` | 수명주기 원칙 재사용 | 기존 owner/barrier 정리 뒤 전환, 전체 정지 우선, 늦은 세션 무효화, 실패 owner 보존 |
| `RuntimeGuard` | 출력별 확인 분리 필요 | Studio HID/RAM 확인을 Bridge에 요구하지 않되 캡처 형식/PID 보호까지 없애지 않음 |

PC StudioRuntime에는 Studio의 48k→3k/int8/BT, 실제 게임 요청 취득, Studio converted rumble의 60/160Hz 생성 경로가 없다. `native_pcm`은 명시적으로 전달한 haptic PCM이며 게임 rumble 입력 API가 아니다. 이번에는 기존 제품 API를 바꾸지 않았다. 상세한 기존 수치 기준은 [studio-runtime.md](studio-runtime.md)와 [studio-gain-boundary.md](studio-gain-boundary.md)를 따른다.

PC 필터 OFF와 오디오햅틱 전체 OFF는 다르다. Studio Intensity의 1.5승은 설정값 곡선이며 envelope에 임의로 적용하지 않는다. native=0인 Studio Mix도 Replace와 다르다. Bridge의 Audio Haptics Mix/Replace를 Studio의 같은 이름 모드로 대체하지 않는다.

## 5. 최신 Bridge 실제 오디오 경로

이 절은 `ba839b5…` 고정 소스의 경로다. 파일별 위치·추가 경계는 [audio-path-notes.md](../reports/bridge-feasibility/audio-path-notes.md)에 정리한다.

### USB와 Windows 경계

- USB Audio Class 1 Type I PCM, **4ch, signed 16-bit little-endian, 48,000Hz**, interface1 alt1의 adaptive isochronous OUT endpoint `0x01`은 interval1ms, descriptor 최대**392bytes**다. 정상48프레임은384bytes(48×4×2)다. alt0에는 render endpoint가 없다. 채널 mask `0x0033`은 FL/FR/BL/BR이며 index0/1은 speaker, index2/3은 haptic이다. microphone IN은 별개다. [descriptor][descriptor], [config][tusb]
- Windows 클라이언트가 보는 shared mix format과 USB wire format을 구별한다. companion도 endpoint `MixFormat`으로 shared `WasapiOut`을 열고 Windows 변환에 맡기는 부분이 있다. descriptor가 PCM16이라는 사실만으로 앱 float buffer가 USB까지 그대로 간다는 보장은 없다. PCM packing, engine mix/session volume/APO/format negotiation은 차기 검증 항목이다. [helper][helper]
- 제안하는 audio-only 출력은 `[0,0,hL,hR]`다. 기존 DS5의 `[L,R,L,R]` 복제를 그대로 사용하면 앞 채널로 가청 speaker가 출력되고 Bridge의 reactive DSP 입력까지 생길 수 있다.
- 최신 firmware의 UAC speaker volume/mute는 `apply_host_speaker_gain()`으로 **앞 두 채널만** 스케일한다. 뒤 채널에는 별도 `volume[1]` haptic gain(최대5배)이 있다. Windows speaker mute를 전체 햅틱 정지 수단으로 사용하면 안 된다. 이 firmware 내부 분리가 Windows의 다른 volume 단계까지 무효화한다는 뜻도 아니다. [render gain][rendergain]

### Bridge 내부와 Bluetooth

TinyUSB OUT FIFO → `audio_loop()`의 최대4회 polling → `process_usb_audio_packet()`/`tud_audio_read()` 최대384byte read → 고정 4ch PCM 해석 → host speaker gain → `process_audio_reactive_haptic_frame()` → haptic 정규화 → WDL resampler → gain/양자화 → frame queue → controller output compositor/scheduler → Bluetooth 전송 순이다. USB callback에서 바로 DSP하는 구조가 아니다. FIFO는 endpoint 최대 크기의3배이며 descriptor392/read384 차이와8byte frame 경계의 host fixture 결과는 §14를 따른다. [audio.cpp][audio], [bt.cpp][bt]

| 단계 | 실제 처리 / 의미 |
|---|---|
| reactive OFF | 뒤 채널을 reactive 변환 없이 통과시킬 수 있음. session/suppress/rumble 상태는 별도 |
| reactive ON | 앞 speaker 오디오에 자체 low-pass·envelope/gate/punch 처리를 적용하고 rear와 Mix/Replace. Studio의90Hz carrier 합성과 다름. Mix는 derived gain0에서도 native softclip가 가능하므로 중립 아님 |
| haptic 리샘플 | WDL `SetMode(true,0,false)`, `SetRates(48000,3000)`, feed mode, float 빌드. sinc/IIR AA 없는 선형 보간 설정. PC Studio AA를 이 단계가 대신하지 않음 |
| haptic 양자화 | 정규화 PCM ×127×haptic gain → int로 0방향 절삭 → [-128,127] clamp. signed int8 stereo |
| frame / batch | 64 haptic bytes = 32 stereo samples = 약10.667ms. 최신은2 frames를 0x39/547byte report로 배치; haptic128bytes offset12..139. buffer length 기본64, 허용16..128은 총 지연 보장값이 아님 |
| speaker | 별도512 stereo-frame raw queue(깊이2)→core1 WDL51200→48000→480frames→Opus restricted CELT/48k stereo/10ms/160kbps CBR/complexity0/200bytes. headset route tag0x16, speaker0x13. haptic bytes는 Opus 인코딩하지 않음 |
| Bluetooth | speaker 활성 시 두 Opus frame을 기다리며 pending haptic이 차면 oldest drop, route 변경 시 pending 폐기. `bt_write_audio_stream`→0xA2 prefix/CRC→깊이4 queue(overflow oldest drop)→CAN_SEND_NOW→arrival-order state/audio scheduling→sequence/CRC 갱신→`l2cap_send`. enqueue 성공은 패드 소비 ACK가 아님 |

버퍼 길이 설정, USB/BT backlog, audio/state interleave, silence/preroll/tail, 연결 generation은 단순 DSP 함수 밖의 동작이다. `SET_INTERFACE alt0`의 stream close는 partial batch/resampler를 비우지 않는다. 원문 host fixture에서 close/reopen 후 이전64byte haptic 절반과 새0 절반이 같은0x39 report에 들어가는 것을 재현했다. 물리 패드 재생 결과를 검사한 것은 아니다. native game HID는 haptic low-pass 값도 output state에 남길 수 있다. [controller output state][outstate], [수명주기 검사](../reports/bridge-feasibility/lifecycle-notes.md)

**앞 채널0은 speaker 전송 OFF와도 다르다.** 연결/준비 완료·`volume[0]>0`이면 `should_keep_speaker_route_open()`이 true여서 silent Opus 경로가 계속 동작할 수 있다. 따라서 `[0,0,hL,hR]`에서도 Opus 공급 대기·queue 정책은 남는다. 이를 없애려고 companion의 speaker gain을 자동 변경하지 않는다.

Studio 기준은 0x36/398byte frame에 한 haptic block을 넣는다. Bridge 최신의 0x39 batched 전송과 전체 packet bytes를 같게 만드는 목표는 부적절하다. unpack한 haptic sample sequence와 presentation timing을 따로 비교한다.

## 6. PC로 옮길 것과 중립 계약

| 처리 | PC 이동/유지 판단 |
|---|---|
| 캡처·공통 전처리·PC 억제 | 기존 PC에 유지 |
| Studio LPF/split/Envelope/Gate/Intensity/90Hz 파형/native Mix/AA | 기존 PC 구현을 재사용 가능. 원래 Studio 설정 의미와 수치 기준 유지 |
| USB 4ch packing/PCM16 양자화 | 새 PC 전송 경계 필요. 현재 제품에는 구현하지 않음 |
| Bridge USB 수신·3k 변환·int8·BT packet/scheduler/연결 관리 | 기존 UAC 경로를 쓸 때 Bridge에 남음 |
| Bridge reactive DSP·haptic gain·classic rumble arbitration | 제거됐다고 가정할 수 없음. 중복 효과를 막는 상태 계약 필요 |
| 물리 컨트롤러 DSP/actuator/게임 HID 상태 | PC에서 소스 조사만으로 제거하거나 역보정할 수 없음 |

**중립의 제한된 뜻**은 입력 rear PCM에 추가 reactive 합성을 하지 않고, 명시한 gain·resampler·quantizer만 적용하는 것이다. float identity transport나 물리 무가공 출력을 뜻하지 않는다.

중립 후보의 필요조건은 다음과 같다. 모두 충족해도 실기 안정성은 별도다.

1. 검증된 protocol/descriptor 조합, 정확한 bridge·controller·render endpoint 대응, 고정 연결 generation.
2. reactive DSP OFF, haptic gain=1, 숨은 session/suppress 상태와 test/quiet 상태의 의미 확정. native=0 Mix를 OFF의 대용으로 사용하지 않음.
3. companion mirror/test와 다른 rear writer 없음. companion은 실행 중일 수 있지만 관련 설정의 재적용·power-saving 변경을 감지/협의할 수 있어야 함.
4. classic rumble의 활성/명시적0/종료 후 audio ownership 반환이 검증되고, 게임의 haptic LPF 등 잔존 상태를 명시적으로 처리.
5. PC stop·입력 중단·endpoint close·BT 끊김의 drain/tail/queue 정책과 소유권 반환을 검증.

**현재 공개 인터페이스만으로 이 조건을 계속 읽어 확인하고 원자적으로 보장할 수는 없다.** 최신 STATUS는 haptic gain/settings revision/일부 상태를 반환하지만 reactive enabled/session/suppress·전체 buffer/filter 상태·타 앱 audio writer와 lease를 모두 반환하지 않는다. 알려진 코드의 reset default를 현재 장치 설정으로 대체하지 않는다. 따라서 무설정 UAC만의 안정적인 제품 중립 계약은 **미성립**이다. 이번 오프라인 모델은 중립 조건을 fixture의 명시 입력으로 설정했으며 장치에서 그 상태를 확인한 증거가 아니다.

특히 command0x22의 `session_active`는 protocol minor≥23, suppress-classic flag는 minor≥9에서 DSP enabled와 분리된다. 최신 raw UAC 수신은 reactive enabled일 때만 producer heartbeat를 갱신한다. **DSP OFF/session ON/suppress OFF** 조합의 수용, game rumble0 후 session active일 때만 audio ownership 복귀,250ms lease와 clock wrap을 원문 host fixture에서 확인했다. DSP OFF의 raw UAC는 suppress lease를 갱신하지 않는다. lease 만료는 session flag를 끄지 않으며 늦은 명시적 game0이 owner를 다시 바꿀 수 있다. bare UAC만으로는 session을 설정할 수 없고, session OFF 명령만으로 enabled UAC producer까지 정지하는 것도 아니다. 이 제한은 PCM bypass 함수 통과와 별개다.

## 7. capability 우선 호환성 제안

최신 control 경로는 vendor WinUSB interface이며 GET_REPORT request `0x31`, SET_REPORT `0x32`, 64byte reports와 `DS5B` magic을 사용한다. 공개 사용 인터페이스이지만 표준 UAC 자체와는 별개인 Bridge 전용 계약이다. companion의 과거 HID usage page `0xff5d`나 공유 VID/PID만으로 확정하지 않는다. [transport][transport], [host bridge][hostbridge], [protocol][protocol]

최신 firmware protocol은 **1.24**이며 command validator는 minor7..24를 받는다. 반면 최신 companion의 일반 STATUS parser는 정확한 1.24를 요구한다. 일부 다른 report만 과거 minor를 허용한다. 이 숫자를 범용 하위/상위 호환 보장으로 읽지 않는다. `audioReactiveHapticsControl`조차 별도 neutral capability bit가 아니라 minor>=7에서 유추된다.

`hapticsReady`는 `audio_initialized`를 읽는 값이다. 중립 설정이나 물리 actuator owner가 확보됐다는 확인으로 사용하지 않는다. STATUS 조회는 출력 설정을 쓰지 않지만 cooldown 만료 bookkeeping은 갱신할 수 있으므로 모든 GET을 완전 무부작용이라고 부르지 않는다. `bridge-service` 전체를 탐지 코드로 가져오면 연결 후 설정 재적용까지 실행되므로 읽기 전용 observer의 재사용 경계가 아니다.

제안하는 판정 순서는 다음과 같다.

1. vendor interface는 **후보 탐색**으로만 사용. 길이/report ID/magic/알려진 schema와 실제 응답을 확인한다.
2. STATUS + DEVICE_IDENTITY(schema2의 board unique ID, 연결된 physical controller 정보) + Windows ContainerId/USB topology로 render endpoint를 결합한다. board ID는 보드 모델 인증이나 암호학적 firmware 신원 증명이 아니다. ContainerId/경로 역시 재열거 때 바뀔 수 있다. [identity][identity]
3. actual host persona와 지원 mask, render descriptor/format/채널 의미, BT controller 연결/준비를 확인한다. physical DualSense와 Edge persona를 동일시하지 않는다. fallback name-match·첫 번째 장치 선택 금지.
4. source/fixture로 검증한 **인터페이스 프로필**에 적합한지 확인한다. firmware version string은 provenance/진단에 사용하고, raw-neutral/ownership 정보가 없는 기능은 `unknown`으로 둔다.
5. 연결·persona·endpoint·settings revision 변화 또는 uptime 감소/초기화 등 재부팅 징후가 있으면 기존 승인을 무효화하고 다시 확인한다. 정상적인 uptime 증가는 여기에 포함하지 않는다. 재확인 중에는 전송을 허용하지 않는다.

| 상황 | 제안 동작 |
|---|---|
| 알려진 schema + 필요한 계약 확인 | 이후 별도 승인된 구현/실기 검증 단계의 후보. 현재 제품 지원은 없음 |
| 새 firmware semver, 동일한 검증 인터페이스 | 자동 지원 선언 금지. descriptor/DSP/stop/ownership 변경 여부 재검증 후 프로필 확장 |
| 알 수 없는 major/minor/schema/필수 capability | 진단만 허용, output 비활성. 최신이라는 이유로 강제 parse 금지 |
| 짧은 응답/읽기 실패/0 ID/여러 endpoint 모호함 | 상태를 unknown으로 두고 시작 차단. 실행 중이면 자기 세션 정리, 정리 실패 owner 보존 |
| persona 전환/USB 재열거/controller 교체 | 기존 binding·대기 PCM·세션 무효화. 새 generation의 상태 확인 전 자동 재개 금지 |
| companion 설정 revision 변화 | 중립 재확인 전 중단. 설정을 반복 덮어쓰며 경쟁하지 않음 |
| protocol은 맞지만 full neutral 상태 읽기 불가 | 조건부 실험 후보로만 표시; 일반 자동 호환으로 승격하지 않음 |

향후 읽기 전용 probe도 report별 부작용을 확인한다. STATUS/DEVICE_IDENTITY가 우선 후보이며 debug/trace/input GET은 읽기 cursor·event 소비가 있을 수 있다. 이번에는 장치 probe를 실행하지 않았다.

기존 Windows 보조 코드는 이 strict binding 계약을 아직 만족하지 않는다. `windows_audio.py`의 format 정보는 channels/rate/mask까지만이며 subtype/valid bits/blockalign 검사가 필요하다. 현재 PortAudio row와 endpoint ID의 연결은 유일한 이름에 의존한다. 설치된 PyAudioWPatch0.2.12.8의 PE export도 `PyInit__portaudiowpatch` 하나라서 `PaWasapi_GetIMMDevice`를 직접 ctypes로 불러 해결할 수 없다. 제품 observer를 구현할 때 endpoint ID 직접 선택 또는 명시적으로 제한된 binding 정책을 별도 결정한다. [로컬 조사 근거](../reports/bridge-feasibility/windows-integration-notes.md)

Windows shared 모드의 `IsFormatSupported`에서 정확 지원 `S_OK`와 closest match `S_FALSE`를 구별하고, 알 수 없는 형식으로 조용히 전환하지 않는다. mix format 지원은 USB wire bytes 동일성의 증거가 아니다. `IAudioClient::Reset`도 stopped host stream의 pending data를 비우는 계약이며 Bridge firmware/BT queue의 flush ACK가 아니다. [Microsoft format 계약](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-isformatsupported), [Reset 계약](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-reset)

## 8. companion·게임과의 공존

companion `SystemAudioHapticsEngine`의 일반 실행은 helper에 `--haptics-only`를 전달한다. helper는 system render loopback 또는 process loopback을 읽어 자체 haptics DSP를 적용한 뒤 **shared WasapiOut의 뒤 두 채널**에 쓴다. 이 경로는 옛 Host Encoding과 다르다. 동일 endpoint에 DS5BridgeLight도 쓰면 Windows에서 합쳐져 중복 햅틱/클리핑이 생길 수 있다. [audio helper launcher][helperlauncher], [helper][helper]

companion은 연결·profile·설정·power-saving 변화 때 haptic gain, reactive/session/suppress, buffer/interleave, rumble/trigger, speaker, persona 등을 재적용한다. 창을 닫아 tray에 둔 상태도 무작동 상태로 간주할 수 없다. WinUSB handle의 read/write sharing은 앱 사이의 의미상 소유권 계약이 아니다. 한 firmware `last_ack`와 settings revision만으로 두 writer의 명령을 원자적으로 중재할 수 없다. [bridge service][service], [companion firmware][companion]

접근 가능성 자체도 별도 조건이다. Microsoft의 WinUSB 지원표는 여러 application의 동시 접근을 지원하지 않는다고 명시한다. 따라서 companion의 CreateFile sharing flags만 보고 독립 observer와의 상시 동시 접근을 보장하면 안 된다. `control-busy/unavailable`은 지원 판정 실패로 보존한다. 조사한 Electron IPC/helper stdin은 companion 내부 통신이며 외부 앱의 full-state snapshot/lease/handoff API가 아니다. companion 종료·driver 교체 대신 단일 control owner의 협력 broker 또는 명시적 인계가 후속 설계 후보다. [WinUSB 공식 지원 범위](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/winusb-considerations)

| 공존 대상 | 가능한 범위 / 충돌 / 권고 |
|---|---|
| companion 화면·진단 | 종료를 기본 요구하지 않음. 관련 Audio Haptics/test/profile 재적용과 출력 상태를 협의할 방법이 필요. 설정 변화 시 정지 후 재확인 |
| companion mirror | 같은 rear writer이므로 동시 활성 기본 불허. companion 전체 종료 대신 해당 기능의 명시적 비활성/협력 인계를 검토 |
| native game haptic PCM | shared audio의 rear 합산은 가능하지만 source별 경계가 사라짐. Studio `native_pcm`을 얻었다는 뜻이 아니며 Windows 합산은 Studio Mix 제한과 다름 |
| game exclusive render | endpoint 획득 실패를 정식 상태로 처리. exclusive 강탈/자동 shared 전환/다른 출력 fallback 금지 |
| classic game rumble | actuator 모드 및 audio ownership과 상호작용. 단순 PCM 더하기로 공존하지 않음. 시작·0·종료·stale 상태를 별도 검증 |
| game trigger | 오디오와 다른 output state로 전달되지만 companion 강도·고정 override·game timing과 충돌 가능. audio stop을 trigger reset으로 해석하지 않음 |
| speaker/headset/mic | 앞 채널0은 **자신의** speaker 출력0일 뿐 다른 게임의 speaker를 지우지 않음. active speaker/duplex는 packet 비용·스케줄과 상태를 바꿈. 첫 실험 지원 범위와 분리 |
| 캡처 피드백 | 선택 Bridge render endpoint를 system loopback source로 쓰지 않음. 다른 Bridge로 이어진 mirror 연쇄도 검사. 20348+ 게임별 캡처는 대상 PID identity와 자체 writer 제외를 확인 |

companion은 system source가 Bridge일 때 mirror를 bypass하고 firmware reactive 경로를 켜는 동작도 있다. 이것을 DS5BridgeLight의 자동 대안으로 복사하면 PC Studio DSP 계약이 바뀐다. 캡처 실패/소스 변경 시 전체 출력으로 조용히 전환하지 않는다.

새 세션의 전체 정지는 앱이 소유한 모든 출력을 우선 취소해야 한다. 타 게임/companion이 소유한 trigger·speaker까지 무차별 reset할 권한을 의미하지 않는다. 같은 rear 채널에 여러 writer가 있으면 자기 출력만0으로 쓸 수 있어도 전체 물리 무진동을 보장할 수 없으므로 **소유 범위를 먼저 제한**해야 한다. 정리 실패·미확인 전달을 성공으로 숨기지 않는다.

## 9. 버전별 계약·차이·검증 수준·지원 가능성

전체19 tags와9개 실제 변경 전후 Git object를 [version-contracts.json](../reports/bridge-feasibility/version-contracts.json)에 고정했다. 각 `files` 항목에 **정확한 commit, 경로, Git blob ID, 원바이트 SHA256, permalink**가 있다. release/API의 asset 이름·size·digest·발행일은 [github-releases.json](../reports/bridge-feasibility/github-releases.json)에 따로 보존했다. API digest는 이번에 다운로드한 UF2의 로컬 hash가 아니다. UF2와 tag source의 재현 빌드 대응은 확인하지 않았다.

아래의 **S**는 source/literal fixture, **H**는 최신 추출 함수/WDL/수명주기 host 검사, **D**는 최신 descriptor callback·FIFO host 검사다. 어느 행도 실제 firmware/USB/BT/패드 검증을 뜻하지 않는다. 모든 검사 tag의 기본 render template은4ch/16bit/48kHz, EP1/adaptive/max392B/1ms였다. 과거 버전은 S만 수행했다. D는 최신 공식 companion profile에만 수행했으며 Xbox allocation 결함을 포함한 결과다(§14).

| 대표 버전 / 정확 commit | 소스 firmware / protocol | 선정 이유와 실제 차이 | 검증 수준 / 지원 판단 |
|---|---|---|---|
| v1.0.0 `06ca272a4bc4c0421ff1f6f599e61c8f1b1eebac` | 1.0.1 / 1.1 | 초기 안정 세대. Host Encoding + local WDL, 0x36 단일 frame | S / 역사 비교용 |
| v1.0.2 `de522cfc7ca6adb7192ef9c00a9acc84aa4a3f91` | 1.0.2 / 1.1 | classic rumble·stop 수정 세대 | S / 별도 구형 계약 필요 |
| v1.5.0 `af9b6e8af9600f1f760a9c72014882145161cc99` | 1.5.0 / 1.5 | Host Encoding/WinUSB PCM mirror와 USB topology 변경, local16-frame bucket average | S / 최초 지원 제외 |
| v1.5.1 `0c45912c9e655e7f4bf7f6683362e8c3248f88b6` | 1.5.1 / 1.5 | topology migration 수정, Host Encoding 존속 | S / 최초 지원 제외 |
| **v1.6.0 / v.1.6.0b** `0c45912c9e655e7f4bf7f6683362e8c3248f88b6` | **1.5.1 / 1.5** | **v1.5.1과 동일 소스**. release note의 Host Encoder 제거와 tag source 불일치 | S / 버전명 기반 지원 불가, asset 연계 미확인 |
| v1.6.1 `3868b9b1abe11ed2cce12ce05fe4fc3fd4861314` | 1.6.1 / 1.15 | tag에서 Host Encoder 제거 확인. WDL/local reactive, endpoint Test Haptics, DS/DS4/Xbox. physical Edge는 DS로 표시 | S / 이전 주요 세대 비교군 |
| v1.6.2 `e5b1b5650c35ff1b581053f348855cee67c295e2` | 1.6.2 / 1.16 | speaker gain 제어 추가 | S / gain 의미 비교용 |
| v1.6.3 `f0e0910f2c19a0a6cacedc288d945ac1ca5edca2` | 1.6.3 / 1.16 | USB host gain이 rear까지 적용되던 세대, buffer 제어 | S / 최신 중립 조건 적용 불가 |
| v1.6.4 `b5d87094c668cb369f8b9dc7a7ba8902150e9743` | 1.6.4 / 1.17 | host speaker gain/rear haptic 분리, interleave, Waveshare 공식 build | S / 구형 local-DSP 대표, 별도 재검증 |
| v1.7.0-beta.1 `808a86fcc9c4461c5e506599fd683f8440c0d73a` | 1.7.0 / 1.19 | 0x36 단일 frame, rumble fidelity 문제 공개 | S / 변경 직전 fixture |
| v1.7.0-beta.2 `d02e0ebfcafed69c87efee32d241c2da6b551a67` | 1.7.0 / 1.19 | 0x39 두 frame batch·arrival-order scheduling·headphone volume | S / 변경 직후 fixture |
| v1.7.0-beta.3 `ece0c5ed0b0e54e6663b8cbc86560ee51437189d` | 1.7.0 / 1.19 | companion rumble test stop 후 audio ownership/cache 복귀 수정 | S / **같은 protocol** 내 동작 변경 |
| v1.7.0 `cc2245b6a890a9802068c52669738ff478b5004c` | 1.7.0 / 1.22 | Edge host persona, multi-bridge·mic 개선. game rumble 뒤 audio 복귀는 다음 경계 | S / 이전 stable 비교군 |
| v1.7.1 `5ee08e0984085c99eac5afe14c05f572b6e9dc59` | 1.7.1 / 1.23 | DSP와session 분리, game zero-rumble 정규화 | S / 향후 legacy 후보, 현재 지원 아님 |
| v2.0.0 `d23f33d4646cc08d27ddd0f2a3aee7f11f04e124` | 2.0.0 / 1.24 | Replace의 live producer250ms lease, RAM/BT/USB lifecycle 변경 | S / 최신 직전 비교군 |
| **v2.0.1** `ba839b5104ffb775a4f20a3f5426be98b387c1a8` | **2.0.1 / 1.24** | DS/Edge control SET_REPORT(Output)도 interrupt OUT과 같은 submit 경로 사용. Xbox descriptor buffer가 실제 필요량보다1byte 작음 | **S+H+D / DS persona만 최초 실기 후보**, Xbox 지원 제외. 중립·공존·실기 미검증 |

표의 v1.6.0 불일치는 release note를 무시해도 된다는 뜻이 아니다. **배포 artifact의 lineage가 미확인**이므로 해당 버전 이름으로 행동을 예측할 수 없다는 뜻이다. v1.0.0은 firmware1.0.1/companion1.0.0이고 v1.6.1/1.6.2의 companion 소스 버전은1.6.0이다. 기본 DS persona의 `bcdDevice`도 v1.7.0/1.7.1/2.0.0/2.0.1이0x0155로 같아 구별자로 부족하다. 다른 persona의 bcd 값과 구분한다. 나머지 초기v0.1.0/packaging beta는 전체 JSON에 고정했고 대표 지원 후보로 늘리지 않았다.

대표 선택은 다음 실제 diff를 근거로 했다. 각 commit의 부모와 후속을 JSON `boundaries`에서 함께 고정했다.

- [16-frame average 도입](https://github.com/SundayMoments/DS5_Bridge/commit/6d55439) → [local reactive/WDL 경로](https://github.com/SundayMoments/DS5_Bridge/commit/3e9e1cb): 같은 UAC 형식 아래 downsampling 전달함수 변경.
- [Host Encoder 제거](https://github.com/SundayMoments/DS5_Bridge/commit/b615bbf34dfbcf35e75a184c90d0ab5b90ad89b6): 최신에서 구형 host encoder를 사용 가능한 우회로로 제안할 수 없음.
- [speaker/haptic gain 분리](https://github.com/SundayMoments/DS5_Bridge/commit/470754d821c9c58de970ee48779145e2c9a22eaa): v1.6.3 전후의 중립 조건 차이.
- [0x39 batching](https://github.com/SundayMoments/DS5_Bridge/commit/64c24d9d96055bb181496264f62a8cca9394835b): beta.1/2는 protocol1.19가 같아도 packet timing이 다름.
- [companion rumble test 복귀](https://github.com/SundayMoments/DS5_Bridge/commit/67f6606a2b2e25cd18d8ae9d7721038a61d54006)와 [game rumble 복귀](https://github.com/SundayMoments/DS5_Bridge/commit/4e5739642592c90179053168944d396952dbfdf0)는 다른 수정.
- [live producer Replace](https://github.com/SundayMoments/DS5_Bridge/commit/0cc2fd1526a71b5da6f2304f29cf8512fa356570): producer가 사라지면 game rumble을 돌려주는 정책이며 전체 정지 아님.
- [DS/Edge control output 수용](https://github.com/SundayMoments/DS5_Bridge/commit/cef1797f10f8ba3e51a6afb7a0611b018100a32e): v2.0.0/1은 protocol/bcd가 같아도 game rumble·trigger 호환성이 다름.

### 보드·컨트롤러·host mode 축

| 축 | 확인된 소스 차이 / 지원 계약 영향 |
|---|---|
| Pico2 W / Waveshare RP2350B-Plus-W | 별도 build/header/flash·핀 구성. 수식이 같아도 timing·toolchain 재검증 필요. UF2 교환/flash를 기본 해결책으로 삼지 않음 |
| 물리 DualSense / Edge | BT 대상과 identity 별도. DS를 Edge persona로 노출할 수도 있어 USB PID로 physical type 확정 금지 |
| DS / Edge / DS4 / Xbox persona | 최신 callback host 검사에서 모두4ch OUT. Edge mic은2ch, 다른 persona는1ch이며 packet 크기/PID·poll도 다름. Xbox allocation 결함으로 지원 제외. 실제 장치 descriptor/재열거는 별도 검증 |
| bridge-only/wake | controller/audio 없는 control-only 상태가 가능. Bridge가 보인다는 사실과 haptic render 준비를 구별 |

최신 release workflow는 SDK2.3.0, TinyUSB `2d56dc533e45e4e91b15e93fdab5e22e964f328d`, ARM15.2.rel1을 지정한다. workflow에 특정 GCC/Waveshare audio static에 관한 upstream 관찰이 있으나 이번에 재현한 결과는 아니다. firmware를 직접 빌드하는 후속 목표라면 toolchain도 pin해야 한다. 세부 근거는 [version-notes.md](../reports/bridge-feasibility/version-notes.md)다.

## 10. 파일별 출처와 실제 재사용 고지

이번 제품에는 Bridge 코드를 복사하지 않았다. 조사 harness는 원문을 **조사용 work 폴더에 추출·컴파일**하므로 그 자체는 단순 인터페이스 사용과 다르며 원본 LICENSE/NOTICE를 함께 보존했다. 원문 함수는 바꾸지 않고 host adapter/검사만 붙였다고 표시했다. 기존 Studio 이식 코드의 고지도 그대로다.

| 재사용 후보 | 고정 출처 / 확인한 조건 | 결정 |
|---|---|---|
| Bridge audio/BT/companion/protocol/helper 구현 | `ba839b5…` [LICENSE](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/LICENSE), [NOTICE](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/NOTICE), package AGPL-3.0-only | 전체 결합물·Bridge 수정·프로토콜/companion은 AGPLv3 고지. 원작 DS5Dongle MIT만 보고 새 코드를 MIT로 복사하지 않음. 제품 copy/번역/링크는 해당 소스 제공·수정 고지 조건 검토 필요 |
| `src/usb_descriptors.c` | 파일 MIT/HiFiPhile2023 + Bridge 결합/수정 고지 | descriptor 수치 관찰과 코드 복사를 구분. 파일 header 하나로 후속 변경 전부의 재허락을 단정하지 않음 |
| `src/tusb_config.h` | MIT/Ha Thach2019 | 직접 복사하면 고지 유지. 실제 TinyUSB 의존 소스 revision/고지는 별도 |
| WDL resample | `justinfrankel/WDL` `afc0f78dca4a1743a948839ac75f4d7059d739c3`; [파일 고지](https://github.com/justinfrankel/WDL/blob/afc0f78dca4a1743a948839ac75f4d7059d739c3/WDL/resample.cpp#L1-L23) | Cockos 출처·수정 표기·고지 보존의 permissive 조건 또는 LGPLv2+ 선택. Bridge AGPL과 별개. 이번 host oracle의 직접 의존 |
| Opus speaker codec | `xiph/opus` `2d862ea14b233e5a3f3afaf74d96050691af3cd5`; [COPYING](https://github.com/xiph/opus/blob/2d862ea14b233e5a3f3afaf74d96050691af3cd5/COPYING) | BSD형 source/binary notice 및 patent references 확인. PC 복제 권장하지 않음, 이번 실행 harness에서 codec은 실행 안 함 |
| RAM/SDK/보드 파일 | awalol MIT adapted 고지, Raspberry Pi BSD-3-Clause 등 | UAC client에 복사 불필요. firmware fork일 때 파일별 확인 |
| companion UI/assets | Inter OFL1.1, glyph CC BY3.0, Sony 별도 terms, Gamepad Asset Pack MIT | 이번 목적에 불필요, 가져오지 않음 |
| 현재 Studio PC DSP/reference | Studio `76b2e0…`; 파일 MPL-2.0 + artzox MIT 변경 고지, awalol 출처·loteran acknowledgement | 기존 고지·원문 fixture 유지. Studio 루트 MIT를 모든 파일의 라이선스로 대체하지 않음 |

파일별 SHA는 `version-contracts.json`의 Git blob bytes 기준이고 `audio-probe.json`은 실제 compiler 입력의 checkout bytes 기준이다. Windows CRLF 변환으로 값이 다를 수 있으므로 두 종류를 같은 hash라고 표시하지 않는다. WDL/Opus는 별도 repo/pin/file manifest를 가진다.

원작 DS5Dongle에서 유래했다는 고지는 있지만 모든 Bridge 변경 줄의 최초 원본 commit mapping까지 확인된 것은 아니다. 내부 연구 문서의 abbreviated clone commit을 현재 Studio 기준으로 대체하지 않았다. **독립 PC 프로그램이 공개 UAC/조회 인터페이스로 자신의 PCM을 보내는 구조**를 우선 검토하며, 외부 구현을 복사해 전체 제품의 라이선스를 단순화했다고 주장하지 않는다. 이 문서는 확인한 고지와 재사용 경계이며 결합 제품 전체의 법률상 권리를 확정한 의견은 아니다.

## 11. 관측 지점과 수치 기준

세 목표를 구별한다: **A 같은 PCM 생성**, **B 전송 후 같은 햅틱 신호**, **C 실제 같은 체감**. A 통과가 B/C 통과가 되지 않는다. 아래 표의 소프트웨어 경계는 이번 추가 검사로 확인했으며 실제 전송/actuator 검사는 남아 있다.

| 관측 지점 | 비교 방법 / 합격 기준 | 현재 증거와 남은 일 |
|---|---|---|
| P0 캡처/공통 처리 뒤 | 형식·rate·channel mask·packet 길이를 같게 두고 기존 DS5 PCM16 bytes exact | 기존 QA 기준 보존. 실제 capture 검사는 이번에 안 함 |
| P1 PC 억제/양자화 뒤 | 기존 OutputProcessor와 int16/재정규화float32 bits exact. PC 억제 packet/240 통계 경계 유지 | 추가 chain27설정에서 기존 OutputProcessor와 exact. 새 제품 adapter 회귀는 다음 구현에서 직접 검사 |
| P2 Studio 분석/Gate | 동일 계수33열 trace/state exact. raw-host 계수 차이는 별도 보고 | 추가 chain의 Python33열 참조 exact + 기존140사례 기준. 알려진 expf 차이2^-24를 일반 tolerance로 바꾸지 않음 |
| P3 Studio 파형/AA 뒤 | 동일 host 참조·상태·설정/native 입력/rumble0에서 float32 bits exact. OFF/Mix/Replace·AA1/2/3·분할/reset 포함 | 추가 chain host oracle/state exact + 기존108사례66,204frames 기준. actual Pico libm 일치는 미검증 |
| P4 PC4ch packing / Bridge USB 수신 | 앞0/뒤L,R/순서/부호/endian/PCM16 변환 bytes exact. 별도로 Windows mix 전후 signal 확인 | 조사 packer/추출 함수 확인. 추가 PCM16 quantization 차이를 수치 보고. 실제 Windows/USB 검사는 없음 |
| P5 reactive 뒤 / resample 뒤 / int8 뒤 | 동일 pre-resample PCM16 격자·WDL상태/chunk/gain이면3k int8 sequence exact. float Studio 원본과의 차이는 max abs/RMS/bias/lag/spectrum/clip count로 보고 | 추가 chain의 동일PCM16 downstream exact. 원래float 대비389개 sample 값 차이, 관측최대1code. 이를 일반 허용치로 승격하지 않음 |
| P6 BT enqueue / send / controller 수신 | report를 풀어 haptic sample 순서·수·gap/drop/repeat·presentation cadence 비교. sequence/CRC/header bytes는 의미별 비교 | 소스 scheduling 추적만 수행. 실제 USB/BT trace 없음 |
| P7 actuator / 체감 | 같은 보드·physical controller·firmware·speaker/trigger 설정의 가속도·지연 계측, 별도 blind A/B | 미검증. software tolerance로 체감 동등성을 판정하지 않음 |

Studio의 원래 합성 후 float를 USB PCM16으로 다시 보내면 양자화가 한 번 추가된다. nearest rounding을 택해도 단순 무포화 입력에서만 이론적으로1/(2×32768) 이내이며 +1 saturation 등 경계는 별도다. 이것이 최종 int8의 보편 허용오차가 되지는 않는다. threshold 주변에서는 작은 float 차이도 int8 code를 바꿀 수 있다. 먼저 불일치를 기록하고 원인을 분리하며 임의 epsilon으로 통과시키지 않는다. 전달함수를 맞추기 위한 gain/역필터를 실기 없이 최종 보정값으로 정하지 않는다.

### 이번에 실제 수행한 검사

| 검사 | 실제 결과 | 수준 / 증거 |
|---|---|---|
| 배포 기준 대조 | EXE/portable/source SHA 및463파일 모두 일치 | 파일 검사, `baseline.json` |
| 버전/source literal |19 tags +9 변경 전후,9 checks 통과 | compiler/preprocessor 없는 기본 descriptor/source literal, `version-contracts.json` |
| reactive OFF | 모든S16 값에 반대 채널을 짝지은65,536쌍 exact | 원문 함수 host compile; 가능한2^32쌍 전수 아님 |
| Mix gain0 / Replace gain0 | native±16384가Mix에서±15263, Replace에서0 | 중립 아님을 수치 확인 |
| UAC speaker gain0 | front0/rear±16384 유지 | firmware helper 함수만 검사; Windows mixer 검사 아님 |
| int8 양자화 | S16 extrema→gain1에서[-127,+126], float±1→[-127,+127], gain5→[-128,+127] | toward-zero/clamp 확인 |
| WDL48k→3k |48-frame chunk×1,000:48,000→3,000frames, 매16번째 sample 참조와 max error0 | 고정 WDL float host 실행. arbitrary chunk·alias/BT 검증 아님 |
| Studio→Bridge 전체 소프트웨어 경계 |27설정,207,360입력→12,960출력frames. P1/P2/P3와 동일PCM16 P5 exact; 원래float 경로 대비389/25,920 sample values 차이 | `chain-probe.json`, host 합성 입력. 장치 전송 체인 아님 |
| session/rumble/정지·queue |31개 원문 host 검사. close/reopen 뒤 이전 partial64byte 재사용, lease/session·drop/generation 경계 재현 | `lifecycle-probe.json`, clock/USB/Opus/BT sink는 mock |

부분 numeric 증거는 [audio-probe.json](../reports/bridge-feasibility/audio-probe.json)이다. Zig0.13.0/C++20/-O0/WDLfloat로 실행했고 검사 생략용 -O/-OO를 쓰지 않았다. 최신 host 함수 검사와 과거 source literal 검사를 과거 firmware 실행으로 합산하지 않는다. 전체 firmware/Windows render/USB/BT/실제 controller/장시간/절전·복귀는 **전부 미검증**이다.

추가 chain oracle은 Zig0.13.0/C++20/O2와 `-fno-fast-math -ffp-contract=off`를 사용했다. 실행 조건·단계별 오차·출처는 [chain-notes.md](../reports/bridge-feasibility/chain-notes.md), [chain-probe.json](../reports/bridge-feasibility/chain-probe.json), 수명주기 fixture는 [lifecycle-notes.md](../reports/bridge-feasibility/lifecycle-notes.md)를 따른다. 추가 검사의 확정 결과와 실제 출력의 미해결 조건은 §14에서 구분한다.

재실행 명령은 저장소 루트 기준이다. 조사 checkout과 고정 WDL/Opus submodule, 기존 Zig0.13.0이 필요하며 자동 설치/플래시하지 않는다.

```powershell
.\.venv\Scripts\python.exe scripts\probe_bridge_versions.py
.\.venv\Scripts\python.exe scripts\probe_bridge_audio.py
.\.venv\Scripts\python.exe scripts\probe_bridge_chain.py
.\.venv\Scripts\python.exe scripts\probe_bridge_lifecycle.py
.\.venv\Scripts\python.exe scripts\probe_bridge_descriptors.py
```

## 12. 권장 구조와 대안

권장 구조는 **기존 공통 PCM 처리 → 재사용 Studio 분석·파형 → Bridge용 PCM packing → 독립 output transport**다. capability/binding·설정 observer·소유권 상태는 DSP와 분리한다. 공통 처리부는 Bridge/Pico/HID의 존재를 요구하지 않으며 XInput 변환도 계속 독립 정책으로 둔다. 캡처를 복제한 큰 별도 앱이나 새로운 controller emulator를 만들 근거는 없다.

| 안 | 이점 | 조건 / 결정 |
|---|---|---|
| **기존 UAC rear 파형 + 최소 Bridge observer** | Studio 설정 명령/동글 DSP에 대한 의존 감소, 기존 PC DSP 재사용, 공개 오디오 경로 | 우선 연구안. 중립 full readback/rumble handoff/stop 계약 부족을 해결한 뒤 제품 판단 |
| companion과 협력한 session/설정 인계 | companion UI·speaker·trigger 기능 유지 가능 | 공식 IPC/lease가 확인되지 않음. 별도 공개 협력 API 또는 제한된 사용자 인계 필요. 자동 종료·무조건 덮어쓰기 금지 |
| Bridge의 vendor0x07 audio frame 경로 사용 | UAC mixer/추가 PCM16 일부를 피할 여지 | encoded frame/fragment, haptic+speaker 내용, queue/owner의 Bridge 전용 계약 확대. 공개되어 있어도 안정 raw-PCM API와 같지 않음. 별도 목표로 검증하기 전 채택 안 함 |
| firmware fork / raw-haptic capability·readback·lease 추가 | 중립과 stop 의미를 명시할 수 있음 | 사용자 펌웨어 변경·유지보수·라이선스/보드검증 부담. 이번 범위 밖이며 기본 해결책 아님 |
| Bridge 자체 Audio Haptics 사용 | companion의 현재 기능 이용 | Studio 유래 수치/PC 억제 경로의 대체가 아니므로 원 가설의 구현으로 세지 않음 |

아직 조건부 또는 불가능한 항목: XInput 두 값으로 Bridge waveform 대체(불가), 원래 Studio와 무조건 bit-exact 전체 BT packet(목표 부적절), 무협의 다중 rear writer/trigger 동시 소유(계약 없음), 알 수 없는 firmware/공유PID 자동 지원(불허), 동등 체감(실기 없으므로 미판정). 최신 소스만 맞춘 실험 후보를 “v2 전체 지원”으로 표시하지 않는다.

## 13. 새 세션의 첫 제품 구현 — 이 절에서 시작

사용자가 새 세션에서 **“bridge-feasibility.md를 기반으로 구현 작업을 시작해”**라고 요청하면, 조사 harness를 다시 만드는 단계 대신 아래의 **첫 제품 구현 목표 하나**를 수행한다. 이 문서에 나열한 모든 후속 기능의 일괄 구현이나 실제 장치 출력 허가로 확대하지 않는다.

**목표: 현재 공통 PC 억제·Studio 파형 처리 경계를 재사용 가능한 제품 코드로 분리하고, 이를 사용하는 Bridge용4채널 PCM 파이프라인을 구현한다. 기존 DS5/XInput 수치·동작을 보존하며 장치·GUI에는 아직 연결하지 않는다.**

### 시작할 때 읽을 기준

1. `AGENTS.md`, 현재 `status.md`, 이 문서§1/6/11/13/14, `reports/bridge-feasibility/implementation-readiness.json`을 읽고 실제 Git/파일 상태와 대조한다. HEAD만으로 checkout을 초기화하지 않는다.
2. 원 제품 기준은§2의 QA 통합본과 `reports/ds5-qa-integration/delivery.json`이다. 연구 완료 시 제품 지문이 보존되어 있다는 증거는 `implementation-readiness.json`을 따른다. 문서·조사 script 추가를 과거 source ZIP과의 차이로 구분한다.
3. 운영 경로 `xinput_pipeline.py`, `pcm_processing.py`, `studio_runtime.py`, `unified_backends.py`와 기존 `test_xinput_pipeline.py`, `scripts/verify_xinput_chain.py`를 읽는다. 테스트용 source oracle을 제품 구현으로 복사하지 않는다.

### 구현 범위와 API 의미

| 부분 | 이번 첫 구현에 포함할 일 |
|---|---|
| 공통 파형 처리부 | `HapticsPipeline`의 PC 억제→기존 PCM16 경계→StudioRuntime→StudioWaveform을 작은 공통 처리부로 추출한다. 같은 처리를 Bridge 쪽에 복제하지 않는다. DSP식/계수/설정 기본값/packet240 통계 경계는 변경하지 않는다. 코드를 공유하되 pipeline/session별 DSP 상태는 독립적이며 한 instance의 처리는 직렬화한다 |
| 기존 XInput | 공통 처리부 결과에 기존 MotorAdapter를 연결한다. 기존 반환값/peak·모터 정책·호출자 계약을 보존한다. `StudioSettings`/`validate_controls`의 기존 import와 `.processor/.analysis/.waveform` 등 실제 검사 사용점을 확인한다. 호환 위임은 실제 처리 객체에 연결하고 `xinput_pipeline.StudioRuntime/StudioWaveform` 생성 patch 경계도 검토한다. 새 세션은 기존처럼 새 instance로 motor memory까지 초기화한다. 현재 pipeline에는 reset API가 없으며 새 API를 도입한다면 같은 상태 범위를 검사한다 |
| Bridge PCM pipeline |48kHz int16 stereo 입력을 같은 공통 처리에 전달하고 최종 signed float32 waveform을 명시적 `[0,0,hL,hR]` little-endian PCM16 bytes로 packing한다. frames/rate/channels 정보를 함께 제공한다. 장치·HID·Studio 동글 확인 없이 합성 입력으로 동작해야 한다 |
| packing 규칙 | `rint(float32_waveform×32768)` 뒤[-32768,32767] clamp, `<i2`,8bytes/frame. 앞 두 채널은 항상0, 뒤L/R 순서를 유지. 이 추가 양자화는 기존 Studio float 경로의 일부가 아닌 Bridge USB 계약이다 |
| 입력/상태 | int16 stereo와48kHz 계약, 유효 설정, shape·dtype은 DSP 상태 변경 전에 검증한다. 빈블록은 현재 XInput처럼 ValueError로 거부하고 호출자 PCM을 변경하지 않는다. pure packer는 외부 상태를 갖지 않고 NaN/Inf를 거부한다. 새 session은 Processor/analysis/waveform 상태를 새로 만든다. 무음PCM·입력없음·전체정지를 같은 값으로 표현하지 않는다 |
| 설정 경계 | PC Studio 합성의 `haptics_gain`과 Bridge firmware `volume[1]`을 다른 책임으로 유지한다. 첫 구현에는 Bridge 장치 gain을 쓰는 코드가 없다. `native_pcm`은 기존 filtered PCM 기여 의미를 유지하고 게임 native haptic 입력이 생겼다고 주장하지 않는다 |

파일명은 예를 들어 공통 `studio_pipeline.py`와 `bridge_pipeline.py`가 가능하지만 책임 구분이 필수이고 특정 이름은 강제하지 않는다. 기존 DLL ABI나 DSP를 다시 이식할 이유가 없다. 새 의존성, WDL/Opus/Bridge AGPL 구현의 제품 편입도 필요 없다. **PC 출력은48kHz이며 PC에서3kHz로 바꾸지 않는다.** WDL/int8/packetizer는 Bridge firmware에 남고 검사 oracle에서만 사용한다.

**이번 첫 구현에 포함하지 않는 것:** `UnifiedSession`의 세 번째 출력 등록, GUI/설정 저장 형식 확장, actual capture/render open, WinUSB GET/SET 또는 device enumeration 실행, companion launch/종료/설정 변경, native game input/trigger/speaker 공존 구현, firmware flash/fork, installer/portable 재배포. 무출력 제품 처리 모듈 완료를 작동하는 DS5BridgeLight backend 완료로 표시하지 않는다.

### 정확한 완료 기준

1. XInput과 Bridge가 동일 공통 파형 처리 구현을 사용하며 복제된 공통 DSP가 없다. 기존 DS5 운영 경로는 여전히 PC 억제 후 Studio 동글 DSP이고 PC Studio를 이중으로 넣지 않는다.
2. 기존 packet 분할로 P1 PCM16과P2/P3 waveform/state를 현재 QA/독립 참조와 exact 비교한다. XInput 모터 최종값도 기존 체인과 exact여야 한다. PC 억제를 임의 재분할해 다른 통계 결과를 만든 뒤 허용오차로 넘기지 않는다.
3. Bridge packing은 front0, rear좌우·부호·길이·endian·포화·rint tie 규칙이 exact다. silence/impulse/sweep/좌우분리/극값/invalid input/reset을 검사하고, 추가PCM16→3k/int8 차이는 이번 조사 보고서와 구분하여 보고한다. same-PCM16 downstream exact와 original-float 차이를 한 pass로 합치지 않는다.
4. 새 제품 코드를 직접 호출하는 테스트를 추가하고 기존 관련 pipeline/engine/session 테스트를 실행한다. 기존 보고서를 읽은 것만으로 회귀 통과라고 기록하지 않는다. 최소 검증은 아래 명령이며 필요한 새 test module 이름은 실제 구현에 맞춘다.

```powershell
.\.venv\Scripts\python.exe -m unittest test_xinput_pipeline test_xinput_engine test_unified_session test_studio_runtime -v
.\.venv\Scripts\python.exe scripts\verify_xinput_chain.py
# 여기에 새 공통/Bridge 제품 모듈을 직접 검사하는 unittest 명령을 추가한다.
```

테스트는 프로젝트 module import 전에 APPDATA/LOCALAPPDATA를 임시 경로로 격리한 wrapper/프로세스로 실행한다. 명령 자체만으로 환경이 격리됐다고 가정하지 않는다. 이번 연구 chain script의 격리 방식을 참고한다. 필요 범위를 넘어 장치 검사·전체 재빌드를 자동 실행하지 않는다.

현재 `probe_bridge_chain.py`는 **조사 당시 QA 제품 지문 보존을 요구하고 xinput_pipeline import를 금지**한다. 제품 수정 뒤 그대로 실행하면 의도한 제품 변경도 거부한다. 이번 `baseline.json`/원 ZIP/`chain-probe.json`은 불변 연구 근거로 남기고, 고정 oracle·동일 입력 fixture를 재사용하여 **새 제품 모듈을 직접 부르는 후보 검사 모드 또는 별도 test**를 만든다. 후보 보고서는 별도 경로에 쓴다. 원본 보존 검사에서 변경 파일을 조용히 허용한 뒤 `product_inputs_unchanged=true`라고 기록하지 않는다. 이 분리는 첫 구현의 검증 범위이며 새로운 조사 목표가 아니다.

5. 검증을 통과한 제품 변경·직접 테스트·실행 증거·미검증 범위를 `status.md`에 기록한다. EXE/ZIP을 재빌드하지 않았다면 기존 배포 실행 파일에는 새 모듈이 없음을 명시한다. 원문/파일별 고지와 수정 고지를 보존한다.
6. 이 목표가 끝나면 종료한다. observer/WinUSB/renderer/GUI로 자동 확장하지 않는다. 다음 후보는 strict identity/preflight의 제품 구현 또는 full-neutral/stop 인계 방식 결정이며 별도 세션 목표다.

### 실제 출력 구현으로 넘어가기 위한 별도 조건

first physical candidate는 최신 고정 v2.0.1/Pico2 W/physical DualSense/DS persona다. Waveshare·Edge·다른 persona·native speaker/trigger 공존은 자동 포함하지 않는다. Windows10 build19045는 장치 전체 캡처, process capture는20348+에서 별도 확인한다.

라이브 세션을 시작하려면 full neutral 상태 설정/조회·복원 또는 명시적 협력 인계, control owner 접근, 정확한 endpoint binding/format, 이전 partial/queue drain·stop 확인을 해결해야 한다. STATUS/IDENTITY만 성공하거나 사용자가 단순히 gain100으로 맞춘 것을 이 조건의 증거로 삼지 않는다. 미확인 상태를 반복 추측하는 대신 §14의 제한된 API/HW 미검증 항목으로 관리한다. companion 종료·제어권 탈취·firmware 변경은 기본 해결책이 아니다.

## 14. 추가 조사 완료 결과와 남은 조건

이 절은 첫 조사에서 남긴 오프라인 질문을 마무리한 결과다. **§13의 제품 처리 모듈을 시작하기 위해 같은 소스 조사를 반복할 필요는 없다.** 아래의 실제 API/장치 조건은 실험 harness를 더 만들어 해결됐다고 표시할 수 없는 한계다.

| 질문 | 이번에 확보한 근거 | 결정 |
|---|---|---|
| 현재 PC 파형 경계를 실제 재사용할 수 있는가 |27설정에서 기존 PC 억제,33열 분석/Gate, host 파형·상태 exact. 같은PCM16 downstream도 exact | 공통 파형 추출과 Bridge PCM 제품 모듈 착수 가능 |
| 원래 Studio float와 동일한 전송 신호인가 | 추가PCM16으로389/25,920 sample values가 달라짐. 관측 최대1 int8 code, 최대 waveform 오차1/32768 | 무조건 bit-exact 목표는 채택 안 함. 추가 양자화 영향을 별도 보고 |
| resampler의 분할 의미가 같은가 | 양쪽 같은 WDL pin/float. 정상48frame feed는 동일. Studio caller cap=`nframes/4`, 최신 Bridge cap32 | WDL 함수 동일성과 실제 caller 방출 timing을 분리 |
| USB392/384 차이가 반드시 손실인가 | actual TinyUSB FIFO와 원문 reader에서392bytes→384+8,49frames 유지. FIFO1176bytes는4회 read로 배출 | 정상 frame 정렬에서는 크기 차이만으로 손실이라 단정하지 않음 |
| malformed partial/overflow도 무손실인가 |7+1bytes를 각각 read하면 frame0개,9+7이면 첫frame만 남음.392bytes×4 push는 FIFO 초과로 가장 오래된49frames 손실 | 임의 byte fragmentation·overflow 무손실 보장 불가. 실제 Windows 발생 여부는 미검증 |
| close/무음은 이전 출력을 완전히 지우는가 | 원문 callback/packetizer mock에서 partial이 재사용됨. zero PCM heartbeat도 DSP 상태에 따라 다름 | host close/reset·silence·입력없음·firmware flush를 구분; 실제 출력 구현 gate |
| 알려진 identity는 neutral-ready인가 | 제안 strict parser가27개 오류/변경 fixture를 거부. 유효 fixture도 diagnostic-only/neutral unknown | 정체 확인과 출력 권한/중립 확인은 별도 |
| companion 실행 중 독립 observer가 항상 접근 가능한가 | WinUSB 공식 동시 다중 앱 제한, 외부 협력 lease API 미확인 | control-busy를 정상 실패 상태로 처리. broker/명시적 인계는 별도 결정 |

### 최신 descriptor와 FIFO 검사에서 확인한 차이

`probe_bridge_descriptors.py`는 최신 공식 `ENABLE_COMPANION` profile의 실제 descriptor builder/callback을 host에서 실행했다. SDK/hardware ABI는 stub이며 Xbox 크기 검사용 storage에만1byte를 추가했다. DS/Edge/DS4/Xbox·1/2/4ms 및 반복 mode 변경24조회, bridge-only4조회, 합계**28조회**다. 실제 USB enumeration 또는 두 보드 firmware 빌드가 아니다. [descriptor-probe.json](../reports/bridge-feasibility/descriptor-probe.json), [descriptor-notes.md](../reports/bridge-feasibility/descriptor-notes.md)

| 최신 host persona / 상태 | VID:PID / bcdDevice | host 검사 결과 | 최초 지원 판단 |
|---|---|---|---|
| DS |054c:0ce6 /0155|4ch PCM16/48k OUT392B, mic1ch IN96B; game IN/OUT poll1/2/4ms 반영|실기 조건을 해결한 뒤 첫 후보|
| Edge |054c:0df2 /0101|같은 OUT, mic2ch IN196B; HID/descriptor 별도|후속 실기 범위, DS 결과로 승인하지 않음|
| DS4 |054c:09cc /0104|같은 OUT, mic1ch IN96B; game HID 별도|후속 호환성 범위|
| Xbox |1209:db05 /0157|같은 OUT 수치이나 descriptor buffer 크기 결함. IN poll가변/OUT8ms|현재 고정 소스 지원 제외|
| bridge-only |1209:db08 /0106|control-only, audio format/OUT EP1 없음|render 준비 상태 아님|

Xbox의 원문 `XUSB360_CONFIG_EXTRA_LEN=7`과 배열 선언은 base268+7=**275bytes**를 할당하지만 HID32bytes를 XUSB40bytes로 치환하는 builder는**276bytes**를 쓴다. host fixture는 원문 builder를 보존하고 test storage만276bytes로 늘린 뒤 논리 경계의 canary가0xA5→0으로 바뀌는 것을 확인했다. 이는 **소스의1byte 초과 쓰기 근거**이며 장치에서 crash나 손상을 재현한 결과가 아니다. `passed=true`는 진단이 예상대로 재현됐다는 뜻이고 `xusb_original_allocation_safe=false`다. 원 저장소나 펌웨어를 수정하지 않았다. [정의·배열](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/usb_descriptors.c#L78), [builder](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/usb_descriptors.c#L842)

upstream의 source migration host test도 통과했지만 이 allocation 결함을 검출하지 못했다. non-companion 탐색 실행은 timeout으로 끝났으며 통과에 포함하지 않았다. 보드 ABI/정렬·실제 UF2 영향을 확대 추정하지 않는다. Windows/firmware/device 관측 없이 이 결함을 PC 설정이나 companion 종료로 우회했다고 표시할 수 없다.

같은 script의 FIFO 검사는 고정 TinyUSB `2d56dc…` 원문과 Bridge reader를 mock 입출력으로 연결한8 checks/9사례다. TinyUSB byte FIFO는 호출 사이에 fragment를 보존할 수 있지만 Bridge reader는 read된 byte 수를8로 나눈 나머지를 다음 read에 보존하지 않는다.3+5bytes를 read 전에 합친 사례는 정상1frame이었고,7bytes와1byte를 각각 먼저 read한 사례는 손실이었다. 실제 USB stack이 정상 스트림에서 비정렬 read를 만드는지는 검사하지 않았다.

### strict observer의 제안 계약

fixture는 protocol1.24/schema2, persona `{0,1,2,7}`와 알려진 support bits를 정확히 검사한다. unknown persona를 DS로, mask0을 DS지원으로 바꾸는 upstream companion 편의 fallback은 새 observer의 근거로 쓰지 않는다. 새 schema를 대충 기존 구조로 parse하지 않는다. 짧은 응답·0 board ID·controller 미연결·중복 endpoint·ContainerId 불일치·persona/settings/address 변경·uptime 역행은 거부한다.

STATUS/IDENTITY를 반복해서 읽고 같아도 원자적 snapshot이나 lease는 아니다. fixture에서 `output_authorized=false`를 유지한 이유다. 실제 장치 조회·Windows topology 탐색은 수행하지 않았으며 synthetic fixture의 ID를 실제 장치 정보로 기록하지 않았다. callback의 persona 확인과 observer의 오류처리 fixture도 서로 다른 검증이다.

### 실제 출력 단계의 완료 조건은 별도다

- full neutral 상태의 조회/설정/복원 또는 명시적인 협력 인계 계약이 있어야 한다. 현재 불완전 STATUS를 완전 snapshot으로 취급하지 않는다.
- render endpoint와 vendor control/physical controller의 연결을 확인하고 mode/reconnect/settings 변경 때 세션을 무효화해야 한다. WinUSB control 접근 실패를 다른 앱 종료로 해결하지 않는다.
- 자기 스트림 종료 후 이전 partial/queued PCM이 다시 살아나지 않는 방법과 실제 tail/정지 관측치를 확보해야 한다. 다른 writer의 speaker/trigger 상태를 무차별 지우지 않는다.
- Windows shared mix/volume/APO, USB/BT 순서·drop·지연, 실제 actuator/체감은 각각 측정해야 한다. same PCM, 같은 전달 신호, 같은 체감의 판정은 계속 분리한다.

이는 미래 모든 버전 호환 약속이 아니다. source/profile·descriptor·protocol/schema·gain/DSP·queue/stop·companion owner·toolchain/board가 바뀌면 해당 검사를 다시 수행하고 지원 프로필을 갱신한다. §13 완료 뒤 이 조건들을 자동 구현하거나 실제 출력 테스트를 시작하지 않는다.

[repo]: https://github.com/SundayMoments/DS5_Bridge
[release201]: https://github.com/SundayMoments/DS5_Bridge/releases/tag/v2.0.1
[descriptor]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/usb_descriptors.c
[tusb]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/tusb_config.h
[audio]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/audio.cpp
[bt]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/bt.cpp
[rendergain]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/usb_audio_render_gain.h
[outstate]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/controller_output_state.cpp#L419
[protocol]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/src/shared/protocol.ts
[transport]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/native/AudioHelper/WinUsbBridgeTransport.cs
[hostbridge]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/host_bridge.cpp
[identity]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/native/AudioHelper/BridgeDeviceIdentity.cs
[helper]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/native/AudioHelper/Program.cs
[helperlauncher]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/src/main/audio-helper.ts#L281
[service]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/src/main/bridge-service.ts
[companion]: https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/companion.cpp
