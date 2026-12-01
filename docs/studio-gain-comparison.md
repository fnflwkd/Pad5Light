# Intensity·haptics gain 배율 검증

2026-12-01. `studio_gain.py`의 `studio_gain(intensity, haptics_gain, mode)`를 추가했다. 입력은 Intensity 정수0~200, 유한 H 1~2, mode 정수0/1/2이며 반환은 float32 배율이다. 설정값과 곱셈 순서의 의미는 `studio-gain-boundary.md`를 따른다. 앱·분석 실행 경로·파형·모터에 연결하지 않았다.

## 구현 범위

- `n=float32(I)/200`, `curved=n*sqrt(n)`, 활성 mode의 `G=(curved*9)*float32(H)` 순서를 보존했다. mode0은0, mode1/2는 같은 derived 배율을 반환한다. 함수는 상태를 갖지 않는다.
- 범위 밖·잘못된 타입·비유한 입력은 ValueError로 거부한다. bool도 거부하며 mode0에서도 입력을 검증한다. H의 범위는 float32 변환 전에 확인한다. 유효 H만 float32로 변환한다.
- config.cpp의 잘못된 설정 복원 정책은 이 함수에 넣지 않았다. 설정 로딩 계층과 DSP 입력 계약을 혼합하지 않는다. mode0/I0의 결과0은 derived 배율만 뜻하며 native/rumble 전체 음소거가 아니다.
- 결과는0~18의 배율이다. 0~1 clamp나 XInput WORD 변환, Envelope에 대한1.5승, genv와의 곱셈, tanh는 포함하지 않는다. 배율9는 Studio 참조값이며 Flydigi 모터 보정값으로 확정한 것이 아니다.

`tests/reference/studio/gain_probe.cpp`는 지정 Studio 커밋 `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`의 audio.cpp L244–248 표현식을 보존한 C++ 참조다. 설정 접근만 인자로 대체했다. 원문과 해당 블록 일치를 대조했고 MPL/MIT 고지를 보존했다. Python 후보와 참조는 별도 계산이다.

## 재실행

```powershell
.\.venv\Scripts\python.exe scripts\compare_studio_gain.py
.\.venv\Scripts\python.exe -m unittest test_studio_gain -v
```

Windows19045 / Python3.12.14 / NumPy2.4.4 / Zig0.13.0. 기존 도구체인 위치와 준비는 `studio-dsp-comparison.md` 참조. C++17/O2, `-nostdlib++ -fno-fast-math -ffp-contract=off`로 빌드한다.

## 실제 결과

| 검사 | 결과 |
|---|---|
| I201개 × mode3개 × H9개 | 5,427사례 일치 |
| 고정 seed20261201의 추가 설정 | 2,048사례 일치 |
| OFF·0·상한·복귀·반복 설정 순서 | 6사례 일치 |
| 합계 | **7,481사례**, n/sqrt/curved/G 모두 최대 절대 오차0, ULP0 |
| 80자리 Decimal.sqrt를 float32로 반올림한 독립 기준 | 가능한 sqrt 입력201개 모두 일치 |
| 설정 의미·단조성·모드·타입/범위 검증 unittest | 3개 통과, 최종0.032초 |
| 곡선을 선형 gain으로 잘못 바꾼 오류 주입 | 참조 불일치 탐지 |

H9개는1, 1보다 큰 다음 float32, 1.1/1.25/1.3/1.5/1.75의 float32 표현, 2보다 작은 다음 float32, 2다. 참고 H≈1.3은 동봉 프로필의 예이며 사용자 설정으로 가정하지 않는다. 추가 무작위 H는 [1,2]에서 생성해 float32로 변환했다. 모든 가능한 H 비트 패턴을 전수 검사한 것은 아니다.

증거는 `reports/studio-gain/latest.json`, `latest.log`, `semantics.log`, 입력/참조 바이너리다. 보고서에 명령·환경·커밋·소스/입력 SHA256·필드별 오차를 기록했다. 참조 입력은 little-endian uint32 I/mode와 float32 H, 출력은 float32 n/sqrt/curved/G 4개다.

기존 분석·Gate·앱 코드는 변경하지 않았다. 이전 Gate 보고서7개 및 PC 회귀52개 파일 지문이 현재와 같음을 확인했다. 따라서 Gate/전체 수치 비교와84개 PC 회귀는 이번에 재실행하지 않았다. `git diff --check` 통과. 이번 일치는 호스트 설정 배율 검증이며 Pico 펌웨어·전체 DSP·실시간 성능·실제 패드 검증은 아니다.

다음 추천은 현재 분석 단계의 블록 연결 방식과 처리 비용을 측정하는 작은 실험이다. 아직 제품 경로에 연결하거나 대규모 최적화·GUI·출력 구현을 시작하지 않는다.
