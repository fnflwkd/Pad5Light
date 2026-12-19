# Pad5Light 1.4.7 user guide

[한국어](USER_GUIDE_KO.md) · [Home](../README_EN.md) · [Studio settings and setup](../SETUP.md)

We tested DS5 Bridge Companion and its button remapping with a standard DualSense. Compatibility and vibration strength may vary by controller and connection.

## Install and update

Extract the entire release ZIP into a new folder and run `Pad5Light.exe`. Keep `_internal` and accompanying files. Do not run old DS5Light concurrently. Existing settings remain available; launching the app does not start haptics.

For Studio Xbox compatibility, follow the existing in-app additional-driver prompts. Installers are included; installation requires your consent and may request Windows administrator approval.

## Dashboard and game presets

Choose **Language / 언어 → English** at the bottom left or in the top menu of a narrow window. Close and reopen Pad5Light to apply the change. Some controls still show Korean labels.

Choose an output and press Start. Stop all or Esc stops output. Resize the window as needed. The battery and output selector stay at the top in narrow windows. Hover over a question mark or use Tab to read the explanation.

Use **Dark mode** at the bottom left. In a narrow window, open **Help   Language / 언어** at the top right and select **Dark mode**. The app starts in light mode by default. Theme changes apply immediately during playback and are saved for all outputs and games.

New settings enable PC suppression at 55%. Saved off states are respected. A game slot saves the selected route, per-output PC settings, strengths and supported curves. Link a saved slot to an executable in Connection settings. Older slots restore their original common controls. The first upgrade backs up the old file. Older versions cannot read the new format.

Only previously read Studio values are available. Check the selected device in Output settings before loading the pending values into the editor. Saving the device profile requires a separate confirmation. Loading a game preset never activates Xbox mode or remapping and does not restore Bridge start confirmation.

XInput needs a valid wireless battery reading for its four levels. Switch shows a startup reading. Bridge in standalone mode and APEX 6 Pro use values from existing replies. When using Companion, check the battery there. Battery reporting depends on the controller and connection.

## Studio

Connect DS5Dongle-Studio and DualSense, then select **Studio / DS5Light**. Follow the [original DS5Light Studio setup guide](../SETUP.md) for dongle preparation, profile import, slot saving, filter values and switching back to native haptics.

A working dongle does not need resetting or reflashing. Studio Mix/Replace/Native are device settings, separate from the application's output selector.

## Bridge

Connect a standard DualSense to a DS5 Bridge and select **DS5BridgeLight · Bridge**. This mode targets firmware **2.0.1**, protocol **1.24**, identity schema **2** and **DS in Standalone, or DS, DSE, DS4 and Xbox with Companion**. Kitsune firmware is unsupported. Keep game audio on your speakers or headphones and avoid selecting the Bridge as the capture source.

### First-time setup in Companion

**Turn Haptics on and leave Companion’s own Audio Haptics off.** You can keep your button remaps.

| Companion control | Setting |
|---|---|
| Haptics → Haptics Enabled | **ON** |
| Haptics gain | **100%** |
| Audio Haptics / Reactive | **OFF** |
| Controller Quiet | **OFF** |

1. In Companion, check that you have the right Bridge and standard DualSense connected. Turn off in-game rumble and trigger effects. Stop audio mirroring, vibration tests and Trigger Lab previews.
2. In Windows, enable the Bridge speaker for the current USB mode. Keep game audio on your usual speakers or headset.
3. In Pad5Light, select **DS5BridgeLight → Output settings → With Companion**. Check the USB mode and output device, then select **Confirm & start**.

Adjust vibration strength with **Gain in Pad5Light**. Leave Companion’s haptics gain at 100%.

### Switching modes and checking settings

Bridge defaults to **With Companion** and keeps a saved Standalone choice. Each USB mode has its own audio target. Stop all, change mode in Companion, wait for the new mode to appear, then verify the target and press **Confirm & start**. Discovery is automatic. Rescan manually if the device does not appear. Retry cleanup first if needed. Enable the Windows speaker for the current mode.

After stopping and completing cleanup, choose a mode in **Output settings**. If no target is saved, Pad5Light selects a single candidate that passes the checks. Selection leaves output off. In Standalone mode, also keep dongle haptics at 100%, turn off Reactive and Quiet, and stop all other haptic output.

- **Standalone** lets Pad5Light check the dongle and controller identity and status directly. Press **Start** if the initial state is verified and there is no host output history. If past commands or output prevent verification, check the conditions yourself and press **Confirm & start** once. If control access is blocked, fully exit any apps controlling this dongle, including their tray icons, and refresh the device list. Check the connection and permissions if the issue persists.
- Select **With Companion** to keep your Companion button remaps active. Pad5Light uses its existing DSP to send haptics on the rear channels of a **4-channel 48 kHz PCM16** USB audio stream. Companion handles WinUSB control, remapping and trigger settings. For each start, verify the same dongle and controller, firmware, mode and **Audio Haptics off** in Companion. Keep Trigger Lab previews off. Press **Confirm & start** once.

Pad5Light saves the Bridge mode and Companion audio target separately from game presets. Confirmation applies to only one start. If unsure, wait. Both modes check the Windows Bridge interface, matching audio endpoint, format and other active audio sessions. After an error, address the cause and refresh the device list.

When using Companion, Pad5Light may miss a controller swap, changes to dongle settings or game output. Stop and recheck if the connection or profile changes. **Stop all** and **Esc** in the Pad5Light window stop Pad5Light output only. Release persistent trigger effects in Companion separately.

With **device-wide capture**, you can start before launching a game or playing music. **Waiting for audio input** keeps the same device open. Playback on that device resumes processing automatically. Windows may keep sending silent samples, in which case the app can still show Running. After Stop all, a disconnect or an error, check the device and start again manually. Per-game capture retains its process checks and input timeout.

The application does not change Bridge firmware settings for you. Residual vibration immediately after stopping has not yet been validated on physical hardware.

**Gain boost above 130%** (Gain 130% 초과 보강) is on by default. It applies in Mix when the Native contribution is 0% and Gain exceeds 130%. Stop output and turn it off in the Bridge output settings to use the original response curve.

## XInput

Connect your controller in XInput mode and select **XInput / XInputLight**. Flydigi's 2.4GHz dongle connection is the initial target. Check the slot after reconnecting, as slot numbers can change.

Only audio haptics are currently supported. Native-game-rumble mixing and Flydigi-specific trigger control are not supported. XInput vibration differs from DualSense haptics.

## APEX 6 Pro

Use the dedicated 2.4 GHz receiver for the standard Pro, Phantom Blade Zero (PBZ), Zenless Zone Zero (ZZZ) or Evangelion Ayanami Rei (EVA Rei). This output does not support the regular APEX 6, wired USB or Bluetooth.

1. Charge the controller. Turn off X-Haptics in Space Station's global and per-game settings. Check for an engine still running in the system tray.
2. Choose **APEX 6 Pro → Output settings** and refresh the device list. Check the model and the last digits of the device ID before selecting a receiver.
3. Enable rumble in the game. Check **Mix game rumble (experimental)** and start. For audio haptics alone, clear the checkbox.
4. Use **Stop all** before switching controllers. Select the new controller even if you keep the same receiver.

### Tuning the grips

Grip boost ranges from 100% to 300% and starts at 150%. Replay a scene with both footsteps and explosions. If effects feel faint, stop output and try 200%. If music keeps the grips buzzing or every impact feels the same, try 100%. Grip boost and the strength curve affect audio haptics only. Strong game rumble can reduce audio vibration on the same grip.

### Mixing and saved settings

Mixing is on for new setups. Existing profiles and game slots keep your choice. If an older output profile has no mixing preference, it loads with mixing off. Slots with no output settings change only the common controls. Use the checkbox to change mixing alone. **Reset Audio Haptics and mixing** also restores the audio settings for this output and turns mixing on. Grip boost and the strength curve stay as you set them.

Edition support and mixing are experimental. Physical testing of rumble reporting and handoff on Windows is pending for all four models. Even when you capture one game, other apps can send rumble to the same controller. Very short pulses can fall between writes. A sustained effect can drop out if the receiver goes more than 250 ms without refreshing it. The received count includes stop requests. The mixed count tracks reports sent with a game contribution.

If mixing fails, choose **Stop all**. If cleanup is pending, leave the original controller and receiver connected and retry cleanup. Once it finishes, clear the mixing checkbox and restart for audio only. Check that ordinary game vibration returns after stopping.

**Returning to 1.4.6** can require a backup. A single slot containing a mixing preference (even an explicit off), an edition ID or grip boost above 200% can prevent the older version from reading the entire slot file. A slot saved for another output also contains APEX settings. The first time a compatible file becomes incompatible, Pad5Light keeps the old file as `*.backup.json` in the same folder. Close the app, save a separate copy of the current file and restore the compatible backup under its original name. A newly created file has no previous copy.

## Audio and strength

1. Keep game audio playing through your usual speakers/headphones.
2. Choose **Whole device**, or use **Selected game only** and select the actual game executable.
3. If per-game capture cannot start, read the error. Select Whole device yourself if you want all audio instead.
4. Select **Start** and check actual active state.

**Automatic input and channels**

- **Whole device** detects the Windows default playback device and its current channel count on launch. Start checks again. Silence on that device does not switch capture to another device. Choose a specific [Loopback] entry under **Connection settings → Input** to always use that device. All apps playing through it are included.
- **Selected game only** requires Windows build 20348 or later. **Channels → Automatic (recommended)** checks the game's audio session, its playback device, then the Windows default playback format. If none supplies a usable format, Pad5Light requests stereo. Capture stays limited to the game and its child processes.
- The requested format can differ from in-game settings. While stopped, you can request stereo, 5.1 or 7.1 manually. Existing manual game choices are retained. Select **Automatic (recommended)** to detect the format again on each start. Your center, surround and LFE mix choices are preserved.
- Check the detected source and channel count under **Audio input**. A running capture stays on its opened input. Stop and restart after changing playback devices. When upgrading settings, the app keeps the original files as `*.backup.json` in the same folder. Older builds may not read the new last settings (v3) and game presets (v7).

In **Output strength**, adjust **Gain (100–200%)** and **Intensity (0–200%)** during playback.

Pad5Light also offers a **strength curve exponent** (강도 곡선 지수) from 0.25 to 4.0 for XInputLight, both SwitchLight modes and APEX 6 Pro. Lower it to emphasize weak signals or raise it to reduce background vibration. Use the main slider or the arrows in the output settings tab during playback. Stop playback to type an exact value.

The reset button beside the exponent restores only that mode's default. XInput and Switch rotary use 1.30. Switch linear and APEX use 1.00. Each mode retains its own value across restarts. The APEX grip boost and Studio audio profile remain independent.

Your existing XInput exponent is retained. For older settings without a curve revision marker, the app backs up the original file before saving and resets the exponent to 1.30 once.

The PC filter suppresses background audio. Turning it off may leave audio haptics running; use **Stop all** to stop vibration. Do not capture the haptic output device back into the input.

## Switching, stopping and troubleshooting

During playback, select another output and press **선택 방식으로 전환** (Switch to selected output). The curve controls stay locked until the switch finishes. Vibration may pause briefly. **Stop all / Esc** takes priority over switching.

If cleanup fails, inspect the error and retry cleanup. Another output cannot start until cleanup finishes. Distinguish your selected route from actual active state.

Use scrolling on small screens. Back up unreadable settings instead of deleting them. Before restoring an older version's preserved settings, close all versions.

## SwitchLight · APEX 6 Pro

### Export an error log

1. Start the game and Pad5Light output as usual. You can export an error log without administrator privileges or a comparison recording.
2. If output stops, open **진동 비교 기록·오류 로그…** (Rumble comparison and error logs) in the settings for that output.
   - **SwitchLight** — Select **최근 연결·출력 오류 로그 내보내기** to export the latest connection or output error.
   - **APEX 6 Pro** — Select **최근 장치 검색·출력 로그 내보내기** to export the latest discovery or output log. If the device list is empty, select **장치 새로고침** (Refresh devices) and note the message. You can export the log before selecting a controller or starting output.
3. When reporting the issue, include the JSON file, controller model, connection type and game name. Mention whether the game also stopped receiving button presses or only vibration stopped.

Pad5Light keeps the most recent failed session for each output in `%LOCALAPPDATA%\DS5Light\last-hid-error-<output>.json`. The log includes the initial error, any cleanup errors, time since the last audio input and successful transmission, sent and skipped counts, and pending output count. It covers errors the app detected. A forced exit or an interruption confined to the game may leave no record.

[Device settings](../DEVICE_SETTINGS_KO.txt) · [Button remapping](../REMAPPING_KO.md#english-guide) · [Xbox compatibility](../XBOX_KO.txt#L101)
