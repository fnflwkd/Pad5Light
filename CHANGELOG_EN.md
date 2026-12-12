# Release notes

[한국어](CHANGELOG.md)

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
