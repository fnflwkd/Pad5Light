# Pad5Light

**[Download for Windows](https://github.com/fnflwkd/Pad5Light/releases/latest)**　·　[한국어](README.md)　·　[User guide](docs/USER_GUIDE_EN.md)　·　[Release notes](CHANGELOG_EN.md)

Some games rumble when you fire a weapon but give you no feedback when an explosion goes off nearby. Pad5Light turns game audio into controller vibration in real time. You can feel footsteps, gunfire and engine noise even in games that have no rumble support.

Pad5Light started as **DS5Light** for DualSense and DS5Dongle-Studio. It now supports Bridge, XInput, Switch-compatible controllers and APEX 6 Pro. If you already use Studio, choose **DS5Light** and keep your existing dongle profiles.

> **Free to use and modify.** To redistribute for free, preserve the notices and identify any changes and who made them. Selling Pad5Light or including any covered code in paid products or services requires **prior written permission** from the rights holder. [License](LICENSE_EN.txt) · [Examples](DISTRIBUTION_POLICY_KO.md#english)

> **1.4.8** — Improved compatibility and fixed bugs.

## Get started

1. Open the [latest release](https://github.com/fnflwkd/Pad5Light/releases/latest) and download `Pad5Light-1.4.8-Windows-x64.zip` under **Assets**.
2. Extract the whole ZIP to a new folder and run **Pad5Light.exe**. Keep the `_internal` folder next to it.
3. Find your setup in the table below. Choose the matching output, then select your device in **Output settings**.
4. Keep listening through your usual speakers or headset. Choose **Whole device** or **Selected game only** and select **Start**. If you use Bridge, check the [Companion settings](#bridge) first.

Pad5Light runs on **64-bit Windows 10 and 11**. To stop vibration, choose **Stop all** or press **Esc** in the Pad5Light window. Stop output before switching controllers.

Controller compatibility and vibration strength have yet to be tested on hardware with 1.4.8. Start at a low setting and check that vibration stops when you stop output.

## Choose an output

| Your controller | Output in Pad5Light | Connection |
|---|---|---|
| DualSense + DS5Dongle-Studio | [DS5Light](#studio) | Pair with the Studio dongle |
| DualSense + DS5 Bridge | [DS5BridgeLight](#bridge) | Pair with the Bridge dongle |
| Xbox-compatible controller, APEX 5, VADER 5 Pro and others | [XInputLight](#xinputlight) | Any connection that supports XInput vibration in Windows |
| Switch Pro-compatible controller with linear actuators | [SwitchLight · Linear](#switchlight) | Bluetooth in Switch mode |
| Switch Pro-compatible controller with rotary motors | [SwitchLight · Rotary](#switchlight) | Bluetooth in Switch mode |
| Flydigi APEX 6 Pro and supported editions | [APEX 6 Pro](#apex-6-pro) | Dedicated 2.4 GHz receiver |

Only one output runs at a time. The connection determines which features you can use. For example, to mix game rumble on an APEX 6 Pro, connect its dedicated receiver and select **APEX 6 Pro**.

## Choose what drives the vibration

**To feel just the game**, launch it first. With output stopped, choose **Selected game only → Refresh** and select the game executable rather than its launcher. This keeps voice chat and browser audio out of the mix. Per-game capture requires Windows build 20348 or later.

**To use everything you hear**, choose **Whole device** and select your speakers or headset. This is the option to use on standard Windows 10 builds. Notifications and other apps can also trigger vibration.

Leave channel selection on **Automatic (recommended)** to detect stereo, 5.1 or 7.1 each time you start. If the direction feels wrong or some effects are missing, check the game's audio settings, stop output and try selecting the channel layout manually.

## Tune the feel

Replay a short scene with quiet footsteps followed by a gunshot. Change one setting at a time so you can tell what helped.

| What you feel | What to try |
|---|---|
| The controller buzzes through dialogue or music | Turn on the **PC suppression filter** and raise it gradually. New setups start at 55%. |
| The detail is there but everything feels faint | Raise **Gain** to increase overall strength. |
| You want less vibration from the soundtrack | Lower **Intensity** to reduce the audio-derived effect. |
| Explosions feel strong but footsteps disappear | Lower the **strength curve exponent**. Raise it to tame background vibration. Available on XInputLight, both SwitchLight modes and APEX 6 Pro. |

Turning off the PC filter still lets audio reach the controller. Use **Stop all** to end output.

Focus the **Gain** slider and press an arrow key to change the value by one percentage point. In a narrow window, hover over **Input** at the top or focus it with Tab to check the capture source.

## Controller setup

### APEX 6 Pro

Use the dedicated 2.4 GHz receiver for the standard model or the **Phantom Blade Zero (PBZ)**, **Zenless Zone Zero (ZZZ)** and **Evangelion Ayanami Rei (EVA Rei)** editions. The regular APEX 6, wired USB and Bluetooth are outside the scope of this output.

1. Disable **X-Haptics** in both the global and per-game settings in Space Station.
2. In **APEX 6 Pro → Output settings**, refresh the device list. Check the model and the last digits of the device ID before selecting the receiver.
3. Enable vibration in the game and check **Mix game rumble (experimental)**. You will get the game's own impacts alongside vibration generated from sound. Clear the checkbox for audio haptics alone.

**Mixing is on for new setups.** Upgrades keep your saved settings and game slots. If an older profile has no mixing preference, mixing stays off until you check the box. **Reset Audio Haptics and mixing** also resets this output's audio settings.

When mixing is on, your saved **Gain** also applies to game rumble. The default is 130%. **Intensity**, the strength curve and grip boost affect audio haptics only. You can still feel game rumble at zero Intensity.

Grip boost starts at **150%**. Try 100% for more contrast between small effects and heavy impacts, or 200% if vibration feels weak. The maximum is 300%. Higher settings can make background noise more noticeable.

Edition support and mixing are experimental. The receiver can pick up rumble from other apps even when you capture a single game. If mixing fails to start, select **Stop all**, wait for cleanup to finish, then disable mixing and restart for audio only. [Troubleshooting and returning to 1.4.6](docs/USER_GUIDE_EN.md#apex-6-pro)

### Studio

If you are new to **DS5Dongle-Studio**, follow the [Studio setup guide](SETUP.md) to save profiles to the dongle. The `studio-presets` folder in the ZIP contains two examples. Back up your own slots before importing either profile.

- **Audio Haptics** turns game audio into vibration.
- **DS Native** is for games that provide their own DualSense haptics. Stop Pad5Light and activate the corresponding slot in Studio.

Use the **Remapping** tab to assign button actions, set separate left and right touchpad clicks and bind swipes. Check the results in the input test. If a game only recognizes Xbox controllers, try **Xbox compatibility mode**. The app walks you through any required drivers.

[Device settings](DEVICE_SETTINGS_KO.txt) · [Buttons, swipes and gyro](REMAPPING_KO.md#english-guide) · [Xbox compatibility](XBOX_KO.txt#L101)

### Bridge

Keep your **DS5 Bridge Companion** button mappings while Pad5Light handles audio haptics. **With Companion** is the initial selection. The setup below is for a standard DualSense.

| Companion setting | Value |
|---|---|
| Haptics Enabled | On |
| Haptics gain | 100% |
| Audio Haptics / Reactive | Off |
| Controller Quiet | Off |

Disable in-game rumble and trigger effects. Stop mirroring and Trigger Lab previews. Keep the Bridge speaker enabled in Windows and play the game through your usual speakers or headset. Check the USB mode and output device in Pad5Light and select **Confirm & start**. Adjust strength with Gain in Pad5Light.

Choose **Standalone** to run without Companion. This output targets **DS5 Bridge 2.0.1**. Kitsune firmware is unsupported. A speaker listed in Windows cannot confirm that the controller received haptics. [Firmware, USB modes and connection details](docs/USER_GUIDE_EN.md#bridge)

### XInputLight

This output drives the two rumble motors of a controller that supports XInput vibration in Windows. For APEX 5 and VADER 5 Pro, use the dedicated 2.4 GHz receiver. The XInput slot can change after reconnecting. Check the slot and controller before starting again. This mode does not mix game rumble or control Flydigi triggers.

### SwitchLight

Put the controller in Switch mode and pair it over Bluetooth in Windows. Select **Linear** or **Rotary** according to the motor type in the manufacturer's specifications. Both modes generate vibration from audio. How the effects feel depends on the controller.

## Save a setup for each game

For a racing game, try stronger suppression to keep steady engine noise in check. For an action game, adjust the curve to bring out small effects. Save each setup to a separate **game preset** and link its slot to the game executable. Loading a slot also restores the output selection and its settings. Saving a profile to the Studio dongle is a separate step.

Selecting a slot during playback leaves the current output running. To apply a preset, use **Stop all → Load → Start**. If you see **Check field**, correct the value and check your output selection before starting.

- **Battery** readings depend on the controller. A dash means the level is unavailable.
- **Dark mode** takes effect immediately. Choose **Language / 언어 → English** and reopen the app to change languages. In a narrow window, look in the top menu. Some controls still use Korean labels.
- **If vibration cuts out**, see [XInputLight diagnostics](docs/USER_GUIDE_EN.md#xinput) or [SwitchLight and APEX error logs](docs/USER_GUIDE_EN.md#switchlight--apex-6-pro). When [reporting a problem](https://github.com/fnflwkd/Pad5Light/issues), include the model, connection, game and whether the buttons stopped responding too. Review the exported log before sharing it.

## License and source availability

Copyright © 2026 fnflwkd for original Pad5Light contributions. A compatibility discussion or test file does not by itself authorize paid integration. Earlier distributions retain their accompanying terms.

This repository provides guides and licensing information. Future application source will be kept private. The 1.4.7 files and terms remain unchanged. The Windows ZIP includes the matching source for Studio-derived MPL-2.0 files. [Sources and third-party notices](SOURCES.md) · [Korean license](LICENSE.txt)

[Full user guide](docs/USER_GUIDE_EN.md) · [Distribution guide](DISTRIBUTION_POLICY_KO.md#english)
