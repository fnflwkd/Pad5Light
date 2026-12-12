# Pad5Light 1.4.5 user guide

[한국어](USER_GUIDE_KO.md) · [Home](../README_EN.md) · [Studio settings and setup](../SETUP.md)

Bridge and individual Flydigi models are still being validated for hardware compatibility and haptic quality.

## Install and update

Extract the entire release ZIP into a new folder and run `Pad5Light.exe`. Keep `_internal` and accompanying files. Do not run old DS5Light concurrently. Existing settings remain available; launching the app does not start haptics.

For Studio Xbox compatibility, follow the existing in-app additional-driver prompts. Installers are included; installation requires your consent and may request Windows administrator approval.

## Dashboard and game presets

Choose an output and press Start. Stop all or Esc stops output. Resize the window as needed. The battery and output selector stay at the top in narrow windows. Hover over a question mark or use Tab to read the explanation.

New settings enable PC suppression at 55%. Saved off states are respected. A game slot saves the selected route, per-output PC settings, strengths and supported curves. Link a saved slot to an executable in Connection settings. Older slots restore their original common controls. The first upgrade backs up the old file. Older versions cannot read the new format.

Only previously read Studio values are available. Check the selected device in Output settings before loading the pending values into the editor. Saving the device profile requires a separate confirmation. Loading a game preset never activates Xbox mode or remapping and does not restore Bridge raw confirmation.

XInput needs a valid wireless battery reading for its four levels. Switch shows a startup reading. Bridge and APEX 6 Pro use values from existing replies. Battery reporting depends on the controller and connection.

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

In **Output strength**, adjust **Gain (100–200%)** and **Intensity (0–200%)** during playback.

Pad5Light also offers a **strength curve exponent** (강도 곡선 지수) from 0.25 to 4.0 for XInputLight, both SwitchLight modes and APEX 6 Pro. Lower it to emphasize weak signals or raise it to reduce background vibration. Use the main slider or the arrows in the output settings tab during playback. Stop playback to type an exact value.

The reset button beside the exponent restores only that mode's default. XInput and Switch rotary use 1.30. Switch linear and APEX use 1.00. Each mode retains its own value across restarts. The APEX grip boost and Studio audio profile remain independent.

Your existing XInput exponent is retained. For older settings without a curve revision marker, the app backs up the original file before saving and resets the exponent to 1.30 once.

The PC filter suppresses background audio. Turning it off may leave audio haptics running; use **Stop all** to stop vibration. Do not capture the haptic output device back into the input.

## Switching, stopping and troubleshooting

During playback, select another output and press **선택 방식으로 전환** to switch. The curve controls stay locked until the switch finishes. Vibration may pause briefly. **Stop all / Esc** takes priority over switching.

If cleanup fails, inspect the error and retry cleanup. Another output cannot start until cleanup finishes. Distinguish your selected route from actual active state.

Use scrolling on small screens. Back up unreadable settings instead of deleting them. Before restoring an older version's preserved settings, close all versions.
