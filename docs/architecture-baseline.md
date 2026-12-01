# 기존 구조와 보존할 경계

2026-12-01 전체 재검토에서 status.md의 상세 소스 조사 기록을 분리했다. 기준 커밋은 DS5Light da5a9d8 및 Studio 76b2e0a다. 현재 완료 상태와 실행 결과는 루트 status.md를 우선 확인하고 실제 코드와 대조한다. 아래 설계 방향은 제품 통합 완료를 뜻하지 않는다.

이 문서의 초기 설계·이식 후보는 조사 당시 기록이다. 이후 구현된 별도 XInputLight 실행기·native DSP·출력 수명주기는 [xinput-build.md](xinput-build.md), [studio-runtime.md](studio-runtime.md)에 있다. 게임 진동·트리거를 위한 현재 경계와 오프라인 단위는 [haptics-coordination.md](haptics-coordination.md)를 따른다. 이미 구현된 부분을 아래 초기 후보에 따라 다시 만들지 않는다.

## 확인한 기존 구조 — DS5Light는 로컬 확인, Studio는 이력·관련 DSP 소스 재확인

### DS5Light 실행 경로

1. `app.py`의 Tkinter UI에서 `start()`가 `audio.Engine`을 만들고, `Engine.start()` → 작업 스레드 → `_run()`으로 진행한다.
2. `audio.original_namespace()`가 `vendor/ds5audio_original.py`를 AST로 읽고 PyAudio·입출력 스트림 등을 감싼 뒤 원본 `run(args)`를 호출한다. 원본 CLI의 탐색 동작을 그대로 현재 GUI 동작으로 설명하면 안 된다.
3. 장치 전체 캡처는 PyAudioWPatch/WASAPI loopback이다. 게임별 캡처는 `ProcessCaptureStream` → `ProcessCapture.exe`(`native/ProcessCapture.cs`) → `ActivateAudioInterfaceAsync`의 프로세스 트리 loopback이다. 후자는 48kHz/int16, 2/6/8ch를 요청하고 헤더·길이·시각이 포함된 PCM을 표준 출력으로 받는다. 실패 시 전체 장치 캡처로 전환하지 못하도록 보호한다.
4. 감싼 `Stream.read()`에서 `ChannelMixer.process()`가 원래 채널 수를 유지하면서 앞의 2ch에 합산한다. 센터·LFE·후방 선택, 계수 전환, hard/soft 제한이 있다. 이후 원본 `run()`이 앞의 2ch를 추출(mono는 복제)하고 원본 `resample_stereo()`가 48kHz로 선형 보간한다.
5. `install_duplicate()`가 교체한 4ch 복제 매핑 → 감싼 `Stream.write()` → `OutputProcessor.process()`로 이어진다. 필터 사용 시 4ch int16에서 앞의 2ch float PCM을 꺼내 `pcm_processing.suppress_stereo_pcm()`에 전달한다. 이 함수가 최대 240프레임씩 기존 `core.Processor.process()`에 넘긴다. int16으로 되돌려 4ch로 복제하고 48kHz/4ch 출력한다. 기존 입출력은 기본 480프레임 blocking 방식이다.
6. `core.Processor`는 120/600/2500Hz 경계의 4대역, 좌우 공유 배경 추정·순간 변화 보호·매끄러운 감쇠를 수행한다. 결과는 오디오 PCM이며 XInput 강도가 아니다.

호출 경로 근거: [app.py](https://github.com/fnflwkd/DS5Light/blob/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd/app.py), [audio.py](https://github.com/fnflwkd/DS5Light/blob/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd/audio.py), [원본 브리지](https://github.com/fnflwkd/DS5Light/blob/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd/vendor/ds5audio_original.py).

- `core.StreamingResampler`와 `FrameRing`은 추적한 Engine 실행 경로에 없다. `RumbleStateProvider`는 미지원 값을 반환하고 Mock은 테스트용이다. `OutputProcessor`의 pure는 무음을 반환한다. 이를 게임 진동 취득·혼합이 구현됐다는 근거로 삼지 않는다.
- `default_config.json`의 `bypass=true`는 PC 억제를 거치지 않고 PCM을 그대로 전달한다. 캡처·채널 처리·Studio 처리의 정지가 아니다. `Controls` 타입 초기값과 출하 설정도 구분한다.
- `RuntimeGuard`는 Studio HID 식별, HID/오디오 출력의 물리적 대응, RAM AH 상태, 재연결과 출력 허용을 관리한다. 동시에 입력 endpoint/형식/7.1 mask, PID 재사용도 검사하므로 통째로 제거하면 안 된다.
- `ProcessCaptureStream`에는 오래된 입력 폐기가 있지만 이것만으로 향후 XInput 잔류 진동을 멈출 수는 없다. 출력 측 입력 신선도 검사와 종료 책임이 별도로 필요하다.

별도 Xbox 입력 모드에는 실제 게임 진동 수신 경로가 있다. `xbox_ui.py` → `xbox_input.XboxInput` → `xbox_backend.XboxBackend.set_feedback()`의 ViGEm 가상 X360 알림 → `xbox_rumble.Rumble.receive()`/`pump()` → Studio USB 전송이다. 이 경로의 혼합은 Studio 펌웨어 책임이다. 위 `RumbleStateProvider` placeholder와 다르며, 현재 XInputLight/Flydigi 경로의 게임 진동 취득·PC 혼합·트리거 구현을 뜻하지 않는다. 지속 명령·callback 종료·실패한 정리 소유권 처리의 재사용 후보로만 검토하고 Studio 보고서 바이트를 Flydigi 명령으로 전용하지 않는다.

### Studio 실행 처리와 분리 대상

`src/main.cpp`는 `audio_init()`을 호출하고 루프에서 `audio_loop()`를 실행한다. [src/audio.cpp](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp)의 이 함수에 USB PCM 읽기, DSP, 전송이 들어 있다. 설정 필드는 `src/config.h`, 값 검증은 `src/config.cpp`에 있다.

| 구분 | 확인한 내용과 PC 측 취급 방향(방향은 제안) |
|---|---|
| 이식 대상 분석 | 선택 음원의 1/2/4 pole LPF, 선택적 대역 분할, 대역별 Envelope와 기여 가중치, attack/release, 매끄러운 Gate. 상태와 설정 검증도 함께 다룬다. |
| 경계 검증이 필요한 강도 처리 | `auto_haptics_gain`의 1.5승 곡선, `haptics_gain`, 스케일. 현재 `tanh` 제한은 90Hz 반송파를 곱한 뒤 적용되므로 Envelope에 같은 제한을 적용한다고 동등하지 않다. DSP 참조와 XInput 체감 조정을 구분한다. |
| DualSense용 출력 | 90Hz 반송파, native ch2/3와 Mix/Replace, 게임 rumble에서 만든 60/160Hz 반송파, 파형 제한, AA, 48kHz→3kHz, int8화, BT 보고서 조립·전송. XInput에 직접 이식하지 않는다. |
| 그 밖의 장치 처리 | USB/HID·Pico 실행 환경, speaker effect-leak, Opus 스피커/마이크 경로. 공통 오디오 분석과 분리한다. |

- 원래 DSP는 48kHz 샘플마다 갱신된다. 계수 주석의 시간 설명을 그대로 채택하지 않고 실제 수식·갱신 빈도·상태 수명으로 비교해야 한다.
- `auto_haptics_enable`은 0=OFF, 1=Mix, 2=Replace이다. Mix에는 native 기여와 추가 제한이 있어 derived 경로만의 결과와 항상 같지는 않다. DS5Light의 4ch 복제와 선택 프로필 조합까지 비교 범위를 정의해야 한다.
- [동봉 Audio-Haptics 프로필](https://github.com/fnflwkd/DS5Light/blob/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd/studio-presets/Audio-Haptics.profile.json)은 Mix, native level=0, DSP source=0, LPF=80Hz, split=50Hz/100/40, slope=24 등이다. 참고 기준일 뿐 사용자 현재 값이 아니다. `studio-presets/README.txt`, `PROVENANCE.json`도 읽었다.

## 초기 아키텍처 방향 — PC 억제 PCM 경계 분리 당시 기록

다음 항목의 미결정·향후 표현은 당시 상태다. 현재는 별도 Tkinter 앱과 native DSP, QPC 시각·입력 만료·실패한 정리 소유권을 처리하는 XInput 출력이 구현되어 있다. 주기·모터 배율 등은 여전히 실기 보정 전 실험값이다.

기존 캡처 → 공통 채널 처리/리샘플링 → PC 억제 → Studio 유래 분석 → XInput 변환/출력으로 책임을 구분한다. 기존 Studio 출력은 장치 확인·AH 확인·4ch 전송을 유지한다. 공통부에서 Studio 필수 조건을 분리하되 입력 식별과 실패 보호는 보존한다.

- PCM 경계: 샘플 타입·rate·채널 수/배치·시각/신선도·상태를 명시한다. 기존 Processor의 48kHz stereo를 재사용 후보로 삼는다. PC 억제의 float32 stereo 함수 경계는 구현됐고, 전체 파이프라인의 시각·상태 전달 API는 미결정이다.
- 분석값 경계: Envelope·대역 기여·Gate 등의 강도/특성값이다. 오디오 L/R 정보와 모터 역할은 별개로 다룬다.
- 출력 경계: XInput의 두 WORD 값(0~65535)이다. API에서 왼쪽은 저주파 모터, 오른쪽은 고주파 모터이며 Flydigi 실기 응답은 미확인이다. [Microsoft 구조체 사양](https://learn.microsoft.com/en-us/windows/win32/api/xinput/ns-xinput-xinput_vibration)
- `XInputSetState`의 연결 없음 등 반환값을 처리해야 한다. 슬롯 선택, 정지·오류·입력 정체·연결 해제 시 영 출력/내부 상태 폐기·재연결 정책은 출력 계층에서 검증해 정한다. 구체적인 주기와 시간 기준은 미결정이다. [Microsoft API 사양](https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputsetstate)
- DS5Light 통합을 고려해 기존 스택 재사용을 우선 검토한다. 독립 앱 신설, GUI 변경, 새 의존성, 스레드 재설계는 결정하지 않았다. 이는 사용자 지정 방향이며 전체 리팩터링 허가가 아니다.

## 출처와 라이선스 확인

- DS5Light [SOURCES.md](https://github.com/fnflwkd/DS5Light/blob/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd/SOURCES.md)는 원본 브리지의 출처를 Studio `8613a5388baa77f8d9e389b20069d6918e3067a1`로 기록한다. 이번에 조사한 Studio HEAD와는 다른 유래다.
- DS5Light [LICENSE.txt](https://github.com/fnflwkd/DS5Light/blob/da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd/LICENSE.txt)는 무료 이용·수정·무료 재배포를 허용하는 독자 라이선스이고 판매·유료 통합을 제한한다. 원본 라이선스·출처 파일을 그대로 확보했다. 전체 체크아웃의 이미지도 원본 고지를 유지하며 앱 제작·배포에 재사용한 것은 아니다. 추가 파일과 변경 범위는 `docs/pc-baseline.md`에 표시했다.
- Studio [루트 LICENSE](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/LICENSE)는 MIT이나 `src/audio.cpp` 앞부분에는 auto-haptics 변경의 MIT 표기와 MPL-2.0 파일 헤더가 함께 있다. MPL 헤더 추가(`dbf77e3c`) 뒤에 auto-haptics 및 MIT 변경 고지 추가(`4f0805c9`)가 있었음을 확인했다. 파일 전체의 MIT 단독 재허락은 미확정이다. 고지 보존·파일 단위 취급 방안은 `docs/studio-dsp-reference.md`에 정리했다. 이번에는 고지를 보존한 별도 LPF/Envelope 참조와 후보만 반입·작성했다. DS5Light에 원래 포함된 브리지와 `vendor/LICENSE-Studio.txt`는 그대로 보존했다.

