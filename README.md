# DS5 Light

**DualSense 게임 오디오햅틱을 위한 가벼운 Windows 도구**  
**A lightweight Windows audio-haptics companion for DualSense**

[Windows 다운로드 · Download v1.2](https://github.com/fnflwkd/DS5Light/releases/download/v1.2/DS5Light-1.2-stability-20261122-release-Windows-x64.zip) · [업데이트 내역 · Release notes](https://github.com/fnflwkd/DS5Light/releases) · [한국어 설정 안내](SETUP_KO.md) · [English setup](SETUP.md)

## 한국어

DS5 Light는 **[DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio)**와 함께 사용하는 비공식 Windows 프로그램입니다. 게임 오디오 중 동글로 보내는 복사본에 적응형 필터를 적용하여 음악·대사에서 발생하는 불필요한 진동을 줄이고 효과음의 타이밍과 질감을 살리는 것을 목표로 합니다. 스피커와 헤드폰으로 듣는 소리는 그대로 유지합니다.

### 주요 기능

- 선택한 게임 또는 출력 장치 전체의 오디오 캡처.
- Detail / Balanced / Suppression 필터와 억제 강도 조절.
- 다채널 입력의 후방 L/R·센터·LFE 선택 합산과 채널별 조절.
- 게임별 PC 프리셋 12개, 마지막 PC 옵션 복원, 한국어·영어 UI.
- Studio 슬롯 선택, 전체 Gain·오디오햅틱 Intensity·공유 트리거 감소량 조절.
- 버튼·키 조합 리맵, **터치패드 좌우 클릭 리맵**, Xbox 360 호환 모드와 터보·토글.
- 지원 펌웨어의 자이로 마우스 켜기·끄기·토글 리맵(Studio 1.43 이상).
- 연결 장애 자동 복구와 수동 **연결 복구** 버튼. 단절 복구 후 오디오·Xbox 모드는 직접 다시 시작합니다.

필터는 소리의 주파수 대역별 변화와 지속성을 분석하는 CPU 신호 처리입니다. AI 음원 분리 기능은 아니며 음악의 순간음이 통과하거나 지속 효과음이 줄어들 수 있습니다. 게임 믹스와 설정에 따라 결과가 달라집니다.

### 준비 및 시작

Windows 10/11 x64, DS5Dongle-Studio 동글과 DualSense, 정상 작동하는 Studio 오디오햅틱 설정이 필요합니다. 게임별 캡처에는 Windows 빌드 20348 이상이 필요하며, 이전 버전에서는 출력 장치 전체 캡처를 사용합니다. v1.2의 Studio 설정 지원 범위는 **1.42.0 / 1.43.0 / 1.44.0 / 1.44.1**입니다.

1. 위 Windows ZIP을 **전체 압축 해제**하고 `_internal` 폴더를 유지한 채 `DS5Light.exe`를 실행합니다. Python 설치는 필요 없습니다.
2. [설정 안내](SETUP_KO.md)에 따라 제공된 Studio 프로필을 저장하고 **Audio Haptics**를 선택합니다.
3. 게임을 선택하고 PC 억제 필터를 켠 뒤 **Balanced**로 시작합니다. 출하 기본값에서는 PC 필터가 꺼져 있습니다.
4. 네이티브 햅틱 게임에서는 DS5 Light 오디오 처리를 정지하고 **DS Native** 프로필을 사용합니다.

PC 프리셋과 Studio 슬롯 저장은 별개입니다. 입력 테스트는 오디오햅틱을 끈 상태에서 사용합니다. [리맵 안내](REMAPPING_KO.md) · [Xbox 안내](XBOX_KO.txt)

### 버전 및 소스

최신 배포 이름과 ZIP 파일명은 **v1.2**이며, 이 패키지의 앱 내부 버전 표시는 **1.1**입니다. 실행 파일을 재빌드하지 않고 배포 파일명을 맞췄습니다. 변경 내역은 [Releases](https://github.com/fnflwkd/DS5Light/releases)에서 한국어와 영어로 확인할 수 있습니다.

소스 빌드는 [빌드 안내](BUILD_FROM_SOURCE_KO.txt)를 참고하세요. 정확한 배포 소스는 [v1.2 첨부 소스 ZIP](https://github.com/fnflwkd/DS5Light/releases/download/v1.2/DS5Light-1.2-stability-20261122-source.zip)을 사용하세요. 기존 v1.1/v1.2 태그는 이전 커밋을 가리키므로 GitHub 자동 생성 `Source code` 다운로드와 첨부 소스 ZIP의 내용이 다릅니다. `main`에는 v1.2 첨부 소스를 반영했습니다.

## English

A lightweight Windows audio-haptics preprocessor for **[DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio)**.

DS5 Light adds adaptive filtering to the copy of game audio sent to your dongle. It aims to reduce unwanted vibration from music and dialogue while retaining the timing and texture of game effects. Your listening audio stays unchanged.

## Features

- Capture a selected game's audio or an entire output device.
- Choose Detail, Balanced or Suppression, with adjustable suppression strength.
- Include rear L/R, Center and LFE separately with 5.1 input.
- Remap buttons, keyboard combinations, and left/right touchpad clicks.
- Use Xbox 360 compatibility mode with turbo and toggle controls.
- Assign gyro mouse on/off/toggle on supported Studio firmware (1.43 or later).
- Recover connections automatically or with the manual connection-recovery button; restart audio and Xbox mode manually after disconnect recovery.
- Save game settings in 12 preset slots.
- Switch between Korean and English UI.
- Switch Studio dongle slots and adjust overall Gain, audio-haptics Intensity and shared trigger reduction from the main window.
- View DualSense battery status, refreshed every five minutes, and sort processes by sampled CPU usage.
- Restore the last PC settings on launch; Studio settings are separate.
- Use the included **Audio Haptics** and **DS Native** Studio profiles.

## How the filter works

The filter considers how sound changes over time, adding another layer before Studio's own processing:

1. **Adaptive background estimation:** Track the recent energy level in four frequency bands. Sound that stays near its background level receives more attenuation than sound rising above it.
2. **Transient protection:** Compare sudden level increases with recent changes to reduce attenuation around new impacts, shots and other brief events. A sudden sound does not bypass the filter completely.
3. **Limited, smooth attenuation:** Adjust each band's gain gradually, using shared left/right control. The filter reduces levels rather than applying an automatic output boost.

This is CPU-based signal processing, with no large AI model or GPU inference in the default path. It does not identify or separate individual instruments or voices: music transients can pass through, and sustained effects can also be reduced. Results depend on the game, audio mix and Studio settings.

## Requirements

- Windows 10/11 x64. Selected-game capture requires Windows build 20348 or later; earlier Windows 10 builds can use whole-device capture.
- A supported dongle running DS5Dongle-Studio and a DualSense controller.
- A working Studio audio-haptics setup. Start with the supplied Audio Haptics profile.

## Download and start

Use the **Windows-x64 ZIP** from this repository's Releases section, rather than GitHub's source-code ZIP. Extract the entire archive and run `DS5Light.exe`; no Python installation is needed for the packaged app.

1. Follow the [setup guide](SETUP.md) to store the supplied profiles in Studio.
2. Activate **Audio Haptics** in Studio and open DS5 Light.
3. Select your game, turn on the PC suppression filter, choose **Balanced**, and select **Start**.
4. For native-haptics games, stop DS5 Light and activate **DS Native** in Studio.

The PC filter is off in the shipped default configuration. Channel-format selection does not automatically read the game's internal audio settings.

[Studio profile instructions](studio-presets/README.txt) · [Build instructions](README.txt) · [Component sources](SOURCES.md)

## Release and source versions

The latest release and ZIP filenames are **v1.2**; the packaged application still displays internal version **1.1**. The binaries have not been rebuilt for this filename change. Supported Studio settings versions are **1.42.0, 1.43.0, 1.44.0 and 1.44.1**.

Use the [attached v1.2 source ZIP](https://github.com/fnflwkd/DS5Light/releases/download/v1.2/DS5Light-1.2-stability-20261122-source.zip) for the exact release sources. Existing v1.1/v1.2 tags point to an older commit, so GitHub's automatically generated source archives differ from the attached ZIP. The `main` branch has been synchronized with the attached v1.2 sources. See [build instructions](BUILD_FROM_SOURCE_KO.txt).

## Attributions and licenses

DS5 Light is an unofficial companion to [DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio), independently maintained rather than an official Studio release. Thank you to the upstream developers and contributors.

| Project / component | License | Use in DS5 Light |
|---|---|---|
| [DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio) | MIT | Portions of the `ds5audio.py` audio bridge; original notices for awalol and artzox are retained |
| [NumPy](https://numpy.org/) | BSD-3-Clause; bundled components have additional notices | Numerical array processing |
| [SciPy](https://scipy.org/) | BSD-3-Clause; bundled components have additional notices | Digital filters and signal processing |
| [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) | Apache-2.0 for the fork's contributions; retained PyAudio/PortAudio MIT notices | Windows audio capture and playback |
| [Python](https://www.python.org/) | PSF license and included component notices | Packaged runtime |
| [PyInstaller](https://pyinstaller.org/) | GPL-2.0-or-later with the distribution exception; component terms also apply | Application packaging |
| DS5 Light's own code | [Custom free-use license](LICENSE.txt) | Application UI, processing and integration; sales and paid integration restricted |

This table summarizes the main components, not every bundled dependency. Original Studio notices are in [vendor/LICENSE-Studio.txt](vendor/LICENSE-Studio.txt). See [SOURCES.md](SOURCES.md), [upstream notices](licenses/upstream), and the release's `THIRD_PARTY` directory for detailed provenance and license texts. Third-party licenses remain in force; the restrictions on DS5 Light's own code do not override them.

Background-estimation concepts were also informed by [noisereduce](https://github.com/timsainb/noisereduce). Its implementation is not copied into the runtime; this is design reference, not an additional code dependency.

## License

Free use, modification and free redistribution are permitted under the [DS5 Light license](LICENSE.txt). Selling the program or integrating it into paid products or services requires separate permission. Using it as a tool for monetized game videos or streams is allowed.

[English license translation](LICENSE_EN.txt) · [Distribution policy](DISTRIBUTION_POLICY_KO.md)

The Korean license text controls. This custom license is not an OSI-approved open-source license. It does not grant rights to third-party assets; the current icon's original source and redistribution permission remain unverified.
