# Release notes

[한국어](CHANGELOG.md)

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

- Stopping vibration now takes priority during shutdown. Fixed stale output and cancelled jobs taking effect during transitions.
- Improved automatic audio device selection, game capture timing, Switch frame deadlines, APEX 6 Pro identification and cleanup, and virtual Xbox device discovery.
- The last error can be exported after restarting. Improved settings conflict protection and reduced multichannel processing and UI overhead.
- Adjust response curves live on XInput, both Switch modes and APEX 6 Pro. Existing default curves remain unchanged.
- Game presets store output settings and strength for all six modes. New configurations enable PC suppression at 55%. Existing choices are retained.
- Redesigned the interface.

Older presets are backed up before conversion. Earlier versions cannot read the new format. The development suite passed 2,259 checks. Physical controller behavior and reported interruptions still need field verification.

## Pad5Light 1.4.4 Beta — 2026-12-04

- Issue #4: Retry a missed APEX 6 Pro receiver identity reply and resume on the same controller. Increase grip output at 200%.
- Automatically apply rotary curve 1.3 to reduce faint buzzing from quiet background audio. Hardware verification is needed.

## Pad5Light 1.4.3 Beta — 2026-12-04

Patch for GitHub issues #2 and #3 covering SwitchLight output, rotary rumble and APEX 6 Pro receiver discovery and output. Hardware verification required.

## Pad5Light 1.4.2 Beta — 2026-12-03

- Added connection-error and rumble test logs for SwitchLight and APEX 6 Pro.

## Pad5Light 1.4.1 Beta — 2026-12-03

- Added separate Bluetooth Switch outputs for linear and rotary motors.
- Added grip audio haptics for APEX 6 Pro via its dedicated receiver.
- Added Audio Haptics preset reset to each PC output settings panel.

Hardware compatibility and haptic quality of the new outputs are still under evaluation.

## Pad5Light 1.4.0 Beta — 2026-12-02

**DS5Light is now Pad5Light.** This is a beta release while device-specific hardware validation continues.

### Added since DS5Light 1.3.3

- **Studio, Bridge and XInput in one window.**
- **Bridge audio haptics** with supported firmware and required settings.
- **XInput audio haptics**, converting game audio into two-motor vibration.
- **Separate output settings** retained when switching between routes.
- **Live strength controls** for overall strength and audio-haptics sensitivity on Bridge/XInput.

### Improved

- Output switching, global stop and error handling.
- Numeric readability, initial window size and compact output selection.
- New name/icon and bilingual user guides.
- Existing Studio settings, remapping, Xbox compatibility and driver installation prompts retained.

Bridge/Flydigi hardware compatibility and feel remain under validation. XInput native-game-rumble mixing and Flydigi-specific triggers are not yet supported. See the [user guide](docs/USER_GUIDE_EN.md) for requirements.
