# Pad5Light 1.4.5

![Pad5Light](assets/pad5/banner.png)

[한국어](README.md) · [Download](https://github.com/fnflwkd/Pad5Light/releases/tag/v1.4.5) · [User guide](docs/USER_GUIDE_EN.md) · [Studio setup](SETUP.md) · [Release notes](CHANGELOG_EN.md)

Turn game audio into controller vibration on Windows. Formerly DS5Light, Pad5Light combines six output modes in one application.

> Hardware validation is ongoing. Bridge and individual Flydigi models have not yet been thoroughly tested for compatibility or haptic quality.

## Choose an output

| Output | Device |
|---|---|
| Studio / DS5Light | DS5Dongle-Studio + DualSense; existing Studio features |
| Bridge / DS5BridgeLight | DS5_Bridge + DualSense; check the [required setup](docs/USER_GUIDE_EN.md#bridge) |
| XInput / XInputLight | Controllers with XInput vibration; initial targets: Flydigi APEX 5 / VADER 5 Pro via 2.4GHz |
| SwitchLight · Linear / Rotary | Switch Pro compatible controller via Bluetooth. Choose the matching motor type. |
| APEX 6 Pro | Standard model with its dedicated receiver |

- Use one output at a time, with settings saved separately for each route.
- Adjust strength curves live in XInput, both SwitchLight modes and APEX 6 Pro.
- Per-game capture requires Windows build 20348 or later. On standard Windows 10, choose Whole device.
- XInput native-game-rumble mixing and Flydigi-specific trigger control are not yet supported.

## Quick start

1. Extract the entire release ZIP into a new folder and run **Pad5Light.exe**.
2. Select the output route, controller and audio input.
3. Select **Start** and check actual active state. Use **Stop all** or **Esc** to stop.

For Windows 10/11 x64. Keep `_internal` and all accompanying files. New Studio users should start with the [dongle, slot and filter setup guide](SETUP.md). Follow the in-app additional-driver prompts for Xbox compatibility mode.

## Controls and game presets

Choose an output, adjust strength under Audio Haptics and open Output Settings for device options. Hover over ? for help. In DS5Light, use Remapping for buttons, swipes and input testing. The Xbox compatibility switch is at the top right.

The left panel shows battery information when the controller supplies a valid reading. XInput reports levels. SwitchLight checks at output start. A dash means the reading is unavailable.

New configurations start with PC suppression enabled at 55%. A saved Off setting stays off. Each game preset stores the selected mode plus devices, output settings, strengths and supported curves for Bridge, XInput, both SwitchLight modes and APEX 6 Pro. DS5Light stores available Studio readings on the PC. Loading the game preset does not write to Studio.

## Help

[User guide](docs/USER_GUIDE_EN.md) · [Studio settings and setup](SETUP.md) · [Release notes](CHANGELOG_EN.md)

Free use, modification and free redistribution are subject to the [license](LICENSE_EN.txt). Third-party components retain their original terms and notices. [Sources](SOURCES.md)
