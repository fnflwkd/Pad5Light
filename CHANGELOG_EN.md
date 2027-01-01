# Release notes

[한국어](CHANGELOG.md)

## Pad5Light 2.0.0 — 2027-01-02

- Redesigned the user interface
- Added Tutorial mode
- Fixed minor bugs and improved stability

## Pad5Light 1.4.9 — 2026-12-30

### Wired DualSense support over USB

Connect your DualSense to your PC with a USB cable to feel game audio as vibration. No dongle is needed.

#### Direct connection

Keep the standard DualSense button layout and adjust the strength and sensitivity of audio haptics without installing any extra drivers.

#### Virtual DualSense mode

Games recognize your controller as a DualSense. You can use **audio haptics and remapping** together.

> While the virtual DualSense is connected, supported games can still use **native haptics, adaptive triggers and the controller speaker** even if you **turn off audio haptics in Pad5Light**. Remapping and game rumble stay active too.

- Add audio haptics to the game's regular rumble. When the game sends native haptics, those effects take priority.
- Adjust game rumble and native haptics independently in real time, **each from 0% to 200%**. You can also adjust the controller speaker volume separately.
- Assign controller buttons, keystrokes or mouse actions to buttons and touchpad swipes. Turbo, toggle and remapping presets are also available.

**This mode requires the usbip-win2 and HidHide drivers.** To install them, go to **Output settings → DualSense remap setup → Check and install drivers**.

For native haptics, we recommend setting the virtual controller to **four channels (front and rear)** in Windows sound settings.

#### Xbox compatibility mode

Use your DualSense as an **Xbox 360 controller** in games that only support Xbox controllers.

- Add audio haptics to game rumble. Adjust game rumble independently of audio haptics in real time **from 0% to 100%**.
- Assign Xbox buttons, keystrokes or mouse actions to buttons and touchpad swipes. Turbo, toggle and remapping presets are also available.
- Remapping and game rumble stay active when you turn off audio haptics.

**This mode requires the ViGEmBus driver.** You only need HidHide if you want to hide the physical controller to prevent duplicate input.

### Other improvements

- **DS5BridgeLight** now supports audio haptics alongside Kitsune Input. When you use Companion, Pad5Light automatically selects the output if only one is available.
- Improved device detection and compatibility for the **APEX 6 Pro Zenless Zone Zero (ZZZ) Edition** and **Phantom Blade Zero (PBZ) Edition**.
- Brief delays in replies from the **APEX 6 Pro** dedicated receiver are less likely to interrupt vibration.

[Wired DualSense setup guide](docs/USER_GUIDE_EN.md#usb)

## Pad5Light 1.4.8 — 2026-12-24

- Improved compatibility and fixed bugs.

## Pad5Light 1.4.7 — 2026-12-20

- Improved APEX 6 Pro receiver handling and added the Phantom Blade Zero (PBZ), Zenless Zone Zero (ZZZ) and Evangelion Ayanami Rei (EVA Rei) editions.
- Added **game rumble mixing**. Feel the game's own vibration alongside audio haptics. Mixing starts on for new setups. Upgrades keep your existing choice.
- Refined subtle effects and reduced missed short pulses and interruptions.
- Raised the maximum grip boost from 200% to **300%**.
- Fixed other connection and settings issues.

Edition support and mixing are experimental. Select your receiver in **APEX 6 Pro → Output settings** and check **Mix game rumble (experimental)**. Back up your game presets before updating if you may need to return to 1.4.6.

## Pad5Light 1.4.6 — 2026-12-19

### 1. DS5BridgeLight and DS5 Bridge Companion

- **Use Pad5Light audio haptics alongside DS5 Bridge Companion.** Keep your Companion settings and button remaps. We tested this combination on hardware.
- Stop output before changing the USB mode in Companion. Pad5Light detects the new device automatically and remembers your output for each mode. Check the target before restarting.

#### First-time setup in Companion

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

### 2. Stronger DS5BridgeLight vibration

- If vibration feels weak, try **Gain boost above 130%**. The boost makes changes at higher gain settings more noticeable.
- The boost is on by default. Stop output to turn it off or back on in the Bridge output settings.

### 3. Wait for audio and resume automatically

- With Bridge set to **Whole device**, you can start before launching a game or playing music.
- When playback stops, Pad5Light waits for input and resumes automatically when audio returns on the same device.

### 4. Dark mode

- Switch between light and dark mode while the app is running. Pad5Light remembers your choice.

### 5. Automatic audio input and channel selection

- Pad5Light detects the default Windows playback device and selects stereo, 5.1 or 7.1 to match its format.
- **Selected game only** checks the game's audio session in Windows first. If channel information is unavailable, capture stays limited to the game and its child processes.
- Existing manual channel settings are preserved. Select **Automatic (recommended)** to detect the format each time you start.

## Pad5Light 1.4.5 — 2026-12-13

**Stability and performance**

- Pad5Light now stops vibration first when shutting down. Switching outputs no longer replays old vibration or applies previously cancelled changes.
- Fixed errors in automatic audio input selection and tightened timing checks so stale audio from a selected game cannot trigger vibration.
- Refined the timing of Switch vibration stops when input is delayed. Improved APEX 6 Pro identification and disconnect handling, and fixed how virtual Xbox mode handles errors during device discovery.
- You can export the last error and the steps taken to stop output even after restarting Pad5Light. Improved protection against overwriting settings and reduced CPU usage during multichannel audio processing and screen updates.

**Features and interface**

- Adjust vibration response curves in real time on XInput, both Switch modes (linear and rotary) and APEX 6 Pro. Existing default curves remain unchanged.
- Game presets store output settings and strength for all six modes. New configurations enable PC suppression at 55%. Existing choices are retained.
- Redesigned the interface.

**Notes**

Pad5Light automatically backs up older presets before converting them. Earlier versions cannot read the new format. We checked bug reports against the 1.4.4 source code. The update passed 2,259 automated checks. Further hardware testing is needed to confirm how each controller behaves and whether the reported interruptions are resolved.

## Pad5Light 1.4.4 Beta — 2026-12-04

- Addressed issue #4. If the APEX 6 Pro receiver fails to respond once, Pad5Light checks that the same controller is still connected and resumes vibration.
- Strengthened vibration that felt too weak at 200% grip boost on the APEX 6 Pro.
- XInputLight and SwitchLight’s rotary mode now apply a response curve of 1.3 automatically to reduce faint, continuous buzzing from quiet background sounds. Existing users do not need to change any settings.

Hardware verification is still needed.

## Pad5Light 1.4.3 Beta — 2026-12-04

Fixed SwitchLight output interruptions and rotary motor vibration, along with APEX 6 Pro receiver discovery and output handling (GitHub issues #2 and #3). Hardware verification is still needed.

## Pad5Light 1.4.2 Beta — 2026-12-03

- Added connection-error and rumble test logs for SwitchLight and APEX 6 Pro.

## Pad5Light 1.4.1 Beta — 2026-12-03

- Added separate outputs for linear and rotary motors on Bluetooth Switch-compatible controllers. Choose either one directly from the output list.
- Added grip audio haptics for APEX 6 Pro via its dedicated receiver.
- Added Audio Haptics preset reset to each PC output settings panel.

Hardware compatibility and haptic quality of the new outputs are still under evaluation.

## Pad5Light 1.4.0 Beta — 2026-12-02

**DS5Light is now Pad5Light.** This is a beta release while device-specific hardware validation continues.

### Added since DS5Light 1.3.3

- **Studio, Bridge and XInput in one window.** Select your output without leaving the main window.
- **Bridge audio haptics** with supported firmware and required settings.
- **XInput audio haptics**, converting game audio into two-motor vibration.
- **Separate output settings** retained when switching between routes.
- **Live strength controls** for overall strength and audio-haptics sensitivity on Bridge/XInput.

### Improved

- Output switching, global stop and error handling.
- Numeric readability, initial window size and compact output selection.
- New name and icon, with user guides in Korean and English.
- Existing Studio settings, remapping, Xbox compatibility and driver installation prompts retained.

Bridge/Flydigi hardware compatibility and feel remain under validation. XInput native-game-rumble mixing and Flydigi-specific triggers are not yet supported. See the [user guide](docs/USER_GUIDE_EN.md) for requirements.
