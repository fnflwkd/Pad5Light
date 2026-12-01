# 세 출력의 처리 품질과 동등성 재검토

2026-12-01. 기준은 현재 통합 제품의 실제 호출 경로와 Studio
`76b2e0a762a6b0d73a9d512a68e2282fb29207cb`, Bridge
`ba839b5104ffb775a4f20a3f5426be98b387c1a8`, WDL
`afc0f78dca4a1743a948839ac75f4d7059d739c3`다. 완료된 계수·Gate·파형·WDL
조사를 반복하지 않고 보존 보고서의 DSP 소스 지문과 현재 기본설정·운영 연결을 대조했다.

**Bridge의 PC 파형은 같은 입력·설정에서 Studio 유래 호스트 기준을 유지한다.
XInput은 그 파형을 만드는 단계까지 공유하지만, 물리 모터 차이를 제외해도 최종 출력은
Studio와 동등하지 않다.** XInput의 현재 소프트웨어 정책 자체가 파형·좌우 정보를 하나의
에너지 강도로 줄인 뒤 두 모터에 고정 비율로 배분하기 때문이다. 현재의 모델별 보정·체감
동등성을 입증한 자료는 없다. 아래의 수치 일치를 USB/BT·실기 체감 일치로 확대하지 않는다.

## 실제 호출 경로

```text
DS5Light
  audio.Engine → 기존 캡처 / ChannelMixer / StreamingStereoResampler
  → OutputProcessor(PC 억제, PCM16) → [L,R,L,R] 4ch48k PCM16
  → Studio firmware: 분석/Gate → 90Hz·tanh → Mix/Replace/native → AA
  → WDL 48k→3k → int8 → firmware/BT → DualSense

DS5BridgeLight
  CaptureSession → 같은 채널 처리 / 같은 StreamingStereoResampler
  → BridgePipeline → StudioPipeline(PC 억제, PCM16, 분석/Gate, 파형, AA)
  → 추가 PCM16 [0,0,hL,hR] → Windows render → Bridge raw rear 경로
  → WDL 48k→3k → int8 → firmware/BT → DualSense

XInputLight
  CaptureSession → 같은 채널 처리 / 같은 StreamingStereoResampler
  → HapticsPipeline → 같은 StudioPipeline
  → MotorAdapter(좌우 평균제곱 에너지, 20ms 평활, 마지막 샘플 강도)
  → 기본 master0.75 / low1.0 / high0.5 → 10ms 주기 WORD 출력
```

Bridge는 XInput의 모터 강도를 역변환하지 않는다. Studio PC 경로에 PC Studio DSP를
추가하지도 않는다. Bridge firmware의 reactive DSP OFF·gain100·Quiet OFF 및 다른 출력
중지 조건을 만족해야 중복 DSP/추가 gain을 피할 수 있다. 현재 observer는 이 중 공식
report에 있는 상태만 읽는다. 전체 reactive/session/suppress 상태는 매 시작의 사용자
확인이며 장치가 반환한 완전한 중립 ACK가 아니다.

## 같은 부분, 의도한 차이, 결함, 미검증

| 경계 | 판정 | 확인 근거와 실제 영향 |
|---|---|---|
| 입력 캡처·채널 합산 | 구현 재사용 | `xinput_capture.CaptureSession`이 기존 `ChannelMixer`와 공통 streaming resampler를 호출한다. Studio 실제 namespace에도 같은 resampler를 연결했다. 게임별 캡처의 OS 조건은 그대로다. 캡처 원천·레이아웃·설정이 같아야 비교할 수 있다. |
| PC 억제·PCM16 경계 | 같은 처리 | 현재 `audio.OutputProcessor`와 `StudioPipeline`의 PC 출력이 합성 입력에서 exact. 패킷과 내부240프레임 통계 경계를 유지한다. 임의로 더 작은 패킷을 넣어도 같은 결과라는 뜻은 아니다. |
| Studio 분석·Gate·gain·파형·AA | 호스트 수치 기준에서 같은 처리 | 현재 기본설정을 기존 독립 Python 분석/Gate와 원문 표현식 기반 파형 DLL에 비교해 비트 일치. `I/200`의1.5승은 설정 Intensity에만 적용한다. 90Hz carrier 이후 `tanh`, Mix 추가 제한 순서를 보존한다. |
| 실제 Studio 장치 설정 | 미검증 | PC 기본값은 제공 프로필과 대응한다. 사용자의 Studio RAM 설정을 읽어 같은 값이라고 확인한 결과는 없다. 동글 현재 설정과 PC 기본값이 다르면 같은 품질 비교가 아니다. |
| Studio Mix/native/Replace | 의미 유지, 범위 조건 | native0인 Mix도 `derived/(1+abs(derived))`라 Replace보다 작다. 두 PC 출력의 native PCM은 PC 처리된 원본 오디오이며 새 게임 진동 입력이 아니다. Native only는 전체 정지가 아니다. |
| 게임 기본 진동·trigger·speaker 공존 | 미구현/별도 범위 | Studio 원본의 converted rumble60/160Hz, HID/trigger·speaker 경로 전체를 PC에 이식하지 않았다. XInput·Bridge에 같은 공존 기능이 있다고 표시하면 안 된다. Bridge 실제 경로는 다른 출력 중지 조건의 audio-only다. |
| Bridge PCM16 패킹 | 의도한 추가 양자화 | 앞 두 채널0, 뒤 hL/hR, rint/ties-even·saturate. 현재6사례의 관측 최대차는1/65536. 과거 극값 포함 검사 최대는1/32768. 이것은 별도 USB 입력 경계다. |
| Bridge 48k→3k·int8 | 기존 오프라인 근거에서 조건부 일치 | 같은 PCM16·gain1·reactive OFF 입력이면 고정 WDL/downstream exact. Studio의 원래 float 파형과 비교하면 추가 PCM16 때문에 과거 fixture에서349/34,560 sample values가 달랐고 최대1 int8 code였다. 일반 허용오차나 체감 통과 기준이 아니다. |
| AA | 원문 설정 의미 유지 | 1/OFF, 2/단일 pole0.27, 3/2pole0.157. 원문 자체가 촉감과 fold-back의 절충이며 이상적인 brick-wall AA가 아니다. Bridge firmware에서 이 필터를 다시 실행하지 않는다. |
| XInput 에너지 변환 | 의도한 소프트웨어 정보 소실 | 좌우 swap·전체 부호 반전·같은 샘플 에너지의 서로 다른 파형이 같은 두 모터 값으로 귀결된다. 모터 물리 응답 전에 이미 발생한다. 음원 저역/고역을 각각 두 모터로 보내는 정책이 아니다. |
| XInput 시간 응답·강도 | 독립 실험 정책 | 에너지20ms·curve1·master0.75·low1/high0.5·update10ms·stale150ms. 한 강도에서 두 값을 만들며 실제 APEX/VADER 보정이 아니다. 파형48k 전체의 에너지를 계산하고 Studio의3k/int8/BT 후 파형은 계산하지 않는다. |
| XInput 패킷/출력 샘플링 | 의도한 손실, 실기 미검증 | 샘플별 에너지 상태는 연결되지만 API는 캡처 패킷 마지막의 강도 하나만 반환한다. 출력 worker는 최신 요청 하나를 일정 주기로 보낸다. 패킷 내부 파형이나 모든 중간 요청을 전달하는 구조가 아니다. |
| 비48k 입력 resampler | 확인된 공통 결함 수정 | 원본 packet-local 함수의44.1k480→522프레임 반올림은1000패킷에9.354ms 길이 부족을 만들었다. 세 운영 경로에 정수 위상·이전1프레임을 보존하는 공통 선형 resampler를 연결했다. 현재522/523프레임으로 누적 길이를 보정하며 한 입력 샘플 미만의 보간 대기만 남긴다. 48k byte identity와 캡처 패킷/PC통계 호출 경계는 유지한다. |
| 세션 상태 초기화 | 명시한 정책 차이 | PC 두 출력은 새 세션에 새 Processor/Studio/모터 상태를 만든다. Studio firmware 지역 static DSP 상태는 원문 `audio_init`에서 전부 리셋되는 구조가 아니다. 재시작 transient까지 무조건 같다고 주장할 수 없다. |
| 계수/libm/Pico 산술 | 남아 있는 수치 경계 | canonical 계수의 동일 처리식은 exact. 과거 raw-host expf의6개 cutoff에서2^-24 차이가 있었다. 실제 Pico libm·compiler 산술과의 비트 일치는 미검증이다. |
| Windows·firmware·실제 장치 전달 | 실기 미검증 | shared mixer/APO/volume, USB/BT 큐·지연·drop, 장시간 drift, firmware tail·물리 무진동 ACK, 실제 체감 비교를 이번 오프라인 검사로 통과시키지 않는다. |

확인한 현재 Studio DSP 수식·기본값 연결에서 새 결함은 발견하지 않았다. 기존의 의도적
모터 정책을 새 주파수 분리·모델 보정으로 임의 교체하지 않았다. 공통 입력 resampler의
비48k 길이 누적 결함은 별도로 수정하고 Studio 운영 경로까지 같은 경계로 연결했다.
운영 worker의 대기/관찰 지연과 GUI 실제 적용 상태는 별도의 시스템 검토 대상으로
전달했다. 이 문서의 DSP 통과가 그 runtime 검사의 통과를 대신하지 않는다.

## 기본값과 소프트웨어 손실의 구체적 크기

현재 두 PC 출력의 기본 Studio 설정은 제공
`studio-presets/Audio-Haptics.profile.json`과 다음처럼 대응한다.

| 설정 | 현재 기본값 |
|---|---|
| Mode / native contribution / native filter | Mix / 0 / ON |
| LPF / slope / Envelope smooth | 80Hz / 24dB 상당4pole / 30 |
| Split crossover / low / high | 50Hz / 100 / 40 |
| Gate / Intensity / Haptics gain / AA | 25 / 100 / float32≈1.3 / 2 |

프로필의 H JSON은 `1.2999999523162842`, Python 설정은 `1.3`이지만 DLL 경계의
float32 비트는 같다. Intensity125 또는 Intensity80이라는 제품 기본값은 이 경로에 없다.
`80`은 LPF cutoff다. 이 프로필은 사용자 장치의 현재 설정을 읽은 결과가 아니다.

XInput 기본 정책에서 양쪽 파형이0에서1로 계단 상승하면20ms 뒤 요청은
low=`0.59629507321549`, high=`0.298147536607745`다. 독립식
`0.75 * sqrt(1-exp(-1))`와 일치했다. 에너지의 시간상수20ms와 진폭의 응답을 같은
것으로 설명하면 안 된다. 입력이 사라진 뒤 에너지 지수 감쇠의 제곱근을 취하므로
모터 강도 쪽 감쇠 시간상수는40ms다(입력 만료에 의한 전체 정지와 별개).

합성 파형 `(ramp,0)`과 `(0,ramp)`의 모터 요청은 정확히 같다. 전체 파형의 부호를
뒤집어도 같다. 일정한+0.5와 샘플마다±0.5가 교대하는 신호도 제곱 에너지가 같아서
같은 요청이 나온다. 이는 입력 음악이 같다는 가정이 아니라 `MotorAdapter`가 보존하지
않는 정보를 확인하는 검사다. 두 WORD API 자체는 독립 저/고주파 모터 값을 받는다.
현재 하나의 강도로 축약하는 것은 앱의 실험 정책이며 Windows API가 강제하는 선택이
아니다. [Microsoft XINPUT_VIBRATION](https://learn.microsoft.com/en-us/windows/win32/api/xinput/ns-xinput-xinput_vibration)

## 이번 실제 자동 검증

```powershell
.\.venv\Scripts\python.exe scripts/audit_system_quality.py
# 전체 QA와 같이 APPDATA/LOCALAPPDATA를 격리한 새 프로세스에서:
.\.venv\Scripts\python.exe -m unittest test_system_quality -v
.\.venv\Scripts\python.exe -m unittest test_input_resampler test_xinput_capture test_engine_pcm_matrix test_bridge_capture_integration -q
```

`reports/system-quality/dsp-quality.json`에 이번 소스/DLL/참조 지문과 결과를 기록했다.
실행기는 제품 모듈 import 전에 설정 경로를 임시 폴더로 격리한다. 장치·캡처·모터 I/O,
네트워크 전송, 새 DLL 빌드, 성능/실시간 benchmark를 하지 않는다.

- 새 **7개 검사 통과**. 현재 기본설정 독립 oracle7패킷·2,938프레임에서 PC PCM16,
  분석/Gate·파형·상태 exact, 독립 scalar 모터 결과 차이0.
- 현재 제품의 Mode0/1/2 × PC필터 ON/OFF **6사례·17,280프레임**에서 DS5 PC PCM과
  두 PC 출력의 공통 분석/파형 exact, 각 패킷의 분석/파형 DSP 각각1회 실행 확인.
- Bridge 앞 채널0과 추가PCM16 경계, XInput의 stereo/부호/파형 축약, 에너지 상태의
  블록 연결, 기본 시간 응답을 검사했다. 물리 모터 모델은 사용하지 않았다.
- 32k/44.1k/48k/96k 입력의 변경 전후 프레임 수를 대조했다. 44.1k480프레임
  1000패킷은 기존522,000 대신522,448프레임을 출력한다. 이상적인 연속 길이는
  522,448.9796프레임이며 남은0.9796프레임/0.020408ms는 다음 입력 샘플을 기다리는
  경계다. 패킷 수에 비례하는 drift가 아니다. 실제 underflow를 측정한 결과는 아니다.
- 기존 `reports/bridge-implementation/numeric-latest.json`의36사례와8설정전환
  총284,160프레임, `reports/xinput-build/chain-latest.json`,
  `reports/studio-coefficients/latest.json`은 관련 DSP 소스 지문을 다시 대조해 재사용했다.
  이번 새 실행 횟수에 과거 사례를 더하지 않는다.

### 공통 입력 resampler 수정과 회귀 경계

새 `input_resampler.StreamingStereoResampler`는 선형 보간을 유지하면서 출력 샘플k의
입력 위치를 `k * source_rate / target_rate`로 계산한다. 위상·누적 프레임은 정수로
보존하고 이전 입력의 마지막1프레임만 넘긴다. 아직 도착하지 않은 샘플은 외삽하지
않으며 종료 때 오래된 tail을 새 세션으로 밀어 넣지 않는다. 새 AA 필터·polyphase
품질 정책은 추가하지 않았다. 따라서 고주파의 downsample alias 억제 한계는 남아 있다.

`vendor/ds5audio_original.py` 원문 함수는 보존했다. `audio.Engine`의 실제 AST 실행
namespace만 세션별 wrapper로 교체하고, 입력 stream 생성 때마다 reset한다.
`CaptureSession`도 open마다 새 resampler를 만든다. 같은 객체에서 source/target rate가
바뀌면 명시적 reset 전에는 오류다. 48k→48k는 입력 bytes를 그대로 반환한다.

각480프레임 capture read를 그대로 한 번 변환하고 그 결과를 한 번 PC 처리에 넘긴다.
PC 내부240프레임 slicing·블록 통계 수식은 변경하지 않았다. 44.1k의 패킷 결과는
522/523프레임이므로 마지막 PC slice가42/43프레임이 되는 것은 누락 샘플과 시간축
수정의 의도된 결과다. 임의로480프레임씩 다시 모아 필터 통계 경계를 바꾸지 않았다.
96k도 기존 패킷 양끝을 늘리던 linspace 대신 연속한 정확한2:1 위치를 사용한다.
변경된 비48k PCM을 과거 원문과 비트 일치한다고 기록하지 않는다.

경계 보간이 이전 패킷의 마지막 샘플을 쓰면 `CapturePacket.captured_at`에는 이전과
현재의 **원래 QPC 중 더 이른 값**을 넣는다. 현재 시간으로 재표시하거나 샘플 시각을
추정해서 더하지 않는다. 다음 패킷에는 직전 원QPC만 보존하여 최초 시각을 영구히
전파하지 않는다. 이 보수적인 만료 시각은 실제 첫 출력 샘플보다 한 캡처 패킷만큼
이를 수 있지만 늦은 입력의 유효기간을 늘리지 않는다. 48k QPC 경로는 그대로다.

독립 `Fraction` 보간 oracle에32k/44.1k/48k/96k/192k 전체·1/17/239/480프레임 등
임의 분할을 비교해 바이트 일치했다. 경계 보간·1000패킷 누적 길이·empty/짧은 조각·
48k identity·reset·형식 변경·invalid 입력 시 상태 보존과 실제 Studio namespace의
capture reopen reset을 검사했다. 가짜 capture의 원QPC·채널 처리, 실제 Engine
36조합, Bridge capture 연결까지 포함한 대상 검사 **76개 통과**(첫 실행4.250초).
여기에는 기존 회귀가 포함되므로 새7개 검사와 전체 QA의 합계에 중복 가산하지 않는다.

원문 근거는 보존된 `tests/reference/studio/audio.cpp.upstream` 및
[Studio 고정 audio.cpp](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp),
[Bridge 고정 audio.cpp](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/audio.cpp)다.
기존 세부 근거는 [Studio runtime](studio-runtime.md),
[계수 정책](studio-coefficient-policy.md), [gain 경계](studio-gain-boundary.md),
[Bridge 처리 검증](bridge-implementation.md), [실제 Bridge transport](bridge-live-transport.md)를 따른다.

## 함께 수정한 시스템·전환 문제

| 발견한 문제 | 수정과 검증 경계 |
|---|---|
| Bridge PCM worker가 주기적 WinUSB/CoreAudio 조회를 기다림 | 전용 감시 스레드가 조회하며 PCM은 완료 시각·오류 캐시만 읽는다. 오래된 관찰은 출력 차단, 감시 종료 미확인 시 control owner 유지. 실제 OS write 직전 원QPC·취소를 재확인한다. |
| 성공한 Bridge PCM 처리 뒤에도 매번5ms 대기 | 입력이 없는 step에서만 대기한다. 가짜 backend로 연속 패킷·취소·no-input expiry를 검증했다. 실시간 성능 확보를 의미하지 않는다. |
| 내부 정리 실패를 wrapper가 곧바로 재시도하여 성공으로 덮음 | Studio/XInput wrapper와 CaptureSession 초기화 경계가 최초 실패를 먼저 보고한다. 자원이 나중에 해제됐어도 실패를 숨기지 않고 명시적 전체 정지에서 재확인한다. |
| 정지 중 늦은 XInput capture read가 추가 DSP 수행 | read 직후 취소/lease를 확인한다. 출력 전 검사와 원QPC도 유지한다. 열거 PortAudio 정리 실패는 기존 registry와 전환 barrier에 보존한다. |
| 명시적 전환의 설정 저장 실패 후 이전 출력 계속 실행 | 기존 오류 barrier로 이전 owner를 정리하고 새 시작을 막는다. 일반 저장의 활성 snapshot 보존은 유지한다. |
| Bridge/XInput 표시가 저장된 Studio 대상·캡처 대기를 표시 | 실제 선택과 활성 출력으로 표시한다. 외부 출력 중 공통 controls의 실제 invoke도 설정을 바꾸지 못하는지 검사했다. |
| 이름을 바꾼 Studio 출력의 자기 재캡처 | RuntimeGuard가 입력/출력 endpoint ID를 양방향 open 경계에서 비교한다. 출력 stream이 열리기 전에 차단한다. |
| 명시적 Studio 입력의 초기 PortAudio index 재사용 | 최초 선택의 endpoint·이름·형식을 snapshot하고 실제 input open 전에 대조한다. 기존 AUTO 초기 probe/smartscan 의미는 유지한다. |

GUI 대상73개, Bridge/runtime205개, 마지막 Studio 정리 보완35개, Studio 입력 보호144개를
각각 실행했다. 이들은 겹치는 대상 검사이며 합산하지 않는다. 초기 수정 중 지문이 달라진
검사는 최종 전체 QA를 대신하지 않는다. 최신 전체 QA·동결 EXE·패키지 결과는
[status.md](../status.md)와 `reports/system-quality-review/build-final/`에 기록한다.
설정 파일은 새 테스트 프로세스의 APPDATA/LOCALAPPDATA를 격리했고 실제 장치 출력은
수행하지 않았다. 설정 왕복·원본 복원, 세 출력6방향, 초기화 중 정지, 늦은 요청, 오류와
정리 재시도, 기존 Studio/XInput 기능은 기존 통합 전체 QA에 함께 포함한다.

2026-12-02 최종 실행: **1,936개 통과**(unittest290.605초, wrapper292.737초),
검사 전후 소스 지문 일치. 첫 전체 실행의 가짜 엔진 필드 누락2건은 fixture를 보완했고,
게임별 helper의 최초 close 실패도 같은 호출의 복구 성공으로 숨기지 않도록 수정했다.
첫 실행 증거는 build-first에 보존했다. 동결 EXE의 실제 Tk640×400·6방향 전환,
새 resampler와 Bridge 감시/만료/정리 경계가 모두 통과했다.97개 앱 모듈과1,133개
동결 파일의 코드·DLL/helper/vendor/default 대응을 확인했다. 현재 공식 Bridge interface
열거는0개였고 stream/control handle을 열거나 firmware 설정을 쓰지 않았다.
