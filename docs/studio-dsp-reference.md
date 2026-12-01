# Studio LPF·Envelope 이식 전 조사

확인일: 2026-12-01 (Asia/Seoul). 범위는 출처·고지와 다음 수치 비교의 설계다. DSP 구현, C++ 참조 실행기, golden 출력은 아직 만들지 않았다.

## 고정한 소스

Studio 기준은 `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`이며 이번 공개 HEAD 조회도 같았다. 버전명 대신 커밋과 Git blob SHA로 식별한다.

| 파일 | Git blob SHA |
|---|---|
| `src/audio.cpp` | `6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e` |
| `src/config.h` | `3dee46577e8c6380f7e03069ae121321336dbbd1` |
| `src/config.cpp` | `10b544503f4edc9b04a1381ead377d3c1f319489` |
| `LICENSE` | `888de7db2375a01a6ea45d49a410cd0a5640e9d0` |

조회는 GitHub 연결 도구의 파일/커밋 API로 수행했다. 소스의 별도 로컬 복사본은 만들지 않았으며 다음 실행기 구현 시 동일 커밋·blob을 재확인해야 한다.

## 라이선스 이력: 확인한 사실

1. [dbf77e3c](https://github.com/artzox/DS5Dongle-Studio/commit/dbf77e3c710ce7bd62d1f18d6445ced7bd5b5e3b)는 `src/audio.cpp`에 MPL-2.0 파일 헤더를 추가했다. 해당 diff를 확인했다.
2. [4f0805c9](https://github.com/artzox/DS5Dongle-Studio/commit/4f0805c92c44b64b1d3a48632ccd06c2a998b7e3)는 기존 MPL 헤더를 유지하면서 auto-haptics 변경에 대한 MIT 고지와 LPF·Envelope·Gate 등을 추가했다. 당시 작성자 표기는 Serge이고 현재 파일은 artzox로 표기한다. 사람의 법적 동일성까지 확인한 것은 아니다.
3. 위 추가 커밋의 부모 `ec30c95b2ebc124fa23c4a41e77bd85db479d310`의 audio.cpp에는 MPL 헤더가 있고 `auto_haptics_lowpass_hz`는 없다. 추가 diff에서 관련 분석 블록이 새로 들어왔음을 확인했다.
4. 기준 커밋까지 `src/audio.cpp` 경로의 커밋 목록을 조회했다. 마지막 변경인 `2687a1057f4f3c7ad754e775040f362bc0858caa`의 파일 blob은 기준 커밋의 것과 동일하다. 모든 후속 변경의 저작권 계보를 개별 감사한 것은 아니다.
5. 현재 [루트 LICENSE](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/LICENSE)는 MIT이며 awalol·artzox 고지를 담고 있다. [audio.cpp 앞부분](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp#L1-L14)에는 변경의 MIT 고지와 파일의 MPL 고지가 모두 남아 있다.

### 이식 시 취급 방향 — 결론과 미확정 부분

- **고지의 공존 원인은 이력으로 확인했지만, 파일 전체의 MIT 단독 재허락이나 이중 라이선스 선택권이 확인된 것은 아니다.** 루트 LICENSE만 보고 MPL 헤더를 삭제하지 않는다.
- 다음 로컬 참조 실행기/직접 이식은 파일의 MPL-2.0 조건을 고려한 별도 파일로 두고 기존 MIT 저작권·출처 고지도 보존하는 방안을 추천한다. 이식 범위, 원본 커밋·줄, 수정자/수정 내용을 기록하며 DS5Light 자체 라이선스로 덮어쓰지 않는다. 이는 보수적인 개발 방안이지 권리 관계가 모두 확정됐다는 뜻은 아니다.
- MPL 본문은 기존 코드가 포함된 새 파일도 Modifications에 포함하고, 해당 소스 배포와 고지 보존을 규정한다. 별도 파일로 결합한 Larger Work는 해당 부분의 조건을 지키며 다른 조건으로 배포할 수 있다. 파일 분리는 고지·책임 구분을 위한 것이며 MPL 의무를 없애는 수단이 아니다. [MPL 2.0 §§1.7, 1.10, 3.1–3.4](https://www.mozilla.org/en-US/MPL/2.0/)
- Mozilla FAQ는 사적 이용·수정과 외부 배포의 의무를 구분한다. 현재 로컬 연구와 향후 배포 검토를 구분한다. [공식 FAQ Q5–Q10](https://www.mozilla.org/en-US/MPL/2.0/FAQ/)
- MIT만 적용해 배포하려면 대상 블록의 권리·라이선스 범위를 권리자에게 확인하거나 명시적인 재허락 근거를 확보해야 한다. 이번에는 외부 문의나 배포를 하지 않았다. 특정 언어로 번역했다는 이유만으로 고지가 불필요하다고 판단하지 않는다.

## 수치 참조 범위

첫 구현 후보는 **split OFF의 LPF + 절댓값 Envelope**까지만이다. 이 단계의 출력은 샘플별 stereo 분석 강도이며 XInput 두 모터 값이 아니다. split/Gate/강도 곡선/파형 합성/Mix를 제외한 부분 검증이므로 전체 오디오햅틱 재현으로 설명하지 않는다.

### 입력과 출력

- 48,000Hz, 유한한 float32 `(frames, 2)`를 사용한다. 이미 선택된 오디오 L/R을 입력한다. 채널 선택·합산·리샘플링은 별도 단계다.
- 원본의 분석 입력은 int16을 32768로 나눈 값이다. 첫 참조 벡터는 이 격자에서 생성한다. 이후 PC 필터와 연결할 때도 기존 int16 양자화 경계를 보존하는 참조와 양자화 없는 float 입력을 분리한다. 현재 `suppress_stereo_pcm`의 float 출력을 바로 붙이는 것과 기존 Studio 입력은 바이트 단위로 같다고 가정하지 않는다.
- 비교 출력: LPF 결과 `fl/fr`, 기본 Envelope `env_l/env_r`, 호출 후 각 필터 상태. Gate 이후 값이나 반송파 샘플을 대신 비교하지 않는다.

### 원본 연산 의미

근거: [계수·상태 정의 L250–291](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp#L250-L291), [분석 루프 L459–510](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp#L459-L510).

- LPF 계수는 `1 − exp(−2π fc / 48000)`이다. 한 샘플에서 각 pole을 앞 단계의 **갱신된 값**으로 순차 갱신한다. slope 6/12/24는 1/2/4 pole에 대응한다. Butterworth 필터로 대체하지 않는다.
- 각 채널에서 LPF 출력의 절댓값을 취한다. 절댓값이 이전 Envelope보다 큰 경우 attack=0.15, 나머지는 release=`0.030 − (smooth/100)×0.028`을 적용한다. RMS나 블록당 한 번의 갱신으로 바꾸지 않는다.
- 계수·상태는 float 기반이다. C++의 float 상수, 연산 순서, `expf`, 중간 반올림을 기록한다. Python 기본 float64 또는 임의 fast-math 결과를 그대로 동등 기준으로 삼지 않는다.
- 상태는 원본 함수의 static으로 유지된다. slope를 낮추면 사용하지 않는 뒤쪽 pole은 갱신되지 않는다. 모드 OFF에서는 분석 상태 갱신을 건너뛴다. cutoff 변경은 계수 캐시를 갱신하지만 LPF 상태를 초기화하지 않는다. `audio_init()`에도 이 지역 static들을 명시적으로 초기화하는 코드가 없다. 이 상태 의미와 향후 PC 세션 정지 시 리셋 정책을 구분한다.

### 설정 경로의 차이

근거: [config.cpp](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/config.cpp#L160-L168).

| 설정 | 검증된 설정 경로 | audio.cpp의 직접 방어/해석 |
|---|---|---|
| cutoff | 20~400 밖이면 60 | 동일 |
| smooth | 100 초과면 40 | 100 초과면 50 |
| slope | 6/12/24 외에는 12 | 24 이상→4, 12 이상→2, 나머지→1 pole |
| auto mode | 2 초과면 0 | 0보다 크면 분석 실행 |

첫 비교는 유효 설정만 대상으로 하고, 잘못된 값 검증과 DSP 방어 경로는 별도 사례로 표시한다. 서로 다른 fallback을 하나의 기본값으로 합치지 않는다. 동봉 프로필의 LPF 80Hz/slope 24/smooth 30은 참고 사례 한 개이며 사용자 설정이 아니다. 이 프로필은 실제로 split ON이므로 split OFF 시험의 전체 프로필 재현을 주장할 수 없다.

## 조사 당시 제안한 비교 — 후속 실행 결과는 studio-dsp-comparison.md 참조

| 사례 | 비교 목적 |
|---|---|
| 0, ±DC, 단일 impulse, step 후 무음 | 초기 상태, 극성 대칭, attack/release·감쇠 꼬리 |
| 좌측만 입력, 역상, 서로 다른 좌우 신호 | 채널별 독립 상태, 임의 모노화 방지 |
| cutoff 아래/근처/위 정현파, 고정 seed 잡음 | pole 수·주파수 응답과 연산 순서 |
| cutoff 20/60/80/400, slope 6/12/24, smooth 0/30/100 | 유효 경계와 참고 설정 |
| 동일 입력을 1/17/48/239/240/480 및 혼합 길이로 분할 | 호스트 블록 크기에 관계없는 샘플별 상태 연속성 |
| cutoff/slope/smooth 변경, OFF→ON, 명시적 새 세션 | 상태 유지와 의도적 리셋의 차이 |

- 원본 관련 블록의 C++ 참조 실행기와 PC 후보를 분리해 같은 float32 입력·유효 설정·초기 상태로 비교하는 안을 권한다. 공유 구현 하나를 양쪽에서 호출하는 자기 비교는 피한다. 컴파일러/버전/최적화·FP 옵션·라이브러리와 입력 seed를 기록한다. 현재 `cl`, `clang++`, `g++`는 PATH에서 발견하지 못했으며 설치 가능 여부까지 조사한 것은 아니다.
- 원본 하드웨어 산술과 호스트 C++도 자동으로 동일하지 않다. 먼저 호스트 참조와 이식 후보의 중간값·최종 상태를 비교하고, 그것을 실제 동글 비트 일치로 확대하지 않는다.
- float32 상태·상수와 평가 순서를 보존한다. 첫 측정에서 최대 절대 오차·상대 오차·ULP 및 발생 샘플을 보고한다. 허용 오차의 최종값은 아직 정하지 않았다. 동일 구현 내 블록 분할 결과는 바이트 일치를 목표로 하고, 언어 간 오차 기준은 참조 환경의 차이를 분석한 후 고정한다. 테스트를 통과시키려고 허용치를 사후에 무조건 늘리지 않는다.
- Gate, split 기여도, Intensity 곡선, 반송파·tanh 및 Mix 제한은 후속 범위다. 모터 곡선·주기·체감은 별도의 검증이며 이 조사에서 정하지 않는다.

## 조사 세션 당시 검증의 한계

소스·이력·공식 라이선스 문서를 읽고 호출 경계/수식을 대조했다. C++ 빌드, 수치 비교, 새 DSP 테스트, Windows 캡처, 실제 컨트롤러 검증은 수행하지 않았다. 이전 PC 회귀 84개는 이번에 재실행하지 않았고 보고서에 기록된 소스 등 52개 파일의 SHA256이 그대로임을 확인했다. `git diff --check`도 통과했다.

후속 세션(2026-12-01)에서 split OFF 최소 참조/후보와 수치 비교를 수행했다. 실제 실행 결과·명령·한계는 [studio-dsp-comparison.md](studio-dsp-comparison.md)에 기록했다. 위 미실시 표기는 이 문서를 처음 작성한 조사 시점의 상태다.
