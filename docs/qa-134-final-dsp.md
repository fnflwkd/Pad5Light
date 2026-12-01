# QA134 DSP 채널 추출 측정·변경 고지

사용자가 제공한 로컬 1.3.4 기반 QA 수정본 `c8bd2fb0481b5f9cba7ad33fbd245b8bdb0cd7c7`의 후속 성능 작업이다. 공개 1.3.4 또는 새 공식 버전으로 표시하지 않는다.

## 외부 소스 보존과 수정

- 원 출처: artzox/DS5Dongle-Studio commit `8613a5388baa77f8d9e389b20069d6918e3067a1`, 기존 `SOURCES.md` 및 `vendor/LICENSE-Studio.txt`의 MIT 고지를 보존했다.
- 변경 전 `vendor/ds5audio_original.py`의 바이트 원문을 `tests/fixtures/ds5audio_before_qa134.py`에 그대로 보존했다. SHA-256 `b5a76b746e952ecb736dd424f3306e93c962d5a67174b4b4cb2a17422ea2e390`.
- 2026-12-01 로컬 수정: 실제 vendor `run`의 front 두 채널 추출만 비어 있지 않은 완전한 int16 frame·연속 byte buffer·양의 정수 채널·NumPy 사용 가능 조건에서 NumPy view와 bytes copy로 처리한다. mono 복제, stereo identity, 나머지 채널에서 앞 두 채널 선택은 동일하다.
- 그 외 입력과 NumPy 미설치에서는 원래 struct 구현을 사용한다. 불완전 frame의 오류 class/message, 비연속·비byte buffer, 비정상 channel 값은 원래 경로에 남긴다.
- 리샘플링·PC 억제 수식/계수·반올림/양자화·패킷 크기·480-frame read·RuntimeGuard·차단 출력 수명주기 코드는 변경하지 않았다. AST 비교 테스트로 해당 추출 블록과 수정 고지 외 vendor 실행 코드가 같음을 검사한다.
- `test_compat.py`의 원문 해시 검사를 삭제하지 않고 보존 fixture로 옮겼다. 이제 원문 runpy 실행과 수정된 실제 namespace/run을 독립 비교한다.

## 측정 경계

`benchmark_qa134_dsp.py`는 실제 Engine nested Stream과 실제 vendor 추출 AST를 로드한다. 가짜 transport/guard만 사용하며 실제 device/PortAudio를 열지 않는다. 고정seed 1341201, warmup64block, repeat9×350block, 11개의 채널/속도/정책 조건으로 측정한다. 출력 지문 반복 일치는 결정성 증거이며 독립 수치 oracle는 별도 회귀 테스트다. stage·cProfile·allocation은 전체 경로 시간분포와 분리한다.

첫 계측의 10-stack tracemalloc 장기 추적은 처리 비용이 과도하여 자기 계측 프로세스만 Ctrl+C로 중단했다. 11-case timing summary·profile·당시 harness를 `reports/qa-134-final/dsp-interrupted.*`에 보존했고, 이 실행은 완료된 baseline으로 세지 않는다. 장기 할당 추적을 제외한 bounded 재실행 `dsp-baseline.json`은 정상 완료됐으며 반복별 raw time·소스 전후 일치·manifest 기준 commit을 기록한다. 장시간 자원 증거는 별도의 실제 Engine 모의 soak가 담당한다.

아래 수치는 오프라인 처리 비용이며 실제 음향→진동 종단 지연이 아니다.


## 결과와 변경 채택 근거

독립 측정 slot에서 source별 실행을 순차 수행했다. 기본 측정은 같은 seed/32-input corpus/controls/warmup64/350block×9회다. 전체 처리 시간은 계측하지 않은 실제 Stream.read→mixer→vendor front→vendor resample→duplicate→Stream.write 경로에서 잰다. 별도 stage run은 구간별 시간을 기록한다.

| 조건 | baseline 전체 ms/block (반복 평균들의 중앙값 ± 표준편차) | 수정 후 | front 추출 μs 전→후 |
|---|---:|---:|---:|
| 2ch 기본 48k | 0.876 ± 0.052 | 0.906 ± 0.049 | 0.50 → 0.50 |
| 2ch bypass 48k | 0.029 ± 0.002 | 0.031 ± 0.002 | 0.30 → 0.30 |
| 2ch pure 48k | 0.029 ± 0.002 | 0.031 ± 0.002 | 0.30 → 0.30 |
| 6ch front only 48k | 1.270 ± 0.102 | 0.931 ± 0.028 | 260.75 → 9.70 |
| 6ch hard 48k | 1.668 ± 0.127 | 1.339 ± 0.049 | 270.10 → 9.50 |
| 6ch soft 48k | 1.553 ± 0.370 | 1.289 ± 0.033 | 264.50 → 9.50 |
| 6ch bypass 48k | 0.672 ± 0.048 | 0.419 ± 0.014 | 203.60 → 8.00 |
| 8ch soft 48k | 1.585 ± 0.069 | 1.305 ± 0.027 | 270.50 → 9.60 |
| 2ch 44.1k | 1.498 ± 0.106 | 1.351 ± 0.033 | 0.50 → 0.50 |
| 6ch 44.1k | 2.084 ± 0.155 | 1.757 ± 0.019 | 261.85 → 9.50 |
| 8ch soft 96k | 1.242 ± 0.046 | 0.975 ± 0.051 | 224.40 → 9.40 |

수정이 실행되지 않는 2ch에서도 시간대별 변동이 관측되므로 위 순차 비교만으로 효과를 확정하지 않았다. 동일 프로세스의 같은 실제 Engine/DSP에서 **원문·수정 vendor 추출 AST만 교대**하는 AB/BA 9쌍으로 효과를 확인했다. 입력/설정/warmup/반복 수는 동일하다.

| AB/BA 조건 | 원문→수정 중앙값 μs/block | 쌍별 감소율 중앙값 | 감소율 표준편차 | 9쌍 최소~최대 |
|---|---:|---:|---:|---:|
| 6ch hard 48k | 1518.00 → 1276.26 | 15.83% | 2.02 percentage points | 12.32~18.52% |
| 8ch soft 48k | 1542.91 → 1325.58 | 15.09% | 3.93 percentage points | 7.65~21.26% |

모든 쌍이 개선됐으며 전후 마지막 출력 bytes SHA가 같다. 11개 조건 전체의 입력 SHA와 96block 누적 출력 SHA도 전후 일치한다. source 입력 지문 전후 일치가 각 JSON에 기록돼 있다. 44.1k에서 기존 480→522frame 패킷 의미를 그대로 유지한다.

500block/1-stack의 짧은 tracemalloc 진단(6ch hard)은 retained 67,642→64,156bytes, peak 415,531→345,251bytes다. telemetry deque는 양쪽 모두 564entry이며 초기 증가를 포함한다. 반복 장기 누수 판정이 아니라 일시 할당 비교다. 실제 Engine 장기 모의 자원/큐 검증은 별도 soak 결과를 따른다.

선택한 최적화는 front 채널 추출 한 곳뿐이다. baseline profile에서 core/SciPy 필터와 mixer도 큰 비용이지만 수식/상태를 바꾸지 않았다. peak meter 약10.5μs와 duplicate 약10μs 규모는 이번에 수정하지 않았다. offline block당 비용 감소가 실제 controller 지연 감소·호환성·체감 품질을 입증하지 않는다.

## 독립 검증과 발견한 후보 회귀

- `test_qa134_final_dsp`, `test_compat`, `test_optimization`, `test_exact_optimization`: **21개, 12.348초 OK**. 신규8개 포함, skip 없음.
- 수정 전 원문 vendor + 이전 mixer/filter fixture와 실제 run 경로 **92,160 input frames** 비교, bytes·stream open 인수 일치. 1/2/6/8ch, 44.1/48/96k, NumPy 사용/미사용, pure/bypass/filter와 live control 변경 포함.
- 기존 독립 필터 **490,500frames / 1,800blocks** float·PCM 일치. 기존 mixer/duplication 상태·소유권·잘못된 길이 검사도 통과했다.
- 새 direct extraction 비교: int16 전 범위, 1/2/3/4/6/8/17ch, 빈/부분 frame, bytearray/view, 비연속·비byte buffer, NumPy fallback, unusual channel 값. stereo는 원본 object identity까지 보존한다.
- GUI 담당 독립 리뷰가 제안한 `empty bytes + channels=sys.maxsize`에서 최초 후보가 원문의 b'' 대신 NumPy ValueError를 내는 회귀를 실제 **1FAIL**로 확인했다. `total > 0` fastpath guard로 빈 입력은 원문으로 보내고 위21개 검사에 해당 반례를 포함해 통과시켰다. 이는 이전 제품 결함이 아닌 최적화 후보의 리뷰 중 발견·수정한 회귀다.
- vendor AST 비교는 추출 if 블록과 module 수정고지 외 실행 코드가 원문과 같음을 강제한다. RuntimeGuard·filter·resampler·출력/장치 초기화·재연결 정책은 바꾸지 않았다.

## 증거

- `reports/qa-134-final/dsp-baseline.json`, `.log`, `.profile.txt`: 완료된 baseline. 당시 harness는 `dsp-baseline-harness.py`로 보존.
- `dsp-after.json`, `.log`, `.profile.txt`: 수정 후11조건. `dsp-comparison.json`: 입력/출력 동일 여부 및 전후 집계.
- `dsp-paired.json`: AB/BA 각9쌍 raw sample 요약·순서·출력 SHA·fixture SHA. 전체 timing과 같은 실제 Engine에 추출 블록만 교체한 비교다.
- `dsp-allocation-before.json`, `dsp-allocation-after.json`: 각각64 warmup +500blocks, trace depth1.
- `dsp-candidate-edge-before.log`: 후보 경계회귀1FAIL. `dsp-regression.log`: 수정 후21개OK.
- `dsp-interrupted.log`, `.profile.txt`, `dsp-interrupted-harness.py`: 완료 baseline으로 세지 않는 중단 계측.

각 실행의 명령·환경·소스 지문·harness 지문은 JSON에 있다. `baseline_commit`는 보존된 baseline-source manifest의 commit이며, enclosing Git HEAD와 별도 필드다. build/최종 소스 인계 지문은 최종 전체 QA 문서와 manifest를 따른다.
