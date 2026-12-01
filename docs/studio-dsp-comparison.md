# Studio LPF·split·Envelope 오프라인 수치 비교

2026-12-01, Windows 10 build 19045에서 LPF·split·대역별 Envelope부터 Gate 직전까지의 부분 분석 경계를 검증한다. 실제 동글·게임패드는 사용하지 않았다. 앱 통합이나 XInput 출력은 추가하지 않았다.

## 구현과 경계

- `studio_analysis.py`: NumPy float32 독립 후보. 48kHz 정규화 stereo PCM을 받아 LPF·Envelope와 진단 상태를 반환한다. 채널은 아직 오디오 좌우이며 모터 두 채널이 아니다. 실시간 성능은 측정하지 않았다.
- `tests/reference/studio/lpf_envelope.cpp`: 원본의 LPF·Envelope 갱신 블록을 보존한 C++ 참조. 유효 설정의 계수 수식과 1/2/4 pole 갱신 순서를 유지한다. 장치 의존 부분 대신 파일 입출력만 추가했다.
- 원문·고지·수정 내역은 `tests/reference/studio/`에 있다. 원문 커밋은 `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`, 출처·라이선스 이력은 `studio-dsp-reference.md` 참조. 파일 단위 MPL 고지와 MIT 고지를 함께 보존한다.
- 시험 입력은 int16/32768 격자의 float32이다. DS5Light의 int16 출력 경계를 생략한 통합은 아직 하지 않았다. 호출자가 이미 48kHz/선택된 stereo를 제공한다고 가정한다.
- OFF 동안 상태를 동결하고, 설정 변경 시 기존 상태를 유지하며 미사용 pole도 동결한다. 새 Python 인스턴스/참조 reset은 새 세션을 뜻한다. 원본 `audio_init()`이 static 상태를 리셋한다는 뜻이 아니다.
- 유효 cutoff 20~400, slope 6/12/24, smooth 0~100만 받는다. 잘못된 설정의 config/DSP fallback 차이는 구현하지 않았으며 입력을 거부한다.

## 재실행

저장소 루트 PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts\compare_studio_analysis.py
.\.venv\Scripts\python.exe scripts\run_pc_baseline.py
```

비교 도구는 `work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe`가 필요하다. 기존 `BUILD_FROM_SOURCE_KO.txt`가 지정한 Zig 0.13.0 Windows x64 ZIP을 사용했다. ZIP SHA256 `d859994725ef9402381e557c60bb57497215682e355204d754ee3df75ee3c158`을 확인했다. 앱 런타임 의존성이 아니라 참조 빌드용이다. 자동 다운로드는 하지 않는다.

C++17, `-O2 -nostdlib++ -fno-fast-math -ffp-contract=off`로 빌드한다. C 헤더/stdio/expf만 사용하며 Zig의 Windows GNU 대상 C 런타임을 사용한다. C++ 표준 라이브러리를 링크하지 않는다. 호스트 M_PI가 없을 때 원본 float32 변환에 필요한 π 상수를 정의했다. Python 3.12.14 x64 / NumPy 2.4.4에서 비교했다.

## 이전 split OFF 세션 결과

| 검사 | 결과 |
|---|---|
| cutoff 20/60/80/400 × slope 6/12/24 × smooth 0/30/100 × 입력 8종 | 288개 통과 |
| 설정 전환·OFF→ON·새 세션 연속 시나리오 | 1개 통과 |
| 전체 592,224프레임의 filtered L/R, envelope L/R, 8개 pole 상태, 2개 계수 | 모든 float32 값 일치; 최대 절대·상대 오차 0, ULP 0 |
| Python 블록 길이 1/17/48/239/240/480/혼합 × 3 slopes | 21개 바이트 일치 |
| 무음·좌측만 입력·OFF 상태 동결, 잘못된 설정/형식/비유한/범위 초과 입력 | assertion 통과 |
| 기존 PC 회귀 | 84개 통과, 실패/오류/건너뜀 0, 30.302초 |

입력 8종은 무음, ±DC, 왼쪽 impulse, 역상 step→무음, 고정 seed(20261201) 잡음, cutoff의 0.25/1/4배 정현파다. 정현파의 오른쪽은 다른 진폭·주파수를 사용한다. 각 기본 사례는 2,048프레임이며 전환 시나리오는 2,400프레임이다. 모든 가능한 설정·장시간 감쇠 꼬리를 포괄하지 않는다.

`reports/studio-analysis/latest.json`에 필드별 오차, 최대 절대 오차 발생 사례/샘플, 환경·컴파일 명령·입력과 소스 SHA256을 기록한다. 오차가 전부 0이면 첫 샘플이 표시된다. 기준은 해당 호스트의 float32 값 일치이며 임의 허용치를 추가하지 않았다. `input.bin`, `reference.bin`도 남긴다. 보고서/실행 파일은 Git 제외 로컬 생성물이다. 비교 실패는 종료 코드 1을 반환한다.

최초 회귀 실행은 도구체인 첫 빌드/압축 해제와 겹쳐 subprocess 30초 시간 초과 2개가 발생했다(82개 통과). 코드·시간 제한을 바꾸지 않은 재실행에서 84개가 통과했다. 최초 증거는 `reports/pc-baseline/initial-timeout.*`, 최종은 `latest.*`이다. 최초 빌드의 M_PI 누락을 보완했으며, 불필요한 libc++ 초기 빌드는 중단하고 C 런타임만 사용하는 최종 명령으로 빌드했다.

## 미검증

아래 최신 결과도 호스트 참조와 후보의 일치이며 Pico 펌웨어/실제 동글의 비트 일치 보증이 아니다. 실시간 부하, 캡처, Gate, 강도 곡선, 반송파·tanh·Mix 제한, XInput 모터 매핑·정지/오류·실제 체감은 미검증이다. 동봉 프로필은 split ON이므로 이번 결과는 그 프로필 전체의 재현이 아니다. 다음 추천은 남은 계수 차이의 기준 정책 결정이며 자동 착수하지 않는다.

## split 확장 — 2026-12-01

원본 `audio.cpp` L268–278 및 L493–511을 대조했다. split 저역은 **원본 PCM**에 적용한 2-pole LPF이고, 고역은 메인 LPF 결과에서 그 저역을 뺀 값이다. 두 대역의 절댓값에 각각 attack/release를 적용한 뒤 low/high gain을 곱해 더한다. 이 값은 Gate 이전 분석 강도이며 모터 출력이 아니다. crossover가 메인 cutoff보다 높더라도 임의로 정렬하거나 제한하지 않는다.

유효 crossover는 0(OFF) 또는 30~200Hz, gain은 0~100이다. `config.cpp`의 지정 커밋(blob `10b544503f4edc9b04a1381ead377d3c1f319489`)을 다시 조회해 확인했다. 잘못된 설정의 clamp/fresh-flash 처리는 이번 경계에서 재현하지 않고 거부한다. crossover 변경은 상태를 유지한다. split OFF와 전체 분석 OFF에서는 split 상태·계수가 동결된다. 가중치 0은 상태 갱신을 끄지 않는다.

Python 후보와 C++ 참조의 진단 열을 14개에서 29개로 확장했다. 프로토콜과 열 순서는 `tests/reference/studio/README.md` 참조. 기존 앱에서는 아직 사용하지 않는 실험 경계다.

첫 비교(830사례)에서 NumPy float32 `exp`와 호스트 C++ `expf`의 반올림 차이를 발견했다. crossover 계수 최대 절대 오차는 `5.960464477539063e-08`, 가중 Envelope 최대 절대 오차는 `5.4836273193359375e-06`이었다. 최초 실패 보고서는 `reports/studio-analysis/split-initial-numpy-exp.json`으로 보존했다. 허용치를 완화하지 않고 float32 지수 입력 → Python `math.exp` → float32 반올림 → float32 뺄셈으로 계수 생성을 보완했다. 다른 호스트의 libm 일치까지 보장하는 것은 아니다.

검증 입력: 기존 289사례에 crossover 30/50/100/200 × cutoff 20/80/400 × slope 6/12/24 × smooth 0/30/100 × gain (100/100,100/40,0/100,100/0,0/0)의 540사례, split 전환 1사례를 추가했다. 새 기본 사례는 impulse·잡음·step/무음·crossover 주변 정현파를 이어 붙인 1,360프레임이다. 별도로 cutoff 20~400Hz의 모든 정수 381개를 순회하면서 crossover 30~200Hz의 모든 정수도 포함하여 계수를 비교한다. 이 계수 sweep을 모든 설정의 시간 응답 검증으로 확대하지 않는다.

독립 의미/상태 검사 명령:

```powershell
.\.venv\Scripts\python.exe -m unittest test_studio_split -v
```

`test_studio_split.py`는 raw-input 분기, high=filtered-low, gain과 상태 갱신의 분리, 무음·채널 독립·극성, split/전체 OFF 동결·복귀를 검사한다. 고정 split 설정 21개와 전환 시나리오 7개의 블록 분할 바이트 일치를 검사하며 기존 비교 스크립트의 split OFF 21개는 유지한다.

### 최종 결과와 남은 문제

- 수치 비교 총 **1,211사례 / 1,329,885프레임**. 기존+split 시간 응답 830사례/1,329,504프레임의 모든 29개 값은 정확히 일치했다. 기존 split OFF 참조의 첫 14열은 이전 세션 바이너리와 바이트 일치했다.
- 계수 sweep에서는 main 167/197/281/298/318/371Hz, split 167/197Hz에 차이가 남았다. 최대 계수 절대 오차는 `5.960464477539063e-08`, 최대 계수 ULP는 32다. 이는 `1-exp` 뺄셈 전 exp 값의 1 ULP에 해당한다. 따라서 엄격한 비교 실행기는 **종료 1, passed=false**이며 전체 float32 일치는 미달이다. 이 주파수들의 비무음 시간 응답 오차는 이번에 추가 측정하지 않았다.
- Python 계수는 유효 main 정수 주파수 381개 모두 80자리 Decimal.exp를 float32로 반올림한 기준과 일치했다. 이것이 실제 Pico 펌웨어의 산술을 보장하지는 않는다. Windows GNU 호스트 expf와 수학적 반올림 기준 중 어느 것을 장기 이식 기준으로 삼을지는 미결정이다. 허용 오차·계수 테이블·C 런타임 의존성을 임의로 도입하지 않았다.
- 독립 unittest **5개 통과**, 그 안의 블록 분할 검사 28개와 기존 split OFF 21개를 합쳐 **49개 바이트 일치**. 기존 PC 회귀 **84개 통과**, 43.559초. 앱·캡처·패드는 미실행이다.
- 증거: `reports/studio-analysis/latest.json`, `latest.log`, `coefficient-audit.json`, `split-semantics.log`. 이전 split OFF 기준은 `split-off-baseline.json/bin`으로 보존했다. `git diff --check`, 원본 blob/그대로 추출한 split 블록, 최종 보고서 소스 해시도 대조했다.

추천 후속 목표는 **계수 참조 기준을 정하고 차이가 난 주파수의 시간 응답 오차를 측정하는 것**이다. Gate 확장은 그 뒤 별도 선택 후보로 둔다. 이번 결과는 구현·수치 비교를 끝낸 상태이며 엄격한 전체 동등성 검증을 통과한 상태가 아니다.

후속 계수 분석 세션에서 시간 응답 영향을 측정하고 PC 개발 비교 기준을 정리했다. 최신 기준과 111사례 결과는 [studio-coefficient-policy.md](studio-coefficient-policy.md) 참조. 위 엄격 비교 실패는 당시 결과로 보존하며, 동일 계수 처리식 검사 통과와 혼동하지 않는다.
