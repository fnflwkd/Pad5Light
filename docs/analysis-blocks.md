# 분석 블록 연결과 처리 비용 실험

2026-12-01. **연결·상태 검증은 통과했지만 현재 수치 검증용 구현은 측정 환경에서 실시간 처리 속도에 못 미쳤다.** 최적화·제품 연결·출력 정책은 이번에 구현하지 않았다.

## 실험 경계

`scripts/benchmark_analysis_blocks.py`의 `AnalysisExperiment`는 제품 API가 아닌 오프라인 실험 어댑터다. 기존 처리식을 복제하지 않고 다음 함수를 호출한다.

```text
이미 채널 합산/리샘플링된 48kHz int16 stereo
→ float32 정규화
→ suppress_stereo_pcm + 유지되는 core.Processor (PC bypass면 생략)
→ 기존 rint/clip/int16 양자화 경계 → float32 정규화
→ 유지되는 StudioAnalysis → weighted Envelope
→ 유지되는 StudioGate → gain/적용 Envelope
별도 studio_gain(I,H,mode) → 설정 배율
```

- 배율과 Envelope를 별도로 반환한다. 이를 합쳐 파형·0~1 모터 강도로 만들지 않는다. Studio 분석의 29열과 Gate의 4열은 진단 자료다.
- 설정은 패킷 시작 시 전달된 불변 snapshot을 사용한다. 서로 다른 설정의 패킷을 합치는 처리는 하지 않는다. 캡처 시각/오류/입력 만료를 갖춘 제품 API는 아직 아니다.
- PC bypass에서는 int16을 그대로 통과시키고, 다시 활성화하면 새 Processor를 사용한다. Studio 상태는 PC bypass에서도 이어지며 Studio mode0에서는 분석/Gate 상태를 동결한다. mode1/2는 현재 derived 분석 범위에서만 비교한다.
- 새 실험 인스턴스가 상태를 초기화한다. 명시적 종료/재연결/실기 출력 정지는 이번 범위가 아니다. PC pure 정책은 지원하지 않는다고 명시적으로 거부하며 기존 앱 동작은 변경하지 않는다.
- 입력은 비어 있지 않은 int16 stereo이며 유효 설정만 사용한다. 잘못된 설정을 적용했을 때 전체 체인의 상태를 원자적으로 복구하는 제품 정책은 구현하지 않았다.

## 연결 검증

- 보존한 `tests/fixtures/audio_before_exact.py`의 OutputProcessor 클래스를 AST로 추출해 PC 처리·양자화·bypass 복귀를 비교했다. 전체 파일을 import하지 않아 장치 모듈을 불러오지 않는다. 기존 core.Processor를 사용하므로 이 검사는 독립 DSP 수식 검증이 아니라 **어댑터 연결과 상태 정책 회귀**다.
- 12패킷에서 크기48/120/240/480/960/239, PC bypass·강도 변경, Studio mode0/1/2·split·Gate 변경을 비교했다. 중간 PCM과 단계별 분석 결과가 일치했고 입력 배열도 보존됐다.
- PC 처리 후 고정된 PCM을 Studio 분석/Gate에만1/17/48/239/240/480/960프레임으로 나눈7개 검사는 바이트 일치했다.
- PC 처리 이전에 패킷 크기를 바꾸는 것은 동등하지 않다. 고정 입력의480프레임 기준 대비 PC 출력 최대 절대 차이는48프레임에서0.7701388597,120에서0.4574553967이었다.240/960에서는0이었다. 기존 내부240프레임 경계, 블록 통계와 초기 gain ramp가 관여하므로 작은 패킷을 임의로 재분할해도 동일하다고 가정하지 않는다. 이는 이번 입력의 관측값이다.
- 실제 입력·출력 장치를 열지 않았고 `audio`, `pyaudiowpatch`, `hid`, `runtime_guard`, `studio_slots`가 import되지 않았음을 검사했다.

초기 실행은 참조 fixture 전체 import가 장치 모듈까지 불러오는 것을 탐지해 실패했다. 어댑터 클래스만 추출하도록 수정한 최종 실행에서 통과했다. 실제 장치 호출을 수행한 것은 아니다.

## 재실행과 측정 방법

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_analysis_blocks.py
```

Windows19045, Intel Core i7-7700 3.60GHz(4코어/8논리프로세서), Python3.12.14, NumPy2.4.4, SciPy1.17.1. CPU 정보는 PowerShell Get-CimInstance Win32_Processor로 확인했다. 다른 작업을 차단하거나 CPU affinity/전력 설정을 고정하지 않았다.

48/120/240/480/960프레임 × PC 활성/bypass × split+Gate OFF/ON =20조건. 각 조건에서 최초 블록을 따로 기록하고5개 warmup 뒤40개를 측정했다. 무음·고정 seed 잡음·60/120Hz 정현파·DC 네 입력을 반복했다. 공통 설정은 cutoff80/slope24/smooth30, split ON은50Hz/gain100·40/Gate30, OFF는split0/Gate0, Intensity100/H1.3이다. 사용자 설정이 아닌 실험 조건이다.

perf_counter_ns로 단계별/전체 벽시계 시간을 측정했다. 진단 배열 생성과 계측 비용을 포함한다. 전체 구간은 정규화부터 설정 배율 계산까지이며 입력 검증·결과 dict 반환 이후, 캡처·채널 합산·리샘플링·스케줄링·출력 비용은 제외한다. 지연 보장 시험이 아니다. 샘플 수40의 p95는 해당 실행의 요약이며 장시간 최악 지연을 뜻하지 않는다.

## 결과

480프레임 =10ms 오디오 기준:

| PC | split/Gate | 총 중앙값 | 총 p95 | 측정40개 중 오디오 길이 초과 |
|---|---|---:|---:|---:|
| 활성 | OFF |29.84ms|44.51ms|40|
| 활성 | ON |50.69ms|71.04ms|40|
| bypass | OFF |23.85ms|60.78ms|40|
| bypass | ON |59.72ms|83.74ms|40|

480/PC활성/split·Gate ON의 단계별 중앙값은 PC 억제1.39ms, Studio 분석35.37ms, Gate12.91ms, 설정 배율0.027ms였다. 단계별 중앙값의 합은 전체 중앙값과 반드시 같지 않다. 서로 다른 시점의 bypass 조건이 더 느린 경우도 있으므로 이를 bypass 자체의 비용 증가로 해석하지 않는다.

20조건 모두40/40이 오디오 길이를 초과했다(총800표본). 최초 Processor 준비는3298.67ms로 SciPy 지연 import를 포함했고, 이후480/PC활성/split ON 조건의 준비는1.65ms였다. 전체 앱 시작 시간 측정은 아니다.

결과는 현재 Python 샘플별 루프와 작은 NumPy 연산·진단 배열을 포함한 구현의 비용이다. 단계 시간상 Studio 분석과 Gate가 우선 개선 대상이나, 개별 연산의 정확한 CPU 기여율까지 프로파일링한 것은 아니다. 블록 크기만 늘려 문제를 해결했다고 할 수 없다. **실시간 준비 완료로 표시하지 않는다.**

`reports/analysis-blocks/latest.json`에20조건의 최초/준비 시간, 단계별 median/p95/max, 길이 초과 수, 검증 결과, 환경·커밋·소스 해시를 기록했다. 기능 소스를 수정하지 않았고 기존 Gate7개·gain7개·PC 회귀52개 지문이 그대로임을 확인했다. 해당 기존 수치 비교/84개 회귀는 재실행하지 않았다. `git diff --check` 통과.

다음 추천은 **StudioAnalysis 한 단계의 성능 개선 후보 실험**이다. 동일 계수의 수치·상태 일치를 먼저 유지하면서 기존 측정기로 비용을 비교한다. 새 언어/주요 의존성/스레드 구조를 미리 결정하지 않으며, Gate 최적화·제품 연결·모터 출력까지 자동 확장하지 않는다.
