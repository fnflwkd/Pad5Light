# Bridge 파형 처리와 오프라인 출력 어댑터

2026-12-01 (Asia/Seoul). 이번 목표는 기존 PC 처리의 재사용, Bridge 입력 PCM 생성,
모의 전송·장치·시계 기반 수명주기 검증이다. 사용자용 세 출력 UI와 실제 Windows
렌더러/WinUSB 연결은 포함하지 않는다. 조사 기준은 [bridge-feasibility.md](bridge-feasibility.md)이며,
그 문서 §13의 처리 모듈에 이번 사용자가 요청한 **오프라인 출력 어댑터**를 더했다.

## 기준과 변경 경계

- 작업 기준: `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd` + 기존 미커밋 QA 통합 트리.
  시작 시 기존 QA source ZIP 463파일 중 문서/index 외 제품 차이는 없었다.
- Bridge: `ba839b5104ffb775a4f20a3f5426be98b387c1a8`, protocol 1.24/schema 2.
  WDL: `afc0f78dca4a1743a948839ac75f4d7059d739c3`.
  실제 checkout/pin과 조사 문서·실행기·보고서 해시가 조사 완료 지문과 일치했다.
- 독립 Studio 기준: `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`.
  기존 native DSP ABI·수식·계수·프리셋 기본값을 유지한다.
- 시작 증거는 `reports/bridge-implementation/start-state.json`이다.
  `reports/bridge-feasibility/`의 과거 보고서와 보존 검사 실행기는 수정하지 않는다.

## 제품 처리 경로

```text
혼합·리샘플링이 끝난 48kHz int16 stereo
  → StudioPipeline: 기존 PC 억제 → 기존 PCM16 경계
                    → StudioRuntime 분석/Gate → StudioWaveform
  → XInput: 기존 MotorAdapter → 기존 두 모터 출력 경로
  → Bridge: pack_bridge_pcm → [0, 0, hL, hR] PCM16 bytes
```

`studio_pipeline.py`는 기존 `HapticsPipeline`의 파형 처리 부분을 옮긴 공통 구현이다.
PC 억제의 호출 패킷과 내부 240프레임 통계 경계를 보존한다. Bridge를 위해 PC 억제
입력을 임의로 재분할하지 않는다. Studio 이후 샘플 처리의 분할 불변성과는 다른 계약이다.
각 pipeline은 별도 Processor/분석/Gate/파형 상태를 소유하며 한 인스턴스의 처리는 직렬화한다.

`xinput_pipeline.py`는 같은 공통 객체의 결과에 기존 `MotorAdapter`를 적용한다.
기존 반환값, `StudioSettings`/`validate_controls` import, `.processor/.analysis/.waveform`
검사 경계와 `xinput_pipeline.StudioRuntime/StudioWaveform` 생성 patch 경계를 유지한다.
XInput 모터 곡선·에너지 메모리·두 모터 비율은 변경하지 않는다.

`bridge_pipeline.py`의 `BridgePipeline.process(pcm, sample_rate=48000)`은
`BridgePcmBlock(data, frames, rate=48000, channels=4, sample_format='<i2', peak)`를 반환한다.
`StudioPipeline.process`의 `WaveformBlock`은 PC 처리 PCM, 33열 분석, 부호 있는 float32
파형과 peak를 별도로 제공한다. 파형 좌우를 모터 두 강도로 축약하지 않는다.

패킹은 float32 파형에 32768을 곱해 `rint`(정확한 중간값은 짝수로 반올림)한 뒤
[-32768, 32767]로 제한하고 little-endian signed int16으로 저장한다. 프레임당 8바이트,
앞 두 채널은 0, 뒤는 hL/hR 순서다. 이 추가 양자화는 Bridge USB 입력 계약에 속한다.
48kHz에서 3kHz로의 WDL 리샘플링, Bridge 게인/reactive DSP/int8 제한을 PC에서 반복하지 않는다.

형식·레이트·설정 검증은 DSP 상태 변경 전에 수행한다. 빈 입력·NaN/Inf 파형은 거부하고
호출자의 PCM은 변경하지 않는다. 무음은 DSP tail을 포함할 수 있는 PCM이며 정지 신호가 아니다.
새 세션은 새 pipeline을 만들어 PC/분석/파형/XInput 모터 메모리를 함께 초기화한다.
부분 상태만 초기화하는 별도 reset API는 추가하지 않았다.

기존 DS5 Studio 운영 경로는 `audio.py`의 PC 억제 후 동글 DSP를 그대로 사용한다.
그 경로에 PC Studio DSP를 추가하지 않는다. `native_pcm`은 기존 filtered PCM 기여이며
실제 게임 진동을 새로 획득했다는 뜻이 아니다.

## 오프라인 출력 계약

`bridge_output.py`는 세션 토큰, 명시적 재검증, 입력 만료, 캡처/출력/버퍼/임시 설정의
정리 소유권을 관리한다. 전송과 캡처, 시계를 주입하여 검사하며 생성·설정 준비만으로
출력하지 않는다. `UnifiedSession`에 등록하거나 GUI에서 호출하지 않는다.

`revalidate()`가 반환한 `BridgeValidationToken`을 `start(validation)`에 직접 전달한다.
시작 성공 시 반환한 `BridgeSessionToken`으로 `submit(token, BridgePcmBlock)`/
`poll(token)`/`capture_failed(token, error)`를 호출한다. 토큰은 값 복사가 아닌 동일
객체인지 확인하므로 이전 재검증·세션의 늦은 요청이 새 세션을 사용하지 못한다.
전체 정지 후에는 재검증부터 다시 시작한다. `input_timeout`은 호출자가 명시해야 하는
실험 정책이며 실기 보정값으로 고정하지 않았다.

공식 고정 Bridge에는 완전한 neutral snapshot/조건부 복원 lease/소유한 firmware·BT
buffer flush ACK가 없다. 따라서 이 모듈의 해당 메서드는 **모의 검증 계약**이다.
기본 transport는 `unsupported`로 실패하며 실제 장치 연결용 구현은 제공하지 않는다.
protocol/identity가 맞거나 STATUS의 `hapticsReady`가 참인 것만으로 이 조건을 충족하지 않는다.

호출자는 입력이 없는 동안에도 `poll`을 호출해야 한다. 자체 watchdog thread나 실제
캡처 loop는 없다. `request_stop`은 새 요청을 취소하고 `close`가 진행 중 작업과 정리
확인을 담당한다. 실패한 출력·캡처·버퍼·설정 복원은 owner에 남겨 재시도한다.
장치 부재, 일반 I/O 오류, 지원하지 않는 계약, 연결/endpoint/설정 변경을 구별한다.
재연결 후 자동 재개하지 않는다. PC 무음/host close를 firmware flush로 대체하지 않는다.

임시 설정은 완전한 모의 snapshot과 조건부 복원 소유권이 있을 때만 변경하며,
다른 owner의 설정·연결 세대가 바뀌면 무조건 덮어쓰지 않는다. 실제 companion 종료,
설정 탈취, 장치 모드 전환, trigger/speaker reset 명령은 구현하지 않는다.

## 검증 실행과 증거

```powershell
.\.venv\Scripts\python.exe scripts\run_bridge_qa.py
```

실행기는 프로젝트 모듈 import 전에 새 자식 프로세스의 `APPDATA`와 `LOCALAPPDATA`를
임시 폴더로 격리한다. 새 Bridge unit tests와 기존 pipeline/engine/session/capture/빌드
계약 검사, 기존 `verify_xinput_chain.py`, 새 `verify_bridge_pipeline.py`, 계수 진단을 실행한다.
`--only unit|xinput|candidate|coefficients`로 필요한 단계만 재실행할 수 있다.
소스 지문·명령·exit code·로그는 `reports/bridge-implementation/`에 남는다. `-O/-OO`는 거부한다.

수치 검증은 독립적인 기존 PC OutputProcessor, Python Studio 분석/Gate, 원문 유래
host waveform 기준, 고정 Bridge의 실제 처리 함수와 WDL을 사용한다. 후보 제품을
직접 호출하며 기존 조사 구현을 제품 DSP로 복사하지 않는다. 고정 소스와 LICENSE/NOTICE를
보존한 host oracle은 검증 전용 work 폴더에만 생성한다.

P1 PCM16, P2 분석/상태, P3 파형/상태, P4 패킹을 exact로 검사한다.
같은 PCM16 입력을 쓴 P5 downstream 일치와, 원래 Studio float 대비 추가 PCM16 양자화
차이를 분리하여 보고한다. raw-host 계수 차이를 신규 제품 오차의 허용치로 사용하지 않는다.
실행별 실제 결과는 `status.md`와 후보 보고서를 따른다.

후보는 36개 고정 사례 276,480프레임과 8개 연속 설정 스냅샷 7,680프레임을 검사한다.
임펄스·주파수 sweep·다중 대역·무음·포화·좌우/역상, OFF/Mix/Replace, AA1/2/3,
설정 극값과 상태 동결/복귀, 새 세션, PC 이후 분할을 포함한다.
현재 제품의 `native_pcm`은 항상 PC 처리 PCM이다. 과거 조사에는 native 없음/독립 native
fixture도 있으므로 과거 27사례 전체와 후보 36사례의 양자화 차이 개수를 직접 비교하지 않는다.
같은 의미를 가진 과거 9사례는 입력부터 최종 int8까지 해시가 정확히 일치해야 한다.

첫 후보 실행에서 추가 PCM16의 최대 파형 차이는 1/32768, 원래 float 대비 최종 int8
차이는 349개/34,560 sample values, 관측 최대 1코드였다. 같은 PCM16 downstream은 exact다.
이 수치는 fixture 관측 결과이며 일반적인 신호 허용치·체감 동등성 판정이 아니다.
독립 계수 진단은 381개 계수/111사례에서 기존 6개 주파수의 raw-host `2^-24` 차이를
따로 확인하고, 동일 계수 처리식 exact 및 오류 주입 탐지를 검사한다.

## 남은 범위

실제 Windows shared mixer/APO/volume, endpoint 결합, WinUSB control owner, USB/BT 지연·drop,
펌웨어 partial queue 정지, physical DualSense actuator와 체감은 미검증이다.
현재 실행 파일·portable/source ZIP은 재빌드하지 않았으며 새 모듈이 포함되지 않는다.
새 GUI, 실제 게임 입력 획득, trigger backend, 드라이버/에뮬레이션, firmware fork/flash를
추가하지 않았다. 공식 펌웨어 수정이나 추측한 명령으로 누락 계약을 메우지 않는다.
