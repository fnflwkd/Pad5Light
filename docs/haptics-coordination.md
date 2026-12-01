# 오디오·게임 진동·트리거의 계약과 출력 소유권

2026-12-01 (Asia/Seoul). 기준은 DS5Light `da5a9d8`와 기존 미커밋 XInputLight 작업 트리다. **독립 오프라인 상태 관리에 기존 DSP의 실제 모터 계산 결과를 연결했다.** `haptic_session.py`·`audio_haptics_adapter.py`와 오프라인 검증 경로는 GUI·실제 XInput·Flydigi 전용 통신에 연결하지 않는다. 게임 입력 획득, 트리거 명령 바이트, 드라이버·후킹·가상 장치 설치는 추가하지 않는다. 실행 결과는 루트 [status.md](../status.md)에 기록한다.

## 실제 구현과 이번 경계

| 경로 | 확인한 구현과 범위 |
|---|---|
| 기존 XInputLight | `xinput_app` → `XInputEngine` → `CaptureSession` → `HapticsPipeline` → `RumbleOutput`. 오디오만으로 몸체 두 모터를 출력한다. |
| 기존 공통 오디오 | 기존 채널 처리·리샘플링 → 48kHz int16 stereo → PC 억제 → int16 경계 → Studio 분석·파형 → `MotorAdapter`의 정규화 저/고주파 모터 강도. 이 순서와 Python/C++ 독립 비교는 유지한다. |
| 기존 DS5Light Xbox 모드 | `xbox_input.XboxInput` → `XboxBackend.set_feedback()` → ViGEm 가상 X360 알림 → `xbox_rumble.Rumble` → Studio USB. 실제 게임 진동 수신 운영 코드지만 Studio 전용이며 XInputLight에 연결되지 않았다. |
| 오프라인 상태 관리 | 별도 오디오/게임 모터 요청·트리거 요청, 출처/대상/세대 검사, 독립 상태, 혼합, 정지·정리·재시도와 모의 sink 호출. 모의 입력은 실제 게임 출력이라고 표시하지 않는다. |
| 오프라인 오디오 연결 | `AudioHapticsAdapter`가 기존 `HapticsPipeline` 인스턴스를 재사용해 합성 PCM을 처리하고 결과·원래 캡처 시각을 오디오 `Request`로 전달한다. 게임/트리거와 모든 장치 출력은 모의다. |
| 가짜 캡처 수명주기 | `CaptureHapticsEngine`이 주입된 open/read/close와 기존 어댑터·세션을 연결한다. 정체/오디오 오류 격리, 전체 정지, 실패 소유권·늦은 입력 보호는 [별도 문서](capture-haptics-lifecycle.md) 참조. 실제 GUI/캡처 스레드는 미통합이다. |
| 후속 통합 제안 | 실제 캡처 수명주기, 게임 입력 adapter·검증된 모델별 출력 adapter를 연결한다. 실제 런타임 연결·갱신 주기·동시성 구조는 이번에 확정하지 않는다. |

오프라인 API는 `Binding`, `SourceHandle`, `Request`, `Motors`, `Triggers`/`Effect`, `Capabilities`와 `HapticSession`이다. `MixFrame`은 입력과 다른 출력 타입이다. `Sink.body()`·`triggers()`·`release_triggers()`는 논리 호출 계약이며 장치 보고서가 아니다. 호출자는 `start()` → `open_source()` → `submit()`/`tick()` → `stop()` 순서를 관리하고 정리 실패 시 `retry_cleanup()`한다. 이 순차 API의 다른 스레드 호출이나 sink 재진입은 거부한다.

```mermaid
flowchart LR
  subgraph Live["기존 실행기: 유지"]
    C["캡처·채널 처리·리샘플링"] --> P["HapticsPipeline"]
    P --> X["RumbleOutput → XInput"]
  end
  subgraph Offline["이번 오프라인 연결"]
    PCM["합성 int16 stereo PCM"] --> A["AudioHapticsAdapter: 기존 HapticsPipeline 재사용"]
    A -->|"모터 요청 · 캡처 시각 · 만료"| Q["HapticSession: 혼합·세대·전체 정지"]
    G["모의 게임 요청 · 상태 유지"] --> Q
    T["모의 트리거 요청 · 별도 상태"] --> Q
    Q --> O["단일 모의 sink: 몸체 설정/0 · 트리거 설정/해제"]
  end
```

두 경로는 별도 실행이며 같은 물리 모터에 동시에 쓰지 않는다. `replay_haptics.py`는 종전의 합성 강도만 사용하고, `verify_audio_haptics_link.py`는 합성 PCM으로 실제 기존 DSP를 실행한다. 향후 통합 시 현재 `RumbleOutput`과 새 장치 adapter가 같은 모터를 각각 쓰게 하지 않는다. 하나의 출력 소유자가 몸체·트리거 전송을 조정해야 한다.

PCM·분석 Envelope·signed 파형·0..1 모터 강도는 서로 다른 데이터다. 오디오 L/R은 모터 저/고주파가 아니다. PC bypass는 Studio OFF가 아니며 Studio Mix/Replace/Native 의미도 그대로 유지한다. 새 모터 혼합은 Studio Mix와 별개이며 90Hz 샘플을 XInput 값으로 전달하지 않는다. 세부 보존 경계는 [studio-runtime.md](studio-runtime.md), [studio-gain-boundary.md](studio-gain-boundary.md) 참조.

### 오디오 연결 API와 실패 경계

실행 중인 `HapticSession`에 `AudioHapticsAdapter(session, controls=..., studio=..., motors=...)`를 만들면 AUDIO_PIPELINE 출처의 새 오디오 핸들과 새 `HapticsPipeline`을 소유한다. `process(pcm, sequence=..., captured_at=..., sample_rate=48000)`는 기존 채널 처리/리샘플링 이후 형식인 int16 stereo만 처리한다. 캡처 장치를 열거나 리샘플러·DSP를 중복 구현하지 않는다. 기존 `MotorSettings.stale_ms`에서 원래 캡처 시각 기준 만료를 계산하며 처리 완료 시각으로 갱신하지 않는다.

`HapticSession.check_request()`는 `submit()`과 같은 검사식을 사용하지만 입력 상태·순번을 변경하지 않는다. 어댑터는 이를 DSP 전에 호출해 stale/future/역순/이전 핸들 PCM이 필터 상태를 바꾸지 못하게 하고, 처리 후에는 원래 핸들과 만료를 보존한 실제 결과를 `submit()`으로 재검사한다. 사전 거부는 `AudioSubmission.request=None`, `processed=False`이며 검사에 쓴 0 값을 실제 오디오 결과로 노출하지 않는다. 처리 후 거부된 결과는 반환되더라도 admission이 수락을 뜻하지 않으므로 출력으로 재제출하지 않는다.

잘못된 PCM·형식·DSP 오류는 해당 어댑터의 고정 핸들만 종료하고 원래 예외를 전달한다. 생성 실패도 새로 연 오디오 소스만 종료한다. 정상 게임/트리거는 다음 tick에 계속 유지된다. `close()`도 오디오만 끝내며 전체 정지는 호출자의 `session.stop()` 책임이다. 지연된 이전 처리의 성공·실패가 새 오디오 핸들을 획득하거나 종료하지 않는다. 명시적인 새 어댑터는 새 DSP 상태에서 시작한다. 단순 만료 뒤 같은 어댑터의 유효 패킷은 기존 DSP 상태에서 계속되며, 건너뛴 패킷의 DSP 계산은 보충하지 않는다.

검증 시 가짜 시계는 요청 수명주기에 사용한다. 기존 PC 처리 내부의 `perf_counter`와 정상 모드 DSP 수식을 변경하지 않았다. 처리 중 stop/restart/소스 교체는 주입한 처리 콜백으로 재현하며 실제 다중 스레드의 지연·경합 검증은 아니다. 실제 출력 반영은 여전히 호출자의 tick이고 어댑터가 sink를 직접 호출하지 않는다.

## 데이터와 시간 계약

오프라인 조정자는 호출자가 제공하는 단조 증가 시각으로 순차 실행한다. 새 스레드·벽시계·장치 탐색을 만들지 않는다. 실제 연결 시 기존 `time.perf_counter()`/QPC 초와 동일 epoch를 사용해야 한다. 기존 helper 패킷의 같은 capture 시각을 분할 패킷마다 갱신하지 않는 보호도 유지한다.

| 구분 | 의미 |
|---|---|
| 경로 바인딩 | 대상 게임, 논리 컨트롤러, 불투명 물리 장치 ID, 연결 세대, 현재 슬롯을 함께 지정한다. 문자열 ID는 모의 계약이며 실제 장치 식별을 구현한 것이 아니다. 슬롯 번호만으로 동일 장치를 판단하지 않는다. |
| 요청 출처 | 오디오·게임·트리거를 구분하고 소스 핸들에 세션·소스 세대를 묶는다. 중재가 만든 최종 출력을 입력으로 등록하지 않는다. 실제 입력 adapter는 관측 위치가 최종 출력 이전임을 별도 입증해야 한다. |
| 순서·시각 | 소스별 증가 순번과 같은 clock 기준 시각을 검사한다. 역순·미래 요청, 다른 세션·대상·연결 세대는 수락하지 않는다. |
| 모터 요청 | 유한한 정규화 저/고주파 강도 0..1. PCM·물리 힘·주파수 명령이 아니다. 출처별 활성 상태와 배율은 독립적이다. |
| 오디오 유효기간 | 연속 입력의 원래 시각에서 만료한다. stale 오디오만 혼합에서 제외하며 정상 게임 입력을 함께 종료하지 않는다. 실기 만료값의 최적화는 별도다. |
| 게임 명령 | 만료를 지정하지 않으면 다음 명령·명시적 0·소스 종료·비활성화·전체 정지까지 유지한다. 값이 바뀌지 않는 동안 주기 재전송을 요구하지 않는다. 선택적인 만료는 요청자가 명시해야 하며 오디오 TTL을 상속하지 않는다. 입력 adapter의 건강 상태/종료 신호는 별도 필요하다. |
| 트리거 요청 | 전송 형식과 분리한 논리 효과이며 기본은 유지, 명시적 만료도 가능하다. 몸체 0을 트리거 해제로 간주하지 않는다. 효과와 별도 release capability를 모두 확인하며 미지원과 미확인을 구분해 거부한다. |

명시적 0은 유효한 요청이다. 입력 없음, 오래됨, 소스 종료, 기능 비활성화, 장치 연결 해제는 서로 다른 상태다. 소스 종료나 비활성화 뒤 과거 값을 자동 복구하지 않으며 새 유효 요청과 세대가 필요하다. `open_source()`도 그 소스의 이전 상태를 폐기한다. 전체 정지는 모든 소스 핸들을 무효화한다. 지연 도착한 요청으로 다시 시작하지 않는다.

`submit()`은 요청 수락/거부를 반환하며 실제 sink 호출은 `tick()`에서 수행한다. 소스 종료·만료·배율 변경도 다음 tick에 출력으로 반영된다. 반대로 전체 `stop()`은 요청을 먼저 무효화하고 소유한 출력의 정리를 동기적으로 시도한다. 역순·미래·미지원 요청을 거부할 때 기존 유효 상태는 유지되므로 트리거를 멈추려면 유효한 해제 요청 또는 stop이 필요하다. 일정 간격 tick 실행과 입력 adapter의 건강 감시는 향후 런타임 책임이며 이 모듈에는 watchdog 스레드가 없다.

게임 세션의 실제 식별은 PID 하나보다 강한 근거가 필요하다. `Binding.target_game`은 설정된 대상이며 실제 요청을 보낸 프로세스가 확인됐다는 뜻이 아니다. 기존 ViGEm callback에는 게임 PID가 없으므로 출처 귀속의 한계를 표시해야 한다. 논리 컨트롤러와 출력 장치의 대응도 adapter가 확인해야 한다. XInput 슬롯 재사용·재연결·모드 변경은 새 연결 세대와 명시적 바인딩을 요구하는 사건으로 취급한다. 이번 모의 ID 검사는 이 탐색·대응 절차를 대신하지 않는다.

## 혼합과 트리거 정책

모터마다 오디오 `a`, 게임 `g`와 독립 배율 `A`, `G`에 대해 두 후보를 비교한다.

| 정책 | 식 | 확인할 손실 |
|---|---|---|
| 합산 후 제한 | `min(1, A*a + G*g)` | 합산 강도를 보존하지만 상한에서 작은 변화가 사라진다. |
| 최대값 | `min(1, max(A*a, G*g))` | 과도한 합산을 줄이지만 강한 입력 아래 약한 효과가 사라진다. |

이번 배율은 각각 0..1 감쇠이고 정책은 생성 시 명시한다. 실험 입력이며 최종 모터 보정값이 아니다. `MixFrame.unclipped`·`saturated`로 제한 전 값과 포화를 관찰한다. 만료·명시적 0·비활성화 전환의 출력 차이를 모의 재생으로 확인한다. 이번 경계에서 새 평활·체감 곡선을 임의 추가하지 않는다. 기존 `MotorAdapter`의 에너지 평활은 기존 경로에 남는다.

트리거는 사용자 고정 프리셋, 오디오/몸체 연동, 게임 효과·상황 입력을 출처로 구별한다. 논리 `RESISTANCE`·`RECOIL`은 0..1 요청 강도를 가진 프리셋 의도이며 물리 힘·반동 파형·타이밍은 정하지 않았다. 이번 모의 효과 요청은 장치가 효과를 수용한다거나 게임 상황에 적응한다는 증거가 아니다. 게임 상황 기반 효과에는 별도 게임 정보·효과 입력이 필요하다. 모델 capability가 모르는 효과는 지원으로 승격하지 않고 거부하며, 대체 효과 정책은 아직 선택하지 않는다.

## 출력 소유권과 종료

논리 몸체·트리거 상태는 한 조정자 아래 독립적이다. tick은 변경된 값만 전송한다. 전체 정지·출력 실패는 새 요청 수락을 막고, 소유한 live/unknown 몸체에는 0, 트리거에는 별도 해제를 시도한다. 한쪽 정리 실패로 다른 쪽 정리를 건너뛰지 않는다. 실패한 소유권과 미확인 상태를 보존하며 재시도 완료 전 새 출력을 시작하지 않는다. 성공한 호출은 모의 sink가 수락한 사실일 뿐 실제 모터 정지 증명이 아니다.

연결이 없다는 확인은 0/해제 전달 성공과 다르다. 연결 해제 후에는 옛 슬롯으로 정리 명령을 재전송하지 않는다. 다른 패드가 그 슬롯을 재사용했을 수 있기 때문이다. 새 연결은 새 세대로 명시적으로 바인딩하고 이전 요청을 재생하지 않는다. 실제 adapter는 동일 연결의 일반 I/O 오류와 확인된 endpoint 부재를 구별해야 한다.

현재 오디오 엔진의 stop/arm 직렬화, 종료 중 재시작 거부, 늦은 DSP 재출력 차단, stale/future/역순 보호, 실패한 capture/output 소유권 보존은 변경하지 않는다. 기존 `RumbleOutput`의 오디오 TTL에 지속형 게임/트리거 요청을 그대로 넣는 방식은 사용하지 않는다. 실제 다중 입력 통합은 이런 보호를 유지하는 출력 adapter 설계가 완료된 뒤 별도로 검토한다.

## 게임 진동 입력 후보와 재사용

`XInputGetState`가 반환하는 `XINPUT_STATE`는 패킷 번호와 게임패드 입력 상태이며 게임의 출력 진동이 아니다. 몸체 출력은 별도 `XInputSetState` 호출이다. [Microsoft 입력 구조체](https://learn.microsoft.com/en-us/windows/win32/api/xinput/ns-xinput-xinput_state), [출력 API](https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputsetstate).

기존 ViGEm 경로는 가상 패드를 대상으로 게임이 보낸 진동 callback을 받으며, `xbox_rumble.Rumble`은 값 변경을 보존하고 Studio 전송에 필요한 heartbeat를 자체 생성한다. 이 지속 상태·종료/실패 처리 방식은 재사용 후보지만 Studio 보고서·HID 장치 확인·숨김/리맵 정책을 Flydigi에 그대로 적용하지 않는다. callback의 0..255 값을 정규화하더라도 입력 자체의 해상도가 늘지는 않는다. `core.RumbleStateProvider`는 미지원 placeholder이므로 입력 취득 근거가 아니다.

| 후보 | 관측 위치와 지원 경계 | 의존성·지연·배포 측면의 판단 |
|---|---|---|
| 가상 X360 경유 | 게임이 선택한 가상 컨트롤러의 출력 알림. 이 저장소의 `XboxBackend`가 재사용 후보다. 해당 가상 장치를 사용하는 요청만 받고 게임 PID 귀속은 별도로 해결해야 한다. | 원본 패드 입력 전달·중복 입력 방지·논리/물리 대응이 필요하다. 큐·callback·추가 전달 지연은 미측정이다. 기존 ViGEmBus는 종료된 프로젝트이므로 새 제품의 기본 의존성으로 자동 채택하지 않는다. [ViGEm 종료 안내](https://docs.nefarius.at/projects/ViGEm/End-of-Life/). |
| API 호출 관측 | 대상 게임 프로세스의 원래 진동 호출을 관측하는 후보. XInput 외 API·다른 프로세스·자체 장치 통신까지 포괄한다고 가정하지 않는다. | Detours는 API 계측 수단의 근거일 뿐 게임 진동 수집기가 아니다. 프로세스 접근·배포·아키텍처별 연동·게임/보호 도구 호환성과 부가 지연을 조사해야 한다. 이번에 주입·후킹하지 않는다. [Microsoft Detours](https://github.com/Microsoft/Detours/wiki/). |
| 게임/공식 연동 경로 | 게임이 명시적으로 제공하는 효과·상황 데이터 또는 지원 연동. 상황 telemetry는 원래 게임 진동 명령과 다르다. 적용 대상 게임별로 입력·종료 의미를 확인한다. | 직접 연동이 없는 게임을 지원한다고 확대할 수 없다. GameInput의 입력/장치 callback 목록과 `SetRumbleState` 출력 API도 타 프로세스의 출력 구독 API 근거가 아니다. [GameInput callback](https://learn.microsoft.com/en-us/gaming/gdk/docs/features/common/input/advanced/input-callbacks?view=gdk-2610), [SetRumbleState](https://learn.microsoft.com/en-us/gaming/gdk/docs/reference/input/gameinput/interfaces/igameinputdevice/methods/igameinputdevice_setrumblestate?view=gdk-2604). |

위 자료는 2026-12-01 확인했다. 실제 입력 방식은 이번에 선택하지 않는다. 어느 후보도 모의 입력 통과만으로 게임 지원을 주장할 수 없다. 최종 혼합 출력을 원본 요청처럼 재수집하는 경로는 거부한다. 가상 경로는 수신 가상 대상과 물리 출력을 분리하고, API 관측 경로라면 자체 출력 호출을 배제할 근거까지 확인해야 한다. 타입·origin 검사는 잘못된 내부 연결을 막지만 외부 관측 adapter의 출처 정확성을 보증하지 않는다.

## 모델과 Space Station 경계

APEX 5와 VADER 5 Pro의 모델 capability를 별도 취급한다. 공식 자료에서 확인한 제품 기능과 이 앱의 전송 지원을 구별한다.

| 모델 | 공식 자료의 기능 설명 | 이번 코드에서 확인되지 않은 부분 |
|---|---|---|
| APEX 5 | FORCEADAPT 트리거와 기본·레이싱·스나이퍼·반동·진동·트리거 잠금 설정. 게임 연동 adaptive 안내는 Space Station과 지원 게임을 사용한다. [공식 매뉴얼, 영문 인쇄 2쪽](https://cdn.shopify.com/s/files/1/0634/4245/2649/files/User_Manual_Apex_5.pdf?v=1779271232). | 직접 효과/해제 프로토콜, 2.4GHz 동글·펌웨어별 명령 수용, XInput 몸체와의 동시성, Space Station 인계. |
| VADER 5 Pro | FORCESWITCH의 Hall/microswitch 트리거 전환과 몸체·트리거의 네 모터 진동 설명. APEX 5의 저항 효과와 같은 기능/프로토콜이라는 근거는 아니다. [공식 제품 설명](https://shops.flydigi.com/products/vader5pro). | 전용 트리거 진동 제어/해제 형식, 동글·펌웨어별 기능 노출, 몸체와의 동시성. APEX 5 효과를 지원한다고 가정하지 않는다. |

[제조사 매뉴얼 색인](https://shops.flydigi.com/pages/flydigi-user-manual)과 위 자료는 제품 기능의 근거이며 전송 바이트의 근거가 아니다. XInput 몸체 API의 두 값이 있다는 사실도 각 동글의 응답 검증이 아니다. 실제 모델용 capability profile은 추가하지 않았다. 기본은 `UNKNOWN`이며 모의 capability만 테스트 fixture로 사용한다.

GameInput의 저/고주파 및 좌/우 트리거 진동 필드도 저항 효과 명령과 같지 않다. 두 모델이 이 API로 어떤 기능을 노출하는지는 별도 미검증이다. [Microsoft 진동 출력 계약](https://learn.microsoft.com/en-us/gaming/gdk/docs/reference/input/gameinput/interfaces/igameinputdevice/methods/igameinputdevice_setrumblestate?view=gdk-2604).

2026-12-01 사용자는 Space Station 유지가 필수가 아니며 몸체·트리거 제어 범위에서 대체도 허용한다고 결정했다. 따라서 병용과 직접 제어를 모두 조사할 수 있다. 종료·제어권 탈취·모드 변경은 기본값으로 정하지 않는다. 설정 UI·펌웨어 업데이트·매크로 복제는 범위 밖이다.

다음은 **미구현 인계 제안**이다. 병용 시 양쪽이 쓰는 몸체/트리거 범위와 설정 유지 영향을 확인하고, 충돌 없는 기능만 각 소유자에 배정한다. 직접 제어로 바꾸려면 기존 소유자의 요청 중단·해제 확인 → 바인딩/모드 재확인 → 새 소유자 활성화 순서를 검증한다. 복귀도 자체 출력 0/해제 확인 후 사용자의 기존 제어 경로를 복구해야 한다. 실패하면 소유권을 이중 활성화하지 않고 복구 미확인 상태를 남긴다. 실제 Space Station이 이런 인계·복구를 지원하는지 아직 확인하지 않았다.

## 검증과 보류

```powershell
.\.venv\Scripts\python.exe -m unittest test_haptic_session -v
.\.venv\Scripts\python.exe scripts\replay_haptics.py
.\.venv\Scripts\python.exe -m unittest test_audio_haptics_adapter -v
.\.venv\Scripts\python.exe scripts\verify_audio_haptics_link.py
```

재생기는 가짜 시계와 sink만 사용한다. 기본 보고서는 `reports/haptics-coordination/replay-*.json`이며 입력 시간선, 논리 출력 호출, 기대값, 소스 지문을 기록한다. 실제 장치 명령 바이트를 생성하거나 전송하는 검사가 아니다.

오디오 연결 검증은 `reports/audio-haptics-link/link-*.json`에 동일 합성 PCM·설정·패킷 경계의 기존 직접 호출과 어댑터 결과, 모의 혼합·만료·오류 격리, 소스/DLL 지문을 남긴다. 이는 연결의 값 보존 검사다. DSP 자체의 독립 Python/원문 호스트 기준은 별도 `scripts/verify_xinput_chain.py` 결과와 구별한다. 현재 실행 수치는 `status.md`에서 확인한다.

이번 자동 검증 대상은 합성 강도의 시간순 재생, 합산/최대값과 포화·약한 입력 소실, 독립 만료·지속·0, 역순/미래/지연 요청, 소스 재시작, 전체 정지 뒤 늦은 입력, 연결 세대·슬롯 재사용, 모의 출력 실패·정리·재시도, 미지원 효과와 호출 순서다. 실행 결과·명령·소스 지문은 해당 보고서와 `status.md`가 근거다. 이 목록 자체는 통과 기록이 아니다.

실제 게임 입력 방식, 드라이버/후킹 채택, 실제 모델 capability와 전용 프로토콜, Space Station 인계 방식, 최종 gain/곡선/주기·만료값은 보류한다. 각각 지원 게임과 관측 위치, 버전별 프로토콜 근거, 사용자 경험·배포 부담, 실기 측정이 부족하기 때문이다. 새로운 DualSense 에뮬레이션도 추가하지 않는다.

실기기가 있어야 동글의 명령 수용, 트리거 저항·반동, 몸체와 트리거 동시 제어 충돌, Space Station 병용·인계·복구, 실제 게임 진동 획득·호환성, 최소 작동 강도·물리 지연·체감·장시간 안정성을 확인할 수 있다. Windows GUI·캡처나 호스트 DSP 비교는 이를 대체하지 않는다. 기존 실행 파일·ZIP에 이번 모의 단위가 들어갔다고 간주하지 않으며 빌드 receipt/지문 보호를 우회하지 않는다.
