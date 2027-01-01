# Pad5Light · 출처와 권리 / Sources and rights

Pad5Light(구 DS5Light)의 자체 창작 부분에는 배포본의 한국어 라이선스가 적용됩니다. 외부 구성요소와 별도 라이선스가 표시된 파일에는 원래 조건이 적용됩니다. Windows ZIP을 재배포할 때는 `THIRD_PARTY`, `_internal/vendor`, 라이선스, 수정 고지와 해당 소스를 함께 제공하세요.

The [Korean license](LICENSE.txt) governs original Pad5Light contributions. See the [English translation](LICENSE_EN.txt) and [distribution guide](DISTRIBUTION_POLICY_KO.md). Third-party and separately licensed material retains its own terms. Keep the accompanying notices, modifications, applicable source and runtime vendor files when redistributing the Windows ZIP.

## 2.0.0 사용자 인터페이스 / User interface

Pad5Light 2.0.0은 Qt 6.8.3(Core, GUI, Widgets, SVG, Network), PySide6-Essentials 6.8.3, Shiboken6 6.8.3을 LGPLv3 조건으로 사용합니다. Windows ZIP의 `THIRD_PARTY/Qt/`에 라이선스 전문, 제3자 고지, 원본 소스 주소와 해시, 호환 라이브러리 교체 방법이 있습니다. 이 라이브러리의 수정과 교체, 수정 사항을 디버깅하기 위한 역공학은 제한하지 않습니다. Lucide 및 Feather 아이콘 고지는 `THIRD_PARTY/Qt/Artwork/`에 있습니다. 컨트롤러 이미지는 AI로 제작한 설명용 그림이며 제조사의 공식 사진이 아닙니다.

The Windows ZIP includes Qt (Core, GUI, Widgets, SVG and Network), PySide6-Essentials and Shiboken6, all version 6.8.3 under LGPLv3. See `THIRD_PARTY/Qt/` for license texts, attributions, source locations, hashes and instructions for using compatible replacement libraries. You may modify and replace these libraries and reverse engineer the application to debug your changes. The Artwork subfolder contains the Lucide and Feather notices. Controller illustrations are AI-generated. They do not imply manufacturer endorsement.

**6.8.3 원본 소스 / Library source downloads** · [Qt Base](https://download.qt.io/archive/qt/6.8/6.8.3/submodules/qtbase-everywhere-src-6.8.3.zip) · [Qt SVG](https://download.qt.io/archive/qt/6.8/6.8.3/submodules/qtsvg-everywhere-src-6.8.3.zip) · [PySide6 and Shiboken6](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.8.3-src/pyside-setup-everywhere-src-6.8.3.zip)

## Studio 소스 제공 / Studio source availability

| Windows ZIP | 해당 버전의 소스 위치 / Matching source |
|---|---|
| 1.4.7 | `Pad5Light-source.zip` inside the Windows ZIP |
| Pad5Light 라이선스 1.1 동봉판 / Packages carrying license 1.1 | `THIRD_PARTY/Studio-derived/source/` |

두 위치에서 `studio_analysis.py`, `studio_gain.py`, `studio_runtime.py`, `native/studio_runtime.cpp`를 찾을 수 있습니다. 이 네 파일과 수정분의 MPL-2.0 권리는 Pad5Light의 유료 통합 제한을 받지 않습니다. MIT 고지도 유지하세요.

These four files include the PC adaptations and wrapper for [DS5Dongle-Studio audio processing](https://github.com/artzox/DS5Dongle-Studio/tree/76b2e0a762a6b0d73a9d512a68e2282fb29207cb). They retain the [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/) file license and MIT notices for awalol and artzox. The auto-haptics work acknowledges loteran. The license texts accompany the Windows ZIP under `THIRD_PARTY/Studio-derived/`. The Pad5Light terms do not restrict the MPL rights in this source.

## 유선 가상 DualSense / Virtual DualSense over USB

Pad5Light는 [DualSense Zen v0.4.28](https://github.com/MaximumFreak/dsz/tree/6d60e23d0bdeaa38808ff74e4648463f4d6e3f64/crates/dsz/src/virt/usbip) (MIT)과 [usbip-win2 0.9.8.1](https://github.com/vadimgrn/usbip-win2/tree/55e1fa7f0c2157017b02dc1f3236e98169a535e4) (BSD-2-Clause)의 사용자 모드 코드 일부를 이식했습니다. Windows ZIP의 `THIRD_PARTY/wired-usbip/`에 파일별 변경 고지 `NOTICE.md`와 원문 `DSZ-MIT.txt`, `usbip-win2-BSD-2-Clause.txt`가 있습니다.

Pad5Light adapted user-mode USB/IP code from these two projects for the virtual DualSense. The Windows ZIP includes the file-by-file changes and original licenses in the folder above. Keep those notices with the files.

[usbip-win2 x64 원본 설치기](https://github.com/vadimgrn/usbip-win2/releases/tag/v.0.9.8.1)에 포함된 Microsoft Visual C++ 런타임에는 별도 조건이 적용됩니다. 같은 고지 폴더의 `VC-RUNTIME-KO.txt`와 `VC-RUNTIME-EN.txt`를 확인하세요. Sony VID 054C 사용 승인, 273바이트 HID 보고서 기술자 재배포 권한, 런타임을 포함한 설치기 전체의 재배포 권한은 각각 미확인입니다.

The original usbip-win2 x64 installer includes the Microsoft Visual C++ runtime under [separate terms](https://aka.ms/VCRedistLicense). See the runtime notices above. Permission to use Sony VID 054C, redistribute the 273-byte HID report descriptor and redistribute the complete installer including the runtime remains unconfirmed. Installation consent grants no redistribution rights.

## 구성요소 및 변경 고지 / Components and modifications

- **Studio.** Audio bridge functions derive from [DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio/tree/8613a5388baa77f8d9e389b20069d6918e3067a1). Pad5Light modified front-channel extraction. The MIT notice is in `_internal/vendor/LICENSE-Studio.txt`. Protocol and remapping references include [Studio 1.42.0](https://github.com/artzox/DS5Dongle-Studio/tree/0a91c07512a1f8a18cdb1990f00712a5a26680a5) and [DS5Dongle](https://github.com/awalol/DS5Dongle/releases/tag/v0.7.2-hotfix). The two Studio presets are examples supplied for redistribution.
- **Bridge.** [DS5_Bridge](https://github.com/SundayMoments/DS5_Bridge/tree/ba839b5104ffb775a4f20a3f5426be98b387c1a8) and [WDL](https://github.com/justinfrankel/WDL/tree/afc0f78dca4a1743a948839ac75f4d7059d739c3) provided protocol and audio references. Pad5Light does not ship the AGPL-3.0-only Bridge firmware, Companion or WDL resampler. See `THIRD_PARTY/Bridge-reference/`.
- **APEX.** GPA6 protocol, waveform and reporting references come from Mikalai Kaliaha’s [openflydigi](https://github.com/mkaliaha/openflydigi/tree/5e2ace80c1131255dac237854b6f60eee7196000) and its [later reporting implementation](https://github.com/mkaliaha/openflydigi/tree/8fb560a03ebf6fb1b739ab980118b9ecaadb258f). Retain the MIT notice in `THIRD_PARTY/HID-haptics/`. Hardware fixtures are CC0-1.0. The GPL Qt interface is excluded. [ApexSenseBridge](https://github.com/ReynArts/ApexSenseBridge/tree/49d23b7061e37b8edfe88afe1a561fc62d55d865) was a protocol reference. No code or binary from that GPL project is included.
- **Switch.** Bluetooth reports were checked against dekuNukem’s protocol notes, SDL and Linux. No implementation or lookup table from those projects is included. See `THIRD_PARTY/HID-haptics/switch-haptics-references.txt` for authors, revisions and notices.
- **Windows.** The application uses [Microsoft application loopback](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/). It uses cython-hidapi under its BSD-style option. Python, NumPy, SciPy, PyAudioWPatch, PortAudio, Tcl/Tk, PyInstaller and bundled dependencies retain their own notices in `THIRD_PARTY/`.
- **Optional drivers.** The local Xbox client modifies [ViGEmClient](https://github.com/nefarius/ViGEmClient/tree/b66d02d57e32cc8595369c53418b843e958649b4) (MIT) for Xbox notification shutdown and I/O handling. It is an unofficial build. See `THIRD_PARTY/DS5Light-ViGEm/` and `_internal/vendor/vigem/`. The ViGEmBus 1.22.0 (BSD-3-Clause) and HidHide 1.5.230 (MIT) installers retain their original terms and notices, including those in `_internal/vendor/hidhide/`.
- **Artwork.** The Pad5Light icon adapts a generated gamepad illustration. The controller diagram is AI-generated and is not an official Sony asset or endorsement. The application license grants no separate artwork or trademark rights. Third-party marks belong to their owners.
