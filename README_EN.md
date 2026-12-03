# Pad5Light 1.4.4 Beta

**New in 1.4.1:** Bluetooth Switch (linear or rotary), APEX 6 Pro receiver audio haptics, and Audio Haptics preset reset.

![Pad5Light](assets/pad5/banner.png)

[한국어](README.md) · [Download](https://github.com/fnflwkd/Pad5Light/releases/tag/v1.4.4-beta) · [User guide](docs/USER_GUIDE_EN.md) · [Studio setup](SETUP.md) · [Release notes](CHANGELOG_EN.md)

Turn game audio into controller vibration on Windows. Formerly DS5Light, Pad5Light brings **Studio, Bridge and XInput** outputs into one application.

> **Beta release.** Hardware validation is ongoing. Bridge and individual Flydigi models have not yet been thoroughly tested for compatibility or haptic quality.

## Choose an output

| Output | Device |
|---|---|
| Studio / DS5Light | DS5Dongle-Studio + DualSense; existing Studio features |
| Bridge / DS5BridgeLight | DS5_Bridge + DualSense; check the [required setup](docs/USER_GUIDE_EN.md#bridge) |
| XInput / XInputLight | Controllers with XInput vibration; initial targets: Flydigi APEX 5 / VADER 5 Pro via 2.4GHz |

- Use one output at a time, with settings saved separately for each route.
- Adjust overall strength and audio-haptics sensitivity live on Bridge/XInput.
- Capture an entire audio device or a selected game. Per-game capture availability depends on your Windows environment.
- XInput native-game-rumble mixing and Flydigi-specific trigger control are not yet supported.

## Quick start

1. Extract the entire release ZIP into a new folder and run **Pad5Light.exe**.
2. Select the output route, controller and audio input.
3. Select **Start** and check actual active state. Use **Stop all** or **Esc** to stop.

For Windows 10/11 x64. Keep `_internal` and all accompanying files. New Studio users should start with the [dongle, slot and filter setup guide](SETUP.md). Follow the in-app additional-driver prompts for Xbox compatibility mode.

## Help

[User guide](docs/USER_GUIDE_EN.md) · [Studio settings and setup](SETUP.md) · [Release notes](CHANGELOG_EN.md)

Free use, modification and free redistribution are subject to the [license](LICENSE_EN.txt). Third-party components retain their original terms and notices. [Sources](SOURCES.md)
