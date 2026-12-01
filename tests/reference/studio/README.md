# Studio LPF / Envelope 호스트 참조

- 출처: https://github.com/artzox/DS5Dongle-Studio/tree/76b2e0a762a6b0d73a9d512a68e2282fb29207cb
- `audio.cpp.upstream`: 지정 커밋 `src/audio.cpp` 원문. Git blob SHA `6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e` (체크아웃 개행은 달라질 수 있다).
- `lpf_envelope.cpp`: xinputlight, 2026-12-01 수정. 원본 LPF/Envelope 및 split 갱신 블록을 보존하고 USB/Pico/출력 처리를 제거한 별도 호스트 시험 실행기. 설정 계수는 원본 수식을 유지한다. M_PI 정의, 바이너리 입력/진단 출력, 명시적 새 세션 reset을 추가했다. reset은 원본 `audio_init()` 동작을 주장하지 않는다.
- `../../../studio_analysis.py`: 같은 수식의 별도 Python 후보. 앱에 연결하지 않았다.
- 파일 단위 MPL-2.0 고지와 auto-haptics MIT 고지를 함께 보존한다. 원본 루트 LICENSE는 `LICENSE-MIT.txt`, MPL 본문은 `MPL-2.0.txt`에 있다. 파일 전체의 MIT 단독 재허락으로 해석하지 않는다. 이력 근거는 `../../../docs/studio-dsp-reference.md` 참조.

입력은 little-endian uint32 9개 `(frames, cutoff, slope, smooth, enabled, reset, xover, low_gain, high_gain)` 뒤 interleaved int16 stereo PCM이다. 유효 설정만 시험한다. 출력은 매 프레임 float32 29개다. 기존 14개(filtered L/R, envelope L/R, pole1~4 L/R, LPF/release 계수) 뒤 split pole1/2 L/R, low/high Envelope L/R, low/high PCM L/R, 가중 Envelope L/R, crossover 계수가 이어진다.

OFF의 filtered/bands/use_env=0은 진단 표기이며 동글 출력 신호가 아니다. OFF 동안 상태와 crossover 계수는 유지한다. split OFF는 split 상태를 동결하고 단일 대역 Envelope를 선택한다. reset 시 모든 분석 상태와 crossover 계수를 초기화한다.

원본의 장치/음원 선택을 거친 48kHz 정규화 PCM부터 Gate 직전까지 검증한다. Gate, 강도 곡선, 파형 합성, 모터 전송은 포함하지 않는다. 호스트 libc/컴파일러 결과를 실제 Pico 펌웨어 비트 일치로 확대하지 않는다. 이번 확장은 원본 split 블록을 그대로 보존하고 대역별 진단 출력만 추가했다.

## Gate 참조 확장 (2026-12-01)

- `gate_reference.h`: audio.cpp L516–532 원본 표현식을 보존한 Gate 상태. 설정 접근을 인자로 대체하고 static gain을 인스턴스 상태로 옮겼다. 원본과 동일한 MPL/MIT 고지를 유지한다.
- `gate_probe.cpp`: `(frames,gate,enabled,reset)` uint32 4개 뒤 float32 stereo Envelope를 읽고 gain L/R 및 Gate 출력 L/R 4개를 쓴다.
- `lpf_envelope.cpp`를 `-DSTUDIO_GATE_REFERENCE`로 빌드하면 기존 헤더 뒤 gate uint32가 추가되어 총10개이고, 출력29열 뒤 Gate4열을 추가해 총33열이다. 기본 빌드는 기존9개/29개 프로토콜을 유지한다.
- 시험 범위·명령·결과는 `../../../docs/studio-gate-comparison.md` 참조. Gate0과 분석OFF는 gain을 동결한다. 강도 곡선·반송파·출력 제한은 포함하지 않는다.

## 설정 배율 참조 (2026-12-01)

`gain_probe.cpp`는 audio.cpp L244–248의 n→sqrt→curved→G 표현식을 보존한다. 입력은 little-endian uint32 Intensity/mode 2개와 float32 H, 출력은 float32 n/sqrt/curved/G 4개다. 유효 설정만 주입하며 원본 설정 접근을 인자로 대체했다. 파형 합성·출력 제한은 포함하지 않는다. `../../../docs/studio-gain-comparison.md` 참조.

## 파형 호스트 참조 (2026-12-01)

`waveform_reference.cpp`는 audio.cpp L452–638 중 carrier·tanh·native Mix·AA·최종 clamp 표현식을 보존한 C ABI 시험 참조다. 설정/Envelope/native PCM을 인자로 주입하고 static 상태를 호출자 버퍼로 옮겼다. 원본 게임 rumble·meter·장치 리샘플링은 제외했다. 실행용 `../../../native/studio_runtime.cpp`와 독립 컴파일하며 PCM/상태를 비교한다. 같은 호스트 sinf/tanhf 비교이며 Pico 수치 일치 주장이 아니다. 빌드와 검증은 `../../../docs/studio-runtime.md` 참조.
