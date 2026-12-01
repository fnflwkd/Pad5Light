# 가짜 캡처와 다중 입력 수명주기 연결

2026-12-01 (Asia/Seoul). `capture_haptics_engine.py`의 `CaptureHapticsEngine`은 기존 캡처의 `open/read/close` 계약을 기존 `AudioHapticsAdapter`·`HapticSession`에 연결한 **오프라인 수명주기 조정자**다. 기존 `xinput_engine.py`·GUI·실제 캡처/출력은 변경하지 않았다. 새 스레드·드라이버·전송 프로토콜을 도입하지 않았으며, 실기 호환성과 실행 지연을 검증한 결과가 아니다.

```mermaid
flowchart LR
  C["가짜 Capture: open / read / close"] -->|"기존 CapturePacket: PCM bytes · QPC"| E["CaptureHapticsEngine"]
  E --> A["기존 AudioHapticsAdapter · HapticsPipeline"]
  A -->|"오디오 모터 요청"| S["기존 HapticSession"]
  G["모의 게임 진동 · 트리거 요청"] --> E
  E -->|"요청 전달 · tick · 전체 정지"| S
  S --> O["모의 sink: 몸체 0 / 트리거 해제 별도"]
  E -. "출력 갱신·정리 후 캡처 close" .-> C
```

## 실제 재사용과 범위

- 실제 `CapturePacket` 데이터 형식은 PCM bytes, 원래 QPC `captured_at`, 원본 rate/channels와 처리 후 48kHz/2ch다. 새 조정자는 완전한 int16 stereo 바이트 길이와 처리 후 형식을 확인해 배열 view로 전달한다. 채널 처리·리샘플링·DSP·모터 변환을 복제하지 않는다.
- `AudioHapticsAdapter`가 기존 수치 처리와 DSP 전/후 수락 검사를 담당한다. 새 조정자는 패킷 순번과 캡처 소유권·세대를 관리한다. 원래 캡처 시각과 만료를 갱신하지 않는다.
- `HapticSession`이 혼합, 세션/소스 핸들, 몸체/트리거 출력 상태와 정리 재시도를 계속 담당한다. 새 조정자는 그 세션을 소유하며 외부에 GAME/TRIGGER 요청 API만 노출한다. 오디오 소스는 `start_audio()`가 소유한다.
- 실제 `CaptureSession`은 기본값으로 생성하지 않는다. 호출자가 제공한 factory만 사용하고 검사에서는 전부 가짜 캡처를 주입한다. `CapturePacket`을 가져오는 것은 캡처 장치를 여는 작업이 아니다.

## API와 상태 전이

`CaptureHapticsEngine(sink, policy=..., clock=...)` → `start(binding, capabilities)` → `start_audio(capture_factory, **settings)` → 반복 `step()` → `stop()` 순서다. 모의 게임/트리거는 `open_source()`·`submit()`·`end_source()`로 관리한다. `start_audio()`의 일반 시작 실패는 False와 오류 상태로 보고하며, 읽기/DSP 오류는 오디오를 종료한 frame으로 보고한다. 실패 원인은 `snapshot().errors`에서 확인한다.

| 사건 | 오디오·캡처 | 게임/트리거와 출력 |
|---|---|---|
| 처음 `read() is None` | WAITING, 소스 유지 | tick 수행, 정상 입력 유지 |
| 입력을 받다가 `None` 지속 | 원래 만료 시 STALLED/EXPIRED, 캡처 유지 | 오디오 기여만 제외 |
| 유효한 0 PCM | 유효 ACTIVE 입력; 기존 DSP 상태에 따라 계산 | 입력 없음·만료로 취급하지 않음 |
| 정체 뒤 새 유효 패킷 | 같은 DSP 세대로 재개 | 정상 입력과 다시 혼합 |
| 캡처/DSP/PCM 형식 오류 | ERROR, 고정 오디오 핸들 종료 | 정상 게임/트리거 frame을 먼저 적용한 뒤 캡처 정리 |
| `end_audio()` | ENDED, 고정 핸들 종료 | 정상 게임/트리거 유지, 이후 캡처 close |
| 가짜 `read()`의 EOFError | 유한 재생 종료 ENDED | `end_audio()`와 같은 격리 |
| 전체 `stop()` | 이전 세대 무효화·캡처 정리 | 세션 정지가 모든 요청보다 우선, 몸체 0과 트리거 해제 각각 시도 |
| sink 오류/출력 중 인터럽트 | 오디오 중단·캡처 정리 | 전체 정지, 실패 출력은 UNKNOWN/STOPPING으로 보존 |

**None은 EOF가 아니다.** 실제 `CaptureSession`에는 정상 EOF sentinel이 없으며, EOFError는 이번 유한 가짜 입력의 명시적 이벤트다. DSP에서 발생한 EOFError는 정상 캡처 종료로 오인하지 않고 처리 오류로 기록한다. 무음에서 실제 캡처가 반드시 None을 반환한다고 가정하지 않는다.

## 정리 소유권과 늦은 입력

- 전체 정지는 세션 무효화와 몸체 0/트리거 해제를 먼저 실행한 뒤 오디오 어댑터·캡처를 정리한다. 캡처/DSP만 실패했을 때는 정상 게임/트리거 출력을 먼저 적용한다.
- 캡처 객체를 보관한 후 `open()`을 호출한다. open이 부분 실패하거나 `close()`가 `closed=True`를 설정한 뒤 실패해도, close가 정상 반환할 때까지 정확히 그 객체를 보존한다.
- 초기 정리 시도 후 실패한 캡처는 `step()`마다 자동 재시도하지 않는다. `retry_cleanup()` 또는 명시적인 전체 정지로 재시도한다. 성공한 출력의 0/해제를 다른 정리 실패 때문에 반복하지 않는다.
- 출력·캡처·어댑터의 정리가 남거나 open/read/process/close가 진행 중이면 새 세션과 새 캡처를 시작하지 않는다. `snapshot()`은 출력 상태, 정리 보류, 일반 오류와 출력 정리 오류를 함께 제공한다. 주입된 어댑터의 소스 해제 자체가 실패하면 전체 정지하고 어댑터도 보존한다.
- read 전에 캡처·어댑터·세대를 고정한다. read 중 전체 정지/소스 종료 후 반환된 패킷은 DSP 전에 차단한다. DSP 중 정지 후의 결과는 기존 어댑터와 세션 검사로 거부한다. 새로운 어댑터나 핸들을 자동으로 획득하지 않는다.
- read/open/process 콜백에서 정지되면 출력은 즉시 정리하되 캡처 close는 해당 호출이 반환한 뒤 수행한다. 이 사이 재시작은 거부한다. sink/close 콜백에서의 재진입은 상태를 바꾸기 전에 거부한다.

## 실행한 검증과 한계

```powershell
.\.venv\Scripts\python.exe -m unittest test_capture_haptics_engine -v
.\.venv\Scripts\python.exe scripts\verify_capture_lifecycle.py
```

검사에는 가짜 시계·캡처·sink를 사용한다. 재생기는 기존 native DSP도 실제 실행하며 합성 PCM 지문, 상태, 입력 순서, 몸체/트리거/캡처 호출 순서와 실행 전후 소스/DLL 지문을 `reports/capture-haptics-lifecycle/lifecycle-*.json`에 기록한다. 최종 개수·결과·실행 파일은 [status.md](../status.md)에 있다. 로그가 없는 검증을 통과했다고 해석하지 않는다.

정체·오류 격리, 여러 정리 실패의 독립 재시도, 부분 open 실패, 정리 중 재시작 금지, 늦은 read/DSP 결과, sink 재진입과 인터럽트 종료를 확인한다. 기존 실제 캡처/엔진 회귀는 가짜 의존성을 쓰는 별도 테스트이며 이번 엔진을 GUI에 통합한 것은 아니다.

호출자는 같은 스레드에서 bounded/nonblocking read와 정기적인 step을 보장해야 한다. 고의로 호출을 멈추거나 OS/드라이버에서 read가 영구 정체되면 이 동기식 조정자가 독립적으로 만료를 감시하지 못한다. 콜백으로 주입한 정지는 실제 스레드 경합·물리적 정지 지연 검증이 아니다. 실제 스케줄링/스레드 통합과 watchdog 선택은 후속 결정이다.

APEX 5/VADER 5 Pro, 실제 게임 진동 획득, Flydigi 전용 효과/해제, Space Station 병용·인계, 실제 몸체/트리거 충돌과 체감은 미검증이다. 기존 DSP 수식·계수·DLL을 변경하지 않았고 EXE/ZIP도 이번에 재빌드하지 않았다. 관련 모델·프로토콜 경계는 [haptics-coordination.md](haptics-coordination.md)를 따른다.
