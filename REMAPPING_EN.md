# Pad5Light 2.0.0 remapping guide

[한국어](REMAPPING_KO.md) · [User guide](docs/USER_GUIDE_EN.md) · [Setup](SETUP.md) · [Release v2.0.0](https://github.com/fnflwkd/Pad5Light/releases/tag/v2.0.0)

Open **Remap** to choose a button on the controller diagram or assign a swipe by starting side and direction. Review **Selected input → Draft** and apply the change for your connection. Orange dots and asterisks mark pending edits.

## Choose your connection

| Connection | First steps | Where mappings apply |
|---|---|---|
| DS5Dongle-Studio dongle | In **Connection → DS5Light · Studio · Pico 2 W**, select **Read device**. Check the dongle and current profile. Use **Remap → Read mappings** if needed. | Selected Pico and its Studio profiles |
| DualSense connected directly to your PC by USB | Choose **Connection → DualSense · Wired USB**. Close your game and select **Virtual DualSense** or **Xbox mode** on Home to connect. | One PC mapping shared by the two wired virtual modes |
| Direct USB mode | **Direct** keeps the original controls. | Choose a virtual mode to use USB mappings. |

Virtual DualSense requires usbip-win2 and HidHide. Wired Xbox needs ViGEmBus and uses HidHide only when hiding the physical controller. See [USB connection and drivers](docs/USER_GUIDE_EN.md#usb). Close any other Studio portal before editing a dongle profile.

## Change one button

1. On the **Pad** diagram, select the original button or its label. You can also use the arrow keys or select an existing mapping from **List**.
2. Pick **Pad**, **Keys** or **Mouse** for the output. To map × to Q, choose **Keys**, click the input field, then press and release Q. Keyboard and mouse actions go to the active window.
3. Enable **Keep original button** if you also want × to reach the game. Swipes and one-shot actions have fixed behavior.
4. Review the draft, then follow [wired USB](#wired) or [Studio](#studio) below. Scroll down if the action buttons are below the visible area.

**The key field captures Esc and Backspace as assignments.** To stop immediately, click **Stop all** at the top. Holding a key does not add repeated characters. The next entry replaces the previous assignment. Release all keys before saving. To clear the selected mapping, choose **Reset action** and apply the change.

### Input conditions and output combinations

| Goal | Control |
|---|---|
| Hold an action while holding a button | **Single action** |
| Send multiple pad buttons from one button | **Pad combo** |
| Run an action only when holding L1 and × together | **Select an input chord** |
| Press keys together, such as Ctrl+Q | **Key combo**, up to four keys including modifiers |
| Press and release keys in sequence once | **Key sequence**, up to four keys with the original pad input passed through |

Numpad keys use separate codes from the top number row. If the keyboard layout or Num Lock makes a key hard to capture, open **Special keys**. Choose NUM0–NUM9, NUMADD, NUMSUBTRACT, NUMMULTIPLY, NUMDIVIDE, NUMDECIMAL or NUMENTER directly. Ctrl, Shift, Alt and Windows modifiers are available. The editor does not create custom delays or multistage macros.

### Touchpad clicks and swipes

- **Left click** and **Right click** use the first point of contact. Each assigned side takes precedence over **Full click**. On Studio, the center strip (X 800–1118) and clicks without detected finger contact do not trigger side actions.
- In **Touchpad swipes**, choose the left or right starting side and one of four directions. You can also drag on the diagram. Swipe with one finger and lift without clicking. Each of the eight possible assignments uses one of the 32 mapping slots.
- Studio recognizes gestures lasting 40–600 ms that travel at least 300 horizontal or 200 vertical coordinate units. Try moving about a quarter of the pad's width or height. Existing two-finger mappings are preserved. The editor does not create new ones.

<a id="wired"></a>
## Apply and save on wired USB

| Control in Remap | Effect |
|---|---|
| **Presets → Save preset** at the top | Saves a copy of buttons and swipes. Current input and turbo and toggle choices stay unchanged. |
| **Stage temporarily** or **Apply temporarily** | Prepares a profile for the next connection or requests a temporary change during forwarding. Temporary settings expire on app exit. |
| **Save to PC** or **Save and request change** at the bottom | Saves the wired profile, including turbo and toggle. During forwarding, wait for confirmation before relying on the new input. |
| **Load saved** | Shows the saved PC profile in the editor. Current input continues until you apply the change. |
| **Reset buttons** | Clears the draft buttons, turbo and toggle. Saved presets remain intact. |

Use **Presets → Import DS5Light preset** to preview a Studio PC preset. The original stays intact. Unsupported active actions can block import. Unsupported disabled entries are omitted from the working copy. Wired settings and presets are stored in `wired_remap.json` and `wired_remap_presets.json` in the settings folder.

Connect the virtual device and select **Test input** to view the buttons currently forwarded and keyboard and mouse events sent to the PC. This works with app audio haptics off. **Ending the test, navigating away or stopping audio haptics leaves the virtual controller and mappings active.** To end forwarding, disconnect on Home or select **Stop all**.

<a id="studio"></a>
## Apply and save on Studio

Stop audio haptics and read the dongle first. After loading a Studio profile, check the active profile and refreshed mappings. Some controls are unavailable before the read, after a device change or during another operation.

| Goal | Action |
|---|---|
| Keep a draft on the PC across restarts | Open **Presets**, choose 01–04, enter a name of 1–24 characters and choose **Save to PC**. |
| Try a mapping on the dongle | Choose **Apply temporarily**. Normal exit restores the original mappings. A disconnect leaves a recovery record. |
| Write mapping definitions to the dongle | Choose **Save to Pico**. Profiles share these definitions. To keep the current activation states and PS shortcut setting across reconnections, also review [Studio → Save current profile](DEVICE_SETTINGS_EN.txt). |
| Use the same activation states in all saved profiles | Follow the steps below. |
| Return to the last read settings in the editor | Choose **Revert edits**. To undo temporary changes already on the device, use the recovery tools. |

Choose a saved PC preset to preview its mappings on the diagram. Choosing an empty slot keeps your draft. Hover over a slot to see the saved name. Changing language preserves your own names. The app asks before replacing pending edits and blocks presets that conflict with advanced macros. A preset does not grant permission to turn off PS shortcuts. The default file is `%LOCALAPPDATA%\DS5Light\remap_presets.json`. A damaged file is protected against automatic overwrites.

**Reset all buttons** discards pending edits and disables the mappings while keeping the definitions read from the Pico. Apply separately to update the device. This leaves PC presets, haptics, filters, Studio PS shortcuts and firmware intact.

### If a mapping stops working after switching profiles

The Pico shares up to 32 definitions across profiles. Each profile stores which entries are active. A definition may still exist even if another profile has it switched off. Reading settings leaves other slots intact.

1. Keep a PC preset of your edits. Save pending Studio changes or load a saved profile, then read the device again. Close other portals and stop audio.
2. Review the mappings and select **Save the same mapping to all device profiles**. Temporary application is unavailable with this option enabled.
3. Choose **Save to Pico** and read the warning. The app checks up to 32 slots and saves only changed, valid profiles. It compares readable values including names, audio settings and trigger effects. Empty slots and future profiles are excluded.
4. Allow about a minute per profile. A large set can take tens of minutes. Keep USB and power connected. On success the app returns to the original slot. A failure can leave some slots updated or a different slot selected. Read the device again because there is no automatic rollback.

### Supported controls and input tests

- Studio remapping supports 1.42.0, 1.43.0, 1.44.0 and 1.44.1. With other firmware, automatic mapping retries stop and successfully read audio settings remain available. The editor targets the 19 standard DualSense buttons. Stick axes, Edge-only buttons, advanced gestures and existing complex macros are outside its editing scope.
- PS and Mute can serve as inputs. To remap PS, clear **Use Studio PS shortcuts** yourself. Enabling shortcuts keeps the PS definitions but disables their mappings. Before remapping Mute, turn off the PC mute shortcut in Settings. The controller's own power and mute functions can remain active.
- On supported firmware from 1.43.0, configure gyro mouse in Studio first. Then assign **Gyro on**, **Gyro off** or **Toggle gyro**. The Pico performs the action and passes the original button through. Sensitivity and axes remain unchanged. Profile changes and reconnection clear a temporary pause.
- While [Studio Xbox mode](XBOX_EN.txt) forwards input, open **Turbo and toggle** for ordinary pad outputs. These PC controls exclude keys, mouse, gyro and complex macros. A full-click keyboard or mouse action combined with side-click pad actions blocks the PC turbo switch. Clear the full-click action and configure each side separately.
- Stop audio haptics and turn off the PC mute shortcut, then choose **Test input**. It shows buttons received by the PC or sent to Xbox, plus identifiable Pico keyboard events. Your regular PC keyboard is excluded. Up to 32 recent events appear across the latest four lines and expire after 2.5 seconds. No input history is saved to disk. Ending the test or leaving the page stops observation.

## Recover from an interrupted operation

- **To restore the previous mapping**, reconnect the same Pico and choose **Troubleshoot → Undo temporary changes**. A device or profile mismatch can block recovery. Keep the recovery record intact.
- **If the result of a Pico save is unclear**, read the mappings first. **Retry failed Pico save** uses the values recorded at the time of failure. It excludes your current edits and stops if it detects conflicting changes.
- **If a key or mouse action is missing**, check that Windows sees the corresponding interface on the same Pico. When necessary the app requests one USB reconnection during application and checks for up to ten seconds. Input and audio may briefly disconnect. If the result is unconfirmed, turn off Xbox and audio and check again.
- **To recover the connection**, use **Studio → Diagnostics → Recover connection**. This stops audio, Xbox and input testing, restores temporary mappings and reloads the last saved state of the current slot. Unapplied edits are discarded. Wait for cleanup before writing again, then restart the features you want manually.
- **To inspect logs**, use **Troubleshoot → Open log folder** and open `%LOCALAPPDATA%\DS5Light\logs\remap.log`. The current log and two previous files each hold about 512 KiB. Regular saves first back up original mappings, activation states, PS settings and profile details under `remap_backups`. Temporary changes update a per-device recovery record. These backups are for reference and do not include a full firmware image or automatic restore button.

Some mapping operations can briefly pause audio. The app resumes audio only on success and if the original conditions still hold. Check the status after a failed connection check or **Stop all** before restarting.
