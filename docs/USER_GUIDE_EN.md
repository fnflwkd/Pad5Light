# Pad5Light 1.4.1 Beta user guide

**New in 1.4.1:** Bluetooth Switch (linear or rotary), APEX 6 Pro receiver audio haptics, and Audio Haptics preset reset.

[한국어](USER_GUIDE_KO.md) · [Home](../README_EN.md) · [Studio settings and setup](../SETUP.md)

**Beta release.** Bridge and individual Flydigi models are still being validated for hardware compatibility and haptic quality.

## Install and update

Extract the entire release ZIP into a new folder and run `Pad5Light.exe`. Keep `_internal` and accompanying files. Do not run old DS5Light concurrently. Existing settings remain available; launching the app does not start haptics.

For Studio Xbox compatibility, follow the existing in-app additional-driver prompts. Installers are included; installation requires your consent and may request Windows administrator approval.

## Studio

Connect DS5Dongle-Studio and DualSense, then select **Studio / DS5Light**. Follow the [original DS5Light Studio setup guide](../SETUP.md) for dongle preparation, profile import, slot saving, filter values and switching back to native haptics.

A working dongle does not need resetting or reflashing. Studio Mix/Replace/Native are device settings, separate from the application's output selector.

## Bridge

Connect DS5_Bridge and an ordinary DualSense, then select **Bridge / DS5BridgeLight**.

- Requires firmware **2.0.1**, protocol **1.24**, schema **2**, **DS host mode**.
- Explicitly select the correct **4-channel, 48kHz** output device.
- Confirm **Reactive OFF, Haptics 100, Quiet OFF** before starting.
- Stop other vibration producers, including Companion test/mirror, other haptic apps and game rumble.
- Follow the confirmation prompt at every start. Unresolved requirements block startup.

The application does not change Bridge firmware settings for you. Residual vibration immediately after stopping has not yet been validated on physical hardware.

## XInput

Connect your controller in XInput mode and select **XInput / XInputLight**. Flydigi's 2.4GHz dongle connection is the initial target. Check the slot after reconnecting, as slot numbers can change.

Only audio haptics are currently supported. Native-game-rumble mixing and Flydigi-specific trigger control are not supported. XInput vibration differs from DualSense haptics.

## Audio and strength

1. Keep game audio playing through your usual speakers/headphones.
2. Choose **Whole device**, or use **Selected game only** and select the actual game executable.
3. If per-game capture cannot start, read the error. Select Whole device yourself if you want all audio instead.
4. Select **Start** and check actual active state.

The03 area provides live **Gain 100–200%** and **Intensity 0–200%** for Bridge/XInput. Values are saved per output. Stop before changing other settings.

The PC filter suppresses background audio. Turning it off may leave audio haptics running; use **Stop all** to stop vibration. Do not capture the haptic output device back into the input.

## Switching, stopping and troubleshooting

Switching waits for previous-output cleanup, so a brief interruption is expected. **Stop all / Esc** takes priority over switching.

If cleanup fails, inspect the error and retry cleanup. Another output cannot start until cleanup finishes. Distinguish your selected route from actual active state.

Use scrolling on small screens. Back up unreadable settings instead of deleting them. Before restoring an older version's preserved settings, close all versions.
