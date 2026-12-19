# Pad5Light 1.4.6

![Pad5Light](assets/pad5/banner.png)

[English](README_EN.md) · [다운로드](https://github.com/fnflwkd/Pad5Light/releases/tag/v1.4.6) · [사용 설명서](docs/USER_GUIDE_KO.md) · [Studio 설정](SETUP_KO.md) · [업데이트](CHANGELOG.md)

게임 소리를 컨트롤러 진동으로 전달하는 Windows 프로그램입니다. 기존 DS5Light에서 이름을 바꾸고 여섯 가지 출력 모드를 통합했습니다.

**DS5 Bridge Companion**의 버튼 리맵과 Pad5Light 오디오햅틱을 함께 쓸 수 있습니다. 다크 모드와 스테레오·5.1·7.1 자동 감지도 추가했습니다.

일반 창 왼쪽 아래 또는 좁은 창 상단의 **Language / 언어**에서 **한국어**나 **English**를 선택한 뒤 앱을 다시 실행하세요.

## 출력 선택

| 출력 | 대상 |
|---|---|
| Studio / DS5Light | DS5Dongle-Studio + DualSense. 기존 Studio 기능 사용 |
| Bridge / DS5BridgeLight | DS5_Bridge + DualSense. [필수 설정](docs/USER_GUIDE_KO.md#bridge) 확인 |
| XInput / XInputLight | XInput 진동 지원 컨트롤러. 우선 대상: Flydigi APEX 5 / VADER 5 Pro의 2.4GHz 연결 |
| SwitchLight · 리니어 / 로터리 | Bluetooth로 연결한 Switch Pro 호환 패드. 모터 종류에 맞게 선택 |
| APEX 6 Pro | 표준 모델 전용 수신기 |

- 한 번에 하나의 출력을 사용하고, 출력별 설정을 따로 보존합니다.
- XInput, SwitchLight 두 모드, APEX 6 Pro에서는 강도 곡선을 실시간 조절할 수 있습니다.
- 게임별 캡처에는 Windows 빌드 20348 이상이 필요합니다. 일반 Windows 10에서는 장치 전체를 선택하세요.
- XInput용 게임 기본 진동 혼합과 Flydigi 전용 트리거 제어는 아직 지원하지 않습니다.

## 시작하기

1. 배포 ZIP 전체를 새 폴더에 풀고 **Pad5Light.exe**를 실행합니다.
2. 출력 방식과 장치, 오디오 입력을 선택합니다.
3. **시작**을 누르고 실제 활성 상태를 확인합니다. **전체 정지** 또는 **Esc**로 중단합니다.

Windows 10/11 x64용입니다. `_internal` 폴더를 삭제하거나 실행 파일만 따로 이동하지 마세요. Studio를 처음 사용한다면 [동글·슬롯·필터 설정 안내](SETUP_KO.md)를 먼저 읽으세요. Xbox 호환 모드는 프로그램의 추가 드라이버 설치 안내를 따릅니다.

## 화면과 게임별 프리셋

출력 모드를 고른 뒤 오디오햅틱에서 강도를, 출력 설정에서 장치별 옵션을 조절하세요. ?에 마우스를 올리면 설명이 나옵니다. DS5Light의 리매핑 탭에서 버튼, 스와이프, 입력 테스트를 이용하고 오른쪽 위에서 Xbox 호환 모드를 켜거나 끌 수 있습니다.

왼쪽 배터리 표시는 장치가 유효한 정보를 제공할 때만 갱신됩니다. XInput은 잔량 단계로 표시하며 SwitchLight는 출력 시작 시 확인합니다. 정보가 없을 때 표시되는 대시는 방전을 뜻하지 않습니다.

새 설정의 PC 억제 필터는 켜짐 55%입니다. 기존에 저장한 꺼짐 설정도 유지됩니다. 게임별 프리셋에는 선택 모드와 Bridge, XInput, SwitchLight 두 모드, APEX 6 Pro의 장치·출력 설정·강도 및 지원하는 곡선이 함께 저장됩니다. DS5Light는 조회한 강도와 설정을 PC에 보관합니다. 게임 프리셋을 불러와도 Studio에 자동 기록되지 않습니다.

## 안내

[장치 설정](DEVICE_SETTINGS_KO.txt) · [버튼 리매핑](REMAPPING_KO.md) · [Xbox 호환 모드](XBOX_KO.txt)

[사용 설명서](docs/USER_GUIDE_KO.md) · [Studio 설정값과 설정법](SETUP_KO.md) · [업데이트 내역](CHANGELOG.md)

무료 이용·수정·무료 재배포 조건은 [라이선스](LICENSE.txt)를 따릅니다. 제3자 구성요소의 원래 라이선스와 고지는 유지됩니다. [출처](SOURCES.md)
