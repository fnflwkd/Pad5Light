# XInputLight — Windows 오디오햅틱 실험 빌드

DS5Light의 오디오 캡처·PC 억제와 DS5Dongle-Studio 유래 처리를 연결해 XInput 게임패드를 진동시킵니다. Studio 동글 없이 실행합니다. 우선 목표는 2.4GHz 동글로 연결한 Flydigi APEX 5 / VADER 5 Pro의 XInput 모드입니다. **실제 대상 패드의 동작과 원본 대비 체감 동등성은 아직 검증하지 않았습니다.**

DS5Light 및 Studio 공식 배포판이 아닌 수정 실험판입니다. 원본 앱은 `app.py`, 새 실행기는 `xinput_app.py`입니다.

## 실행

1. `XInputLight` 폴더 전체를 같은 위치에 두고 `XInputLight.exe`를 실행합니다. Python 설치는 필요 없습니다. `_internal` 폴더를 분리하지 마세요.
2. 게임 소리가 재생되는 오디오 장치와 패드의 XInput 슬롯(0~3)을 선택합니다. XInput만으로 APEX/VADER 모델을 식별하지 않습니다.
3. 필요한 PC 필터·Studio 설정을 정하고 **시작**을 누릅니다. PC 필터 끄기는 Studio 처리까지 끄는 기능이 아닙니다. 설정은 정지한 상태에서 변경합니다.
4. **정지**, Esc 또는 창 닫기로 출력을 멈춥니다. 입력 만료·오류·연결 해제 후에는 직접 다시 시작해야 합니다.

선택한 오디오 장치를 기억합니다. 장치가 사라지거나 같은 이름의 장치를 구분할 수 없으면 자동으로 다른 입력을 선택하지 않습니다. 장치를 다시 연결하거나 목록에서 직접 선택하세요. 작은 창에서는 설정 탭을 스크롤할 수 있으며 시작/정지 버튼은 하단에 유지됩니다.

Windows 10/11 x64 대상입니다. 일반 Windows 10은 장치 전체 캡처를 사용합니다. 게임별 캡처는 빌드 20348 이상에서 PID를 지정하며, 실패하면 자동으로 전체 캡처로 바꾸지 않습니다. 이 빌드는 Windows 10 19045에서 검사했으므로 실제 게임별 캡처는 미검증입니다.

설정은 시작 시 `%LOCALAPPDATA%\XInputLight\settings.json`에 저장합니다. 기존 DS5Light 설정이나 Space Station 설정을 변경하지 않습니다. Space Station 종료를 요구하지 않습니다. 다른 앱·게임의 같은 슬롯 진동 출력과 공존할 때의 충돌은 별도로 확인해야 합니다. 원래 게임 진동을 읽거나 합성하지 않습니다.

패드가 연결 해제된 것으로 확인되면 앱 출력을 종료하고 창을 닫을 수 있습니다. 이때 패드에 0 명령을 전달했다고 표시하지 않습니다. 다른 드라이버 오류로 출력 종료를 확인하지 못하면 오류를 표시하고 정리를 재시도합니다.

## 처리와 설정의 의미

`장치/프로세스 PCM → 기존 채널 합산·리샘플링 → PC 억제 → int16 경계 → Studio LPF/split/Envelope/Gate → Intensity 곡선·90Hz 파형·tanh·Mix 제한·AA → 파형 에너지 → XInput 두 모터`

- Studio 초기값은 저장소 `Audio-Haptics.profile.json`의 참고값입니다. 사용자 실제 설정으로 가정하지 않습니다. 프로필에서 관련 오디오 설정만 가져올 수 있습니다.
- Mix는 추가 제한을 적용하므로 Native 기여도 0이어도 Replace와 다릅니다. Native 입력은 DS5Light의 4채널 복제를 기준으로 한 PC 처리 PCM입니다. 원래 게임의 XInput 진동이 아닙니다.
- `Native only`는 Studio auto-haptics OFF에 해당합니다. 파형의 Native 경로는 남습니다. 전체 출력 종료는 **정지**를 사용합니다.
- 두 모터는 오디오 좌우가 아닙니다. 좌우의 파형 에너지를 합쳐 저주파·고주파 모터 배율을 적용합니다. 90Hz 샘플을 XInput에 직접 전달하지 않습니다.
- 모터 배율·곡선·20ms 에너지 평활·10ms 출력 간격·150ms 만료는 조정 가능한 실험값입니다. 원본 DSP와 달라지는 변환 경계이며 아직 Flydigi에 보정하지 않았습니다.
- DualSense 전송용 3kHz 리샘플링·int8/BT 패킷, 스피커/마이크·조명·커스텀 트리거는 이 실행기에 없습니다. 이 부분과 실제 액추에이터의 차이 때문에 원본 체감과 동일하다고 보증하지 않습니다.

## 소스 실행과 빌드

Python 3.12 x64 가상환경에서 저장소의 고정 의존성을 설치합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe scripts\build_studio_runtime.py --with-reference
.\.venv\Scripts\python.exe xinput_app.py
```

네이티브 빌드는 기존 고정 Zig 0.13.0을 `work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe`에서 사용합니다. 확보 방법/체크섬은 `docs/studio-dsp-comparison.md`에 있습니다. 게임별 캡처 보조 프로그램은 Windows의 .NET Framework 4.x C# 컴파일러로 빌드합니다.

```powershell
.\build_xinput.ps1
```

빌드는 선택한 단위 검증, DLL/C# 컴파일, PyInstaller, 고지·소스 묶음, 패키징된 앱의 합성 PCM 및 숨긴 GUI 검증을 실행합니다. 장치나 모터는 열지 않습니다. 결과는 `dist-xinput/XInputLight/`, 검증 보고서는 `reports/xinput-build/`입니다.

실행 파일의 코드·DLL 입력은 `build-receipt.json`으로 연결합니다. 코드나 바이너리가 달라지면 이전 실행 파일을 다시 포장할 수 없고 재빌드해야 합니다. 문서/테스트 갱신 후 휴대용 묶음은 다음 명령으로 갱신합니다.

```powershell
.\.venv\Scripts\python.exe scripts\package_xinput.py dist-xinput/XInputLight --portable
```

```powershell
.\.venv\Scripts\python.exe xinput_app.py --self-test reports/xinput-build/source-selftest.json --gui-smoke
```

호스트/제한된 실행 환경에서 Tcl 초기화가 차단될 수 있습니다. 정상 Windows 데스크톱에서 검사해야 하며, 해당 실패를 Tcl 설치 파일 수정으로 우회하지 않습니다.

self-test는 먼저 기존 보고서를 새 `running`/`passed: false` 상태로 교체합니다. 완료 시 `passed`, `failed` 또는 `interrupted`와 실행 시각·실패 단계를 기록합니다. 성공 여부는 이번 실행의 종료 코드와 보고서를 함께 확인하세요. 쓰기 권한이나 강제 종료로 최종 기록을 남기지 못하면 `running`은 성공이 아닙니다.

라이선스/출처는 `LICENSE.txt`, `LICENSE_EN.txt`, `SOURCES.md`, `THIRD_PARTY/`를 유지합니다. Studio 유래 파일의 MPL 및 MIT 고지도 보존했습니다. 대응 소스·검증·빌드 스크립트는 `XInputLight-source.zip`에 들어 있습니다. 새 DLL 컴파일러는 실행 시 필요하지 않습니다.
