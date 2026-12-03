# Pad5Light 1.4.1 Beta

**1.4.1 추가 기능** · Bluetooth Switch 리니어·로터리 출력, APEX 6 Pro 전용 동글 오디오햅틱, 출력별 Audio Haptics 기본값 복원.

![Pad5Light](assets/pad5/banner.png)

[English](README_EN.md) · [다운로드](https://github.com/fnflwkd/Pad5Light/releases/tag/v1.4.1-beta) · [사용 설명서](docs/USER_GUIDE_KO.md) · [Studio 설정](SETUP_KO.md) · [업데이트](CHANGELOG.md)

게임 소리를 컨트롤러 진동으로 전달하는 Windows 프로그램입니다. 기존 DS5Light에서 이름을 바꾸고 **Studio · Bridge · XInput** 출력을 하나의 프로그램에 통합했습니다.

> **베타 버전입니다.** 장치별 실기 검증이 진행 중이며, 특히 Bridge와 Flydigi 모델별 호환성·진동 품질은 충분히 검증되지 않았습니다.

## 출력 선택

| 출력 | 대상 |
|---|---|
| Studio / DS5Light | DS5Dongle-Studio + DualSense. 기존 Studio 기능 사용 |
| Bridge / DS5BridgeLight | DS5_Bridge + DualSense. [필수 설정](docs/USER_GUIDE_KO.md#bridge) 확인 |
| XInput / XInputLight | XInput 진동 지원 컨트롤러. 우선 대상: Flydigi APEX 5 / VADER 5 Pro의 2.4GHz 연결 |

- 한 번에 하나의 출력을 사용하고, 출력별 설정을 따로 보존합니다.
- Bridge/XInput의 전체 강도와 오디오햅틱 감도를 실행 중 조절할 수 있습니다.
- 장치 전체 또는 선택한 게임의 소리를 사용할 수 있습니다. 게임별 캡처는 Windows 환경에 따라 이용이 제한될 수 있습니다.
- XInput용 게임 기본 진동 혼합과 Flydigi 전용 트리거 제어는 아직 지원하지 않습니다.

## 시작하기

1. 배포 ZIP 전체를 새 폴더에 풀고 **Pad5Light.exe**를 실행합니다.
2. 출력 방식과 장치, 오디오 입력을 선택합니다.
3. **시작**을 누르고 실제 활성 상태를 확인합니다. **전체 정지** 또는 **Esc**로 중단합니다.

Windows 10/11 x64용입니다. `_internal` 폴더를 삭제하거나 실행 파일만 따로 이동하지 마세요. Studio를 처음 사용한다면 [동글·슬롯·필터 설정 안내](SETUP_KO.md)를 먼저 읽으세요. Xbox 호환 모드는 프로그램의 추가 드라이버 설치 안내를 따릅니다.

## 안내

[사용 설명서](docs/USER_GUIDE_KO.md) · [Studio 설정값과 설정법](SETUP_KO.md) · [업데이트 내역](CHANGELOG.md)

무료 이용·수정·무료 재배포 조건은 [라이선스](LICENSE.txt)를 따릅니다. 제3자 구성요소의 원래 라이선스와 고지는 유지됩니다. [출처](SOURCES.md)
