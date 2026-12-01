> Pad5Light1.4: 현재 배포·설치 안내는 [README](README.md), [한글 설명서](docs/USER_GUIDE_KO.md), [English guide](docs/USER_GUIDE_EN.md), [빌드](docs/BUILD_PAD5LIGHT.md)를 따릅니다. 아래는 통합 개발 단계의 상세 기록이며 이전 DS5Light 실행 파일명/경로를 포함합니다.

# DS5Light / DS5BridgeLight / XInputLight 통합 실험 빌드

로컬 DS5Light **1.3.4 최종 QA 수정본**을 반영한 통합본입니다. 공개 태그나 실기 인증본이 아닙니다.
기반 반영 근거는 [QA본 통합 보고서](docs/ds5-qa-integration.md), 최신 재검토·검증은 [시스템 품질 검토](docs/system-quality-review.md)와 [현재 상태](status.md)를 따릅니다.

`DS5Light.exe` 한 창에서 **DS5Light · Studio / DualSense** , **DS5BridgeLight · Bridge**, **XInputLight · XInput / Flydigi**를 선택합니다. **Bridge 실제 Windows 전송을 구현했으며 수동 raw 설정을 전제로 하는 조건부 기능입니다. 실기 미검증입니다.** 앱 실행·설정 복원·출력 선택만으로 출력하지 않습니다. **시작**을 눌러 실행하고, 실행 중 다른 방식을 선택한 뒤 **선택 방식으로 전환**을 누릅니다. 기존 출력과 PC 소유 자원 정리를 확인한 뒤 새 출력을 시작합니다. 동시 출력·무중단 전환은 지원하지 않습니다.

전체 정지 또는 Esc는 전환을 취소하고 현재 소유한 오디오·몸체 출력과 기존 DS5 Xbox 경로를 종료합니다. 정리 미확인은 새 출력을 차단하며 **정리 재시도**로 다시 확인합니다. 다른 장치나 출력으로 자동 fallback하지 않습니다. 전환 처리 중 반복 시작·전환은 큐에 넣지 않고 거절합니다. 원래 DS5 리맵 적용의 내부 오디오 일시정지는 사용자 전체 정지와 별개로 기존 Xbox 소유권을 유지합니다.

DS5 Xbox의 종료 확인 오류가 남으면 DS5Light를 선택해 **연결 복구**를 명시적으로 요청할 수 있습니다. 오디오 자원 정리가 실패한 경우에는 먼저 **정리 재시도**로 확인해야 합니다. 창 닫기 도중 정리에 실패하면 상단 **종료 취소**로 돌아올 수 있으며, 출력은 다시 시작되지 않습니다. 진행 중이던 연결 복구도 이전 종료 요청의 취소를 유지하므로 필요하면 다시 요청하세요.

## 실행 및 설정

XInput/Bridge의 오디오햅틱 탭03 영역에서 전체 강도(Gain100~200%)와 오디오햅틱
감도(Intensity0~200%)를 조절합니다. 두 값은 실행 중 다음 오디오 블록부터 반영되며
필터 상태를 초기화하지 않습니다. 나머지 세부 설정은 기존처럼 정지 후 변경합니다.
전환·정리 중에는 슬라이더도 잠기며 값은 출력별로 보존합니다. PC 억제 강도나
게임 진동 입력 감도와는 별개이고 Bridge firmware 설정을 쓰지 않습니다.
출력 선택과 실제 활성은 같은 줄에 표시합니다. 초기 창은1120×900을 기준으로
현재 모니터 작업 영역에 맞춰 제한하고 작은 화면에서는 기존 스크롤을 사용합니다.

숫자 출력 설정은 어두운 입력칸에 밝은 글자로 표시합니다. XInput/Bridge 설정 탭은
해당 출력 방식을 선택했을 때만 접근할 수 있습니다. 실행 중에는03 Gain/Intensity를 제외한 세부 설정 잠금이 유지됩니다.
기본 Studio 필터값은 동봉 Audio-Haptics 프로필과 동일하며 변경하지 않았습니다.

게임별 캡처는 세 출력 모두 같은 ProcessCapture helper의 실제 초기화 결과로 판단합니다.
Microsoft 문서의 최소 기준은20348이지만, 현재19045 환경에서도 helper 시작/종료가
성공하여 빌드 번호만으로 미리 차단하지 않습니다. 실패 시 오류로 정지하며 장치 전체
캡처로 자동 전환하지 않습니다. 초기화 성공과 실제 게임 음원의 분리 검증은 별개입니다.

Bridge는 **firmware2.0.1 / protocol1.24 / DS host mode / 일반 DualSense**를 조건부 대상으로 합니다.
Companion에서 **자체 DSP OFF·haptic100%·Quiet OFF**를 설정한 뒤 Companion/mirror/test와
다른 Bridge 출력·게임 기본 진동을 중지하세요. **Bridge 출력 설정**에서 장치를 직접 선택하고
**이번 시작의 raw 출력 확인**을 체크합니다. 이 확인은 저장되지 않으며 자동 장치 검증을 뜻하지 않습니다.
앱은 장치 identity·연결·형식·관찰 가능한 상태를 읽어 확인하되 설정을 쓰지 않습니다.
지원하지 않는 firmware/mode, control 사용 중, 대상 부재/변경은 시작을 차단합니다.
장치 목록에 새 장치가 없으면 앱을 다시 여세요. **PC 정리 완료는 동글/BT 잔류 출력 종료 ACK가 아닙니다.**
전체 중립 readback·firmware queue flush·게임 진동 공존은 제공하지 않습니다.
구현과 제한은 [실제 Bridge 전송](docs/bridge-live-transport.md)에 있습니다.

- 배포 폴더 `dist-unified/DS5Light/` 전체가 필요합니다. 사용자 실행 파일은 `DS5Light.exe` 하나이며 `_internal`의 DLL·캡처 helper·vendor 자산을 따로 떼지 마세요.
- 기존 DS5Light 화면·프리셋·Studio 설정·리맵·Xbox 호환 기능을 재사용합니다. Studio 조회는 해당 출력에서 **연결 확인·설정 읽기**로 요청합니다. Bridge/XInput 선택 중에는 Studio 장치 기능이 비활성화됩니다.
- 입력·게임 선택·채널 합산·PC 억제는 기존 오디오햅틱 화면에서 조정합니다. XInput 출력별 Studio 처리·슬롯·모터 배율/곡선·갱신/만료는 **XInput 출력 설정** 탭에 있습니다.
- 기존 `%LOCALAPPDATA%/DS5Light/last_settings.json`, 프리셋·기능 설정은 유지됩니다. 출력 선택과 독립 Bridge/XInput 전용 값은 같은 폴더의 `unified_settings.json`에 저장됩니다.
- Bridge의 Studio 처리·실험 시간 설정은 **Bridge 출력 설정** 탭에서 보존합니다. XInput 값과 공유하지 않으며 firmware/host mode 설정을 쓰지 않습니다. 기존 통합 version 1은 첫 저장 전에 `unified_settings.v1.backup.json`으로 정확한 원본 bytes를 보존합니다. 복원하려면 앱을 닫고 백업을 `unified_settings.json`으로 복사합니다. 다시 열어도 출력은 시작되지 않습니다. 백업 충돌이나 원본 변경은 저장을 차단합니다.
- 최초 실행 시 기존 `%LOCALAPPDATA%/XInputLight/settings.json`의 출력별 값만 가져옵니다. 원본 파일과 전체 이전 값은 보존합니다. 공통 입력·PC 필터는 기존 DS5Light 값을 유지하며 이름이 같다는 이유로 자동 변환하지 않습니다. 읽을 수 없는 통합 설정 파일은 덮어쓰지 않고 오류를 표시합니다.
- `--settings-dir PATH`는 독립 PC/통합 설정 폴더를 지정합니다. 자동 검사는 임시 사용자 데이터 경로만 사용합니다.
- 기존 DS5Light 또는 XInputLight 실행기가 이미 열려 있으면 통합 앱의 실행을 차단하여 서로 출력하지 않게 합니다.

## 출력 경로와 기능 범위

**오디오햅틱 품질:** Bridge의 PC 파형은 같은 입력·설정에서 Studio 유래 호스트 기준과 일치하지만, Windows·USB/BT를 거친 실기 체감 동등성은 미검증입니다. XInput은 파형을 단일 에너지 강도로 줄여 두 모터에 배분하는 실험 정책입니다. 물리적 모터 차이를 제외해도 좌우·파형 정보가 줄어들므로 Studio와 같은 전체 품질을 구현했다고 표시하지 않습니다.

DS5Light는 기존 PC 억제 후 PCM을 Studio 동글에 보내고 **동글에서 DSP**를 실행합니다. XInputLight는 PC 억제 후 **PC에서 Studio 유래 DSP·파형 처리**, 독립 모터 변환을 실행합니다. DS5Light에 PC Studio DSP를 중복 추가하지 않습니다. PC 필터 OFF는 전체 오디오햅틱 OFF가 아닙니다. Studio Mix/Replace/Native는 출력 방식 선택 또는 실제 게임 진동 입력과 다릅니다. XInput 두 모터는 오디오 좌우가 아니며 90Hz PCM을 직접 받지 않습니다.

실제 XInput 경로는 오디오 단독입니다. 선행 게임 진동 혼합·트리거·다중 입력 수명주기 코드는 오프라인 계약으로 보존했습니다. 실제 게임 진동 획득과 Flydigi 트리거 명령 전송은 미구현이며 활성 기능으로 제공하지 않습니다. 기존 DS5 Studio 전용 Xbox/ViGEm 게임 진동 경로와 구별합니다. Space Station을 자동 종료하거나 제어권·모드를 변경하지 않습니다.

Windows 10/11 장치 전체 캡처를 사용합니다. 게임별 캡처는 위의 실제 helper 초기화 정책을 따르며 실패 시 장치 전체로 자동 전환하지 않습니다. 실제 APEX 5/VADER 5 Pro, Studio 동글·DualSense, Space Station 공존, 실제 게임·트리거, 지연·체감·장시간 안정성은 **미검증**입니다.

## 개발과 검사

```powershell
.\.venv\Scripts\python.exe unified_app.py
.\.venv\Scripts\python.exe -m unittest discover -p 'test_unified*.py' -v
.\.venv\Scripts\python.exe scripts/run_unified_qa.py
.\.venv\Scripts\python.exe unified_app.py --self-test reports/unified/source-smoke.json --gui-smoke
.\build_unified.ps1
.\.venv\Scripts\python.exe scripts/package_unified.py dist-unified/DS5Light --portable
```

`--self-test`는 합성 PCM·가짜 출력 엔진·임시 설정만 사용합니다. GUI 검사는 실제 Windows Tk 창을 생성하지만 캡처·컨트롤러 출력을 하지 않습니다. 전체 빌드는 DLL/helper/자산을 포함하며 코드·DLL·동결 파일 지문과 대응 소스·외부 라이선스 고지를 검증합니다. 입력 지문이 달라지면 재빌드해야 합니다.

세 출력의 지원/조건부/미구현/실기 미검증 구분과 실제 검사 결과는 [세 출력 검증](docs/unified-three-output.md)에 있습니다. 실제 구조와 상태 전이는 [통합 아키텍처](docs/unified-architecture.md), 빌드 세부 사항은 [통합 빌드](docs/unified-build.md), 이번 실행 결과와 한계는 [현재 상태](status.md)를 확인하세요. 기존 문서의 단독 XInput 실행기 설명은 이전 산출물의 기록입니다.

현재 배포 지문과 검사 결과는 [현재 상태](status.md), 실제 Bridge 경로는 [구현 문서](docs/bridge-live-transport.md)를 따릅니다. [이전 최종 재검토](docs/unified-final-review.md)와 [구현 제안](docs/bridge-transport-options.md)은 전송 추가 이전의 기록입니다.
