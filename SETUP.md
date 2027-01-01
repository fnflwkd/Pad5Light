# Pad5Light 2.0.0 · Studio setup

[한국어](SETUP_KO.md) · [Pad5Light user guide](docs/USER_GUIDE_EN.md) · [Device settings and saving](DEVICE_SETTINGS_EN.txt) · [Xbox compatibility](XBOX_EN.txt)

These profiles and firmware instructions apply only to **DS5Light with a DS5Dongle-Studio dongle**. For a controller plugged directly into your PC, follow the [DualSense USB guide](docs/USER_GUIDE_EN.md#usb). For a Kitsune dongle, see [Kitsune Input with DS5BridgeLight](docs/USER_GUIDE_EN.md#kitsune).

## First-time walkthrough

Have a Studio-compatible dongle and DualSense ready. On 64-bit Windows 10 or 11, extract the entire `Pad5Light-2.0.0-Windows-x64.zip` from the [2.0.0 release](https://github.com/fnflwkd/Pad5Light/releases/tag/v2.0.0) into a new folder. Keep `_internal` and the other files together.

1. Follow the official instructions below if you are installing Studio for the first time. Keep a working installation as it is. Back up your settings and slots before changing profiles.
2. Locate `Audio-Haptics.profile.json` and `DS-Native.profile.json` in the ZIP's `studio-presets` folder. Each file holds one profile. Do not use the full-slot Restore command.
3. Exit Pad5Light and select **Connect** in the [Studio configuration portal](https://artzox.github.io/DS5Dongle-Studio/ds5-config-portal.html). For older firmware, use the portal paired with that release. Select **Import Profile** for the Audio Haptics file. Review the macro choices and device settings before choosing **Save to Device**. In **Slots**, save it to an empty slot named Audio Haptics. Repeat for DS Native in a different slot. Any slot numbers will work. Saving over an occupied slot replaces its contents.
4. Activate **Audio Haptics** in the portal and close the portal. Run `Pad5Light.exe` as a standard user. Pick Studio in **Tutorial → Quick start** or select **Connection → DS5Light · Studio · Pico 2 W**.
5. Click **Read device** and verify the dongle and current profile. On **Home**, choose your listening device and click **Start audio haptics**. To capture a specific game, see [Choose the channel format](#choose-the-channel-format).
6. Save your PC settings in **Presets**. For games with native haptics, select **Stop all**, wait for cleanup and activate the DS Native slot in Studio. Turning off the PC filter alone leaves audio forwarding active.

DS Native is the contributor's configuration. To restore your own previous setup exactly, use your own backup or preserved slot. Imported profiles also contain trigger/device settings. See the [profile instructions](studio-presets/README.txt).

## Relationship to Studio
Pad5Light’s DS5Light output is an **unofficial PC audio preprocessor for DS5Dongle-Studio**. Studio firmware is distributed separately. Pad5Light reuses portions of Studio’s ds5audio bridge and retains the original copyright and MIT notices.

The PC selects channels and suppresses background noise on a copy of the game audio. The Studio dongle processes this audio into haptics for the controller. Your listening audio stays on its original output. Turning off PC suppression leaves Studio filtering active.

## 1. Prepare Studio
- Already using Studio? Keep your working firmware and matching portal. Pad5Light does not require a new UF2 or a reset.
- New to Studio? You need compatible dongle hardware and a DualSense. Follow the upstream [Quick start](https://github.com/artzox/DS5Dongle-Studio#quick-start) and [releases](https://github.com/artzox/DS5Dongle-Studio/releases) to install the firmware for your board and connect your controller. Use the portal paired with that firmware release.
- Firmware is not bundled here. A flash_nuke reset is not a routine installation/update requirement. Back up existing slots in the portal before changing settings.

## 2. Prepare a Studio slot
**PC game presets** and **Studio dongle slots** are separate. Loading a PC preset leaves the active dongle slot unchanged. If a preset includes Studio values, select **Studio → Read device** to verify the dongle. Choose **Load on screen** under **PC game preset · Pending** and review the values.

- In **Studio → Load & save profiles**, choose a slot and select **Load profile**. This replaces the levels, device settings and active mappings. Unsaved edits are lost.
- Under **Studio → Haptics**, releasing a slider requests a temporary change on the device. Stop audio before saving.
- **Save current profile** backs up the active slot on the PC, overwrites it under the same name and reads it back. Confirm only after checking the slot. Find the backup path in the diagnostic log.

The supplied profile already includes the values below. To preserve existing slots, save the two profiles in separate empty slots.

| Studio setting | Baseline for this app's path | Purpose |
|---|---|---|
| Auto-Haptics Mode | Mix | Combine audio-derived haptics with normal game rumble |
| Auto-Haptics DSP Source | ch0/1 | Analyze the processed audio pair sent by the PC |
| Native Passthrough in Mix | 0% | Avoid additionally passing the duplicate audio pair through the separate haptic path |
| Converted Rumble Strength | Adjust to taste, supplied value 50 | Controls normal game rumble separately from audio-derived haptics |
| Auto-mute Speaker (Mix) | On | Suppress copied game audio from the controller speaker |
| Effect Leak Volume | Start at 0 | Baseline does not use speaker effect leak |

Native Passthrough at 0 does not turn off normal rumble. This is a non-native-game setup. Keep separate existing profiles for games with genuine native haptic streams or controller-speaker effects.

### Filter values in the included Audio Haptics profile
Start with the supplied profile as your baseline, then tune it for individual games. You can choose any available slot number.

| Setting | Included profile |
|---|---:|
| Intensity | 100 |
| Smoothness | 30 |
| Noise Gate | 25 |
| LP Cutoff | 80 Hz |
| Filter Slope | 24 dB/oct |
| Frequency Split Crossover | 50 Hz |
| Low Band Gain | 100 |
| High Band Gain | 40 |
| Haptics Gain | approximately 1.3 |

Speaker Volume and Speaker Gain are both 0 in the supplied profile. They are already included in its JSON; no separate change is needed. See the [profile instructions](studio-presets/README.txt) for application details.

## 3. Run on the PC
1. Keep game audio playing through your usual speakers/headphones.
2. On **Connection**, read the Studio dongle and click **Choose output device**. Verify the dongle's four-channel DualSense output. Select a different playback device for capture.
3. On **Home**, **Device audio** captures all apps playing on the chosen device. For **Game only**, launch the game, refresh the list and choose its actual executable.
4. Under **Advanced → Capture & channels**, check the detected or requested channel count. Check game settings separately. If **RAM Audio Haptics** shows OFF on the **Studio** page, check the dongle profile and settings before starting.
5. Click **Home → Start audio haptics** and check the active output. New configurations enable background suppression at **55%**. A saved Off setting stays off.
6. Click **Stop all** and wait for cleanup. On **Presets**, choose an empty slot, enter a name and select **Save current**. Check that the corresponding Studio slot is still active next time.

Basic Studio output needs no additional drivers. **Xbox compatibility** requires firmware 1.42 or later, ViGEmBus and HidHide. Use **Connection → Manage Xbox 360** to check the drivers, then use the Xbox switch on Home. Stopping audio haptics leaves this relay connected. Use **Stop all** or **Esc** to end both.


### Choose the channel format

- **Device audio** follows the Windows playback device's capture format. Automatic selection checks the default playback device at startup.
- In **Game only**, automatic detection checks the game's audio session, its playback device and then the Windows default device. If none gives a usable format, Pad5Light requests stereo. While stopped, you can request stereo, 5.1 or 7.1 under **Advanced → Capture & channels → Game channels**.
- Rear L/R, Center and LFE switches apply to six or eight channels and are disabled for stereo.
- Per-game capture requires Windows build 20348 or later and the capture helper. There is no automatic fallback. Choose **Device audio** yourself for all audio on standard Windows 10.

## 4. Adjust haptics and troubleshoot
- Try disabling Center for dialogue vibration or LFE for music bass. Dialogue/music can also exist in other channels.
- Suppression strength is not a vibration-volume control. More suppression can also weaken effects. Change one setting at a time, including when tuning Studio strength.
- No haptics? Check the dongle, active slot, RAM Audio Haptics, Mix, ch0/1, capture source, four-channel output and PC suppression settings. If cleanup fails, keep the original controller and dongle connected. Check **Diagnostics** and select **Retry cleanup**.
