# Pad5Light 2.0.0 user guide

[한국어](USER_GUIDE_KO.md) · [Home](../README_EN.md) · [Studio settings and setup](../SETUP.md)

Start with the [tutorial](#tutorial) or jump to your connection below. Effects depend on the game and connection. Start at a low level and check that vibration stops when you end output.

[DualSense USB](#usb) · [Studio](#studio) · [Bridge](#bridge) · [Kitsune Input](#kitsune) · [XInput](#xinput) · [SwitchLight](#switchlight) · [APEX 6 Pro](#apex-6-pro) · [Audio and strength](#audio-and-strength) · [Troubleshooting](#switching-stopping-and-troubleshooting)

## Install and update

Download `Pad5Light-2.0.0-Windows-x64.zip` under **Assets** on the [2.0.0 release page](https://github.com/fnflwkd/Pad5Light/releases/tag/v2.0.0). Exit older copies of Pad5Light and DS5Light, including any in the system tray. On 64-bit Windows 10 (version 1809 or later) or Windows 11, extract everything into a new folder. Keep `_internal` and the other files together. Run `Pad5Light.exe` as a standard user. Pad5Light keeps your settings and waits for you to start output.

Click **EN** at the top of the Korean interface to switch to English or **KO** to switch to Korean. You can also use **Settings → Language**. Exit the app completely and reopen it to apply the change.

<a id="tutorial"></a>

## Start with the tutorial

1. Choose **Set up for the first time**. Select your controller and connection, then pick a feature if several are available. Use **Quick start** if you already know the connection mode.
2. Read the checklist and choose an audio source. **Device audio** captures all apps on one playback device. **Game only** requires Windows build 20348 or later and the capture helper. Use Device audio on standard Windows 10.
3. Choose **Apply and open Home** to set the output and capture scope. For Studio Xbox mode, turn on the Xbox switch separately on Home. For wired Virtual DualSense or Xbox mode, choose **Apply only** to defer setup and connection, or close the game and choose **Connect** to [check drivers and connect](#usb-drivers).
4. On **Home**, check your controller and audio input. Click the controller name to open **Connection**. Pick the speakers or headset you listen through, or select a running game for game capture. Click **Start audio haptics** and check the active output at the top. For Direct USB, start with Device audio before you launch the game.

Choose **Skip guide** to open Home with your existing settings. On later launches, you can also click **Use current settings**. Click **Tutorial** at the top to reopen it.

## Dashboard and game presets

| Page | What you can do |
|---|---|
| Home | Check the active output, select audio, start or stop app haptics and adjust strength and sensitivity |
| Connection | Choose a controller and connection, check slots and receivers, or connect a wired controller |
| Studio and Remap | Manage device profiles, buttons and swipes on supported outputs |
| Presets | Save PC settings in slots and link them to games |
| Advanced | Adjust levels, PC filter, bands and mix, device settings, capture and channels |
| Diagnostics | Check device tools, export logs, retry cleanup or manage individual drivers |
| Settings | Change the theme, language, startup screen and tray behavior |

**Stop audio haptics** turns off app effects. A virtual USB or Studio Xbox connection stays active. Use the red disconnect button to end a virtual USB connection. During APEX 6 Pro mixing, use **Stop all**.

Select **Stop all** or press **Esc** in Pad5Light to stop all its outputs. Finish key capture or close an open menu, dropdown or file dialog first. Check that the output has stopped.

Hover over the active output at the top or the status at the bottom to read a longer message. Many labels and controls also show tips about the setting and when it takes effect. Scroll to see more controls in a small window.

**Settings → Dark mode** applies immediately to all games. The default theme is light. In **Startup and tray**, you can open Home on the next launch, minimize to the tray, or close to the tray. Output continues while the window is hidden. With **Close to tray** enabled, Alt+F4 also hides the window. Choose **Exit app** from the tray menu to quit.

### PC game presets

1. Stop all outputs and wait for cleanup. On **Presets**, choose an empty slot, enter a name of 1–60 characters and click **Save current**. Use **Load**, **Overwrite** or **Delete** to manage saved slots.
2. To link a game, select **Capture settings → Game only**. Launch the game and refresh the list. In Presets, select the saved slot and game executable, then click **Link**. The settings apply the next time you select that game.
3. New settings enable background suppression at 55%. Saved Off settings are retained. Game slots store the selected output, per-output PC settings, strength values and supported curves. Older slots that lack output details change only shared settings. Pad5Light backs up the old file before upgrading it. Older builds may be unable to read the new format.

Relink the game if you see a warning after overwriting a slot. If **Preset change saved** is followed by a game link cleanup error, the preset has already been saved or deleted. Check the game and slot in Presets.

For Studio, only previously read strength values and device options are included. Check the dongle on the **Studio** page before selecting **Load on screen** for pending values. Saving the device profile requires separate confirmation. Loading a game preset never starts Xbox mode, enables remapping or restores a one-time Bridge confirmation.

XInput shows four levels when a wireless battery reading is available. Switch shows the reading at startup. Standalone Bridge and APEX 6 Pro use the battery information in device replies. APEX 6 Pro shows ten levels on the standard model and PBZ, ZZZ and EVA Rei editions. Invalid or conflicting readings can leave the level blank. The charging status may be unknown even when a level is available. With Companion, check the battery there.

<a id="usb"></a>

## DualSense · Wired USB

Connect one standard DualSense to the PC with a USB data cable. No dongle is needed. Close your game and choose **Connection → DualSense · Wired USB**. On **Home**, clicking Virtual DualSense or Xbox mode starts the connection process.

| Mode | Controller and features available to the game | Required drivers |
|---|---|---|
| **Direct** | Physical DualSense with its original buttons and audio haptics | No additional drivers |
| **Virtual DualSense** | Virtual DualSense with remapping and dedicated effects in supported games | usbip-win2 0.9.8.1 x64 and HidHide 1.5.230 |
| **Xbox mode** | Virtual Xbox 360 controller with remapping and game rumble | ViGEmBus 1.22.0, plus HidHide only if you hide the physical controller |

Enable the physical controller speaker in Windows and check for 4-channel audio at 48 kHz. Play your game through your usual speakers or headset. App haptics with **Virtual DualSense** require **Device audio**. Automatic selection checks the Windows default playback device. If that is a controller, select your listening device manually. Pad5Light blocks controller speakers as inputs. In the tutorial, **Choose later** preserves your current capture scope. You can use game effects and remapping first, even if Game only is still selected.

### Start in Direct mode

1. Select **Home → Direct**. For your first session, leave **Track rumble and resume** off under **Advanced → Device**.
2. Press **Start audio haptics** before opening the game. Adjust **Haptic strength** and **Sensitivity** as you play. Selecting the mode alone leaves haptics off.
3. Pad5Light yields automatically when the game uses controller audio. Adjust game rumble and dedicated haptics in the game. Direct mode uses the original button layout without remapping.

**Advanced → Device → Restore haptics on Direct start** is on by default. With device-wide capture, Pad5Light may send one restore request to the verified controller at startup. This can interrupt rumble. Turn it off if another app controls the same controller and avoid competing outputs. Rumble tracking may require permission to access performance logs. If a tracking error stops output, turn tracking off and start again.

<a id="usb-drivers"></a>

### Prepare the drivers for a virtual controller

Close the game and other controller emulators. Select **Stop all** and wait for cleanup. Save your work and finish USB transfers. Click **Connect** at the end of the tutorial or click the mode on Home. Pad5Light checks the drivers it needs. If they are ready, it continues without installation. Keep working drivers from earlier versions.

- **Virtual DualSense** uses usbip-win2 and HidHide. If both are missing, review the usbip-win2 BSD terms, Microsoft Visual C++ terms and protections, and HidHide terms in one window. Accept each separately and select **Accept and install**. Pad5Light runs usbip-win2 setup first, then HidHide. Windows may ask for administrator approval twice. Restart Windows once after both finish. If only one is missing, Pad5Light offers just that driver.
- **Xbox mode** checks ViGEmBus. It checks HidHide only if you choose to hide the physical controller. Approve each missing component individually. If no restart is needed, setup can continue to the connection. Follow the [Studio instructions](#studio) for Xbox mode on a Studio dongle.

Use the bundled installers through Pad5Light only. If files or notices are missing, extract the entire ZIP into a new folder. Cancel if a file check fails or the publisher in the Windows approval prompt is unknown or unexpected. If the second installation is interrupted, the first driver's restart requirement stays in place. When prompted, restart Windows yourself and click the mode on Home to check what remains. Reopening the app alone cannot clear a pending Windows restart.

### Check and remove registered drivers

Open **Diagnostics → Driver setup → Remove drivers…** to check registrations. This step only lists the drivers. Other programs may depend on them.

- A standard usbip-win2 0.9.8.1 registration is recognized even when its uninstall path ends with the `/LOG` option. **Origin unknown** means Pad5Light cannot confirm who installed it. This can happen with an earlier installation.
- **Other version or conflict** and **Unverified** block removal. Check the version and duplicate entries in Windows Installed apps. Avoid registry edits or an unnecessary reinstall.
- Click **Remove…** only for a component you no longer use. Read the impact and origin warnings. The default is **No**. If you decide to proceed, follow Windows approval and the official uninstaller prompts. If a restart is required, restart Windows, then check the list again.

### Combine game effects and audio haptics with Virtual DualSense

1. With the game closed, select **Home → Virtual DualSense** and review the prompts. HidHide temporarily hides the physical controller input while Pad5Light connects the virtual controller. Check the connection status. Use **Test input** to check your buttons.
2. **For native haptics, we recommend four channels on the virtual controller.** Keep it connected. In Windows, open **Sound → Playback → the newly added Wireless Controller → Configure** and choose **Quadraphonic** (front and rear). Leave the setting alone if you cannot tell the two controllers apart. After changing it, disconnect and reconnect the virtual controller in Pad5Light. Remapping works in stereo, but dedicated haptics may be weak or missing.
3. Open the game and select the virtual DualSense. **App audio haptics start off.** Remapping, game rumble, native haptics, adaptive triggers and the controller speaker remain available in supported games. Press **Start audio haptics** to add effects generated from game audio.

| Control | Behavior with app audio haptics off or on |
|---|---|
| Game rumble | Adjust it live from 0–200% in either state. With app haptics on, rumble mixes with app effects. **Advanced → Device → Mix with app on** applies an additional 0–100% mix level. Disconnect before changing that level. It takes effect on the next connection. |
| Native game haptics | Adjust it separately from 0–200% in either state. Dedicated haptics take priority while the game sends them, even at 0% strength. |
| Adaptive triggers | The game controls the effects. Neither strength slider changes them. |
| Pad speaker volume | Adjust the front channels from 0–100% in either state. This can also affect headphones connected to the controller. |

**100% preserves the original level** of game rumble and dedicated haptics. Boosting can clip loud peaks and cause distortion. Start with low speaker volume. If you hear noise, press **Esc** and stop playback immediately. If controller audio fails, buttons and triggers can keep working while the speaker and dedicated haptics stop.

### Start in Xbox compatibility mode

1. Select **Home → Xbox mode** and wait for the connection. Open the game and choose the **Xbox 360** controller. If an input registers twice, close the game, disconnect the virtual controller, enable **Connection → Hide this controller (HidHide)** and reconnect. Pad5Light asks you to confirm hiding each time.
2. Adjust **Game rumble** live from 0–100%. Press **Start audio haptics** to add app effects to game rumble. **Stop audio haptics** leaves game rumble and remapping active. Xbox supplies two motor signals only. DualSense dedicated haptics, speaker audio and adaptive trigger effects are unavailable in this mode.

### Remap, disconnect and recover

- In either virtual mode, open [Remap](../REMAPPING_EN.md#wired) and choose a button on the controller diagram or a swipe direction on the left or right half of the touchpad. Assign controller buttons, keyboard shortcuts or sequences (up to four keys), or mouse actions. Check the result with **Test input**. Keyboard and mouse events go to the active window.
- Remapping presets store buttons and swipes. Use **Save to PC** to also keep turbo and toggle settings shared by both virtual modes. While connected, choose **Save and request change** and check that the settings take effect. Temporary settings expire when you close the app.
- **Haptic strength** (Gain) and **Sensitivity** (Intensity) affect only the effects generated by Pad5Light. Stopping audio haptics or ending an input test keeps the relay connected. Close the game and choose the red **Disconnect virtual DualSense** or **Disconnect Xbox** button. Wait for cleanup before switching modes. After restarting Pad5Light, select the displayed mode again to connect. The app remembers your choice without reconnecting automatically.
- After an interrupted session, reopen Pad5Light with the original controller connected and wait for recovery. Checking whether a virtual device reappears can take 31 seconds or longer. If recovery is incomplete, check **Diagnostics → Driver setup → USB diagnostics · Drivers and export…**, then select **Retry cleanup**. Keep the recovery records and leave HidHide settings unchanged.

## Studio

Connect the dongle and DualSense. Choose **Connection → DS5Light · Studio · Pico 2 W → Read device**. Check the dongle and current profile. Click **Choose output device** and verify its four-channel output. See [Studio setup](../SETUP.md) for firmware preparation, profile import, slot saving, filter values and switching back to native haptics.

[Studio device settings](../DEVICE_SETTINGS_EN.txt) · [Button remapping](../REMAPPING_EN.md) · [Xbox compatibility](../XBOX_EN.txt)

A working dongle does not need resetting or reflashing. Studio Mix/Replace/Native are device settings, separate from the application's output selector.

**Studio Xbox compatibility** requires firmware 1.42 or later, ViGEmBus and HidHide. Open **Connection → Manage Xbox 360** to check the bundled drivers. Installation requires consent and Windows administrator approval. The Xbox switch on Home hides physical input and enables the Xbox 360 relay. Start app haptics separately.

In **Xbox compatibility mode**, **Stop audio haptics** leaves the Xbox connection active. **Stop all** or **Esc** blocks new game rumble requests and repeat transmissions of the last effect. If Pad5Light cannot confirm the stop command, keep the original controller and dongle connected and select **Retry cleanup**. Wait for cleanup to finish before enabling Xbox compatibility again.

If **Xbox rumble stop unconfirmed** appears when you exit, select **No** to keep the original connection and retry cleanup. **Yes** saves a record of the unconfirmed stop and closes the connection to exit. Check the controller yourself as it may still be vibrating. Pad5Light will not send the old stop command to another controller.

Recovery of temporary remaps may stop if the original profile in the recovery record does not match the device. Keep the record, check the original dongle and profile, and follow the [recovery instructions](../REMAPPING_EN.md#recover-from-an-interrupted-operation).

## Bridge

Connect a standard DualSense to a DS5 Bridge and open **Connection → DS5BridgeLight · Bridge · Pico 2 W**. The original DS5 Bridge uses firmware **2.0.1**, protocol **1.24** and identity schema **2**. Use **DS** in Standalone or **DS, DSE, DS4 or Xbox** with Companion. For a dedicated Kitsune dongle, choose [With Kitsune Input](#kitsune). Keep game audio on your speakers or headphones and avoid selecting the Bridge as the capture source.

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
3. In Pad5Light, choose **Connection → DS5BridgeLight · Bridge · Pico 2 W → With Companion**. If exactly one output passes the checks, Pad5Light selects it automatically. Check the USB mode and output device, then press **Start audio haptics**.

Adjust vibration strength with **Home → Haptic strength** (Gain) in Pad5Light. Leave Companion’s haptics gain at 100%.

**If the speaker appears but there is no vibration**, check the firmware and the Companion settings. In Companion mode, the USB audio format alone cannot identify the firmware or paired controller.

If Pad5Light stops because a Bridge status check is out of date, note the USB or audio check in progress and the elapsed time. **PC waveform sent** means the PC wrote nonzero data at least once. Check separately whether the controller received it.

### Switching modes and checking settings

Bridge defaults to **With Companion** and keeps a saved Standalone choice. Before changing USB modes, press **Esc** and wait for cleanup, then change mode in Companion. Enable the Windows speaker for the new mode. Select **Rescan** after a change or on waking from sleep. Use **Retry cleanup** first if necessary.

After stopping and completing cleanup, choose a mode on **Connection**. With Companion, the automatically selected device may differ from the saved target. Verify the dongle and USB mode each time. Selection leaves output off. In Standalone mode, also keep dongle haptics at 100%, turn off Reactive and Quiet, and stop all other haptic output.

- **Standalone** lets Pad5Light check the dongle and controller identity and status directly. Press **Start audio haptics** if the initial state is verified and there is no host output history. If past commands or output prevent verification, check the conditions yourself before starting. If control access is blocked, fully exit any apps controlling this dongle, including their tray icons, and refresh the device list. Check the connection and permissions if the issue persists.
- Select **With Companion** to keep your Companion button remaps active. Pad5Light uses its existing DSP to send haptics on the rear channels of a **4-channel 48 kHz PCM16** USB audio stream. Companion handles WinUSB control, remapping and trigger settings. For each start, verify the same dongle and controller, firmware, mode and **Audio Haptics off** in Companion. Keep Trigger Lab previews off. Press **Start audio haptics** once.

Pad5Light saves the Bridge mode and Companion audio target separately from game presets. Confirmation applies to only one start. If unsure, wait. Both modes check the Windows Bridge interface, matching audio endpoint, format and other active audio sessions. After an error, address the cause and refresh the device list.

When using Companion, Pad5Light may miss a controller swap, changes to dongle settings or game output. Press **Stop audio haptics** and recheck if the connection or profile changes. Persistent trigger effects can continue after you press **Esc** in Pad5Light. Release them separately in Companion.

With **device-wide capture**, you can start before launching a game or playing music. **Waiting for audio input** keeps the same device open. Playback on that device resumes processing automatically. Windows may keep sending silent samples, in which case the app can still show Running. After a manual stop, a disconnect or an error, check the device and start again manually. Per-game capture retains its process checks and input timeout.

The application does not change Bridge firmware settings for you. Residual vibration immediately after stopping has not yet been validated on physical hardware.

**Boost gain above 130%** is on by default. It applies in Mix when the Native contribution is 0% and Gain exceeds 130%. Press **Stop audio haptics** and turn off the boost under **Advanced → Device** to use the original response curve.

<a id="kitsune"></a>

### With Kitsune Input

On a dedicated Kitsune dongle, **Kitsune Input** handles the controller connection, remapping and triggers. Pad5Light sends haptics on the rear two USB audio channels. You can skip the Virtual DualSense drivers.

1. In the Kitsune app, check that a **Pico 2 W and one standard DualSense** are connected. Check the app and firmware versions separately because they can update independently. The reference setup uses version **1.6.0** for both, with the **DS5** host. The USB host list includes DS5, Xbox, DSE, DS4 and NS Pro. Haptics and game input outside DS5 mode remain unverified. XSX is unsupported.
2. Set regular haptics to **ON at 100%**. Turn off [Stereo Mode](https://kitsuneinput.com/updates), **Labs Audio Haptics**, boost and conversion. Stereo Mode disables haptics. Stop game rumble, vibration tests and audio mirroring. Close calls and other apps using the dongle, including muted sessions.
3. In Windows, use your usual speakers or headset for both default and multimedia playback. If the dongle is either default, it can appear in the list but cannot start. Select a separate listening device as the input in Pad5Light too.
4. Choose **Connection → DS5BridgeLight · Bridge · Pico 2 W → With Kitsune Input**. If exactly one output passes the checks, Pad5Light selects it automatically. Check the Kitsune connection, host and settings each time, then press **Start audio haptics**.

After a normal **Stop audio haptics**, Pad5Light waits for cleanup and checks the available outputs again if the input and output selection have stayed the same. Verify the new result and click **Start audio haptics** again. Vibration does not restart automatically.

Pad5Light cannot detect every change to the app, firmware, profile or controller. Before making changes or putting the PC to sleep, press **Esc** and check that cleanup finishes and vibration stops. Release persistent Kitsune effects in the Kitsune app. After reconnecting or waking the PC, select **Rescan**, check the device and start manually. Stop immediately if the wrong device vibrates, haptics become audible or vibration persists.

## XInput

Choose **Connection → XInputLight** for controllers that support XInput rumble in Windows. For Flydigi APEX 5 and VADER 5 Pro, the dedicated 2.4 GHz receiver is the initial target. Pad5Light checks slots 0–3 and automatically selects a single connected controller when all checks succeed. If several are connected or a check fails, click **Rescan** or choose a verified slot manually. Pad5Light rechecks the slot when you start output. Only manual choices are saved to settings and presets.

This mode converts game audio into rumble. Both motors use combined audio. Game rumble mixing and Flydigi-specific trigger controls are unavailable. Turn off live vibration in the manufacturer's app if it competes for the same controller.

If you see error **1167** after a disconnect, check that the original controller has stopped vibrating. A different controller can take over the same slot, so Pad5Light does not replay the old stop command on a reconnected slot. Recheck the XInput slot in **Connection** before starting again.

If you see **Master output is zero** during playback, press **Stop audio haptics** and check **Advanced → Device → Master output (0–1)**. Raising Gain has no effect when this value is zero.

Under **Diagnostics → Device tools**, choose **Save last 60 seconds…** or **Export last error…**. The last error may be from a different session. Review the exported JSON before sharing it. It can include timestamps, process IDs (PIDs), settings and output events.


## SwitchLight

Pair the controller over Bluetooth in Switch mode. Choose **Connection → SwitchLight · Linear** or **SwitchLight · Rotary**, select **Refresh devices**, then pick the controller manually. A controller can send button presses without supporting the Switch Pro rumble commands required for this output.

- **Linear** sends separate low and high bands to each grip.
- **Rotary** sends the same strength to both grips for rotary motors.

Both modes use audio only. Check the motor type, then stop all output and wait for cleanup before switching. If you lose the connection, see [error logs](#switchlight--apex-6-pro).

## APEX 6 Pro

Use the dedicated 2.4 GHz receiver for the standard Pro, Phantom Blade Zero (PBZ), Zenless Zone Zero (ZZZ) or Evangelion Ayanami Rei (EVA Rei). This output does not support the regular APEX 6, wired USB or Bluetooth.

For PBZ and ZZZ, select the edition reported by the receiver. Do not substitute a standard model. Select **Pad missing? · PBZ / ZZZ** for checks if it does not appear.

1. Charge the controller. Turn off X-Haptics in Space Station's global and per-game settings. Check for an engine still running in the system tray.
2. Choose **Connection → APEX 6 Pro · Dedicated receiver → Refresh devices**. Check the model and the last digits of the device ID before selecting a receiver.
3. Enable rumble in the game. Check **Mix game rumble (experimental)** and start. For audio haptics alone, clear the checkbox.
4. Press **Esc** and wait for cleanup before switching controllers. Select the new controller even if you keep the same receiver.

If the list stays empty, check pairing, competing apps and device visibility in HidHide. Even if the scan shows a model name, selection still requires a compatible connection, supported capabilities and a valid device ID (UUID). Export the latest discovery and output log from [rumble diagnostics](#switchlight--apex-6-pro) immediately after refreshing.

### Tuning the grips

**When mixing is on, Combined strength (Gain) controls both game rumble and audio haptics.** Your saved value applies too. Start at 100% for a baseline. Replay the same scene and gradually increase Gain to the default 130%. You can go up to 200% if needed. You can still feel game rumble at zero Intensity. **Stop audio haptics** is disabled during mixing. Press **Stop all** or **Esc** to end both effects.

Grip boost ranges from 100% to 300% and starts at 150%. Replay a scene with both footsteps and explosions. If effects feel faint, stop output and try 200%. If music keeps the grips buzzing or every impact feels the same, try 100%. Intensity, the strength curve and grip boost affect audio haptics only. Strong game rumble can reduce audio vibration on the same grip.

### Mixing and saved settings

Mixing is on for new setups. Existing profiles and game slots keep your choice. If an older output profile has no mixing preference, it loads with mixing off. Slots with no output settings change only the common controls. Use the checkbox to change mixing alone. Under **Advanced → Bands & mix**, **Reset Audio Haptics and mixing** also restores the audio settings for this output and turns mixing on. Grip boost and the strength curve stay as you set them.

Edition support and mixing are experimental. Physical testing of rumble and the return to normal game vibration on Windows is pending for all four models. Even when you capture one game, other apps can send rumble to the same controller. Studio **Mix** is a separate setting.

Replay a scene with game rumble. The **Game rumble reports** counter includes stop requests. **Mixed** counts reports sent with a game contribution. Neither counter measures the strength felt at the grips. Open **Diagnostics** for more detail.

| Status | Meaning |
|---|---|
| Waiting for rumble | No game rumble request has arrived yet. |
| Stop requested | Both values in the game request are zero. |
| Expired | 250 ms have passed since the last valid request without an update. |
| Missed grip pulses | A pulse ended before it could be sent. Each grip counts separately. Missed pulses are never replayed. |

When capture keeps responding without samples during loading, Pad5Light clears old audio and waits on the same source. Fresh game requests can still play if mixing is enabled. Output stops if the input expires or the selected game process exits. After cleanup, select the new process if the game has restarted.

Mixing requires confirmation from the receiver that rumble reporting has started. If **Diagnostics** shows a `0xFC` timeout, check Space Station's global and per-game X-Haptics settings, any engine still running in the system tray and other apps sending output to the same controller.

If mixing fails, press **Esc**. If cleanup is pending, leave the original controller and receiver connected and select **Retry cleanup**. Once it finishes, clear the mixing checkbox and restart for audio only. Check that ordinary game vibration returns after stopping.

**Returning to 1.4.6** can require a backup. A single slot containing a mixing preference (even an explicit off), an edition ID or grip boost above 200% can prevent the older version from reading the entire slot file. A slot saved for another output also contains APEX settings. The first time a compatible file becomes incompatible, Pad5Light keeps the old file as `*.backup.json` in the same folder. Close the app, save a separate copy of the current file and restore the compatible backup under its original name. A newly created file has no previous copy. Edition IDs and boost values above 200% can also affect saved output settings. Check game links again after restoring a backup.

## Audio and strength

1. Keep game audio playing through your usual speakers/headphones.
2. Choose **Device audio** or **Game only** on **Home** or **Connection**. To capture a game, start it, click the refresh icon and choose its executable. Sorting by audio activity puts apps with detected audio first, regardless of volume.
3. If per-game capture cannot start, read the error. Select Device audio yourself if you want all audio instead.
4. Press **Start audio haptics** and check which output is active.

**Automatic input and channels**

- With **Device audio** set to **Automatic (recommended)**, Pad5Light checks the Windows default playback device and its channel count on launch and again when you start output. Silence on that device does not switch capture to another device. Choose a specific [Loopback] entry under **Advanced → Capture & channels → Audio input** to always use that device. All apps playing through it are included.
- If Pad5Light cannot verify a standard 5.1 layout for a six-channel device, it uses just the first two channels. When you see **Layout unknown** or **First two channels only**, check the playback device's speaker configuration in Windows. If identically named inputs cause an error, refresh the device list and select the source again.
- **Game only** requires Windows build 20348 or later. **Advanced → Capture & channels → Game channels → Automatic (recommended)** checks the game's audio session, its playback device, then the Windows default playback format. If none supplies a usable format, Pad5Light requests stereo. Capture stays limited to the game and its child processes.
- The requested format can differ from in-game settings. While stopped, you can request stereo, 5.1 or 7.1 manually. Existing manual game choices are retained. Select **Automatic (recommended)** to detect the format again on each start. Your center, surround and LFE mix choices are preserved.
- Check the detected source and channel count under **Audio input**. A running capture stays on its opened input. Stop and restart after changing playback devices. When upgrading settings, the app keeps the original files as `*.backup.json` in the same folder. Older builds may not read the new last settings (v3) and game presets (v7).

On **Home**, adjust **Haptic strength** (Gain 100–200%) and **Sensitivity** (Intensity 0–200%). The controls and timing depend on your output. Studio requests changes on the dongle. During APEX mixing, Gain also affects game rumble.

For supported outputs, **Advanced → Bands & mix** lets you choose how Pad5Light uses source audio. **Native only** uses processed source audio, adjusted with Gain. In **Mix**, a positive source contribution can keep vibration active at zero Intensity. **Replace** uses synthesized haptics only. These modes are separate from mixing in game rumble.

Pad5Light also offers a **Strength curve** exponent from 0.25 to 4.0 for XInputLight, both SwitchLight modes and APEX 6 Pro. Lower it to emphasize weak signals or raise it to reduce background vibration. Use the Home slider or the arrows under **Advanced → Device** during playback. Stop playback to type an exact value.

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
2. Choose the affected output, then select **Diagnostics → Device tools → Open rumble diagnostics**. You can also use **Advanced → Device → Record rumble and view errors…**.
   - **SwitchLight** — Select **Export recent connection and output errors**.
   - **APEX 6 Pro** — Select **Export recent discovery and output logs**. If the device list is empty, click **Refresh devices** and note the message. You can export the log before selecting a controller or starting output.
3. Review the exported JSON for timestamps, process IDs (PIDs), settings and output events before sharing it. When reporting an issue, include the file you want to share, controller model, connection type and game name. Mention whether the game also stopped receiving button presses or only vibration stopped.

Pad5Light keeps the most recent failed session for each output in `%LOCALAPPDATA%\DS5Light\last-hid-error-<output>.json`. The log includes the initial error, any cleanup errors, time since the last audio input and successful transmission, sent and skipped counts, and pending output count. It covers errors the app detected. A forced exit or an interruption confined to the game may leave no record.

Export checks the selected output and log format, then copies the fields intended for sharing. Check the output and capture cleanup results separately. A comparison recording you start yourself may also include the game and controller names you entered.

[Device settings](../DEVICE_SETTINGS_EN.txt) · [Button remapping](../REMAPPING_EN.md) · [Xbox compatibility](../XBOX_EN.txt)
