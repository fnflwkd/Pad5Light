# Studio 실행용 분석과 파형 경계

2026-12-01. `studio_runtime.py`와 `native/studio_runtime.cpp`는 기존 Python 진단 구현을 유지하면서 같은 상태 갱신을 네이티브 DLL로 실행한다. 장치·GUI·XInput 호출은 없다. 새 Python 의존성 없이 기존 Zig 0.13.0과 ctypes를 사용한다.

## API와 의미

- `StudioRuntime.process()`는 48kHz 정규화 float32 stereo PCM을 받아 LPF → split/Envelope → Gate를 처리한다. 반환된 `StudioBlock`의 `main_envelope`, `low_envelope`, `high_envelope`, `weighted_envelope`, `gated_envelope`는 모두 오디오 L/R 분석값이다. 모터 저/고주파 채널이 아니다.
- `analysis` 29열과 `gate_trace` 4열은 기존 진단 구현과 같은 샘플별 추적값이다. split OFF의 대역 상태, 분석 OFF의 내부 상태는 동결된다. 활성 관측값인 weighted/gated 출력은 분석 OFF일 때0이다.
- 계수는 기존 `studio_analysis._coefficient()`의 고정밀 기준을 사용한다. native host `expf`로 교체하지 않았다. `-fno-fast-math -ffp-contract=off`로 float32 연산 순서를 유지한다.
- `StudioWaveform.process()`는 gated envelope와 설정으로90Hz carrier → `tanh(genv * carrier * G)` → Mix/Replace → 선택 AA → clamp를 실행한다. `G`는 기존 `studio_gain()` 결과다. **이 PCM은 에너지 분석용이며 XInput에 샘플값을 보내는 API가 아니다.**
- Mix의 `native_pcm`은 명시적으로 전달된 오디오 haptic 채널이다. DS5Light duplicate4ch를 선택하면 후처리 PCM을 공급할 수 있다. `None`은0이다. native filter·level과 H를 보존하며, native=0인 Mix도 Replace와 다르다. 별도 게임 진동 입력은 없다.
- `mode=0`은 carrier/native LP를 동결하지만 native PCM×H와 AA를 유지하는 원본 의미다. 앱 전체 정지는 별도 출력 계층이 책임진다. `reset()`은 새 처리 세션이며 firmware `audio_init` 재현이 아니다.
- Studio의48k→3k 장치 리샘플링, int8 변환, BT 전송은 포함하지 않는다. AA는 선택적으로 원본1/off·2/light·3/strong 의미를 보존한다. 실기 모터 감각·실제 Pico math·원본 게임 rumble과의 혼합은 검증 범위 밖이다.

## 빌드와 검증

```powershell
.\.venv\Scripts\python.exe scripts\build_studio_runtime.py --with-reference
.\.venv\Scripts\python.exe -m unittest test_studio_runtime -v
.\.venv\Scripts\python.exe scripts\benchmark_studio_runtime.py
.\.venv\Scripts\python.exe scripts\verify_xinput_chain.py
```

빌드 산출물은 `build/native/studio_runtime.dll`이다. 배포 시 `native/studio_runtime.dll`에 포함할 수 있으며 사용자가 실행할 때 컴파일하지 않는다. 참조 DLL은 테스트 전용이다. 빌드 JSON은 소스·바이너리 SHA256, 도구 버전과 명령을 기록한다. 파일별 MPL-2.0 및 artzox MIT 고지와 `tests/reference/studio/`의 라이선스를 보존한다.

실행한 수치 검증: 6개 테스트 통과. 분석/Gate는 독립 Python 구현 대비140개 설정/enable 전환 사례에서33열 float32 비트 일치. 파형은 `tests/reference/studio/waveform_reference.cpp`의 원문 표현식 기반 호스트 참조 대비108사례/66,204프레임에서 PCM·전체 상태 비트 일치. OFF/Mix/Replace, AA1/2/3, native filter/level, 위상 wrap, 패킷 분할·reset·잘못된 입력 거부를 확인했다. 실제 Pico libm과의 비트 일치를 주장하지 않는다.

성능 측정 증거는 `reports/studio-runtime/`에 기록된다. 이 측정은480프레임의 분석과 파형 합성 비용만 다룬다. 캡처·PC 억제·출력 스케줄링과 경합을 포함한 실시간 전체 성능은 별도다.

전체 연결 검증은 실제 `HapticsPipeline`에12개 설정/PC정책·84패킷/35,256프레임을 통과시켰다. 기존 `audio.OutputProcessor`의PC처리·int16경계, Python 분석/Gate, 원문 호스트 파형 참조와 각각 비트 일치했고, 독립 scalar float64 에너지/모터 변환의 최종값 차이는0이었다. `reports/xinput-build/chain-*.json`에 단계별 결과, 소스·DLL지문과 빌드 manifest를 기록한다. 캡처·장치·실기 체감은 포함하지 않는다.
