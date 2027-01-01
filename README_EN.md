# Pad5Light

**[Download for Windows x64](https://github.com/fnflwkd/Pad5Light/releases/download/v2.0.0/Pad5Light-2.0.0-Windows-x64.zip)** · [User guide](docs/USER_GUIDE_EN.md) · [Release notes](CHANGELOG_EN.md) · [한국어](README.md)

Pad5Light **turns game audio into controller vibration in real time.** Feel footsteps, gunfire and explosions even in games with no rumble support. With one standard DualSense and a USB data cable, you can get started without a dongle or extra drivers.

![Pad5Light Home showing the controller connection, audio source and haptic controls](docs/images/home-en.png)

**[Pad5Light 2.0.0](https://github.com/fnflwkd/Pad5Light/releases/tag/v2.0.0)** · January 2, 2027 · Windows 10 version 1809 or later, or Windows 11 (64-bit)

- Redesigned the user interface
- Added Tutorial mode
- Fixed minor bugs and improved stability

## Get started

1. Extract all of [Pad5Light-2.0.0-Windows-x64.zip](https://github.com/fnflwkd/Pad5Light/releases/download/v2.0.0/Pad5Light-2.0.0-Windows-x64.zip) to a new folder and run **Pad5Light.exe**. Keep the `_internal` folder next to it.
2. In **Tutorial**, choose **Set up for the first time**. Pick your controller and connection to see the available features and what you need. If you already know which mode to use, choose **Quick start**.
3. Choose **Device audio**, then **Apply and open Home**. For a [virtual controller over USB](#usb), close the game and choose **Connect** or **Apply only** instead.
4. Check the controller or receiver under **Connection**. On **Home**, select the speakers or headset you use for game audio and choose **Start audio haptics**. Check **Active output** and start with low settings. In Direct mode on a DualSense, start audio haptics before launching the game.

![The Tutorial screen with Set up for the first time and Quick start](docs/images/tutorial-en.png)

Skipped the tutorial? Open **Connection → Controller & connection** to select a controller. Choose **Tutorial** at the top of the window to run through setup again.

> **To stop all output, select Stop all** at the top of the window. You can also press **Esc** in the main window. When assigning keys, Esc is treated as a key assignment, so use the button. Wait for vibration to stop and cleanup to finish before starting another output.

## Choose an output

Pad5Light runs one output at a time. Available features depend on your connection and controller firmware.

| Your controller | Choose under Connection | What to check |
|---|---|---|
| One standard DualSense | [DualSense · Wired USB](#usb) | USB data cable and controller playback device enabled |
| DualSense + DS5Dongle-Studio | [DS5Light · Studio](#studio) | Paired controller and Studio profile |
| DualSense + DS5 Bridge | [DS5BridgeLight · Bridge](#bridge) | With Companion or Standalone |
| Standard DualSense + Kitsune Input | [DS5BridgeLight → With Kitsune Input](#kitsune) | Dedicated Pico 2 W running Kitsune |
| Xbox-compatible controller, APEX 5, VADER 5 Pro and others | [XInputLight](#xinputlight) | XInput rumble support in Windows and the correct slot |
| Switch Pro-compatible controller | [SwitchLight · Linear or Rotary](#switchlight) | Bluetooth connection and motor type |
| Flydigi APEX 6 Pro and supported editions | [APEX 6 Pro · Dedicated receiver](#apex-6-pro) | Dedicated 2.4 GHz receiver, edition and device ID |

## Choose what drives the vibration

- **Device audio** uses everything played through one device, including notifications and voice chat. **Automatic** checks your default Windows playback device when you start. Use Device audio on standard Windows 10 builds.
- For **Game only**, stop audio haptics and launch the game. Select **Refresh game list** and choose the game executable. This requires Windows build 20348 or later and the capture helper. If capture fails, the app will not switch to Device audio automatically. **Virtual DualSense supports Device audio only.**
- In **Advanced → Capture & channels**, check the stereo, 5.1 or 7.1 layout and channel mix. Start with automatic selection. If some effects are missing, compare the layout with the game's audio settings.

## Tune the feel

Hover over a control label or slider on Home for tips. Replay a short scene with quiet footsteps followed by gunfire. Adjust one setting at a time so you can tell what helped.

| What you feel | What to try |
|---|---|
| The controller buzzes through music or engine noise | Turn on **Background suppression** and raise it gradually. New setups start at 55%. |
| You can tell effects apart but everything feels faint | Raise **Haptic strength (Gain)**. |
| Vibration from game audio feels too strong | Lower **Sensitivity (Intensity)**. In Mix, the original audio can still produce vibration at 0%. |
| Explosions feel strong but footsteps disappear | Try a **Strength curve** below 1. Go above 1 to reduce faint background vibration. Available on XInputLight, SwitchLight and APEX 6 Pro. |

Turning off the filter leaves audio haptics running. Select **Stop audio haptics** to stop vibration from sound. Both virtual USB modes keep game rumble and remapping active.

## Controller setup and features

<a id="usb"></a>

### DualSense over USB

Close the game and connect one standard DualSense to your PC. Leave the controller playback device enabled and play game audio through your usual speakers or headset.

| Mode on Home | What you can use | Required drivers |
|---|---|---|
| **Direct** | Audio haptics with the usual button layout | No extra drivers |
| **Virtual DualSense** | Game rumble, native haptics, adaptive triggers, controller speaker and remapping | usbip-win2 and HidHide |
| **Xbox mode** | Xbox 360 controller compatibility, game rumble and remapping | ViGEmBus. Add HidHide only if you hide the physical controller. |

In **Direct** mode, Pad5Light yields when the game uses controller audio. If another app controls rumble on the same controller, turn off **Restore haptics on Direct start** in **Advanced → Device**. The restore request can interrupt rumble already in progress.

For **Virtual DualSense or Xbox mode**, choose **Connect** in the tutorial or click the mode on Home. **Apply only** applies your choices without installing drivers or connecting.

1. Pad5Light checks for required drivers when you connect. If prompted, review the licenses and publisher. If both Virtual DualSense drivers are missing, review and accept the three separate terms in one window to install the drivers in sequence. Windows may ask for administrator approval for each installer.
2. Once both drivers are installed, restart Windows once, then select the same mode on Home. Virtual DualSense uses HidHide to hide the physical controller during the connection. For native haptics, set the virtual controller to four channels in Windows sound settings and reconnect.
3. Open **Remap** to assign controller buttons, keystrokes or mouse actions to buttons and touchpad swipes. Turbo, toggle and PC presets are also available. To add vibration from sound, select **Start audio haptics** separately on Home.

In Virtual DualSense mode you can adjust game rumble and native haptics independently from 0 to 200% and set the speaker volume separately. When a game sends native haptics, they take priority. Xbox mode offers game rumble from 0 to 100% and does not pass through DualSense-specific effects.

To switch modes, close the game, select **Disconnect** and wait for cleanup. To review or remove drivers, open **Diagnostics → Driver setup → Remove drivers…**. Other apps may share these drivers, so remove only those you no longer need. [USB connections and driver setup](docs/USER_GUIDE_EN.md#usb)

### XInputLight

Use the two rumble motors of a controller that supports XInput vibration in Windows. Connect an APEX 5 or VADER 5 Pro with its dedicated 2.4 GHz receiver. Under **Connection → XInput slot**, Pad5Light selects a single verified controller automatically. If several are connected or you have reconnected one, select **Rescan** and check the slot. This output does not mix game rumble or control Flydigi triggers.

### SwitchLight

Put the controller in Switch mode and pair it over Bluetooth in Windows. Choose **Linear** for linear actuators or **Rotary** for rotating motors. Select **Refresh devices** and choose the controller. It must support Switch Pro rumble commands. Vibration strength and feel vary by model.

### APEX 6 Pro

Use the dedicated 2.4 GHz receiver for the standard model or the Phantom Blade Zero (PBZ), Zenless Zone Zero (ZZZ) and Evangelion Ayanami Rei (EVA Rei) editions. This output excludes the regular APEX 6, wired USB and Bluetooth.

1. Turn off global and per-game **X-Haptics** in Space Station.
2. Under **Connection**, select **Refresh devices**. Match the edition and last digits of the device ID before choosing the controller.
3. Turn on **Mix game rumble (experimental)** to add vibration from sound to the game's own effects. Mixing is on for new setups. Older settings with no mixing preference load with mixing off.

When mixing is on, Gain (130% by default) also affects game rumble. Sensitivity, Strength curve and Grip boost (150% by default, range 100–300%) affect audio haptics only. You may also feel rumble from other apps. Edition support and mixing are experimental. If mixing fails, select **Stop all**, wait for cleanup, then disable mixing and try again. [Troubleshooting APEX 6 Pro](docs/USER_GUIDE_EN.md#apex-6-pro)

### Studio

Follow the [Studio setup guide](SETUP.md) to check your DS5Dongle-Studio dongle and profile. Back up your own profiles before importing examples from the `studio-presets` folder in the ZIP. Choose **Audio Haptics** for vibration from sound or **DS Native** for the game's DualSense haptics. Stop Pad5Light output before switching slots.

Use **Remap** to set up buttons, left and right touchpad clicks and swipes separately. To connect in Studio Xbox compatibility mode, turn on the **Xbox** switch on Home. This requires firmware 1.42 or later, ViGEmBus and HidHide.

[Device settings](DEVICE_SETTINGS_EN.txt) · [Buttons, swipes and gyro](REMAPPING_EN.md) · [Xbox compatibility](XBOX_EN.txt)

### Bridge

Choose **DS5BridgeLight → With Companion** to manage button mappings in Companion while Pad5Light sends audio haptics. These steps cover one standard DualSense and Bridge 2.0.1.

- In Companion, turn on **Haptics Enabled** and set gain to **100%**. Turn off **Audio Haptics**, **Reactive** and **Controller Quiet**. Disable game rumble, trigger effects, mirroring and Trigger Lab previews.
- Keep the Bridge speaker enabled in Windows. Use your regular speakers or headset for default playback and audio capture. Pad5Light selects a single verified output automatically. Check the USB mode and output device before starting.
- Without Companion, select **Standalone** and verify the DS host and controller connection. [Bridge firmware and USB modes](docs/USER_GUIDE_EN.md#bridge)

<a id="kitsune"></a>

### Kitsune Input

Connect one standard DualSense and a dedicated Pico 2 W running Kitsune. Select **DS5BridgeLight → With Kitsune Input**. Manage buttons and triggers in Kitsune. Enable regular haptics at 100% and turn off **Stereo**, **Labs Audio Haptics**, boost and conversion. Check the controller connection, USB mode and output device before each start. [Kitsune setup and supported modes](docs/USER_GUIDE_EN.md#kitsune)

## Game presets and troubleshooting

- In **Presets**, choose a slot, enter a name and select **Save current**. You can save up to 12 game presets on your PC. Select **Link** to associate one with an executable. It applies the next time you select that game. Check the output and controller after loading a preset, then start audio haptics. Save mappings and Studio dongle profiles separately.
- Open **Settings** to enable dark mode, skip the tutorial on startup or choose when to minimize to the tray. Active output continues while the app is hidden. After changing **Language**, exit the app and reopen it.
- A dash for **Battery** means a reading is unavailable. Reporting and refresh timing depend on the controller.
- If cleanup is unconfirmed, keep the original controller and dongle connected and retry cleanup in **Diagnostics**. [XInputLight diagnostics](docs/USER_GUIDE_EN.md#xinput) · [SwitchLight and APEX error logs](docs/USER_GUIDE_EN.md#switchlight--apex-6-pro)
- When [reporting an issue](https://github.com/fnflwkd/Pad5Light/issues), include the controller model, connection, game and whether button input stopped too. Review the contents of any logs before sharing them.

## License and source availability

**Free to use and modify.** To redistribute for free, preserve the notices and identify any changes and who made them. Selling Pad5Light or including any covered code in paid products or services requires **prior written permission** from the rights holder. [License](LICENSE_EN.txt) · [Examples](DISTRIBUTION_POLICY_KO.md#english)

Copyright © 2026 fnflwkd for original Pad5Light contributions. A compatibility discussion or test file does not by itself authorize paid integration. Earlier distributions retain their accompanying terms.

This repository provides guides and licensing information. Application source is maintained privately. The 1.4.7 files and terms remain unchanged. The Windows ZIP includes the matching source for Studio-derived MPL-2.0 files. [Sources and third-party notices](SOURCES.md) · [Korean license](LICENSE.txt)

[Latest release](https://github.com/fnflwkd/Pad5Light/releases/latest) · [Full user guide](docs/USER_GUIDE_EN.md) · [Distribution guide](DISTRIBUTION_POLICY_KO.md#english)
