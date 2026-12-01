# Bridge 캡처 연결과 오프라인 안정성 검증

이 문서는 통합 이전 캡처 검증의 보존 기록이다. 현재 제품은 기존 caller-stepped 엔진을
전용 worker에서 실행하고 실제 host transport를 조건부 연결한다. 입력 resampler의
분수 위상 보정·Bridge 감시 분리·최신 전체 QA는 [시스템 품질 검토](system-quality-review.md),
현재 호출 구조는 [통합 아키텍처](unified-architecture.md)를 따른다. 아래 과거 성능 수치를
최신 수정의 실시간 성능이나 실기 품질 통과로 간주하지 않는다.

2026-12-01 (Asia/Seoul). 이번 범위는 캡처→Bridge PCM 처리→모의 출력의 실행 흐름과
처리 성능·장시간 안정성 검사다. **기존 통합 프로그램에 Bridge를 추가하는 작업은
마지막 별도 세션으로 남긴다.** 새 GUI, unified backend 등록, 설정 저장 형식 변경,
실제 장치 출력·설정 변경·펌웨어 작업은 포함하지 않는다.

## 재사용 경계

기준은 `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd` + 기존 QA/Bridge 구현 미커밋 트리다.
시작 시 이전 `reports/bridge-implementation/final-check.json`의 변경/신규 파일 15개가
실제 파일과 일치했다. `reports/bridge-capture/start-state.json`에 시작 지문을 보존한다.
고정 Bridge·Studio 소스와 수치 비교 기준은 [bridge-implementation.md](bridge-implementation.md)를 따른다.

```text
기존 CaptureSession.open/read/close
  └ ChannelMixer + 기존 resample_stereo
      → CapturePacket(48kHz stereo PCM16, 원래 captured_at, 원본 형식)
          → BridgeCaptureEngine
              → BridgePipeline / StudioPipeline
              → BridgeOutputAdapter
                  → 주입한 OfflineBridgeTransport
```

`xinput_capture.py`의 실제 캡처 경계와 PCM 계약을 재사용한다. 채널 합산·리샘플링·PC
억제·Studio DSP를 새 엔진에 복제하지 않는다. 실제 캡처 경계를 검사할 때는 PyAudio와
process helper 입출력만 가짜로 주입한다. Windows 장치나 게임 캡처를 실행했다는 뜻이 아니다.
Windows10 build20348 미만에서 게임별 캡처를 막는 검사, PID identity, 7.1 mask,
선택 endpoint 변경 검사와 실패 시 자동 fallback 금지는 기존 CaptureSession에 남는다.

## 실행·수명주기 계약

`BridgeCaptureEngine(transport, input_timeout=..., max_packet_frames=...,
capture_factory=CaptureSession, clock=time.perf_counter)`를 만든 뒤 다음 순서로 호출한다.

1. `prepare(CaptureConfig, Controls, StudioSettings)` → 불투명 시작 요청.
2. `start(request, temporary_settings=False)` → 세션 토큰. 설정 변경은 명시적 선택이다.
3. `step(token)` → 성공 시 `BridgePcmBlock`, 그 외 `None`. 상태는 `snapshot()`으로 구분한다.
4. `end_source(token)`은 명시적 소스 종료, `request_stop()`은 전체 취소,
   `close()`는 직렬화된 정리 완료 여부를 반환한다.

생성 시 캡처·분석·출력 자원을 열지 않는다. `prepare`는 설정을 내부 복사하고 모의 출력을
조회한다. 반환 요청에는 변경 가능한 설정 딕셔너리를 노출하지 않는다. 다음 시작은 새
요청 객체가 필요하며 이전 요청과 값이 같은 복제 객체도 거부한다.
장치 캡처에는 `expected_device.endpoint_id`를 포함한 명시적 선택 정보가 필요하다.
프로세스 캡처는 `expected_process`가 필요하며 자신의 PID는 거부한다. CaptureConfig와
Controls의 채널 라우팅 설정이 다르면 조용히 한쪽을 선택하지 않고 거부한다.

엔진은 호출자가 반복해서 `step`을 실행하는 방식이다. 독립 GUI나 백그라운드 스케줄러를
추가하지 않는다. 입력이 없는 동안에도 호출해야 입력 만료·출력 상태를 검사할 수 있다.
실제 capture/read와 transport는 유한 시간 안에 반환해야 하며, 오프라인 호출 흐름만으로
실제 Windows/USB/BT에서 차단되는 I/O의 종료 시간을 보장하지 않는다.

설정 준비는 출력하지 않으며 명시적인 시작 요청을 거쳐야 한다. 각 시작에는 독립적인
캡처·DSP 상태·세션 토큰을 사용한다. 중단이나 새 세션 뒤 늦게 도착한 이전 요청을
재사용하지 않는다. 실패한 캡처/출력 owner는 정리가 확인되기 전까지 보존한다.

캡처 시각과 현재 시각은 같은 `perf_counter`/QPC 시간축을 사용한다. 처리 완료 시각으로
입력 수명을 연장하지 않는다. 처리 전후에 원래 `captured_at`의 만료 여부를 확인한다.
같은 process-helper 패킷의 fragment는 같은 시각일 수 있으므로 동일 시각은 허용하지만
과거로 역행하는 시각, 미래/비정상 값은 거부한다. `None`은 일시적인 입력 부재이며,
무음 PCM과 소스 종료는 별개다.

한 `step`에서 한 패킷을 처리하고 앱 내부 PCM 대기열을 만들지 않는다. 최대 패킷 크기와
입력 만료 시간은 호출자가 명시하는 실험 계약이다. 실기 보정값으로 확정하지 않는다.
수락한 작업과 정리는 직렬화하며, 취소 중 이미 진행된 전송의 종료는 `close` 결과로 확인한다.

Bridge adapter의 neutral/restore/firmware flush는 계속 **모의 계약**이다. 공식 API의
누락된 보장을 새 엔진으로 해결하지 않는다. Bridge가 출력한 endpoint를 자기 캡처 입력으로
선택하는 명백한 피드백은 거부하며, 실제 Windows topology·다중 앱 mirror 연쇄의 탐지까지
구현한 것으로 설명하지 않는다.

## 검증 해석

수치 정확성은 이전 독립 Studio/Bridge oracle 비교와 이번 캡처 연결의 exact 검사를
함께 사용한다. 같은 입력 패킷에서 엔진이 보낸 bytes가 직접 BridgePipeline 결과와
같은지는 **연결 정확성** 검사다. 같은 DSP를 양쪽에서 호출한 결과만으로 독립 DSP
정확성을 새로 증명했다고 표시하지 않는다.

성능은 실제 경과 시간의 준비/첫 패킷 비용과 warm read/처리/submit/step 분포를 측정한다.
패킷의 오디오 길이를 넘긴 횟수는 관측 결과로 기록하며, 늦은 값을 제거하거나 보편적인
실시간 성능 확보로 해석하지 않는다. 실제 capture/USB/BT 지연과는 다른 측정이다.

긴 합성 입력은 **처리한 오디오 길이**와 **실제 wall-clock 시간**을 분리한다.
가속 실행한 오디오 30분은 실제 프로그램을 30분 켜 둔 실험과 같지 않다.
Python 추적 메모리와 Windows process working set/private bytes는 별도 값으로 기록한다.
할당기 캐시·OS working set 변동을 곧바로 누수나 누수 없음으로 단정하지 않는다.
메모리 관측에 맞춰 임의의 허용치를 늘리지 않고, 보존되는 패킷/진단 기록의 구조적 한계와
반복 세션 종료 뒤 owner/자원 해제를 직접 검사한다.

`scripts/bridge_simulation.py`의 가짜 전송은 카운터·rolling hash·길이가 제한된 최근
진단만 보존한다. 벤치마크 도구 자체가 PCM 전체를 쌓아 제품 메모리 증가로 오인하지 않게 한다.
관측한 모의 전송의 버퍼 한계는 실제 Bridge firmware·USB·BT queue의 한계를 뜻하지 않는다.

실제 실행 결과·명령·소스 지문과 미검증 범위는 `reports/bridge-capture/`와 `status.md`에 기록한다.

## 재실행

정확성 검사는 기존 실행기를 확장해 새 프로세스의 사용자 설정 경로를 격리한다.

```powershell
.\.venv\Scripts\python.exe scripts\run_bridge_qa.py --report-dir reports/bridge-capture/qa
```

성능·안정성 측정은 별도 실행한다. 실행기 자체가 프로젝트 import 전에 설정 경로를
격리하며, native DLL/소스 manifest·ABI·고정 compiler와 실행 전후 소스 지문을 확인한다.

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_bridge_capture.py --iterations 128 --audio-seconds 1800 --wall-seconds 120 --lifecycle-cycles 240
```

측정 중 다른 QA/컴파일 작업을 겹쳐 실행하지 않는다. 최종 계측에서는 자식 프로세스의
`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`을 사용하고 보고서에 기록한다.
`-O/-OO`로 검증을 생략하지 않는다. 짧은 도구 smoke 실행과 위 전체 계측은 별도 보고서로 남긴다.

## 실제 정확성 검사 결과

`reports/bridge-capture/qa/20261201T114139260885Z/review.json`의 최종 실행에서
**351개 테스트**가 통과했다. 이전 305개에 엔진31개·실제 캡처 경계 연결11개·출력 시각4개를
더했다. 기존 XInput 체인의12설정/84패킷/35,256프레임 모터 오차는0이었다.
독립 Bridge/Studio 수치 비교36사례와8설정 전환도 통과했다. 같은 PCM16 후단은 exact이며,
기존 raw-host 계수 차이와 추가 PCM16 양자화 차이는 기존 기준대로 별도 기록한다.

새 통합 검사는 실제 `CaptureSession`의1/2/6/8채널×44.1/48/96kHz 조합12개와
process2/6/8채널을 실행했다. 장치/프로세스 입출력만 가짜이며, 채널 믹서·리샘플러와
helper FIFO fragment 코드가 실제 호출된다. endpoint·7.1 layout·OS/PID 보호와
캡처 정리 실패 owner 유지, 정상 무음·입력없음·오래된 조각의 차이를 검사했다.

엔진 검사는 준비·생성·open/read/DSP/write 중 취소, 이전/복제 요청, 설정 딕셔너리
변경 격리, 입력 크기/형식/시각 검증, 처리 중 만료, 재진입, 양쪽 정리 실패·재시도를 포함한다.
EOF는 캡처 read에서만 정상 소스 종료로 취급하며 DSP/출력 오류를 정상 종료로 숨기지 않는다.

`reports/bridge-capture/source-audit.json`에서 기존 통합 프로그램, 기존 캡처·PC·Studio
DSP·Bridge 파이프라인과 DLL이 시작 지문과 그대로임을 확인했다. 기존 제품 변경은
Bridge 출력 어댑터의 원래 캡처 시각 지원에 한정한다.

## 실제 성능·장시간 결과

최종 증거는 `reports/bridge-capture/benchmark-20261201T115015914129Z.json`이다.
전체 실제 경과 시간397.691초, Windows10 build19045/Python3.12.14/NumPy2.4.4,
BLAS/OMP1 thread에서 수행했다. 실행 전후 소스·DLL·compiler 지문이 같았다.

warm 측정은 패킷1/239/240/241/480/777/960/1920프레임 × PC 억제ON/OFF ×
Studio mode0/1/2의48조합, 조합당16 warmup 후128회다. 아래는 기본480프레임,
PC 억제ON에서 캡처 read→처리→모의 submit 전체 step의 값이다.

| Studio mode | 중앙값 ms | p95 ms | p99 ms | 최대 ms | 10ms 초과 |
|---|---:|---:|---:|---:|---:|
| 0 |1.18545|1.448395|1.610571|1.65|0/128|
| 1 |1.26965|2.7484|2.951196|3.9911|0/128|
| 2 |1.2057|1.47876|2.169638|2.6484|0/128|

각128회 전체 샘플의 정확한 분위수다. 1프레임 패킷의 오디오 길이는0.020833ms이며
6조합 모두128/128회 이를 초과했다. PC ON 중앙값은0.694~0.703ms, bypass는
0.301~0.336ms였다. 이런 작은 패킷을 실제 갱신 주기로 권장하지 않는다.
첫 실제 Processor 준비1.705초에는 lazy SciPy 로딩이 포함됐고, 최초 import0.195초와
이후 새 세션 준비·첫 패킷·warm 비용은 각각 분리했다.

| 검사 | 처리량·실제 시간 | 확인 결과와 시간 초과 |
|---|---|---|
| 가속 합성 스트림 |오디오1800초,86,400,000프레임/180,000패킷, 실제233.339초|순서/해시 exact, 상태 유한·저장 크기 고정. 최대33.7493ms,10ms 초과10/180,000회|
| 실제 시계 주기 실행 |실제120.003초, 오디오120.01초/12,001패킷|입력 만료/순서 실패 없음. 최대31.3848ms,10ms 초과46/12,001회|
| 세션 반복 |warmup20회 뒤240회, tracemalloc 포함33.611초|이전 토큰240회 거부. capture/close/discard/restore/release 각각12회, 합계60회 정리 실패·재시도 통과|

긴 실행은2048개 고정 용량 reservoir로 분위수를 추정한다. 가속 실행 p95는 약1.72922ms,
주기 실행 p95는 약7.248885ms다. **최대값과 초과 횟수는 전체 호출에서 정확히 센 값**이다.
주기 실행의 추가 지연을 DSP 수식 오류나 실제 USB 지연으로 단정하지 않는다.
일부 호출이10ms를 넘었으므로 이 실행을 deadline 보장 통과로 표시하지 않는다.

가속 실행의 RSS/private 증가량은458,752/315,392bytes, 주기 실행은339,968/331,776bytes였다.
반복 세션의 추적 Python current 증가량은189,104bytes, peak600,695bytes였고,
process RSS/private는1,204,224/1,400,832bytes 증가했다. 상위 Python 차이는
벤치마크의 PSAPI Counters class52,052bytes/WinDLL35,880bytes, SciPy/ctypes의
할당·캐시였다. 계측 자체의 잔류 할당과 native allocator를 분리하지 못한 byte 관측이다.
따라서 **누수 없음이나 제품 누수 확정으로 해석하지 않는다**.

직접 확인한 구조적 결과는 종료 후 capture/pipeline weak reference0,
보관 PCM0bytes, 엔진 대기 패킷0, 실패 owner의 정리 확인 후 해제다.
이 검사의 통과 조건을 관측 메모리 증가량에 맞춰 넓히지 않았다.
