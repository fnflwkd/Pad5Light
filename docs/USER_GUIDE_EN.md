# Pad5Light 1.4.9 user guide

[한국어](USER_GUIDE_KO.md) · [Home](../README_EN.md) · [Studio settings and setup](../SETUP.md)

For a direct USB cable, see [DualSense · Wired USB](#usb). For a Kitsune dongle, see [With Kitsune Input](#kitsune). Available effects depend on the game and connection. Start with low strength and check that the controller stops vibrating when you stop output.

## Install and update

Download `Pad5Light-1.4.9-Windows-x64.zip` from **Assets** on the [latest release page](https://github.com/fnflwkd/Pad5Light/releases/latest). On 64-bit Windows 10 or 11, extract everything to a new folder and run `Pad5Light.exe` as a standard user. Keep `_internal` and the accompanying files together. Close any older copy of DS5Light first. Pad5Light keeps your settings and waits for you to start haptics.

For Studio Xbox compatibility, follow the existing in-app additional-driver prompts. The bundled installers require your consent and may request Windows administrator approval.

## Dashboard and game presets

Choose **Language / 언어 → English** at the bottom left or in the top menu of a narrow window. Close and reopen Pad5Light to apply the change. Some controls still show Korean labels.

Choose an output and input, then press **Start audio haptics** at the top right. **Stop audio haptics** turns off the effects Pad5Light generates. Use the red disconnect button to end a virtual USB connection and remapping. APEX 6 Pro mixing and Studio Xbox compatibility mode display a separate **Stop all** button.

Press **Esc** to stop all Pad5Light output. Esc also works in the connection and rumble diagnostics windows. Finish key capture or close any open menu, dropdown or file dialog first.

Resize the window as needed. In a narrow window, the battery and output selector move to the top. **Input** shows the capture scope. Hover over it or use Tab to read the full name. Select it to reach the input controls. Hover over a question mark or use Tab to read the explanation.

Use **Dark mode** at the bottom left. In a narrow window, open **Help   Language / 언어** at the top right and select **Dark mode**. The app starts in light mode by default. Theme changes apply immediately during playback and are saved for all outputs and games.

New settings enable PC suppression at 55%. Saved off states are respected. A game slot saves the selected route, per-output PC settings, strengths and supported curves. Link a saved slot to an executable in Connection settings. Older slots restore their original common controls. The first upgrade backs up the old file. Older versions cannot read the new format.

When you change a game link, the new choice applies the next time you select that game. If you see **Preset change saved** followed by a game link cleanup error, the preset has already been saved or deleted. Check the game and slot in Connection settings.

Only previously read Studio values are available. Check the selected device in Output settings before loading the pending values into the editor. Saving the device profile requires a separate confirmation. Loading a game preset never activates Xbox mode or remapping and does not restore Bridge start confirmation.

XInput shows four levels when a wireless battery reading is available. Switch shows the reading at startup. Standalone Bridge and APEX 6 Pro use the battery information in device replies. APEX 6 Pro shows ten levels on the standard model and PBZ, ZZZ and EVA Rei editions. Invalid or conflicting readings can leave the level blank. The charging status may be unknown even when a level is available. With Companion, check the battery there.

<a id="usb"></a>

## DualSense · Wired USB

Connect one standard DualSense to your PC with a USB data cable. No dongle is needed. Close the game and go to **DualSense · Wired USB → Audio haptics**. Choose how the game should see your controller.

| Mode | Controller and features available to the game | Required drivers |
|---|---|---|
| **Direct** | Physical DualSense with its original buttons and audio haptics | No additional drivers |
| **Virtual DualSense (Remapping)** | Virtual DualSense with remapping and dedicated effects in supported games | usbip-win2 0.9.8.1 x64 and HidHide |
| **Xbox compatibility (Remapping)** | Virtual Xbox 360 controller with remapping and game rumble | ViGEmBus, plus HidHide only if you hide the physical controller |

Play the game through your usual speakers or headset. Under **Whole device**, select that listening device manually. Keep the controller out of the capture path. App audio haptics with Virtual DualSense require a manual selection. Automatic device selection and **Selected game only** are unavailable. In Windows, check that the physical controller's speaker is enabled and supports 4-channel output at 48 kHz.

### Start in Direct mode

1. Select **Direct**. For your first session, leave **Track rumble and resume** off under **Output settings → Advanced**.
2. Press **Start audio haptics** before opening the game. Adjust **Gain** and **Intensity** as you play. Selecting the mode alone leaves haptics off.
3. Pad5Light yields automatically when the game uses controller audio. Adjust game rumble and dedicated haptics in the game. Direct mode uses the original button layout without remapping.

**Restore haptics on Direct start** is on by default. With device-wide capture, Pad5Light may send one restore request to the verified controller at startup. This can interrupt rumble. Turn it off if another app controls the same controller and avoid competing outputs. Rumble tracking may require permission to access performance logs. If a tracking error stops output, turn tracking off and start again.

### Prepare the drivers for a virtual controller

Close the game and any other controller emulators. Press **Esc** and wait for cleanup. Finish USB file transfers and save your work. Install only the components your mode needs.

- **Virtual DualSense** — Open **Output settings → DualSense remap setup… → Check and install drivers…**. Keep working drivers. The usbip-win2 installer includes the Microsoft Visual C++ runtime. Review and accept the BSD terms and VC++ protections separately. HidHide has its own consent prompt.
- **Xbox compatibility** — Select **DS5Light → Xbox 360 mode** at the top right, then **Check/install drivers**. You can do this without a dongle. Install ViGEmBus. If you plan to leave the physical controller visible, you can decline HidHide. Return to **DualSense · Wired USB** and recheck the driver status.

Launch the bundled installers through Pad5Light only. If files or notices are missing, extract the entire ZIP to a new folder. Stop if a file check fails. Decline Windows administrator approval (UAC) if the publisher is unknown or differs from the one shown in the app. After setup, restart Windows manually and check the drivers again.

### Combine game effects and audio haptics with Virtual DualSense

1. With the game closed, select **Virtual DualSense (Remapping)** and review the prompts. HidHide temporarily hides the physical controller input while Pad5Light connects the virtual controller. Check the connection status. Use **Test input** to check your buttons.
2. **For native haptics, we recommend four channels on the virtual controller.** Keep it connected. In Windows, open **Sound → Playback → the newly added Wireless Controller → Configure** and choose **Quadraphonic** (front and rear). Leave the setting alone if you cannot tell the two controllers apart. After changing it, disconnect and reconnect the virtual controller in Pad5Light. Remapping works in stereo, but dedicated haptics may be weak or missing.
3. Open the game and select the virtual DualSense. **App audio haptics start off.** Remapping, game rumble, native haptics, adaptive triggers and the controller speaker remain available in supported games. Press **Start audio haptics** to add effects generated from game audio.

| Control | Behavior with app audio haptics off or on |
|---|---|
| Game rumble strength | Adjust it live from 0–200% in either state. With app haptics on, rumble mixes with app effects. **Output settings → Advanced · Mix with app haptics** applies an additional 0–100% mix level. Disconnect before changing that level. It takes effect on the next connection. |
| Game haptics strength (native haptics) | Adjust it separately from 0–200% in either state. Dedicated haptics take priority while the game sends them, even at 0% strength. |
| Adaptive triggers | The game controls the effects. Neither strength slider changes them. |
| Pad speaker volume | Adjust the front channels from 0–100% in either state. This can also affect headphones connected to the controller. |

**100% preserves the original level** of game rumble and dedicated haptics. Boosting can clip loud peaks and cause distortion. Start with low speaker volume. If you hear noise, press **Esc** and stop playback immediately. If controller audio fails, buttons and triggers can keep working while the speaker and dedicated haptics stop.

### Start in Xbox compatibility mode

1. Select **Xbox compatibility (Remapping)** and wait for the connection. Open the game and choose the **Xbox 360** controller. If an input registers twice, close the game, disconnect the virtual controller, enable **Output settings → Hide this controller (HidHide)** and reconnect. Pad5Light asks you to confirm hiding each time.
2. Adjust **Game rumble** live from 0–100%. Press **Start audio haptics** to add app effects to game rumble. **Stop audio haptics** leaves game rumble and remapping active. Xbox supplies two motor signals only. DualSense dedicated haptics, speaker audio and adaptive trigger effects are unavailable in this mode.

### Remap, disconnect and recover

- In either virtual mode, open **Remapping** and choose a button on the controller diagram or a swipe direction on the left or right half of the touchpad. Assign controller buttons, keyboard shortcuts or sequences (up to four keys), or mouse actions. Check the result with **Test input**. Keyboard and mouse events go to the active window.
- Remapping presets store buttons and swipes. Use **Save to PC** to also keep turbo and toggle settings shared by both virtual modes. While connected, choose **Save and request change** and check that the settings take effect. Temporary settings expire when you close the app.
- **Gain** and **Intensity** affect only the effects generated by Pad5Light. Stopping audio haptics or ending an input test keeps the relay connected. Close the game and choose the red **Disconnect virtual DualSense** or **Disconnect Xbox** button. Wait for cleanup before switching modes. After restarting Pad5Light, select the displayed mode again to connect. The app remembers your choice without reconnecting automatically.
- After an interrupted session, reopen Pad5Light with the original controller connected and wait for recovery. Checking whether a virtual device reappears can take 31 seconds or longer. If recovery is incomplete, check **Output settings → USB diagnostics · Drivers and export…**, then select **Retry cleanup**. Keep the recovery records and leave HidHide settings unchanged.

## Studio

Connect DS5Dongle-Studio and DualSense, then select **Studio / DS5Light**. Follow the [original DS5Light Studio setup guide](../SETUP.md) for dongle preparation, profile import, slot saving, filter values and switching back to native haptics.

A working dongle does not need resetting or reflashing. Studio Mix/Replace/Native are device settings, separate from the application's output selector.

In **Xbox compatibility mode**, **Stop audio haptics** leaves the Xbox connection active. **Stop all** or **Esc** blocks new game rumble requests and repeat transmissions of the last effect. If Pad5Light cannot confirm the stop command, keep the original controller and dongle connected and select **Retry cleanup**. Wait for cleanup to finish before enabling Xbox compatibility again.

If **Xbox rumble stop unconfirmed** appears when you exit, select **No** to keep the original connection and retry cleanup. **Yes** saves a record of the unconfirmed stop and closes the connection to exit. Check the controller yourself as it may still be vibrating. Pad5Light will not send the old stop command to another controller.

Recovery of temporary remaps may stop if the original profile in the recovery record does not match the device. Keep the record, check the original dongle and profile, and follow the [recovery instructions](../REMAPPING_KO.md#recover-from-an-interrupted-operation).

## Bridge

Connect a standard DualSense to a DS5 Bridge and open **DS5BridgeLight · Bridge → Audio haptics**. The original DS5 Bridge uses firmware **2.0.1**, protocol **1.24** and identity schema **2**. Use **DS** in Standalone or **DS, DSE, DS4 or Xbox** with Companion. For a dedicated Kitsune dongle, choose [With Kitsune Input](#kitsune). Keep game audio on your speakers or headphones and avoid selecting the Bridge as the capture source.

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
3. In Pad5Light, choose **DS5BridgeLight · Bridge → Audio haptics → With Companion**. If exactly one output passes the checks, Pad5Light selects it automatically. Check the USB mode and output device, then press **Start audio haptics**.

Adjust vibration strength with **Gain in Pad5Light**. Leave Companion’s haptics gain at 100%.

**If the speaker appears but there is no vibration**, check the firmware and the Companion settings. In Companion mode, the USB audio format alone cannot identify the firmware or paired controller.

If Pad5Light stops because a Bridge status check is out of date, note the USB or audio check in progress and the elapsed time. **PC waveform sent** means the PC wrote nonzero data at least once. Check separately whether the controller received it.

### Switching modes and checking settings

Bridge defaults to **With Companion** and keeps a saved Standalone choice. Before changing USB modes, press **Esc** and wait for cleanup, then change mode in Companion. Enable the Windows speaker for the new mode. Select **Rescan** after a change or on waking from sleep. Use **Retry cleanup** first if necessary.

After stopping and completing cleanup, choose a mode under **Audio haptics**. With Companion, the automatically selected device may differ from the saved target. Verify the dongle and USB mode each time. Selection leaves output off. In Standalone mode, also keep dongle haptics at 100%, turn off Reactive and Quiet, and stop all other haptic output.

- **Standalone** lets Pad5Light check the dongle and controller identity and status directly. Press **Start audio haptics** if the initial state is verified and there is no host output history. If past commands or output prevent verification, check the conditions yourself before starting. If control access is blocked, fully exit any apps controlling this dongle, including their tray icons, and refresh the device list. Check the connection and permissions if the issue persists.
- Select **With Companion** to keep your Companion button remaps active. Pad5Light uses its existing DSP to send haptics on the rear channels of a **4-channel 48 kHz PCM16** USB audio stream. Companion handles WinUSB control, remapping and trigger settings. For each start, verify the same dongle and controller, firmware, mode and **Audio Haptics off** in Companion. Keep Trigger Lab previews off. Press **Start audio haptics** once.

Pad5Light saves the Bridge mode and Companion audio target separately from game presets. Confirmation applies to only one start. If unsure, wait. Both modes check the Windows Bridge interface, matching audio endpoint, format and other active audio sessions. After an error, address the cause and refresh the device list.

When using Companion, Pad5Light may miss a controller swap, changes to dongle settings or game output. Press **Stop audio haptics** and recheck if the connection or profile changes. Persistent trigger effects can continue after you press **Esc** in Pad5Light. Release them separately in Companion.

With **device-wide capture**, you can start before launching a game or playing music. **Waiting for audio input** keeps the same device open. Playback on that device resumes processing automatically. Windows may keep sending silent samples, in which case the app can still show Running. After a manual stop, a disconnect or an error, check the device and start again manually. Per-game capture retains its process checks and input timeout.

The application does not change Bridge firmware settings for you. Residual vibration immediately after stopping has not yet been validated on physical hardware.

**Gain boost above 130%** (Gain 130% 초과 보강) is on by default. It applies in Mix when the Native contribution is 0% and Gain exceeds 130%. Press **Stop audio haptics** and turn off the boost in the Bridge output settings to use the original response curve.

<a id="kitsune"></a>

### With Kitsune Input

On a dedicated Kitsune dongle, **Kitsune Input** handles the controller connection, remapping and triggers. Pad5Light sends haptics on the rear two USB audio channels. You can skip the Virtual DualSense drivers.

1. In the Kitsune app, check that a **Pico 2 W and one standard DualSense** are connected. Check the app and firmware versions separately because they can update independently. The reference setup uses version **1.6.0** for both, with the **DS5** host. The USB host list includes DS5, Xbox, DSE, DS4 and NS Pro. Haptics and game input outside DS5 mode remain unverified. XSX is unsupported.
2. Set regular haptics to **ON at 100%**. Turn off [Stereo Mode](https://kitsuneinput.com/updates), **Labs Audio Haptics**, boost and conversion. Stereo Mode disables haptics. Stop game rumble, vibration tests and audio mirroring. Close calls and other apps using the dongle, including muted sessions.
3. In Windows, use your usual speakers or headset for both default and multimedia playback. If the dongle is either default, it can appear in the list but cannot start. Select a separate listening device as the input in Pad5Light too.
4. Choose **DS5BridgeLight · Bridge → Audio haptics → With Kitsune Input**. If exactly one output passes the checks, Pad5Light selects it automatically. Check the Kitsune connection, host and settings each time, then press **Start audio haptics**.

Pad5Light cannot detect every change to the app, firmware, profile or controller. Before making changes or putting the PC to sleep, press **Esc** and check that cleanup finishes and vibration stops. Release persistent Kitsune effects in the Kitsune app. After reconnecting or waking the PC, select **Rescan**, check the device and start manually. Stop immediately if the wrong device vibrates, haptics become audible or vibration persists.

## XInput

Connect your controller in XInput mode and select **XInput / XInputLight**. Flydigi's 2.4GHz dongle connection is the initial target. Check the slot after reconnecting, as slot numbers can change.

Only audio haptics are currently supported. Native-game-rumble mixing and Flydigi-specific trigger control are not supported. XInput vibration differs from DualSense haptics.

If you see error **1167** after a disconnect, check that the original controller has stopped vibrating. A different controller can take over the same slot, so Pad5Light does not replay the old stop command on a reconnected slot. Recheck the XInput slot in **Output settings** before starting again.

If you see **Master output is zero** during playback, press **Stop audio haptics** and check **전체 출력 (0~1)** in **Output settings**. Raising Gain has no effect when this value is zero.

Under **Diagnostics**, choose **Save last 60 seconds…** or **Export last error…**. The last error may be from a different session. Review the exported JSON before sharing it. It can include timestamps, process IDs (PIDs), settings and output events.

## APEX 6 Pro

Use the dedicated 2.4 GHz receiver for the standard Pro, Phantom Blade Zero (PBZ), Zenless Zone Zero (ZZZ) or Evangelion Ayanami Rei (EVA Rei). This output does not support the regular APEX 6, wired USB or Bluetooth.

Version 1.4.9 improves detection and compatibility for **PBZ and ZZZ editions**. Brief delays in receiver responses are also less likely to interrupt vibration. Refresh the device list after updating and verify the model and device ID.

1. Charge the controller. Turn off X-Haptics in Space Station's global and per-game settings. Check for an engine still running in the system tray.
2. Choose **APEX 6 Pro → Output settings** and refresh the device list. Check the model and the last digits of the device ID before selecting a receiver.
3. Enable rumble in the game. Check **Mix game rumble (experimental)** and start. For audio haptics alone, clear the checkbox.
4. Press **Esc** and wait for cleanup before switching controllers. Select the new controller even if you keep the same receiver.

If the list stays empty, check pairing, competing apps and device visibility in HidHide. Even if the scan shows a model name, selection still requires a compatible connection, supported capabilities and a valid device ID (UUID). Export the latest discovery and output log from the rumble diagnostics window immediately after refreshing.

### Tuning the grips

**When mixing is on, Gain controls both game rumble and audio haptics.** Your saved value applies too. Set Gain to 100% to compare with the game rumble level in 1.4.7. Replay the same scene and gradually increase Gain to the default 130%. You can go up to 200% if needed. You can still feel game rumble at zero Intensity. **Stop audio haptics** is disabled during mixing. Press **Stop all** or **Esc** to end both effects.

Grip boost ranges from 100% to 300% and starts at 150%. Replay a scene with both footsteps and explosions. If effects feel faint, stop output and try 200%. If music keeps the grips buzzing or every impact feels the same, try 100%. Intensity, the strength curve and grip boost affect audio haptics only. Strong game rumble can reduce audio vibration on the same grip.

### Mixing and saved settings

Mixing is on for new setups. Existing profiles and game slots keep your choice. If an older output profile has no mixing preference, it loads with mixing off. Slots with no output settings change only the common controls. Use the checkbox to change mixing alone. **Reset Audio Haptics and mixing** also restores the audio settings for this output and turns mixing on. Grip boost and the strength curve stay as you set them.

Edition support and mixing are experimental. Physical testing of rumble and the return to normal game vibration on Windows is pending for all four models. Even when you capture one game, other apps can send rumble to the same controller. Studio **Mix** is a separate setting.

Replay a scene with game rumble. The **Game rumble reports** counter includes stop requests. **Mixed** counts reports sent with a game contribution. Neither counter measures the strength felt at the grips. Open **Diagnostics** for more detail.

| Status | Meaning |
|---|---|
| Waiting for rumble | No game rumble request has arrived yet. |
| Stop requested | Both values in the game request are zero. |
| Expired | 250 ms have passed since the last valid request without an update. |
| 전송 전 끝난 그립 진동 | A pulse ended before it could be sent. Each grip counts separately. Missed pulses are never replayed. |

When capture keeps responding without samples during loading, Pad5Light clears old audio and waits on the same source. Fresh game requests can still play if mixing is enabled. Output stops if the input expires or the selected game process exits. After cleanup, select the new process if the game has restarted.

Mixing requires confirmation from the receiver that rumble reporting has started. If **Diagnostics** shows a `0xFC` timeout, check Space Station's global and per-game X-Haptics settings, any engine still running in the system tray and other apps sending output to the same controller.

If mixing fails, press **Esc**. If cleanup is pending, leave the original controller and receiver connected and select **Retry cleanup**. Once it finishes, clear the mixing checkbox and restart for audio only. Check that ordinary game vibration returns after stopping.

**Returning to 1.4.6** can require a backup. A single slot containing a mixing preference (even an explicit off), an edition ID or grip boost above 200% can prevent the older version from reading the entire slot file. A slot saved for another output also contains APEX settings. The first time a compatible file becomes incompatible, Pad5Light keeps the old file as `*.backup.json` in the same folder. Close the app, save a separate copy of the current file and restore the compatible backup under its original name. A newly created file has no previous copy. Edition IDs and boost values above 200% can also affect saved output settings. Check game links again after restoring a backup.

## Audio and strength

1. Keep game audio playing through your usual speakers/headphones.
2. Choose **Whole device**, or use **Selected game only** and select the actual game executable.
3. If per-game capture cannot start, read the error. Select Whole device yourself if you want all audio instead.
4. Press **Start audio haptics** and check which output is active.

**Automatic input and channels**

- **Whole device** detects the Windows default playback device and its current channel count on launch. Start checks again. Silence on that device does not switch capture to another device. Choose a specific [Loopback] entry under **Connection settings → Input** to always use that device. All apps playing through it are included.
- If Pad5Light cannot verify a standard 5.1 layout for a six-channel device, it uses just the first two channels. When you see **Layout unknown** or **First two channels only**, check the playback device's speaker configuration in Windows. If identically named inputs cause an error, refresh the device list and select the source again.
- **Selected game only** requires Windows build 20348 or later. **Channels → Automatic (recommended)** checks the game's audio session, its playback device, then the Windows default playback format. If none supplies a usable format, Pad5Light requests stereo. Capture stays limited to the game and its child processes.
- The requested format can differ from in-game settings. While stopped, you can request stereo, 5.1 or 7.1 manually. Existing manual game choices are retained. Select **Automatic (recommended)** to detect the format again on each start. Your center, surround and LFE mix choices are preserved.
- Check the detected source and channel count under **Audio input**. A running capture stays on its opened input. Stop and restart after changing playback devices. When upgrading settings, the app keeps the original files as `*.backup.json` in the same folder. Older builds may not read the new last settings (v3) and game presets (v7).

In **Output strength**, adjust **Gain (100–200%)** and **Intensity (0–200%)** during playback. Arrow keys change Gain by one percentage point. Use Gain to control the original audio in **Native only**. In **Mix**, a positive Native contribution keeps the original audio active even at zero Intensity.

Pad5Light also offers a **strength curve exponent** (강도 곡선 지수) from 0.25 to 4.0 for XInputLight, both SwitchLight modes and APEX 6 Pro. Lower it to emphasize weak signals or raise it to reduce background vibration. Use the main slider or the arrows in the output settings tab during playback. Stop playback to type an exact value.

The reset button beside the exponent restores only that mode's default. XInput and Switch rotary use 1.30. Switch linear and APEX use 1.00. Each mode retains its own value across restarts. The APEX grip boost and Studio audio profile remain independent.

Your existing XInput exponent is retained. For older settings without a curve revision marker, the app backs up the original file before saving and resets the exponent to 1.30 once.

The PC filter suppresses background audio. Audio haptics can continue when the filter is off. Press **Stop audio haptics** to turn off app effects or **Esc** to stop all Pad5Light output. Do not capture the haptic output device back into the input.

## Switching, stopping and troubleshooting

During playback, select another output and press **Start audio haptics** to switch to it. If a virtual USB controller is connected, first press the red **Disconnect virtual DualSense** or **Disconnect Xbox** button and wait for cleanup before choosing the new output. The curve controls stay locked until the switch finishes. Vibration may pause briefly. Pressing **Esc** to stop all output takes priority over switching.

Check which output is active as well as which one is selected. If cleanup fails, check the original controller and choose **Retry cleanup**. Another output cannot start until cleanup finishes. **Previous error** shows the earlier failure after app cleanup completes. Verify the controller's behavior separately.

Selecting a preset leaves the current output running. To change settings, press **Esc**, wait for cleanup and load the preset. Check the output and input. For a virtual USB controller, select its mode again to reconnect. Then press **Start audio haptics**. If an invalid setting blocks starting or loading, choose **Check field** and correct the value.

If a warning says the settings file changed, keep the original and any named copy before trying to save again. Reopen Pad5Light and check the values. When importing audio settings from a Studio profile, choose a file containing those settings.

Use scrolling on small screens. Back up unreadable settings instead of deleting them. Before restoring an older version's preserved settings, close all versions.

## SwitchLight · APEX 6 Pro

### Export an error log

1. Start the game and Pad5Light output as usual. You can export an error log without administrator privileges or a comparison recording.
2. Select the output you were using, then choose **Diagnostics → Open rumble diagnostics**. You can also open **진동 비교 기록·오류 로그…** (Rumble comparison and error logs) in Output settings.
   - **SwitchLight** — Select **최근 연결·출력 오류 로그 내보내기** to export the latest connection or output error.
   - **APEX 6 Pro** — Select **최근 장치 검색·출력 로그 내보내기** to export the latest discovery or output log. If the device list is empty, select **장치 새로고침** (Refresh devices) and note the message. You can export the log before selecting a controller or starting output.
3. Review the exported JSON for timestamps, process IDs (PIDs), settings and output events before sharing it. When reporting an issue, include the file you want to share, controller model, connection type and game name. Mention whether the game also stopped receiving button presses or only vibration stopped.

Pad5Light keeps the most recent failed session for each output in `%LOCALAPPDATA%\DS5Light\last-hid-error-<output>.json`. The log includes the initial error, any cleanup errors, time since the last audio input and successful transmission, sent and skipped counts, and pending output count. It covers errors the app detected. A forced exit or an interruption confined to the game may leave no record.

Export checks the selected output and log format, then copies the fields intended for sharing. Check the output and capture cleanup results separately. A comparison recording you start yourself may also include the game and controller names you entered.

[Device settings](../DEVICE_SETTINGS_KO.txt) · [Button remapping](../REMAPPING_KO.md#english-guide) · [Xbox compatibility](../XBOX_KO.txt#L101)
