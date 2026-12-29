[Read the English guide](#english-guide) · 한국어 안내는 아래에 있습니다.

# Pad5Light DS5Light 리매핑

이 문서는 **DS5Dongle-Studio 동글**의 리매핑과 프로필 저장을 다룹니다. PC에 USB로 연결한 DualSense는 [유선 리매핑 안내](docs/USER_GUIDE_KO.md#usb)를 따르세요. 유선에서는 가상 DualSense 또는 Xbox 호환 모드에서 버튼과 스와이프를 바꿀 수 있습니다. 직접 연결 모드는 기본 배치를 유지합니다.

DS5Light를 선택하고 오디오를 정지한 뒤 **연결 확인·설정 읽기**를 누릅니다. Studio 정보와 리매핑을 순서대로 읽습니다. **프로필 불러오기**가 완료되면 리매핑을 다시 읽습니다. **리매핑** 탭에서 버튼, 스와이프, 입력 테스트를 이용하세요. 다른 Studio 포털은 닫아 주세요.

1. 패드 그림에서 바꿀 버튼을 클릭합니다.
2. 동작 목록에서 버튼을 고르거나, 키보드를 선택하고 입력칸에서 원하는 키를 직접 누릅니다. 조합은 최대 4키를 함께 누른 뒤 놓습니다.
3. 편집은 자동으로 준비되며 패드 위 박스에도 새 값이 나타납니다. **임시 적용** 또는 **Pico에 저장**을 눌러야 실제 장치가 바뀝니다.

키를 누르고 있어도 글자가 쌓이지 않습니다. 다음에 누른 키는 이전 지정을 교체합니다. Backspace도 삭제가 아니라 지정할 키로 받습니다. 기본 동작으로 되돌리려면 **선택한 동작 초기화**를 누르세요.

숫자패드는 NUM0~NUM9, NUMADD, NUMSUBTRACT, NUMMULTIPLY, NUMDIVIDE, NUMDECIMAL, NUMENTER로 따로 저장됩니다. 윗줄 숫자/일반 Enter와 다른 USB 키 코드입니다. Windows/Tk가 키를 구분하지 못하는 경우(숫자패드 Enter, NumLock 상태 등)는 **특수키·숫자패드** 창에서 정확한 키를 고르세요. 창에서 Ctrl/Shift/Alt/Win 조합도 지정할 수 있습니다.

## 터치패드 좌측·우측 클릭

패드 그림의 **좌측 클릭**과 **우측 클릭**을 각각 선택해 서로 다른 출력을 지정할 수 있습니다. 임시 적용·Pico 저장·PC 프리셋 저장은 기존 버튼과 같습니다. 아래 **전체 클릭**은 이전 공통 리맵을 보존하는 항목이며, 좌우 설정이 있는 쪽은 해당 설정이 우선합니다.

Studio 1.42.0의 기존 좌우 입력을 사용하므로 펌웨어 업데이트는 필요하지 않습니다. 손가락이 처음 닿은 위치로 구분하며, 중앙 구간(X 800~1118)과 손가락 접촉이 감지되지 않는 클릭은 좌우 리맵을 실행하지 않습니다. 스와이프는 별도 설정입니다.

Xbox 호환 모드에서 좌우의 패드 출력에 터보·토글을 각각 지정할 수 있습니다. 키보드·마우스 출력은 Pico가 처리합니다. 전체 클릭에 키보드·마우스 출력을 두고 좌우에 패드 출력을 혼합하면 PC 터보·토글 전환을 보류하고 기존 Pico 리맵을 유지합니다. 이 경우 전체 클릭을 지우고 좌우에 각각 지정하세요.

## PC 프리셋 4개

1~4번 프리셋을 선택하고 이름을 입력한 뒤 **PC에 저장**을 누르면 현재 편집한 매핑 전체와 사용 여부가 PC에 저장됩니다. 기존 프리셋을 선택해 저장하면 해당 프리셋만 교체합니다. 프리셋 이름은 한글 포함 24자까지입니다.

**저장된 프리셋을 선택하면** 바로 패드 그림에 그 설정을 표시합니다. 장치에 연결하지 않아도 미리 볼 수 있습니다. 편집·적용은 Pico 2 W에서 읽은 후 가능합니다. 저장하지 않은 편집이 있으면 바꾸기 전에 확인합니다. 빈 프리셋은 현재 편집 내용을 저장할 자리이며 선택만으로 지우지 않습니다. 내용을 확인한 뒤 **임시 적용** 또는 **Pico에 저장**을 별도로 누르세요. Pico 2 W의 고급 매크로와 충돌하는 프리셋은 불러오기를 차단합니다. PS 단축키 해제 동의는 프리셋에 저장하지 않으므로 필요 시 다시 선택하세요.

저장 파일은 `%LOCALAPPDATA%\DS5Light\remap_presets.json`입니다. 오디오 프리셋/Studio 온보드 슬롯과 별개이며 다시 실행해도 유지됩니다. 저장 실패 시 이전 파일을 유지하고, 손상된 파일을 자동 덮어쓰지 않습니다. 마지막 버튼 편집을 키를 놓아 지정을 마친 뒤 프리셋을 저장하세요.

## 버튼 입력 방식

- **기본 키 지정**: 패드를 누르는 동안 출력 키를 유지하고, 떼면 해제합니다.
- **키보드 조합**: CTRL+Q처럼 함께 입력할 키를 지정합니다. 수정키 포함 최대4키입니다.
- **키를 순서대로 한 번 입력**: 지정한 최대4키를 순서대로 누르고 해제하는 Studio 1회 동작입니다. 임의 시간 간격/여러 단계 시퀀스 편집은 지원하지 않습니다. 원래 패드 입력도 게임에 전달됩니다.
- **터보(연타)**: 누르고 있는 동안 누름/해제를 반복합니다. Xbox 호환 모드에서 리맵 원본 버튼별로 지정하며, 키보드·마우스 출력에는 적용하지 않습니다. 기본 듀얼센스 모드의 직접 출력은 지원하지 않습니다.
- **여러 패드 버튼 함께 누르기**: L1+✕처럼 두 개 이상의 패드 버튼을 동시에 누르는 입력 조건을 만듭니다. 키보드 출력 조합과 구별됩니다.
- **설정 목록**: 모든 저장 행을 보고 다시 편집할 항목을 고릅니다. 기존 ‘조합 입력 · 전체 목록’을 분리한 메뉴입니다.

회색 컨트롤은 읽기 전·장치 변경·장치 작업 중 등 사용할 수 없는 상태입니다. 오디오햅틱 실행 중에도 리맵을 편집·적용할 수 있으며, 적용 중 잠시 정지하고 성공 후 조건이 유지되면 자동 재개합니다. 입력 테스트는 두 모드 모두 오디오햅틱을 정지해야 합니다. 외부 설정 변경은 적용 직전에도 검증합니다.

**원래 버튼도 함께 누르기**은 기본 키/키보드 조합에서 원래 패드 입력을 함께 보낼지 정합니다. 예: ✕→Q에서 체크하면 ✕와 Q가 모두 입력됩니다. 1회 매크로/스와이프에서는 이 항목을 바꿀 수 없습니다.

## 터치패드 스와이프

각 스와이프는 전체32칸 중1칸을 사용합니다. 왼쪽/오른쪽은 손가락이 닿기 시작한 위치입니다.

터치패드에서 한 손가락 스와이프 8개(왼쪽 절반과 오른쪽 절반에서 각각 위·왼쪽·오른쪽·아래) 중 하나를 선택하고 키를 지정하세요. 새 두 손가락 설정은 제공하지 않으며, 이미 저장된 두 손가락 항목은 보존합니다.

펌웨어 인식 조건은 접촉부터 해제까지40~600ms, 수평300/수직200좌표 이상 이동입니다. 터치패드를 클릭하지 않고 폭/높이의¼ 정도를 짧게 밀었다 떼세요. 시간·거리 기준은 변경하지 않았으며 실제 인식률 개선은 미검증입니다.

## 입력 테스트와 부하

**입력 테스트 시작**을 누른 동안만 관측합니다. 기본 모드는 USB 입력을 읽고, Xbox 모드는 기존 Xbox 출력 관측을 재사용합니다. 양쪽 모두 오디오햅틱 OFF에서만 시작합니다. 선택한 Pico의 키보드 입력도 표시하며 일반 PC 키보드는 제외합니다. 종료·탭 이동·장치 작업·프로그램 종료 시 관측을 정리합니다. 정리가 확인되지 않으면 오디오/Xbox 시작 및 설정 작업을 보류하고 오류를 표시합니다. 오디오/DSP 처리 코드는 바꾸지 않습니다.

숄더 버튼과 트리거는 L1·L2·R1·R2로 표시합니다. **최근 입력**은 새로 누른 패드 버튼과 선택한 Pico의 실제 키보드 출력을 표시합니다(✕, NUM5 등). 최대 32개의 최근 입력을 보관하고 가로로 이어 쓴 최근 4줄을 표시합니다. 각 입력은 2.5초 후 사라집니다. 길게 누른 키의 자동반복은 누적하지 않습니다. 일반 PC 키보드는 장치 식별정보로 제외합니다. Windows Raw Input 관측은 테스트를 켠 동안만 등록하고 종료 시 해제합니다. 파일에 입력 기록을 저장하지 않습니다. Pico 키보드 인터페이스가 없으면 안내를 표시하고 패드 표시만 계속합니다. Pico에서 숨긴 원래 물리 버튼 자체는 여전히 복원하지 않습니다. 표시를 위해 매크로를 일시 해제하거나 장치 설정을 변경하지 않습니다. PC 음소거 단축키와 동시 실행은 차단합니다.

## 모든 버튼 기본값으로

현재 편집 중이던 변경을 버리고, Pico 2 W에서 읽어 둔 매크로 데이터는 보존한 채 모든 리매핑을 끕니다. **임시 적용** 또는 **Pico에 저장**을 눌러야 실제 버튼이 기본 동작으로 돌아갑니다. 저장한 PC 프리셋 4개는 지우지 않습니다.

이 버튼은 리매핑만 초기화합니다. 오디오햅틱, 필터, 기존 Studio PS 단축키, Pico 2 W 펌웨어를 공장 초기화하지 않습니다. 기존 매크로 정의를 지우지 않아 다른 프로필에서 사용하는 데이터도 보존합니다.

## 지원 범위와 저장

- Studio 1.42.0·1.43.0·1.44.0·1.44.1 프로토콜을 지원합니다. 목록 밖 펌웨어는 리맵 자동 재시도를 중지하고 정상 조회한 오디오 설정을 유지합니다. 새 자이로 매크로는 Pico에서 실행하며 기존 행을 보존합니다. 실제 바이너리/장치 동작은 별도 실기 검증이 필요합니다.
- 일반 DualSense 19개 버튼, 버튼 조합 입력, 게임패드 버튼 하나 또는 키보드 조합 출력. PS/Mute는 입력 대상으로 지원하며 출력 목록에는 없습니다. 스틱 축·Edge 전용 버튼·기존 모션/스틱 제스처는 이 편집기의 수정 대상이 아닙니다.
- Pico 매크로의 사용자 지정 시간 간격, 임의 단계 시퀀스, 터보 반복 실행은 지원하지 않습니다. Xbox 터보는 PC에서 별도로 동작합니다. Studio의 최대4키 1회 동작과 누르는 동안 유지하는 동작을 구분합니다.
- 매크로 정의는 공용 테이블에 저장됩니다. 일반 적용에서는 매핑의 활성 상태와 PS 단축키 변경이 **현재 RAM만** 바뀝니다. 아래 공통 적용은 저장된 프로필에도 반영합니다. 일반 적용을 재부팅 후 유지하려면 Studio에서 저장해야 합니다. DS5Light는 다른 RAM 설정까지 영구 저장하는 전체 설정 저장 명령을 보내지 않습니다.
- 키보드/마우스 설정 적용 후 Windows에 해당 입력 장치가 없으면 DS5Light가 기존 펌웨어의 USB 재인식 명령을 한 번 보냅니다. 잠시 게임패드·오디오 연결이 끊길 수 있어 오디오 정지 상태에서만 적용합니다. 연결이 이미 있으면 재인식하지 않습니다. 전체 설정 저장이나 펌웨어 설치는 하지 않습니다.
- PS를 입력으로 사용하려면 기존 Studio PS 단축키 해제를 명시적으로 선택해야 합니다. DS5Light PC 음소거 단축키가 켜져 있으면 Mute 매핑 적용을 차단하므로 연결 설정에서 먼저 끄세요. 컨트롤러 자체 전원/음소거 동작까지 제거한다고 보장하지 않습니다.
- 기존 고급 매크로는 바이트 그대로 보존하며 이 탭에서 삭제/편집하지 않습니다. 입력이 겹치는 복잡한 기존 매크로의 우선순위는 Studio 펌웨어 동작을 따릅니다.

## 백업과 오류

적용 직전 원본 32행, 활성 mask, PS 상태, 프로필을 `%LOCALAPPDATA%\DS5Light\remap_backups`에 JSON으로 백업합니다. 조회 이후 원본이 바뀌면 쓰기를 거부합니다.

쓰기 응답 유실/분리/취소는 부분 적용 가능성이 있습니다. 실패를 성공으로 표시하거나 무조건 재시도/복원하지 않습니다. 다시 읽어 현재 상태를 확인하세요. 백업 자동 복원 UI는 아직 없습니다. 외부 Studio가 동시에 쓰는 것은 PC 내부 잠금으로 막을 수 없으므로 동시에 사용하지 마세요.

항상 켜진 입력 감시나 새 드라이버는 없습니다. 입력 테스트를 직접 켠 동안만 임시 감시합니다. 매핑 실행은 기존 Studio 펌웨어가 담당합니다. 스와이프와 1회 매크로의 실제 반응은 사용 환경에서 확인하세요.

## 키보드가 반응하지 않을 때

Pico 2 W에 매핑만 저장되고 Windows에 키보드 장치가 아직 없는 경우가 있습니다. 이 버전은 적용 후 동일 Pico 2 W의 키보드/마우스 연결을 확인합니다. 필요할 때만 USB를 재인식하고 최대10초 확인한 뒤 결과를 알려 줍니다. 설정 저장과 Windows 연결 확인을 구분하며, 확인 실패는 성공으로 표시하지 않습니다. 다른 USB 키보드를 해당 Pico의 키보드로 착각하지 않도록 장치 식별정보를 비교합니다.

버튼 이름 네모 박스 또는 해당 버튼 위치를 눌러 선택하세요. 음소거 버튼은 ‘음소거’ 박스로 표시합니다.

## Studio 프로필을 바꾸면 리매핑이 꺼지는 이유

매크로 내용32개는 장치 공용이며, 어떤 항목을 켤지(mask)는 Studio 프로필마다 다릅니다. 프로필 전환 후 키매핑이 사라진 것처럼 보여도 정의가 삭제된 것은 아닐 수 있습니다. 일반 적용은 현재 RAM의 활성 상태만 변경하며, 다른 설정까지 함께 저장하는 전체 설정 저장 명령은 보내지 않습니다.

**모든 장치 프로필에 같은 버튼 설정 저장**을 체크하고 적용하면, 현재 저장된 유효 프로필 모두에 같은 활성 상태를 저장합니다. 상시 감시 없이 저장하므로 앱을 종료해도 유지되는 방식입니다. 새로 만들거나 외부에서 가져온 프로필에는 다시 공통 적용해야 합니다.

먼저 미저장 Studio 변경을 저장하거나 저장된 프로필을 불러오고 조회하세요. 필요한 리매핑은 PC 프리셋에 보관한 뒤 다시 선택하면 됩니다. 현재 Studio 프로필에 미저장 변경이 있으면 공통 적용은 비활성화됩니다. Studio 포털은 닫고 오디오를 정지한 상태에서 실행하세요.

최대32개 저장 슬롯을 확인하며 변경된 프로필만 저장합니다. 오디오·트리거 효과·이름 등 기존 값을 읽고 전후 비교합니다. 프로필당 약1분, 많으면 수십 분 걸릴 수 있습니다. 성공하면 처음 선택한 프로필로 돌아갑니다. 중간 실패 시 일부만 저장되거나 선택 프로필이 바뀔 수 있으므로 재조회가 필요합니다. 자동 롤백하지 않습니다. 백업에는 원본 매크로와 읽을 수 있는 설정·효과 및 완료 슬롯이 기록되며 전체 펌웨어 복원 이미지가 아닙니다.

실제 Pico 저장과 재부팅 후 유지 여부는 사용 환경에서 확인하세요. 펌웨어 설치나 상시 재적용은 하지 않습니다. 상단 ‘현재 적용 프로필’은 실제 조회한 프로필이며 불러오기 대상 선택과 구분됩니다.

조회는 리매핑 실행 스위치가 아닙니다. 단순 조회는 활성 mask를 쓰거나 키보드를 재연결하지 않습니다. Studio 프로필 전환으로 해당 프로필의 활성 상태가 적용되므로, 이전 프로필에서만 켜 둔 매핑은 다른 프로필에서 꺼질 수 있습니다. 새 공용 조회는 이를 읽어 화면에 표시할 뿐 다른 프로필을 자동 덮어쓰지 않습니다.


## 자이로 켜기·끄기 (Studio 1.43 이상)
리맵할 버튼을 선택하고 출력 버튼에서 ‘자이로 켜기’, ‘자이로 끄기’, ‘자이로 토글’을 고른 뒤 임시 적용 또는 Pico에 저장을 누릅니다. 토글은 누를 때마다 켜짐/꺼짐을 전환합니다.
Studio에서 자이로 마우스를 먼저 설정해야 합니다. Pico가 처리하며 감도·축 설정은 변경하지 않습니다. 원래 버튼 입력도 함께 전달됩니다. 프로필 전환·재연결 시 일시 정지는 해제됩니다.
Studio 1.42.0에서는 선택할 수 없습니다. 자이로 출력으로 지정한 입력의 PC 터보·토글은 지원하지 않습니다. 기존 고급 자이로 매크로는 보존합니다.

## 임시 적용·문제 해결·작업 기록
Xbox 사용 중 키보드/마우스 리맵 적용 시 Windows 인터페이스가 없으면 입력을 잠시 중립화하고 Pico USB 연결을 준비합니다. 가상 Xbox 장치는 유지합니다. 이미 연결되어 있으면 USB 재연결을 생략합니다. 연결 확인 실패 시 오디오를 자동 재개하지 않으며 오류를 표시합니다.

상단 ‘연결 복구’는 오디오·Xbox·입력 테스트를 정지하고 임시 리맵 복원과 현재 Studio 슬롯의 마지막 저장 상태 불러오기를 진행합니다. 미적용 편집은 취소하지만 저장된 프로필·PC 프리셋은 보존합니다. 완료 후 오디오와 Xbox는 직접 시작하세요. 작업 중에도 복구 요청을 받으며 기존 작업이 안전하게 끝난 뒤 진행합니다. 종료 대기 30초·복원 60초 초과 시 로딩창을 닫고 사유를 표시합니다. 기존 작업이 살아 있으면 새 쓰기는 차단합니다. 장치가 빠졌으면 같은 장치 재연결을 기다립니다. 드라이버 응답이 없으면 USB 재연결이나 프로그램 재실행이 필요할 수 있습니다.

평소에는 임시 적용 또는 Pico에 저장을 사용합니다.
복구 버튼은 리맵 문제 해결 창에 있습니다.
- 임시 적용 전으로 되돌리기: 임시 설정을 취소하거나, 종료/연결 끊김 뒤 원래 설정으로 돌아오지 않았을 때. 정상 종료 시 자동 복원합니다.
- 실패한 Pico 저장 다시 시도: 저장 오류/완료 미확정일 때. 현재 화면 편집값이 아니라 실패 당시 저장하려던 값을 재시도합니다.
- 로그 폴더 열기: %LOCALAPPDATA%\DS5Light\logs\remap.log에서 작업별 소요 시간과 오류 확인. 최대 512KiB씩 현재/이전 2개, 약 1.5MiB.
임시 적용·원복은 장치별 복구 기록에 원본을 먼저 저장하고 갱신합니다. 매번 별도 이력 백업을 만들지 않습니다. 일반 저장/프로필 저장 백업과 설치 로그는 보존되어 누적될 수 있습니다.
읽기 응답은 10ms에 먼저 확인하고 미준비 시 기존 대기시간 내 재조회합니다. 쓰기 재전송은 하지 않고 전후 전체 검증은 유지합니다. 실장치 작업 시간은 PC와 연결 상태에 따라 다릅니다.

---

## English guide

This guide covers remapping and saving profiles on a **DS5Dongle-Studio dongle**. If your DualSense is plugged into the PC, follow the [USB remapping guide](docs/USER_GUIDE_EN.md#usb). Virtual DualSense and Xbox compatibility both support button and swipe mappings. Direct keeps the original controls.

### Remap a button in Pad5Light

Select **DS5Light**, stop audio haptics and close any other Studio portal. Choose **Check connection and read settings** (연결 확인·설정 읽기). Pad5Light reads Studio settings first, then the button mappings. Loading a Studio profile refreshes the mappings. Open **Remapping** (리매핑) to edit buttons, assign swipes or test inputs.

1. Click a button or its name box on the controller diagram. **음소거** means Mute. You can also use the arrow keys to select buttons.
2. Under **Action** (실행 동작), choose a controller button or **Keyboard**. For a keyboard assignment, click the field, press the key and release it. For a shortcut, hold up to four keys together, then release them.
3. Review the new value on the diagram. Orange dots and asterisks mark pending changes. Choose **Apply temporarily** (임시 적용) to try the mapping or **Save to Pico** (Pico에 저장) to write its definition. Saving a PC preset only updates the copy on your computer.

Holding a key does not fill the field with repeated characters. The next key replaces the previous assignment. Backspace is a valid key. To clear a mapping, use **Reset selected action** (선택한 동작 초기화), then apply the change. **Cancel edits** (편집 취소) reloads the last settings read from the device.

The number pad uses separate USB key codes for NUM0–NUM9, NUMADD, NUMSUBTRACT, NUMMULTIPLY, NUMDIVIDE, NUMDECIMAL and NUMENTER. If Windows or Tk confuses a key with the top number row or regular Enter, or if Num Lock affects detection, open **Special keys and number pad** (특수키·숫자패드). You can also choose Ctrl, Shift, Alt and Windows modifiers there.

### Choose an input and an action

- **Basic key assignment** (기본 키 지정) holds the output while you hold the controller button and releases it when you let go.
- **Keyboard combination** (키보드 조합) sends a shortcut such as Ctrl+Q. The four-key limit includes modifiers.
- **Press multiple controller buttons together** (여러 패드 버튼 함께 누르기) makes a combination such as L1 + ✕ the input that triggers an action. To send several controller buttons from a single input, use **Controller button combination** (패드 키 조합).
- **Also press the original button** (원래 버튼도 함께 누르기) sends both inputs for a basic key or keyboard combination. Mapping ✕ to Q with this option on sends both ✕ and Q. Swipes and one-shot actions have fixed behavior.
- A **one-shot Studio action** presses and releases up to four keys in sequence and passes the original controller input to the game. The editor does not support custom delays, arbitrary sequences or repeated Pico macro playback.
- **Settings list** (설정 목록) shows all saved rows. Choose one to review or edit a supported mapping. Existing advanced macros remain intact. Studio firmware determines priority when complex inputs overlap.

Gray controls are unavailable while the device is busy, after it changes or before you read it. You can edit and apply mappings while audio haptics are running. Applying pauses audio briefly. After a successful change, audio resumes if the same conditions still hold. Stop audio first for an input test, USB reconnection or a save across all profiles.

### Touchpad clicks and swipes

Choose **Left click** (좌측 클릭) or **Right click** (우측 클릭) to assign the two halves independently. Each side takes precedence over **Whole click** (전체 클릭), which retains the older shared mapping. Applying and saving work as they do for other buttons.

Studio 1.42.0 already supports these clicks. The first point of contact determines the side. Touches starting in the center strip (X 800–1118) and clicks without a detected finger do not trigger a side mapping.

In Xbox compatibility mode, each side can have its own Turbo or Toggle setting for a controller output. If a whole-click keyboard or mouse assignment overlaps side-specific controller outputs, Pad5Light keeps the Pico mapping and defers PC Turbo and Toggle. Clear the whole-click assignment and configure each side separately.

For a swipe, open **Swipe** (스와이프), choose the starting half and select up, left, right or down. Each of the eight one-finger gestures uses one of the 32 available rows. Existing two-finger entries are preserved. The editor cannot add new ones.

Slide one finger about a quarter of the width or height, then lift it without clicking. Firmware expects 40–600 ms from touch to release, with at least 300 horizontal or 200 vertical coordinate units of travel. Recognition rates still need hardware testing.

### Xbox Turbo and Toggle

Open **Turbo and Toggle** (터보·토글 열기) while Xbox compatibility mode is forwarding input. Choose the original button or a supported one-finger swipe on the diagram. **Turbo** alternates press and release while the button is held. **Toggle** holds an action until you repeat the input. With both options enabled, a second press or swipe stops the repeated action.

These PC controls apply to ordinary controller outputs in DS5Light's Xbox mode. Direct DualSense output, keyboard, mouse, gyro and complex macros are outside their scope. The app releases held actions when settings change, input pauses, the device disconnects or the app closes. See [Xbox compatibility with Studio](XBOX_KO.txt#L101) for setup.

### Gyro controls

Set up the gyro mouse in Studio first. With Studio 1.43 or later, select an input and choose **Gyro on** (자이로 켜기), **Gyro off** (자이로 끄기) or **Toggle gyro** (자이로 토글). Apply temporarily or save to the Pico. Toggle switches the state on each press.

The Pico handles these actions and passes the original input through. Sensitivity and axis settings stay unchanged. A profile switch or reconnection clears a temporary pause. Studio 1.42.0 cannot select these actions. Existing advanced gyro macros are preserved.

### Four PC presets

Select slot 1–4, enter a name of up to 24 characters, including Korean characters, and choose **Save to PC** (PC에 저장). Release any keys you are assigning before saving. This saves all current mappings and their enabled states, replacing only the selected slot.

Selecting a saved preset previews it immediately, even without a device. Read the Pico before editing or applying it. If you have unsaved edits, the app asks before switching. Selecting an empty slot keeps the current draft. After reviewing the preview, apply it separately. The app blocks presets that conflict with advanced Pico macros. If a mapping needs Studio PS shortcuts disabled, confirm that choice again each time.

Presets persist in `%LOCALAPPDATA%\DS5Light\remap_presets.json`. They are independent of audio presets and onboard Studio slots. A failed save leaves the previous file intact. The app preserves damaged files for recovery.

### Restore the default buttons

**Reset all buttons** (모든 버튼 기본값으로) discards pending edits and disables all remaps in the editor. Apply the change to restore normal button behavior. The four PC presets and the macro definitions used by other profiles remain intact. Audio haptics, filters, Studio PS shortcuts and Pico firmware stay unchanged.

### How Studio profiles store mappings

The Pico shares 32 macro definitions across profiles. Each Studio profile has its own set of enabled rows, called the activation mask. A mapping that disappears after a profile change may simply be disabled there. Reading the device displays its current state without writing a mask, reapplying mappings or reconnecting the keyboard.

**Save to Pico** writes shared definitions and can affect other profiles that use them. Ordinary changes to enabled rows and PS shortcuts affect the current RAM state. To keep that state after a restart, also save the current profile in Studio. Pad5Light avoids a general save command that would commit unrelated RAM changes.

To use the same enabled rows across all existing device profiles, follow these steps.

1. Save mappings you want to keep to a PC preset. Save outstanding edits in Studio or load a saved Studio profile. Close the other Studio portal, stop audio and read the Pico again.
2. Check **Currently applied profile** (현재 적용 프로필). The profile selected for loading may differ. Reopen your PC preset if needed.
3. Select **Save the same button settings to all device profiles** (모든 장치 프로필에 같은 버튼 설정 저장) and choose **Save to Pico**. Unsaved Studio changes block this option. Temporary application is unavailable for this operation.

The app checks up to 32 slots, writes only changed profiles and compares names, audio settings, trigger effects and other readable values before and after the operation. Allow about a minute per profile, possibly tens of minutes overall. A successful run returns to the original profile. Repeat the procedure for profiles created or imported later. No background reapplication is needed.

If a write fails midway, only some profiles may have changed and another profile may remain selected. Read the device again. There is no automatic rollback. The backup records original macros, readable settings, effects and completed slots. It cannot restore a complete firmware image. Saving across profiles and reboot persistence still need hardware verification.

### Supported devices and special buttons

The supported Studio protocols are 1.42.0, 1.43.0, 1.44.0 and 1.44.1. For other firmware versions, the app stops automatic remap retries and keeps successfully read audio settings. Individual devices still need hardware testing.

The standard DualSense editor covers 19 buttons, input combinations and supported controller or keyboard outputs. Touchpad clicks and swipes have separate controls. Stick axes, Edge-only buttons and existing motion or stick gestures cannot be edited here.

PS and Mute are available as inputs only. To map PS, explicitly turn off **Use Studio PS shortcuts** (Studio PS 단축키 사용). To map Mute, first disable the PC mute shortcut in Connection settings. The controller may still perform its own power or mute action.

### Test inputs

Stop audio haptics in either mode and choose **Start input test** (입력 테스트 시작). In normal mode the app reads USB input. In Xbox mode it observes the Xbox reports already being sent. The PC mute shortcut and input testing cannot run together.

Shoulders and triggers appear as L1, L2, R1 and R2. **Recent inputs** (최근 입력) shows new button presses and keyboard output from the selected Pico, such as ✕ or NUM5. It retains up to 32 entries and shows the last four lines. Each entry expires after 2.5 seconds. Holding a key does not add repeated entries.

The app registers Windows Raw Input only during the test. Device identity excludes ordinary PC keyboards. No input history is saved to disk. If the Pico keyboard interface is missing, controller monitoring continues with a notice. Physical inputs suppressed by a Pico macro remain hidden. The test leaves macros, device settings and audio processing unchanged.

Ending the test, changing tabs, starting a device operation or exiting releases the monitoring resources. If cleanup cannot be confirmed, the app reports the problem and blocks audio, Xbox startup and settings operations until it is resolved. No new driver or continuous input monitor is required.

### If the keyboard does not respond

The Pico can have a saved mapping before Windows recognizes its keyboard or mouse interface. After applying changes, Pad5Light checks the USB identity of the selected Pico. If the interface is missing, the app requests one USB reconnection and waits up to 10 seconds. This can briefly interrupt controller and audio connections. Stop audio before proceeding.

During Xbox use, input goes neutral while the Pico reconnects. The virtual Xbox controller stays present. An existing connection skips this step. The app reports Windows interface detection separately from the result of the write. If verification fails, audio stays stopped. This procedure installs no firmware and issues no general settings save.

### Recover from an interrupted operation

Before writing, the app backs up the original 32 rows, activation mask, PS state and profile as JSON under `%LOCALAPPDATA%\DS5Light\remap_backups`. A change since the last read blocks the write. Close other Studio tools because an in-app lock cannot prevent them from writing.

A lost reply, cancellation or disconnection can leave a partial write. Save any draft you need to a PC preset, then choose **Read mappings again** (리맵 다시 읽기). The app does not automatically retry uncertain writes. There is no automatic backup restoration screen.

Open **Remap troubleshooting** (리맵 문제 해결) for these actions.

- **Undo temporary application** (임시 적용 전으로 되돌리기) restores the prior settings after a temporary change, disconnection or interrupted shutdown. A normal exit restores them automatically.
- **Retry failed Pico save** (실패한 Pico 저장 다시 시도) retries the values recorded at the time of failure. Subsequent edits in the window are excluded.
- **Open log folder** (로그 폴더 열기) opens the location of `%LOCALAPPDATA%\DS5Light\logs\remap.log`. Each log holds up to 512 KiB. The current file and two previous copies total about 1.5 MiB. Save backups and installer logs can accumulate separately.

Temporary changes update a recovery record for each device, keeping the original state before the first change. The app checks for a read response after 10 ms and polls again within the existing timeout. Writes are sent once and verified against full before-and-after data. Actual timings depend on the connection.

For a wider reset, **Recover connection** (연결 복구) stops audio, Xbox and input testing, restores temporary mappings and reloads the last saved state of the current Studio slot. It discards unapplied edits but keeps saved profiles and PC presets. Restart audio and Xbox manually afterward.

Recovery waits for an ongoing operation to finish safely. After 30 seconds waiting for shutdown or 60 seconds restoring settings, the progress window closes and explains the delay. Pending work still blocks new writes. Reconnect the same device if it was unplugged. An unresponsive driver may require a USB reconnection or an app restart.
