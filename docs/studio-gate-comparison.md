# Studio Gate 상태·전환 검증

2026-12-01. 기존 LPF/split/Envelope 뒤의 Gate만 추가했다. 앱·캡처·XInput·반송파·강도 곡선·출력 제한은 이번 범위 밖이다.

## 원본 의미와 구현 경계

지정 Studio 커밋 `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`의 보존 원문 `tests/reference/studio/audio.cpp.upstream` L516–532를 대조했다. 원본 blob과 참조 산술 블록 일치를 확인했다.

- threshold = gate × 0.001, knee = 0.04. 목표 gain은 `(weighted_envelope-threshold)/knee`를 0~1로 제한한다.
- 목표가 현재 gain보다 크면 0.20, 그렇지 않으면 0.02로 샘플마다 상태를 갱신하고 Envelope에 곱한다. 주석의 ms 표현을 타이머로 구현하지 않았다.
- gate=0은 출력만 우회하며 gain 상태를 동결한다. 전체 분석 OFF도 상태를 동결한다. 재활성화 시 기존 상태를 사용한다. 새 인스턴스는 새 시험 세션이며 원본 `audio_init()`의 reset을 뜻하지 않는다.
- 후보는 유효 정수 설정 0~100만 받는다. 원본의 잘못된 설정에 대한 방어 fallback을 외부 설정 검증 정책으로 합치지 않는다.
- `StudioGate.process()`는 float32 비음수 stereo Envelope를 받는다. 출력 4열은 gain L/R, Gate 적용 Envelope L/R이다. OFF 출력 0은 진단 규약이다. 오디오 PCM 또는 XInput 두 모터 값으로 취급하지 않는다.

`studio_analysis.py`에 독립 `StudioGate`를 추가했고 기존 `StudioAnalysis`의 29열 반환은 유지했다. 실험 실행기에서 두 단계를 연결해 검증하며 제품 실행 경로에는 연결하지 않았다.

원본 Gate 표현식은 `tests/reference/studio/gate_reference.h`에 분리 보존했다. static 변수를 명시적인 참조 상태로 옮기고 설정 접근을 인자로 대체했다. MPL/MIT 고지는 유지한다. `gate_probe.cpp`는 직접 Envelope 입력 시험용이다. 기존 C++ 참조는 `STUDIO_GATE_REFERENCE` 빌드에서만 Gate를 연결하며, 기본 빌드의 9개 헤더/29개 출력 규약은 유지한다.

## 실행과 결과

```powershell
.\.venv\Scripts\python.exe scripts\compare_studio_gate.py
.\.venv\Scripts\python.exe -m unittest test_studio_gate test_studio_split -v
```

Windows 19045 / Python 3.12.14 / NumPy 2.4.4 / Zig 0.13.0. 기존 C++17/O2, fast-math 및 FMA contraction 금지 옵션으로 3개 참조 실행기를 새로 빌드했다. 도구체인 위치·준비는 `studio-dsp-comparison.md` 참조.

| 검사 | 결과 |
|---|---|
| 모든 gate 0~100, threshold/knee의 인접 float32 값, 채널별 다른 Envelope, 전환 | 102사례 / 30,528프레임의 4열 정확히 일치 |
| 계수가 다른 cutoff 6개 × slope 2 × split 2 × gate 3, 전환 추가 | 73사례 / 112,320프레임의 33열 동일 계수에서 정확히 일치 |
| 실제 계수 차이 사용 | raw_host_exact=false, Gate gain 최대 차이 2.6226043701171875e-06 |
| 실제 계수 사용 Gate 출력 차이 | L/R 최대 절대 오차 4.6193599700927734e-07 |
| 임계값 아래/전이/완전 개방 구간 분류 차이 | 이번 입력에서 0개 |
| 독립 Gate 및 기존 split unittest | 10개 통과, 9.472초 |
| Gate 블록 분할 1/17/48/239/240/480/혼합 | 설정·OFF 전환을 포함한 7개 바이트 일치 |
| 잘못된 초기 gain=1 오류 주입 | 참조 불일치 탐지 |
| 기존 기본 C++ 참조 회귀 | 이전 314,880프레임 참조 바이너리와 바이트 일치 |

연결 입력은 threshold와 knee를 지나 상승·하강하는 int16 격자 stereo PCM이며 양 채널은 역상이다. 직접 Gate 시험은 채널마다 다른 입력을 사용한다. 연결 시험은 main 167/197/281/298/318/371Hz, slope 6/24, split 0/167Hz, gate 1/30/100, smooth30, gain100/40이다. 전환에는 split197Hz와 OFF·우회·복귀·reset도 포함했다.

출력 최대 오차는 cutoff167/slope24/split0/gate100, 샘플811에서 발생했다. 참조 0.1269717961549759 / 후보 0.1269722580909729, 해당 사례 RMS 1.697004367702793e-07이다. 관측 오차를 일반 허용치나 체감 차이로 환산하지 않는다. 전체 입력에서 임계값 분류가 항상 같다는 뜻도 아니다.

`reports/studio-gate/latest.json`에 사례별 오차·위치·기준값, 환경·컴파일 명령·소스/입력 해시와 참조 결과를 기록한다. `passed=true`는 직접 Gate 일치와 동일 계수 연결 비교 통과다. 실제 계수 사용의 불일치는 별도 표시한다. 이전 엄격 비교 실패 기록도 유지한다. 계수 정책은 `studio-coefficient-policy.md` 참조.

기존 84개 PC 회귀는 재실행하지 않았다. 관련 52개 파일 지문이 그대로임을 확인했다. 기존 대규모 1,211사례/계수 감사 전체도 재실행하지 않았으며, 이번 참조 바이트 회귀와 split 테스트를 수행했다. `git diff --check` 통과. 실제 게임 캡처·펌웨어·패드·실시간 성능은 미검증이다.

다음 후보는 강도 곡선과 출력 제한의 이식 경계 조사다. 원본의 반송파 이후 tanh 제한을 분석 강도에 그대로 적용해 동등하다고 설명하지 않도록, PC 분석 책임과 장치 파형 합성 책임을 구분하는 작은 작업으로 진행할 수 있다.
