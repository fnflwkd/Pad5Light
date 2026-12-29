# Studio 설정 안내 — Pad5Light / 기존 DS5Light

[English](SETUP.md) · [Pad5Light 사용법](docs/USER_GUIDE_KO.md)

아래 펌웨어와 프로필 설정은 **DS5Dongle-Studio 동글을 쓰는 DS5Light 전용**입니다. 패드를 PC에 직접 연결했다면 [DualSense USB 유선 안내](docs/USER_GUIDE_KO.md#usb)를, Kitsune 동글을 쓴다면 [DS5BridgeLight와 Kitsune Input 병용 안내](docs/USER_GUIDE_KO.md#kitsune)를 따르세요.

## 처음이라면 이 순서로 진행하세요

준비물은 Studio 지원 동글, DualSense, Windows PC와 이 배포 ZIP입니다. 이미 Studio를 쓰고 있다면 1번의 설치 과정은 건너뛰세요.

1. **Studio 준비:** 처음 설치하는 경우에만 아래 공식 설치 안내를 따릅니다. 정상 동작 중인 동글을 초기화하거나 새 펌웨어로 바꿀 필요는 없습니다. 기존 설정이 있다면 먼저 백업하세요.
2. **프로필 파일 찾기:** ZIP 안의 studio-presets 폴더를 엽니다. Audio-Haptics.profile.json과 DS-Native.profile.json 두 개를 사용합니다. 전체 슬롯 복원 기능은 사용하지 않습니다.
3. **Studio에 두 설정 저장:** [Studio 설정 페이지](https://artzox.github.io/DS5Dongle-Studio/ds5-config-portal.html)를 열고 Connect로 동글에 연결합니다. 설치된 펌웨어가 이전 버전이면 해당 릴리스와 짝이 맞는 포털을 사용하세요. 본인 슬롯을 백업한 뒤 Import Profile로 Audio-Haptics.profile.json을 불러오고 Save to Device를 누릅니다. Slots에서 본인이 고른 슬롯에 저장하고 Audio Haptics라는 이름을 붙입니다. DS-Native.profile.json도 같은 방법으로 다른 슬롯에 저장하세요. 이미 쓰는 슬롯을 덮어쓸 경우 그 슬롯만 교체됩니다. 저장 위치를 1번/4번으로 맞출 필요는 없습니다.
4. **오디오햅틱 시작** Studio의 Audio Haptics 슬롯을 활성화하고 Pad5Light.exe에서 DS5Light를 선택합니다. 새 설정에서는 PC 억제 필터가 55%로 켜져 있습니다. 이전에 저장한 꺼짐 설정도 유지됩니다.
5. **게임만 선택:** 게임을 실행하고, Pad5Light가 정지한 상태에서 선택한 게임만 → 새로고침 → 실제 게임 exe를 고릅니다. 필요한 채널 형식을 선택한 뒤 시작을 누르세요. 장치 전체는 해당 출력 장치의 모든 앱 소리를 받습니다. 게임 전용 캡처를 사용할 수 없는 환경에서도 선택할 수 있습니다. 채널 선택의 의미는 아래 설명을 참고하세요.
6. **다음 사용과 네이티브 전환:** PC 설정은 게임별 프리셋에 저장합니다. 네이티브 햅틱 게임으로 돌아갈 때는 Pad5Light에서 정지하거나 종료한 뒤 Studio의 DS Native 슬롯을 Activate합니다. PC 필터만 끄면 오디오 전송은 계속됩니다.

DS Native는 제공자의 설정입니다. 본인이 쓰던 설정으로 정확하게 돌아가려면 본인의 백업이나 보존한 슬롯을 사용하세요. 가져오는 프로필에는 오디오 외의 트리거·장치 설정도 포함됩니다. 세부 적용 설명은 [프리셋 안내](studio-presets/README_KO.txt)에 있습니다.

## 어떤 프로그램인가요?
DS5 Light는 **DS5Dongle-Studio와 함께 쓰는 비공식 PC 오디오 전처리기**입니다. Studio 펌웨어 자체의 수정판이 아닙니다. Studio의 ds5audio 브리지 코드 일부를 재사용하며 원저작권과 MIT 고지는 vendor/에 보존합니다.

처리 순서는 게임 오디오 복사본 → DS5 Light 채널 선택·PC 필터 → 동글의 Studio 오디오햅틱 처리 → 컨트롤러입니다. 귀로 듣는 게임 소리는 기존 출력으로 계속 재생됩니다. PC 필터를 꺼도 Studio 필터는 동작합니다.

## 1. Studio 준비
- **이미 Studio를 사용한다면:** 정상 동작하는 펌웨어와 포털을 그대로 사용하세요. DS5 Light 때문에 새 UF2를 설치하거나 초기화할 필요는 없습니다.
- **처음 사용하는 경우:** 지원 동글 보드와 DualSense가 필요합니다. [Studio 공식 저장소의 Quick start](https://github.com/artzox/DS5Dongle-Studio#quick-start)와 [공식 릴리스](https://github.com/artzox/DS5Dongle-Studio/releases)를 따라 본인 보드용 Studio 펌웨어를 설치하고 컨트롤러를 연결하세요. 포털은 해당 펌웨어와 짝이 맞는 릴리스의 것을 사용하세요.
- 펌웨어 파일은 이 프로그램에 포함하지 않습니다. 정상 설치·업데이트를 위해 flash_nuke로 초기화할 필요는 없습니다. 설정을 바꾸기 전 포털에서 기존 슬롯을 백업하세요.

## 2. Studio에서 사용할 슬롯 준비
PC 게임 프리셋과 Studio 동글 슬롯은 **서로 별개**입니다. 프리셋을 불러와도 동글 슬롯이 바뀌지 않습니다. 저장된 Studio 값이 있다면 장치 설정을 읽고 **출력 설정 → 화면에 불러오기**를 선택하세요. 값을 확인한 뒤 **현재 프로필에 저장**으로 장치 기록을 결정하세요.

위 절차대로 제공 프로필을 가져왔다면 아래 값은 이미 포함되어 있어 다시 입력할 필요가 없습니다. 기존 슬롯을 보존하려면 비어 있는 슬롯 두 개에 각각 저장하세요.

| Studio 항목 | 이 프로그램의 기본 경로와 맞는 설정 | 이유 |
|---|---|---|
| Auto-Haptics Mode | Mix | 오디오햅틱과 게임 일반 rumble을 함께 사용 |
| Auto-Haptics DSP Source | ch0/1 | PC가 보내는 처리된 전면 오디오 쌍을 분석 |
| Native Passthrough in Mix | 0% | duplicate로 복사된 다른 채널 쌍이 별도 햅틱 경로로 더해지지 않도록 함 |
| Converted Rumble Strength | 기존 취향 유지; 원본 참고값 50 | 게임의 일반 진동 경로 강도. 오디오햅틱 강도와 별개 |
| Auto-mute Speaker (Mix) | 켜기 | 컨트롤러 스피커에서 복사된 게임 소리가 나오는 것을 억제 |
| Effect Leak Volume | 0으로 시작 | 스피커 효과 누출을 사용하지 않는 기본 구성 |

Native Passthrough 0은 일반 rumble을 끄는 설정이 아닙니다. 이 구성은 비네이티브 게임용입니다. 진짜 네이티브 햅틱이나 컨트롤러 스피커 효과를 쓰는 게임에는 기존 전용 슬롯을 유지하고 별도로 운용하세요.

### 제공 Audio Haptics 프리셋의 필터값
처음에는 제공 프로필을 그대로 적용해 기준으로 사용하고, 이후 게임에 맞게 조절하세요. 저장 슬롯 번호는 자유롭게 선택할 수 있습니다.

| 항목 | 제공 프리셋값 |
|---|---:|
| Intensity | 100 |
| Smoothness | 30 |
| Noise Gate | 25 |
| LP Cutoff | 80 Hz |
| Filter Slope | 24 dB/oct |
| Frequency Split Crossover | 50 Hz |
| Low Band Gain | 100 |
| High Band Gain | 40 |
| Haptics Gain | 약 1.3 |

제공 프로필의 Speaker Volume과 Speaker Gain은 모두 0입니다. 이 값도 JSON에 포함되어 있으므로 별도로 변경할 필요는 없습니다. 전체 필드와 적용 방법은 [프리셋 안내](studio-presets/README_KO.txt)를 참고하세요.

## 3. PC에서 실행
1. 게임 소리는 기존 스피커·헤드폰으로 출력합니다.
2. Windows x64 배포 ZIP 전체를 풀고 Pad5Light.exe를 실행하고 Studio / DS5Light 출력을 선택합니다. _internal 폴더를 함께 보존하세요.
3. 소리 받을 곳을 선택합니다. 게임만 받으려면 게임을 실행한 뒤 목록을 새로고침하여 실제 게임 exe를 고릅니다. 장치 전체는 그 장치로 나오는 다른 앱 소리도 포함합니다.
4. 연결 설정에서 입력과 DualSense 출력을 확인합니다. 게임/Windows의 7.1, 5.1 또는 스테레오 설정과 프로그램 채널 설명을 대조하세요. 프로그램이 게임 내부 설정을 자동으로 읽는 것은 아닙니다.
5. 시작을 누릅니다. 억제 필터의 초기 설정은 <strong>켜짐 55%</strong>입니다. 기존 설정을 사용한다면 저장된 필터 상태를 확인하세요.
6. 만족한 PC 설정은 게임별 슬롯에 저장합니다. 다음 사용 때 Studio 슬롯도 올바르게 활성화되어 있는지 확인하세요.


### 채널 선택

- **장치 전체** Windows 장치의 실제 캡처 형식을 따릅니다. 자동 장치는 시작 후 형식을 확인합니다.
- **선택한 게임만** 정지 중에 게임에 맞춰 스테레오, 5.1 또는 7.1을 선택합니다. 이 값은 캡처 요청 형식이며 게임 내부 설정은 따로 확인해야 합니다.
- 실제 6채널·8채널 입력에서는 후방 LR·센터·LFE를 각각 켜고 끌 수 있습니다. 스테레오에서는 비활성화됩니다.
- 게임별 캡처에는 Windows 빌드 20348 이상이 필요합니다. 실패하면 오류를 확인하세요. 전체 오디오를 사용하려면 장치 전체를 직접 선택하세요.

## 4. 진동 조절과 문제 확인
- 대사에 진동이 생기면 센터 끄기, 음악 저음이 거슬리면 LFE 끄기를 비교하세요. 다른 채널에도 대사·음악이 있을 수 있습니다.
- PC 필터의 억제 강도는 진동 볼륨이 아닙니다. 높이면 효과까지 약해질 수 있으므로 작은 변화로 비교하세요. Studio 강도를 함께 바꿀 때는 한 번에 한 항목씩 기록하고 조절하세요.
- 진동이 없으면 Studio 슬롯 활성화/Mix/ch0/1, 동글 연결, PC 출력 선택, 필터 우회 상태를 차례로 확인하세요.
