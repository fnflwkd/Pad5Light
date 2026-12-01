# Bridge 실제 Windows 전송 구현

2026-12-01 (Asia/Seoul). 기존 Studio 방식의 PyAudioWPatch/PortAudio WASAPI
4채널·48kHz·PCM16 전송을 재사용한다. 새로운 GUI나 firmware fork는 만들지 않는다.
현재 상태는 **실제 전송 코드 구현 / 조건부 시작 / 실기 미검증**이다.
이전 모의 adapter의 더 강한 계약을 실제 장치가 지원한다고 주장하지 않는다.

## 실제 호출 경로

```mermaid
flowchart TD
  U[기존 GUI: 출력 선택 / 매 시작 raw 확인] --> S[UnifiedSession 단일 owner / 종료 barrier]
  S --> B[BridgeBackend worker]
  B --> E[LiveBridgeCaptureEngine: 입력 선택을 worker에서 확인]
  E --> C[기존 CaptureSession: 채널 / 리샘플 / 원래 QPC]
  C --> P[기존 BridgePipeline: PC 억제와 Studio DSP 한 번]
  P --> A[BridgeLiveOutputAdapter: 세대 / 만료 / 취소 / 정리 부채]
  A --> T[BridgeDeviceTransport]
  T --> R[BridgeAudioTransport: 기존 PyAudio WASAPI open/write/stop/close]
  T --> O[BridgeControlObserver: WinUSB 읽기 전용 STATUS / IDENTITY]
  R --> F[4ch PCM 0,0,hL,hR → Bridge USB → firmware/BT]
```

`bridge_output.py`의 OfflineBridgeTransport와 모의 neutral/restore/firmware flush
계약은 그대로 보존한다. 제품은 `bridge_live_device.create_live_engine`에서 실제
renderer와 observer를 구성한다. 설정으로 모의 transport를 선택할 수 없다.
DS5Light는 계속 `[L,R,L,R]`를 Studio 동글로 보내 동글에서 DSP를 실행한다.
Bridge와 XInput만 기존 PC Studio 처리부를 사용한다.

## 시작 조건과 사용 방법

1. Bridge firmware 2.0.1 / protocol 1.24 / identity schema 2, DS host mode,
   연결된 일반 DualSense를 조건부 대상으로 삼는다. 이름/semver가 고정 커밋과
   동일한 binary임을 증명하지는 않으며 보드 모델도 현재 report로 인증하지 않는다.
2. Companion에서 Bridge 자체 reactive DSP를 OFF, haptic gain을100%, Quiet를
   OFF로 설정하고 Companion·mirror·test와 다른 Bridge 오디오 출력을 종료한다.
   게임 기본 진동/다른 HID 출력과의 공존·인계는 이번 범위에서 지원하지 않는다.
   앱이 설정을 쓰거나 Companion을 강제 종료하지 않는다.
3. 기존 입력 설정에서 게임 오디오를 선택하고 `Bridge 출력 설정`에서 출력 장치를
   직접 선택한다. 4ch/48kHz 후보 목록은 앱 시작 시의 목록이다. 새 장치가 목록에
   없으면 앱을 다시 연다. 이름이 중복되거나 endpoint/container/형식이 불명확하면
   자동 추측하지 않는다. 출력 자체의 loopback을 입력으로 선택하면 거절한다.
4. 이번 시작의 raw 확인을 체크하고 시작/전환한다. 확인은 저장하지 않으며 다음
   시작에 재사용하지 않는다. 장치 설정·연결·형식 확인 실패는 오류로 종료한다.

**수동 확인의 한계:** 공식 report는 reactive enabled/session/suppress를 완전히
읽어 주지 않는다. 체크박스는 사용자의 설정 확인이며 장치에서 중립을 검증한 ACK가
아니다. 전체 중립 검증이 필요한 사용은 계속 지원하지 않는다. 앱이 PC DSP를 두 번
호출하지 않는 것은 자동 검증하지만, 잘못된 수동 설정으로 인한 firmware 추가 DSP까지
자동으로 막았다고 표시하지 않는다. DSP OFF/session ON을 Companion이 별도로
설정할 수 있다고 가정하지 않으며 native rumble 후 자동 인계도 보장하지 않는다.

## 대상과 상태 확인

`bridge_control.py`는 현재 공식 interface GUID를 열거하고 CoreAudio 출력과 같은
ContainerId에 속한 interface 하나만 연다. Windows handle 공유를 허용하지 않아
이미 열린 control owner가 있으면 실패한다. 이것은 OS handle 배제이며 firmware
lease 또는 다른 UAC writer의 원자적인 배제를 뜻하지 않는다.

공식 GET_REPORT(0xC1/0x31) STATUS(0x01), DEVICE_IDENTITY(0x0D)만 읽는다.
길이/DS5B magic/protocol, 연결된 controller type/VID/PID/주소, board ID,
firmware version, DS persona, audio ready, gain100, Quiet OFF, test/HID output
상태를 검사한다. identity 전후 STATUS를 대조하고 시작 이후 revision·uptime 역행·
identity·host output counter 변경은 정지시킨다. 모드 자동 변경이나 재연결 자동 재시작은 없다.
이 보고서에서 보이지 않거나 polling 사이에 발생한 상태 변화까지 탐지하는 것은 아니다.

실행 전 observer/CoreAudio 확인은 PCM worker에서 수행하고, 실행 중에는 별도 감시
스레드가100ms 이하 간격으로 조회한다. PCM 경로는 완료 시각이 붙은 캐시만 읽으며,
입력 만료 시간보다 오래된 관찰·조회 오류는 출력을 막는다. 실제 stream write 직전에도
원QPC 만료와 취소를 다시 확인한다. 성공한 PCM step 뒤에 별도의5ms 대기를 더하지 않고,
입력이 없을 때만 poll 대기한다.
WinUSB control 기본 timeout5초와 PortAudio 동기 write가 실제 종료 지연을 결정한다.
오디오 정리 후 감시 스레드의 종료를 확인하기 전에는 control handle을 닫지 않는다.
coordinator의4초 대기 또는 감시 join을 넘으면 owner를 유지한다. hard realtime
deadline이나 이미 진행 중인 OS write의 중간 취소를 보장하지 않는다.

PortAudio index는 영구 identity로 저장하지 않는다. 기존 unique-name mapper로
endpoint를 보수적으로 대응하고 open 직전에 현재 index를 다시 구한다. `is_format_supported`
에서4ch/48kHz/PCM16을 확인한다. 이는 Windows mixer/APO/volume 이후 USB byte
동일성 검증이 아니다. default output이나 closest device로 fallback하지 않는다.

## 종료·실패 보장

- 취소는 메모리 latch만 변경한다. worker가 진행 중인 read/write의 반환을 기다리고
  스트림·PortAudio·WinUSB handle을 정리한다. 이전 lease/token/늦은 PCM은 새 출력을
  시작하지 못한다. 입력이 없어도 step을 호출하여 원래 QPC 기준 만료를 검사한다.
- stop/close/terminate 실패는 표시하고 owner를 보존한다. stop 실패 후 close로 자원이
  해제되어도 첫 실패를 숨기지 않는다. 다음 명시적 전체 정지/정리 재시도로 확인한다.
  오디오 정리가 불확실한 동안 control handle도 보존한다.
- **성공의 의미는 PC 소유 자원 종료다.** 기존 Studio PC 경로처럼 firmware queue
  flush/BT 소비/물리 무진동 ACK는 받지 않는다. Bridge의 이전 partial batch 잔류는
  선행 host fixture에서 관찰했으며 실기 정지·재시작 시험은 아직 하지 않았다.
  무음 전송·USB reset·타 기능 reset을 정리 확인의 대체로 사용하지 않는다.

## 근거와 검증 구분

wire 계약 근거는 고정 [companion.cpp](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/companion.cpp),
[host_bridge.cpp](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/host_bridge.cpp),
[공식 WinUSB client](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/native/AudioHelper/WinUsbBridgeTransport.cs)다.
upstream firmware/companion을 복사해 배포하지 않으며 별도 Python observer를 작성했다.
기존 원문·파일별 라이선스·Studio DSP 고지는 그대로 유지한다.

Windows interface 열거는 [Microsoft 문서](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/enumerating-installed-device-interface-classes),
control 기본 timeout은 [WinUSB pipe 정책](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/winusb-functions-for-pipe-policy-modification)을 따른다.

새 renderer/observer/adapter/worker의 자동 검사는 OS API·장치만 fake로 주입하고
실제 제품 코드와 합성 PCM을 실행한다. 동결 실행에서도 같은 경계를 검사한다.
최초 구현의 근거는 `reports/bridge-live/`, 이번 품질·수명주기 재검토의 최신 결과와
build/source/EXE 지문은 `status.md`와 `reports/system-quality-review/`에 기록한다.
실제 USB 출력, controller 체감, 재연결, 물리 정지, Windows mixer 영향은 미검증이다.
