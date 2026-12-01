# Pad5Light1.4 권리·라이선스 검토 / Rights review

검토일 / Reviewed: 2026-12-02. 범위: 실제 소스 헤더, 고정 upstream 자료, 패키지 선택 정책. 법적 무결성·상표 등록 가능성의 보증이 아닌 출처/의무 점검입니다. 실제 패키지 지문 검증 결과는 `../status.md`에 기록합니다.

## 한국어

| 대상 | 확인한 조건 | 이번 조치와 남은 범위 |
|---|---|---|
| 자체 코드·문서 | 기존 DS5 Light 무료 이용·수정·재배포 라이선스1.0. 상업 판매/유료 서비스 등 제한. 외부 라이선스 우선 | 이름 변경이 재라이선싱은 아님. 원문/영문 번역 유지, 전체 MIT/OSI 오픈소스라고 표시하지 않음 |
| Studio 유래 DSP | `studio_analysis.py`, `studio_gain.py`, `native/studio_runtime.cpp`와 reference/audio.cpp의 MPL2.0 및 원저자/MIT 수정 고지 | 대응 소스·수정 고지·MPL/MIT 원문 보존. 자체 상업 제한을 MPL 부분의 권리에 덧씌우지 않음 |
| DS5_Bridge | 고정 커밋의 LICENSE/NOTICE는 결합 펌웨어·수정·Companion protocol/app에 AGPLv3를 표시 | 펌웨어/Companion/Inter 폰트/WDL 구현을 제품에 포함하지 않음. Python 읽기 전용 STATUS/IDENTITY 및 WASAPI host 구현과 연구 참조를 구분 |
| Flydigi | 표준 Windows XInput API 사용. 독점 SDK/펌웨어/Space Station 자산·전용 트리거 프로토콜을 포함하지 않음 | 모델명은 설명용이며 공식 호환 인증·상표 사용권·Space Station 소프트웨어 허락을 주장하지 않음 |
| ViGEm/HidHide 및 의존성 | 원래 MIT 및 개별 라이선스. Python/Tk/NumPy/SciPy/PyAudioWPatch/PortAudio/PyInstaller 등의 별도 고지 | 실제 동결 파일 기준 THIRD_PARTY 고지 수집. 기존 Xbox 안내를 위해 설치 파일과 출처 고지 유지 |
| 새 이미지 | 사용자 제공 AI 생성 배너와 요청에 따른 아이콘 변형 | `assets/pad5/NOTICE.md`에 기록. 원본 배너 보존. 기존 출처 미확인 앱 아이콘는 제외. AI 생성만으로 권리 무문제를 단정하지 않음 |

**Bridge 주의점:** AGPL 원문은 단순히 원조 DS5Dongle의 MIT만 보고 무시할 수 없습니다. 현재 확인한 제품 경계는 펌웨어/Companion을 배포하거나 그 구현을 제품으로 이식하지 않는 별도 host client입니다. 이 사실만으로 파생저작물 여부를 법적으로 확정하지 않습니다. 향후 AGPL 구현을 복사·번역·링크하거나 수정 펌웨어를 배포하면 대응 소스, 전체 결합물 조건, 기존 상업 제한과의 충돌을 다시 검토해야 합니다. 프로세스를 분리했다는 사실만으로 면제라고 설명하지 않습니다.

**Flydigi 주의점:** 쇼핑몰 이용약관은 Space Station SDK/펌웨어 라이선스가 아닙니다. 해당 약관으로 역공학이나 SDK 재배포 권한이 있다고 판단하지 않았습니다. 전용 프로토콜/트리거 기능을 추측하여 넣지 않았습니다.

Pad5Light 명칭의 상표 선행 조사, 사용자 이미지 생성 서비스 약관/제3자 권리, 실기 호환성은 이번 코드·고지 검사로 확정하지 않았습니다. 필수 고지와 대응 소스는 경량화 대상이 아닙니다.

## English

This is a source/notice inventory review, not legal clearance or trademark certification. The original custom license remains in force for project-owned code/docs, including commercial restrictions; third-party licenses take precedence. Renaming does not relicense the application or make the whole release MIT/OSI open source.

Studio-derived files retain MPL2.0 and original author/MIT modification notices. Their corresponding source and license texts are supplied; project-owned commercial restrictions do not override recipients' MPL rights.

The pinned Bridge LICENSE/NOTICE applies AGPLv3 to the combined firmware, modifications and Companion protocol/application. No Bridge firmware, Companion, Inter font or WDL implementation is included in the product. The current Python read-only STATUS/IDENTITY client and WASAPI host implementation are distinguished from reference research. This is a factual distribution boundary, not a definitive legal ruling on derivation. Future copying, translation, linking or modified-firmware distribution requires a fresh AGPL/source/license-compatibility review. Process separation alone is not claimed as an exemption.

Flydigi support uses standard Windows XInput. No proprietary SDK, firmware, Space Station assets or guessed trigger protocol is bundled. Store terms are not a Space Station software license. Model names describe targets, not endorsement or certified compatibility.

ViGEm/HidHide and frozen dependencies retain their own notices. Driver installers remain to preserve existing Xbox installation prompts/flow. User-supplied AI artwork and its adaptation are documented separately; no public-domain grant, exclusive right or third-party clearance is asserted. Legacy app icon with unresolved provenance is excluded. Pad5Light trademark availability and the original image-generation service terms were not established.

## Reviewed sources / 검토 근거

- Own controlling terms: [LICENSE.txt](../LICENSE.txt), [English translation](../LICENSE_EN.txt).
- Studio pinned source: [audio.cpp at76b2e0a](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp); preserved source/notices in `tests/reference/studio/`.
- [MPL2.0 text](https://www.mozilla.org/en-US/MPL/2.0/) and [Mozilla FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/): modified covered source and notices remain available; separate files can retain different licenses. The license text controls.
- Bridge pinned [LICENSE](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/LICENSE) / [NOTICE](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/NOTICE). Reviewed the local pinned research checkout because the web fetch failed; it is not bundled firmware.
- [Microsoft XInputSetState](https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputsetstate): Windows motor API and slot/disconnection contract.
- [Flydigi store terms](https://shops.flydigi.com/pages/terms-of-use): store terms only, not SDK/firmware redistribution permission.
- WDL research reference afc0f78dca4a1743a948839ac75f4d7059d739c3; Cockos notice/LGPL alternative is not replaced by the app license.

## Distribution audit policy

Keep executable, internal runtime/helper/DLLs, existing driver installation resources, defaults/profiles, required licenses and exact corresponding source. Omit accumulated reports/logs, research work/build caches, legacy app icon and duplicate loose manuals. Source archive retains build/test code, reference notices and technical docs. `build-manifest.json`, source manifest and receipt bind bytes, not a publisher signature. Final verification is reported separately from this policy.
