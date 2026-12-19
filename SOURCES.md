# Sources and rights

- **Studio bridge:** [artzox/DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio), commit `8613a5388baa77f8d9e389b20069d6918e3067a1`. Functions from `vendor/ds5audio_original.py` are loaded via AST. The original MIT notice is preserved in `vendor/LICENSE-Studio.txt`.
- **DSP:** Independently implemented adaptive band-level background estimation, change detection and gain smoothing. Background-estimation concepts were informed by [noisereduce](https://github.com/timsainb/noisereduce); its implementation is not copied into the runtime.
- **Process capture:** C# implementation using Microsoft's application-loopback API; [official documentation/sample](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/).
- **PyAudioWPatch 0.2.12.8:** Exact source and wheel provenance is recorded in `licenses/PyAudioWPatch-0.2.12.8/PROVENANCE.json`; Apache text and original PyAudio/PortAudio notices are retained.
- **Dependencies:** See `requirements*.txt` and the built release's `THIRD_PARTY/manifest.json`. Third-party components retain their own terms.
- **Pad5Light artwork:** User-supplied AI-generated banner (2026-12-02), with user-requested gamepad icon adaptation. See `assets/pad5/NOTICE.md`. Legacy app icon with unverified provenance is excluded from the Pad5Light package and corresponding source archive. Artwork is not relicensed by the application license.
- Separate StudioProxy evaluation code, research source archives, videos, conversations and unrelated device backups are excluded from this repository.
- **Localization (0.9.0):** UI-only English strings and an independent language preference. Audio DSP, channel mixing, capture and preset schema are unchanged from 0.8.7. English license translation does not replace the controlling Korean original.

- `studio-presets/` contains user-authorized Audio Haptics and DS Native single profiles, with source provenance and application instructions.

## Studio slot support (0.9.1)
Independent host implementation of Studio commands 0x0a (info) and 0x09 (activate), feature reports 0x80/0x84. No save/reconnect commands. Reviewed local Studio source snapshots (their exact upstream commit is not established by these files):
- `studio-src_cmd.cpp` SHA256 `0fbb1616c8531e03c3b1d5480371ded68bec632dcf54f10c7f6a3d045c815365`
- `studio-src_config.h` SHA256 `f25a40c416615efb8d28ecc52560e881b9e63025f4a2a2f9dc1c2c059ad0b857`
- `studio-ds5-config-portal.html` SHA256 `db8027d497fcbf463def816180113b723f547d45c31169aad76cc79be0744f15`

HID access: hidapi Python package 0.15.0 (https://github.com/trezor/cython-hidapi). Included original license texts are collected in THIRD_PARTY.

DS5 Light uses cython-hidapi under its BSD-style license option; all supplied license texts are retained.

DS5 Light uses cython-hidapi under its BSD-style license option; all supplied license texts are retained.


## 0.9.2 Studio Intensity control
The existing local Studio cmd.cpp snapshot maps field 0x13 to auto_haptics_gain. Command 0x04 reads it and 0x01 updates current RAM settings; report 0x81 returns the response. This app verifies the value by reading it back and does not issue config-save (0x02), slot-save (0x08), or forced reconnect (0x03).
The local bt.cpp snapshot switches USB identity or disconnects USB when the controller disconnects. The dialog checks candidate USB presence approximately every two seconds after a successful Studio response; this is not an independent Bluetooth telemetry stream. On 2026-10-23, actual Intensity read/write/readback was tested at 100 → 99 → 100, restoring the original value. Actual controller power-off/on behavior has not been tested for 0.9.2. No upstream source was copied for this addition.


## 0.9.3 Native gain and shared trigger reduction
Same local Studio snapshots: cmd.cpp field 0x01 is little-endian float haptics_gain (1–2); field 0xc0 is uint8 trigger_reduce (0–10). config.cpp validates those ranges. audio.cpp uses haptics_gain both for native channel 2/3 and audio-derived haptics; it is not a native-only volume control. state_mgr.cpp writes trigger_reduce to the high nibble of output byte 36 with AllowMotorPowerLevel, preserving the rumble nibble. This shared motor reduction preserves each trigger effect; at_strength (custom R2 effect) was deliberately not used. Zero adds no override; force restoration timing requires live gameplay testing.
On 2026-10-23, actual reads and same-value writes/readbacks passed for gain 1.2999999523162842 and reduction 0. No saved slot, trigger shape, rumble setting, or firmware was changed. Physical native-haptic/trigger strength differences have not been measured. The custom protocol implementation uses no copied upstream source for these controls.


## 0.9.4 Battery display
Local cmd.cpp snapshot: read-only field 0x68 exposes input report byte 52 without clearing it; it can be stale while the controller is off. The local portal decodes low nibble × 10 as percent and upper nibble as charge state, treating raw zero as no data. The app uses that mapping, labels unknown charge states explicitly, and validates levels 0–10. It queries slot info for Studio identity before the battery read. No battery settings or notifications are changed.
Battery/USB presence checks run every 300 seconds while visible, once on startup and on explicit refresh/target change. Settings-window presence checks also use 300 seconds from 0.9.4. The last-read timestamp makes the sampling delay explicit; physical disconnect detection may take about five minutes. HID transactions are serialized across app-owned settings and battery workers. This cannot coordinate with an external Studio portal.


## 0.9.5 Process sorting and PC session persistence
Independent ctypes implementation using Windows Tool Help process enumeration and GetProcessTimes; no new third-party dependency. CPU sorting uses two process-time samples separated by a 0.5-second wait, checks creation timestamps to reject PID reuse, and divides by logical CPU count. It is an on-demand estimate, not Windows Task Manager's frequency-adjusted CPU/GPU telemetry. GPU sorting was not added. The audio capture/processing code is unchanged. A separate validated, atomically replaced last_settings.json restores PC choices without starting audio or writing Studio settings.


## 0.9.6 Direct strength UI
The slot activation protocol is unchanged. Fixed disabled strength controls after slot activation by re-reading strength values when USB reconnection is not required. The settings dialog reads once on opening/refresh/selection and has no idle polling. Slider release applies only the changed control, using the existing preflight/write/readback protocol; keyboard edits are debounced 300 ms. Partial read failures disable only affected controls. No default slider values are sent during startup. Battery polling is unchanged.

## 0.9.7 Current slot and trigger limitation (2026-10-24)
Studio cmd.cpp command 0x67 supplies current slot index, edited flag and UTF-8 name; command 0x05 supplies firmware text. These are commands, not configuration field IDs. Added independent read-only protocol handling with unknown-slot and unsupported-response states; slot activation remains unchanged. Actual read: firmware 1.42.0, index 3 (04 Audio Haptics), edited=true. Source UI selected that slot without activating it or starting audio.

Primary upstream release: https://github.com/awalol/DS5Dongle/releases/tag/v0.7.2-hotfix (release commit c3308ae; accessed 2026-10-24). Its trigger_reduce note explicitly states that not every trigger effect responds to the built-in motor power reduction field. Studio documents its shared reduction as ported from this feature: https://github.com/artzox/DS5Dongle-Studio#trigger-strength-reduction-new-in-1420 . These references explain a limitation, not a measured force result for this controller. No source was copied from the release.

Local state_mgr.cpp applies the override when constructing an output packet; main.cpp can skip unchanged output while speaker audio is active. Delayed output refresh is a possible additional cause, not a confirmed diagnosis. The user's custom-effect 0/10 comparison showed little perceived difference. This release does not claim to fix physical force reduction and does not rewrite custom trigger effects. UI and both manuals now describe 10 as a maximum reduction request rather than guaranteed minimum force.

## 0.9.8 Integrated UI and gain bound
Same local Studio config.cpp snapshot, validate_config_body: haptics_gain below 1.0, above 2.0 or NaN resets to 1.0. The native protocol remains 1–2; only UI presentation changes to 100–200%. No unsupported 300% write or firmware edit. Studio activation and strength write methods, DSP, audio routing and PC preset schema are unchanged. Battery icon uses existing sample data with no new HID polling. Real trigger force and audio performance were not retested for this UI change.


2026-10-28 modifications to the Windows audio and device identity adapters. Loopback metadata matching, unknown-state merging and stale path caching were corrected. stereo_duplicate.py adapts the stereo duplication algorithm and channel_mix.py selectively applies the conservative mixer candidate while retaining the new 7.1 route. The original bridge, DSP, notices, assets and default Studio profiles remain preserved.

### 2026-10-31 source cross-check
Protocol and API references include Studio commit 0a91c07512a1f8a18cdb1990f00712a5a26680a5, SDL PS5 input parsing, hidapi documentation, and Microsoft ApplicationLoopback/INPUT/SendInput. This review added no copied third-party implementation or runtime dependency; it corrected preservation of a confirmed AH OFF during a profile metadata race. Existing third-party notices remain unchanged.

### 2026-11-13 Studio macro editor
remapping.py and remap_ui.py are locally written implementations based on the Studio wire format documented in src/cmd.cpp, src/input_buttons.h and ds5-config-portal.html at the same pinned commit above: https://github.com/artzox/DS5Dongle-Studio/tree/0a91c07512a1f8a18cdb1990f00712a5a26680a5 . No Flydigi, DS4Windows or JoyShockMapper implementation or artwork was copied. Static Tk controller outline is locally authored. Existing third-party notices remain in force. Protocol and product limits: REMAPPING_KO.md.

### 2026-11-14 controller illustration
The remapping controller is now an AI-generated illustration made with the built-in image_gen tool, replacing the prior native outline. Prompt and provenance: assets/CONTROLLER_ART.md. assets/dualsense-ui.png is a proportional display-size version of assets/dualsense-illustration.png. Downloaded photograph candidates are NOT included in the app. No additional runtime imaging library or input polling was added.

## Remapping UI6 protocol review (2026-11-14)

Studio macro.h/macro.cpp at commit `0a91c07512a1f8a18cdb1990f00712a5a26680a5` were consulted for native swipe encoding and supported playback flags. No upstream implementation was copied. DS4Windows ProfileEditor was consulted for interaction ideas; no driver or source was bundled.

UI8 common profile save protocol reviewed against https://github.com/artzox/DS5Dongle-Studio/blob/0a91c07512a1f8a18cdb1990f00712a5a26680a5/src/config.cpp and src/cmd.cpp (Studio 1.42.0, config v19). No firmware code installed or modified.


### Optional Xbox 360 client (2026-11-15)
- `vendor/vigem/ViGEmClient.dll`: x64 MIT client from vgamepad 0.2.0 source distribution; package was inspected without executing setup. See `vendor/vigem/NOTICE.txt` and both license files. No vgamepad Python runtime or driver installer bundled.
- Official ViGEmBus 1.22.0 setup is bundled under BSD-3-Clause (vendor/vigem/ViGEmBus-LICENSE.txt), and hash/signature checked and executed only after explicit in-app consent. No driver installation during build or startup.
- Xbox feedback now forwards rumble through Studio USB output (report 0x02); Studio Mix combines it with the unchanged audio-haptics stream. The previous preview was input-only. Protocol reviewed at Studio commit 0a91c07512a1f8a18cdb1990f00712a5a26680a5: src/state_mgr.cpp, src/audio.cpp, src/main.cpp and src/utils.h. No firmware implementation copied or flashed.

- ViGEmBus 1.22.0 installer arguments corrected to /qn /norestart (silent-with-progress): https://github.com/microsoft/winget-pkgs/blob/master/manifests/v/ViGEm/ViGEmBus/1.22.0/ViGEm.ViGEmBus.installer.yaml. The previously used /install /passive options did not match this installer. Driver-only preparation is available without a Pico; explicit consent and UAC remain required.
- Windows Installer logging (/L*V!) and uninstall by fixed product code (/x): https://learn.microsoft.com/windows-server/administration/windows-commands/msiexec . Live UI shows the latest log tail; full MSI logs persist locally. Uninstall uses only the 1.22.0 product code published in the winget manifest, with explicit consent.
- Device settings/current-slot save use the unmodified Studio1.42.0 protocol at commit0a91c07512a1f8a18cdb1990f00712a5a26680a5: ds5-config-portal.html fields0x09/0x06/0x07, src/cmd.cpp command0x08 and src/config.cpp slot_save. https://github.com/artzox/DS5Dongle-Studio/tree/0a91c07512a1f8a18cdb1990f00712a5a26680a5 . Current-slot backup/readback reuses our existing CommonRemap reader, without copying the fork implementation. Read-first/diagnostic/thread-failure recovery ideas reviewed against grayexoc/DS5Dongle-Studio-DS5Light commit2ecbebf155a4c0b0fcea2311b53e06b19fecfe7b; no firmware changes.

### HidHide integration (2026-11-15)
- Bundled unchanged official HidHide 1.5.230 x64 installer, MIT license and source attribution: vendor/hidhide/NOTICE.txt and LICENSE.
- hidhide.py implements the documented control-device API with UTF-16 lists. IOCTL reference: https://github.com/nefarius/HidHide/blob/v1.5.230.0/HidHideCLI/src/FilterDriverProxy.cpp ((c) Eric Korff de Gidts, MIT).
- Setup/usage: https://docs.nefarius.at/projects/HidHide/Simple-Setup-Guide/ and https://docs.nefarius.at/projects/HidHide/API-Documentation/ .
- Only the selected Studio gamepad HID instance is hidden. USB parent/audio functions are excluded. Startup/exit changes are scoped and recoverable; no runtime helper polling.

### DS5Light local Xbox client (2026-11-16)
- Runtime is now `DS5LightViGEmClient.dll`, locally built with Zig 0.13.0 from ViGEmClient MIT commit b66d02d57e32cc8595369c53418b843e958649b4. Xbox notification cancellation is drained and the native thread joined before callback/target/client release. No Xbox helper process.
- The original client is no longer distributed. Native source, build scripts, manifest hashes and LLVM/MinGW notices are bundled under vendor/vigem/DS5LightClient-*. Official driver installers are unchanged. Local DLL is not an official signed release.

- Xbox error recovery revision: checked overlapped I/O shared by connect/add/remove/update; unused DS4/async APIs and DS4 target table removed. The local MIT source and manifest document the changes.

### Touchpad click halves (2026-11-18)
- Uses existing Studio 1.42.0 logical chord bits 23/24. Bits 19–22 remain unsupported/preserved; legacy bit 17 and existing output IDs are unchanged.
- Local protocol reference: workspace `research/review-20261031/src_input_buttons.h` and `src_macro.cpp` (`pad_half_from_touch`, `apply_pad_half`, `best_chord`). Host implementation uses first-contact X, strict X < 800 / X > 1118, retains the chosen half until click release, and prefers a configured half over the generic click. No firmware changes.
- Software/mock verification is separate from physical device verification.


### 2026-12-01 audio extraction optimization

The local bridge copy `vendor/ds5audio_original.py` now accelerates only complete-frame front-channel byte extraction. Its original MIT notice remains in `vendor/LICENSE-Studio.txt`. The original upstream-derived file has SHA256 `b5a76b746e952ecb736dd424f3306e93c962d5a67174b4b4cb2a17422ea2e390`. This extraction optimization is a local change.

### 2026-12-03 Switch Bluetooth and APEX 6 Pro

- Both HID routes reuse the existing CaptureSession and StudioPipeline. Studio-derived DSP licenses remain unchanged. No new runtime dependency, Nintendo driver, Flydigi driver, firmware or controller artwork is bundled.
- `switch_haptics.py` independently implements documented Switch Pro Bluetooth reports and a host-specific stereo band-energy mapping. Source revisions, source licensing distinctions and transport limits are in `licenses/switch-haptics-references.txt`. The original dekuNukem protocol notes do not provide a root software license; no source code or copied lookup table is included. SDL/Linux implementations were consulted for protocol and timing cross-checks; no SDL/Linux code or binary is bundled.
- `apex_haptics.py` uses the GPA6 grip protocol documented by Mikalai Kaliaha's openflydigi at `5e2ace80c1131255dac237854b6f60eee7196000`. Preserve `licenses/openflydigi-MIT.txt` and the per-file provenance below; the upstream Qt GUI has a different GPL license and is not included. ApexSenseBridge `49d23b7061e37b8edfe88afe1a561fc62d55d865` was a Windows transport cross-reference, not an imported GPL implementation.
- Local waveform filtering, bounded queue, session ownership, UI and tests were added for these development routes. Synthetic/host validation is separate from physical controller validation. APEX 6 non-Pro XInput operation is user-reported; it does not certify the Pro waveform route or arbitrary third-party Switch HD rumble.


### Controller references and licensing

- Mikalai Kaliaha's openflydigi files [gpa6.py](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/flydigi/gpa6.py) and [waveform.py](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/flydigi/waveform.py) are MIT licensed. Reference packets and measured fixtures use CC0-1.0. See [file licenses](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/REUSE.toml) and the [MIT notice](licenses/openflydigi-MIT.txt).
- [ApexSenseBridge](https://github.com/ReynArts/ApexSenseBridge/tree/49d23b7061e37b8edfe88afe1a561fc62d55d865) provided a Windows compatibility cross-check. The project uses [GPL-3.0-or-later](https://github.com/ReynArts/ApexSenseBridge/blob/49d23b7061e37b8edfe88afe1a561fc62d55d865/LICENSE). Its code and binaries are not distributed here.
- [Switch Bluetooth source revisions, authors and license notices](licenses/switch-haptics-references.txt). [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro/commit/e98891bcdd167a1799bf96e484b389552a801cc8) (MIT) provided [HAC-013 descriptor evidence](https://github.com/hifihedgehog/HIDMaestro/issues/37). HID references include [hidapi](https://github.com/libusb/hidapi/blob/d6b2a974608dec3b76fb1e36c189f22b9cf3650c/windows/hid.c) and [cython-hidapi](https://github.com/trezor/cython-hidapi/blob/0b5671548f20d4e2cb4bbb95b7821839da5de146/hid.pyx).
- [DS5_Bridge](https://github.com/SundayMoments/DS5_Bridge/tree/ba839b5104ffb775a4f20a3f5426be98b387c1a8) is a protocol reference. See its AGPL-3.0-only firmware and Companion terms, original MIT attribution and individual file notices. Pad5Light does not distribute the Bridge firmware or Companion.


### 2026-12-20 · APEX 6 Pro editions and game rumble

- Pad5Light extends experimental game rumble mixing to the PBZ, ZZZ and EVA Rei editions alongside the standard APEX 6 Pro. These editions use the same documented reporting commands below as an experimental implementation choice. Mixing requires a dedicated 2.4 GHz receiver, a verified controller identity and positive `0xFC` acknowledgements for report activation. Windows hardware validation is pending for all four models. The upstream references below do not establish edition-specific compatibility.

- 2026-12-20 update. Standard APEX 6 Pro experimental game rumble reporting uses the [GPA6 commands](https://github.com/mkaliaha/openflydigi/blob/8fb560a03ebf6fb1b739ab980118b9ecaadb258f/flydigi/gpa6.py#L213-L232), [ownership checks](https://github.com/mkaliaha/openflydigi/blob/8fb560a03ebf6fb1b739ab980118b9ecaadb258f/flydigi/waveform.py#L35-L72) and [input layouts](https://github.com/mkaliaha/openflydigi/blob/8fb560a03ebf6fb1b739ab980118b9ecaadb258f/xhaptics/fusion.go#L37-L71) documented by Mikalai Kaliaha. See `licenses/openflydigi-MIT.txt`. Pad5Light implements a Windows single-reader transport, its own 1 kHz carrier mix, timing and stop logic. No external engine, driver or firmware is included. See `docs/apex6-pro-research.md` for limits and references.

The receiver model IDs used with the existing feature checks are 0x96, 0x98, 0x99 and 0x9D. See [ApexSenseBridge](https://github.com/ReynArts/ApexSenseBridge/blob/5350989d042d404d879818a7ba51900954195dd6/README.md#L176) and [OpenFlydigi research](https://github.com/mkaliaha/openflydigi/blob/8fb560a03ebf6fb1b739ab980118b9ecaadb258f/docs/research/xhaptics.md). No ApexSenseBridge code or binaries are included. The converted rumble frequencies follow [DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp#L535-L638). The PC implementation handles grip headroom, report expiry and handoff separately. See the [user guide](docs/USER_GUIDE_EN.md#apex-6-pro) for limitations.
